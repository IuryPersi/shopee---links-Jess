"""Importar o arquivo que a Shopee baixa no painel de afiliados: Oferta -> Oferta de produto -> marcar
os produtos -> Obter link (.csv). Sem a Open API, e o caminho OFICIAL de pegar varios links de uma vez,
com os dados da propria Shopee (Central de Ajuda: "Saiba Como Obter Link em Massa").

As colunas exatas do arquivo do Brasil nao estao documentadas - a Central de Ajuda so cita "Offer
Link" (nas Filipinas a coluna e "Trackable Link"). Por isso a leitura e TOLERANTE e TRANSPARENTE:
- reconhece os nomes de coluna conhecidos, em ingles e portugues, e diz quais achou e quais faltam;
- sem cabecalho conhecido, acha a coluna de link pelo conteudo (links curtos da Shopee);
- preco "original"/"de" e ignorado de proposito (decisao do dono, 17/10: o "De" so vem do historico);
- nunca adivinha: preco com faixa (variacoes) ou valor ilegivel vira motivo de recusa, nao numero.

Com os dados que o arquivo trouxer, aplica os MESMOS filtros da rodada automatica (config/nicho.json,
"filtros": vendas, nota, faixa de preco e comissao minimas) e os bloqueios NBCAL pelo nome, no modo
mais rigido. Os aprovados (os mais vendidos primeiro) viram linhas "LINK PRECO NOME" na caixa do
"Montar postagens", 10 por leva, para a pessoa revisar. Dali em diante o caminho e o de sempre:
conferir o link na Shopee, conta dela, NBCAL de novo, confirmacao, historico e assinatura.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from .links import host_shopee, links_do_texto
from .postagem import MAX_LOTE, bloqueio_do_nome, hmac_local, item_valido
from .texto import milhar, nome_curto, reais

VERSAO_IMPORTACAO = 1
TAM_CSV = 300_000  # caracteres do arquivo
MAX_PRODUTOS = 200  # linhas de produto lidas por arquivo
_TAM_CELULA = 2_000
_HOSTS_CURTOS = ("s.shopee.com.br", "shope.ee", "shp.ee")


def _chave(texto) -> str:
    """'Taxa de Comissão (%)' -> 'taxadecomissao%': sem acento, sem espaco, minusculas."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9%]", "", t)


# Nomes de coluna aceitos, na ordem de preferencia (ingles do painel e portugues)
CABECALHOS = {
    "link": ("offerlink", "trackablelink", "linkdaoferta", "linkdeoferta", "linkdeafiliado", "linkafiliado",
             "affiliatelink", "shortlink", "linkcurto", "linkrastreavel"),
    "nome": ("itemname", "productname", "nomedoproduto", "nomedoitem", "nomeproduto", "produto", "nome",
             "name", "titulo", "title"),
    "preco": ("price", "itemprice", "preco", "precodoproduto", "precoatual", "currentprice", "precodevenda",
              "saleprice", "precopromocional", "pricemin", "minprice", "precominimo"),
    "preco_max": ("pricemax", "maxprice", "precomaximo"),
    "vendas": ("sales", "sold", "vendas", "vendidos", "itemsold", "historicalsold", "quantidadevendida",
               "totalvendido", "salescount"),
    "comissao": ("commissionrate", "taxadecomissao", "taxacomissao", "percentualdecomissao", "comissaopercentual"),
    "nota": ("rating", "ratingstar", "avaliacao", "nota", "itemrating", "estrelas", "notamedia"),
    "item": ("itemid", "iddoitem", "iddoproduto", "productid", "idproduto"),
    "loja": ("shopname", "loja", "nomedaloja", "shop", "vendedor", "seller", "sellername"),
}
# o preco "de" do vendedor nunca entra (decisao do dono, 17/10/2026)
IGNORADOS = ("originalprice", "precooriginal", "precode", "pricebeforediscount", "precosemdesconto",
             "precocheio", "priceoriginal")
# "Comissao"/"Commission" sozinhos podem ser o VALOR em R$: so contam como taxa com "%" no cabecalho
_COMISSAO_SO_COM_PCT = ("comissao", "commission")
_CONHECIDOS = {n for nomes in CABECALHOS.values() for n in nomes} | set(IGNORADOS) | set(_COMISSAO_SO_COM_PCT)
# campos que nunca sao nome de produto: o resto da linha (nomes, loja, colunas desconhecidas) passa pelo NBCAL
_CAMPOS_NAO_TEXTO = ("link", "preco", "preco_max", "vendas", "nota", "comissao", "item")


def _mapear(cabecalho: list[str]) -> tuple[dict[str, list[int]], set[int], set[int]]:
    """(campo -> TODAS as colunas dele, colunas com '%' no cabecalho, colunas ignoradas de proposito).
    69a rodada: com duas colunas do mesmo campo (ex.: 'Item Name' e 'Product Name'; 'Price' e 'Min Price'),
    as duas contam - escolher uma so escondia a outra do NBCAL e da checagem de variacoes. O '%' e a UNIDADE
    da coluna, nao parte do nome ('Commission Rate (%)' e a taxa de comissao, em percentual)."""
    mapa: dict[str, list[int]] = {}
    percentuais, ignoradas = set(), set()
    for j, texto in enumerate(cabecalho):
        chave = _chave(texto)
        base, pct = chave.replace("%", ""), "%" in chave
        if pct:
            percentuais.add(j)
        if base in IGNORADOS:
            ignoradas.add(j)
            continue
        for campo, nomes in CABECALHOS.items():
            if base in nomes or (campo == "comissao" and pct and base in _COMISSAO_SO_COM_PCT):
                mapa.setdefault(campo, []).append(j)
                break
    return mapa, percentuais, ignoradas


def _numero(token: str) -> float | None:
    """'29,90' '29.90' '1.299,90' '1,299.90' '1.299' '29' -> float. Ambiguo ou estranho -> None."""
    t = token.strip()
    if not t or not re.fullmatch(r"[0-9][0-9.,]*", t, re.ASCII) or len(t) > 20:
        return None
    if "," in t and "." in t:
        decimal = "," if t.rfind(",") > t.rfind(".") else "."
        milhar_sep = "." if decimal == "," else ","
        inteiro, _, frac = t.rpartition(decimal)
        grupos = inteiro.split(milhar_sep)
        if not (1 <= len(grupos[0]) <= 3 and all(len(g) == 3 for g in grupos[1:]) and 1 <= len(frac) <= 2):
            return None
        t = "".join(grupos) + "." + frac
    elif "," in t or "." in t:
        sep = "," if "," in t else "."
        partes = t.split(sep)
        if len(partes) == 2 and 1 <= len(partes[1]) <= 2:
            t = partes[0] + "." + partes[1]  # decimal
        elif 1 <= len(partes[0]) <= 3 and all(len(p) == 3 for p in partes[1:]):
            t = "".join(partes)  # separador de milhar
        else:
            return None
    try:
        valor = float(t)
    except ValueError:
        return None
    return valor if math.isfinite(valor) else None


# 67a rodada: gramatica EXATA da celula - um preco so, ou uma faixa completa "A - B". Sinal, faixa
# incompleta ("29,90 -") ou qualquer texto a mais -> None.
_NUM = r"([0-9](?:[0-9.,]*[0-9])?)"
_MOEDA = r"(?:r\$|brl)?\s*"
_PRECO_UNICO = re.compile(rf"\s*{_MOEDA}{_NUM}\s*", re.IGNORECASE)
_PRECO_FAIXA = re.compile(rf"\s*{_MOEDA}{_NUM}\s*(?:-|–|—|~|a|ate|até|to)\s*{_MOEDA}{_NUM}\s*", re.IGNORECASE)


def preco_do_arquivo(valor) -> tuple[float, float] | None:
    """(menor, maior) do preco escrito na celula: 'R$ 29,90', '29.9', 'R$ 10,00 - R$ 20,00'. Qualquer
    outra coisa (ex.: '29,90 (10% OFF)', '-29,90', '29,90 -') ou valor fora de R$ 0,50-100.000 -> None."""
    s = str(valor or "")
    if not s.strip() or len(s) > 60:
        return None
    m = _PRECO_UNICO.fullmatch(s) or _PRECO_FAIXA.fullmatch(s)
    if not m:
        return None
    numeros = [_numero(g) for g in m.groups()]
    if any(n is None for n in numeros):
        return None
    menor, maior = round(numeros[0], 2), round(numeros[-1], 2)
    if maior < menor or not (0.5 <= menor <= 100_000 and 0.5 <= maior <= 100_000):
        return None
    return menor, maior


def vendas_do_arquivo(valor) -> int | None:
    """'1234', '1.234', '1,2mil', '1.2k', '0.499k', '10k+', '+10 mil vendidos' -> inteiro. Senao None.
    69a rodada: com multiplicador (k, mil, mi), o numero e DECIMAL ('0.499k' = 499) - antes passava pela
    regra de milhar e virava 499 mil. Sem multiplicador, tem de ser inteiro ('1.234' = 1234)."""
    s = unicodedata.normalize("NFKC", str(valor or "")).strip().lower()
    m = re.fullmatch(r"\+?\s*([0-9][0-9.,]*)\s*(k|mil|mi|m|milhao|milhoes|milhão|milhões)?\s*\+?"
                     r"\s*(?:vendidos?|vendas|sold)?", s)
    if not m:
        return None
    if m.group(2):
        dec = re.fullmatch(r"([0-9]{1,4})(?:[.,]([0-9]{1,3}))?", m.group(1))
        if not dec:
            return None
        numero = int(dec.group(1)) + (int(dec.group(2)) / 10 ** len(dec.group(2)) if dec.group(2) else 0)
        total = numero * (1_000 if m.group(2) in ("k", "mil") else 1_000_000)
    else:
        numero = _numero(m.group(1))
        if numero is None or numero != int(numero):
            return None
        total = numero
    return int(round(total)) if 0 <= total <= 10**9 else None


def nota_do_arquivo(valor) -> float | None:
    """'4.9', '4,9', '4.9/5' -> 4.9 (de 0 a 5). Senao None."""
    m = re.fullmatch(r"([0-5](?:[.,][0-9]{1,2})?)\s*(?:/\s*5)?", str(valor or "").strip())
    if not m:
        return None
    nota = float(m.group(1).replace(",", "."))
    return nota if 0 <= nota <= 5 else None


AMBIGUA = "ambigua"


def comissao_do_arquivo(valor, coluna_em_percentual: bool = False):
    """Taxa como fracao. Com unidade ('10%', ou coluna 'Taxa de comissao (%)'): sempre percentual, entao
    '0,5' numa coluna (%) e 0,5% (67a rodada: antes virava 50%). Sem unidade: '10' -> 10%; numero menor
    que 1 sem unidade ('0.1') e AMBIGUA (10% como fracao ou 0,1%?) -> devolve AMBIGUA, e o filtro de
    comissao nao usa o valor. Ilegivel -> None."""
    s = str(valor or "").strip()
    m = re.fullmatch(r"([0-9]{1,3}(?:[.,][0-9]{1,4})?)\s*(%?)", s)
    if not m:
        return None
    taxa = float(m.group(1).replace(",", "."))
    if taxa == 0:  # 68a rodada: zero e zero em qualquer unidade - nunca "ambiguo"
        return 0.0
    if m.group(2) or coluna_em_percentual or taxa >= 1:
        taxa /= 100
    else:
        return AMBIGUA
    return taxa if 0 <= taxa <= 1 else None


def _pct(taxa: float) -> str:
    """0.035 -> '3,5%'; 0.03 -> '3%'."""
    texto = f"{taxa * 100:.1f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",") + "%"


def _item(valor) -> int | None:
    s = str(valor or "").strip()
    if not (s.isascii() and s.isdigit() and len(s) <= 20):
        return None
    item = int(s)
    return item if item_valido(item) else None


def _linhas_csv(texto: str) -> list[list[str]]:
    texto = texto.lstrip("﻿")
    primeira = texto.split("\n", 1)[0]
    delimitador = max((",", ";", "\t"), key=primeira.count)  # o mais frequente na 1a linha
    linhas: list[list[str]] = []
    for linha in csv.reader(io.StringIO(texto), delimiter=delimitador):
        linhas.append(list(linha))  # INTEIRAS: cortar antes do NBCAL escondia o fim do nome (67a rodada)
        if len(linhas) > MAX_PRODUTOS + 6:
            break
    return linhas


def _link_curto(valor: str) -> bool:
    links = links_do_texto(valor, limite=1)
    return bool(links) and (urlsplit(links[0]).hostname or "") in _HOSTS_CURTOS


def _colunas_pelo_conteudo(dados: list[list[str]], usadas: set[int]) -> list[int]:
    """TODAS as colunas em que a maioria das celulas preenchidas e link CURTO da Shopee (o link de
    afiliado; o endereco comum do produto nao serve). 70a rodada: com duas candidatas, as duas contam e a
    linha em que elas discordam e recusada - escolher uma so podia pegar o link de outro produto."""
    largura = max((len(linha) for linha in dados), default=0)
    colunas = []
    for j in range(largura):
        if j in usadas:
            continue
        valores = [linha[j] for linha in dados if j < len(linha) and linha[j].strip()]
        curtos = sum(1 for v in valores if _link_curto(v))
        if valores and curtos / len(valores) >= 0.6:
            colunas.append(j)
    return colunas


def bloqueio_dos_textos(textos: list[str], cfg: dict) -> str | None:
    """NBCAL em cada texto da linha E no conjunto deles (72a rodada: 'Garrafinha Silicone' numa coluna e
    'infantil' em outra passam separados, mas juntos sao recipiente infantil). Os dois jeitos: uma excecao
    num texto nunca neutraliza o bloqueio de outro."""
    textos = [t for t in textos if t]
    for t in textos + ([" ".join(textos)] if len(textos) > 1 else []):
        bloqueio = bloqueio_do_nome(t, cfg, "maternidade")
        if bloqueio:
            return bloqueio
    return None


def importar(texto: str, cfg: dict) -> dict:
    """Le o arquivo e devolve o relatorio: colunas achadas, avisos, aprovados (os mais vendidos
    primeiro) e recusados com o motivo. Nunca levanta excecao: arquivo estranho vira 'erro'."""
    rel: dict = {"versao": VERSAO_IMPORTACAO, "erro": None, "colunas": {}, "avisos": [], "lidos": 0,
                 "deixados": 0, "aprovados": [], "recusados": []}
    if not isinstance(texto, str) or not texto.strip():
        rel["erro"] = "O arquivo está vazio."
        return rel
    if len(texto) > TAM_CSV:
        rel["erro"] = "Arquivo grande demais: na Shopee, marque menos produtos de cada vez."
        return rel
    try:
        linhas = _linhas_csv(texto)
    except csv.Error:
        rel["erro"] = "Não consegui ler o arquivo como planilha (.csv)."
        return rel

    cab = next((i for i, linha in enumerate(linhas[:5])
                if any(_chave(c).replace("%", "") in _CONHECIDOS for c in linha)), None)
    if cab is None and linhas and not any(_link_curto(c) for c in linhas[0]):
        cab = 0  # cabecalho com nomes desconhecidos: a 1a linha nao e produto
    cabecalho = linhas[cab] if cab is not None else []
    dados = linhas[cab + 1:] if cab is not None else linhas
    mapa, percentuais, ignoradas = _mapear(cabecalho)
    if "link" not in mapa:
        usadas = {j for cols in mapa.values() for j in cols} | ignoradas
        colunas = _colunas_pelo_conteudo(dados, usadas)
        if not colunas:
            rel["erro"] = ("Não achei a coluna de links da Shopee neste arquivo. Use o arquivo que a Shopee baixa "
                           "em Oferta de produto → Obter link.")
            return rel
        mapa["link"] = colunas

    def titulo(j: int) -> str:
        return cabecalho[j].strip()[:40] if j < len(cabecalho) and cabecalho[j].strip() else f"coluna {j + 1}"
    rel["colunas"] = {campo: ", ".join(titulo(j) for j in cols) for campo, cols in mapa.items()}
    nao_texto = {j for campo in _CAMPOS_NAO_TEXTO for j in mapa.get(campo, [])}

    for j in sorted(ignoradas):
        rel["avisos"].append(f"A coluna \"{titulo(j)}\" foi ignorada de propósito: o \"De\" só vem do histórico do "
                             "robô, nunca do preço que a loja diz.")
    if "preco" not in mapa:
        rel["avisos"].append("O arquivo não traz o preço: na caixa, troque PREÇO pelo preço de cada produto.")
    if "vendas" not in mapa:
        rel["avisos"].append("O arquivo não traz as vendas: confira no app se tem 500 ou mais vendidos.")
    if "nota" not in mapa:
        rel["avisos"].append("O arquivo não traz a nota: confira no app se é 4,8 ou mais.")
    if "comissao" not in mapa:
        rel["avisos"].append("O arquivo não traz a taxa de comissão: confira no painel de afiliados.")

    f = cfg.get("filtros") or {}
    vendas_min = int(f.get("vendas_minimas", 500))
    nota_min = float(f.get("nota_minima", 4.8))
    preco_min, preco_max = float(f.get("preco_minimo", 12.0)), float(f.get("preco_maximo", 300.0))
    comissao_min = float(f.get("comissao_minima", 0.03))
    vistos_links: set = set()
    vistos_itens: set = set()
    comissao_ambigua = False
    links_longos = 0
    primeira = (cab + 2) if cab is not None else 1  # numero da linha no arquivo

    for n, linha in enumerate(dados, primeira):
        if not any(c.strip() for c in linha):
            continue
        if rel["lidos"] >= MAX_PRODUTOS:
            rel["deixados"] += 1
            continue
        rel["lidos"] += 1

        def celulas(campo: str) -> list[tuple[int, str]]:
            """(coluna, valor) de TODAS as colunas do campo nesta linha (vazias de fora)."""
            return [(j, linha[j].strip()) for j in mapa.get(campo, []) if j < len(linha) and linha[j].strip()]

        nomes = [" ".join(v.split()) for _, v in celulas("nome")]
        nome_original = nomes[0] if nomes else ""
        rotulo = nome_original[:90] or f"linha {n}"

        def recusar(motivo: str):
            rel["recusados"].append({"linha": n, "nome": rotulo, "motivo": motivo})

        if any(len(c) > _TAM_CELULA for c in linha):  # 67a: nunca cortar - recusa a linha inteira
            recusar("texto grande demais nesta linha")
            continue
        achados_link = [(v, links_do_texto(v, limite=2)) for _, v in celulas("link")]
        if any(len(ls) > 1 for _, ls in achados_link):
            recusar("mais de um link na mesma célula")
            continue
        # 70a rodada: a celula do link tem de ser SO o link - texto junto (ex.: "... acompanha chupeta")
        # sumiria na extracao e escaparia do NBCAL
        if any(len(ls) != 1 or v != ls[0] for v, ls in achados_link):
            recusar("a coluna do link tem texto além do link")
            continue
        links = {ls[0] for _, ls in achados_link if ls}
        if len(links) > 1:
            recusar("links diferentes na mesma linha")
            continue
        link = next(iter(links), "")
        if not link or not host_shopee(link):
            recusar("sem link da Shopee nesta linha")
            continue
        # 30/11: so link CURTO (s.shopee.com.br, shope.ee). O link longo ja traz a marcacao escrita no
        # endereco, que o robo nao aceita como prova (39a rodada: marcacao escrita a mao parece igual) -
        # todo link longo seria recusado na montagem; melhor avisar aqui, com o que fazer
        if (urlsplit(link).hostname or "") not in _HOSTS_CURTOS:
            links_longos += 1
            recusar("link longo: na Shopee, escolha o link CURTO antes de clicar em Obter link")
            continue
        itens = {_item(v) for _, v in celulas("item")}
        if None in itens or len(itens) > 1:
            recusar("ID do produto ilegível ou diferente entre colunas")
            continue
        item = next(iter(itens), None)
        if link in vistos_links or (item is not None and item in vistos_itens):
            recusar("produto repetido no arquivo")
            continue
        # NBCAL, no modo mais rigido (como em maternidade), em TODO texto da linha que nao e link, preco,
        # numero ou ID: todos os nomes (69a), loja e colunas desconhecidas - sempre o texto INTEIRO
        textos = [" ".join(c.split()) for j, c in enumerate(linha) if j not in nao_texto and c.strip()]
        bloqueio = bloqueio_dos_textos(textos, cfg)
        if bloqueio:
            recusar(bloqueio)
            continue
        # 71a rodada: a coluna de maximo e conferida SEMPRE, com ou sem coluna de preco - texto nela
        # (ex.: "acompanha chupeta") nao pode passar so porque falta a outra coluna
        maximos = [(v, preco_do_arquivo(v)) for _, v in celulas("preco_max")]
        if "preco_max" in mapa and not maximos:
            recusar("preço máximo ausente no arquivo")
            continue
        ruim = next((v for v, faixa in maximos if faixa is None or faixa[0] != faixa[1]), None)
        if ruim is not None:  # 67a/68a: o maximo e UM valor legivel, nunca uma faixa
            recusar(f"preço máximo ilegível no arquivo (\"{ruim[:30]}\")")
            continue
        preco = None
        if "preco" in mapa:
            valores_preco = [(v, preco_do_arquivo(v)) for _, v in celulas("preco")]
            if not valores_preco or any(faixa is None for _, faixa in valores_preco):
                ruim = next((v for v, faixa in valores_preco if faixa is None), "")
                recusar(f"preço ilegível no arquivo (\"{ruim[:30]}\")")
                continue
            menor = min(faixa[0] for _, faixa in valores_preco)
            maior = max(faixa[1] for _, faixa in valores_preco)
            if any(faixa[1] < menor for _, faixa in maximos):
                recusar("preço máximo menor que o mínimo no arquivo")
                continue
            maior = max([maior] + [faixa[1] for _, faixa in maximos])
            if maior - menor > 0.005:  # 69a: precos diferentes em colunas diferentes tambem sao variacoes
                recusar(f"tem variações de preço ({reais(menor)} a {reais(maior)}): monte este à mão, com o "
                        "preço da opção que for divulgar")
                continue
            if not (preco_min <= menor <= preco_max):
                recusar(f"preço {reais(menor)} fora da faixa ({reais(preco_min)} a {reais(preco_max)})")
                continue
            preco = menor
        vendas = None
        if "vendas" in mapa:
            lidas = [(v, vendas_do_arquivo(v)) for _, v in celulas("vendas")]
            ruim = next((v for v, x in lidas if x is None), None) if lidas else ""
            if ruim is not None:
                recusar(f"vendas ilegíveis no arquivo (\"{ruim[:30]}\")")
                continue
            vendas = min(x for _, x in lidas)  # colunas que discordam: vale a MENOR
            if vendas < vendas_min:
                recusar(f"só {milhar(vendas)} vendidos (mínimo {milhar(vendas_min)})")
                continue
        nota = None
        if "nota" in mapa:
            lidas = [(v, nota_do_arquivo(v)) for _, v in celulas("nota")]
            ruim = next((v for v, x in lidas if x is None), None) if lidas else ""
            nota = min((x for _, x in lidas if x is not None), default=None)
            if ruim is not None or nota is None or nota < nota_min:
                mostra = ruim if ruim else str(nota if nota is not None else "ausente").replace(".", ",")
                recusar(f"nota {mostra[:10] or 'ausente'} (mínimo {str(nota_min).replace('.', ',')})")
                continue
        comissao = None
        if "comissao" in mapa:
            lidas = [(v, comissao_do_arquivo(v, j in percentuais)) for j, v in celulas("comissao")]
            ruim = next((v for v, x in lidas if x is None), None) if lidas else ""
            if ruim is not None:
                recusar(f"comissão ilegível no arquivo (\"{ruim[:20]}\")")
                continue
            numericas = [x for _, x in lidas if x != AMBIGUA]
            if len(numericas) < len(lidas):  # sem unidade e menor que 1: nao da para saber; nao filtra por ela
                comissao_ambigua = True
            if numericas:
                comissao = min(numericas)
                if comissao < comissao_min:
                    recusar(f"comissão de {_pct(comissao)} (mínimo {_pct(comissao_min)})")
                    continue
        vistos_links.add(link)
        if item is not None:
            vistos_itens.add(item)
        curto = nome_curto(nome_original) if nome_original else ""
        loja = next((" ".join(v.split()) for _, v in celulas("loja")), "")
        # 72a rodada: os textos vao INTEIROS (cada um ja e <= 2.000 caracteres) para o NBCAL de amanha poder
        # rever com as regras de entao; cortar so na exibicao
        rel["aprovados"].append({"linha": n, "link": link, "item": item, "preco": preco,
                                 "nome": "" if curto == "Produto" else curto, "nome_original": nome_original,
                                 "textos": textos, "vendas": vendas, "nota": nota, "comissao": comissao,
                                 "loja": loja[:60]})
    if comissao_ambigua:
        rel["avisos"].append("A comissão veio sem unidade (ex.: 0,1): não dá para saber se é 10% ou 0,1%, então "
                             "o robô não filtrou pela comissão. Confira no painel de afiliados.")
    if links_longos:
        rel["avisos"].insert(0, f"{links_longos} link(s) do arquivo são LONGOS (shopee.com.br/…). O robô só confere "
                                "link CURTO (s.shopee.com.br/…): na Shopee, escolha o formato de link curto antes de "
                                "clicar em Obter link e baixe o arquivo de novo.")
    rel["aprovados"].sort(key=lambda a: (-(a["vendas"] or 0), -(a["comissao"] or 0), a["linha"]))
    return rel


def texto_da_leva(aprovados: list, inicio: int, cfg: dict) -> str:
    """As linhas 'LINK PRECO NOME' de uma leva (MAX_LOTE produtos a partir de `inicio`), refeitas e
    conferidas a partir do relatorio salvo: link curto da Shopee, preco na faixa, nome limpo. 70a rodada:
    o NBCAL roda de novo nos nomes INTEIROS salvos (com as regras de hoje) ANTES de qualquer limpeza."""
    linhas = []
    for a in (aprovados or [])[max(0, int(inicio)):max(0, int(inicio)) + MAX_LOTE]:
        if not isinstance(a, dict):
            continue
        link = a.get("link")
        if not (isinstance(link, str) and links_do_texto(link, limite=2) == [link] and host_shopee(link)
                and (urlsplit(link).hostname or "") in _HOSTS_CURTOS):
            continue
        textos = a.get("textos") if isinstance(a.get("textos"), list) else []
        nomes = [str(t) for t in textos] + [str(a.get(k)) for k in ("nome_original", "nome") if a.get(k) is not None]
        if any(len(n) > _TAM_CELULA for n in nomes) or bloqueio_dos_textos([" ".join(n.split()) for n in nomes], cfg):
            continue
        preco = a.get("preco")
        ok_preco = isinstance(preco, (int, float)) and not isinstance(preco, bool) and 0.5 <= preco <= 100_000
        preco_txt = f"{preco:.2f}".replace(".", ",") if ok_preco else "PREÇO"
        nome = nome_curto(str(a.get("nome") or "")) if a.get("nome") else ""
        linhas.append(" ".join(x for x in (link, preco_txt, "" if nome == "Produto" else nome) if x))
    return "\n".join(linhas)


def _assinatura_relatorio(rel: dict) -> str:
    corpo = {k: v for k, v in rel.items() if k != "assinatura"}
    return hmac_local("importacao:" + json.dumps(corpo, ensure_ascii=False, sort_keys=True, default=str))


def salvar_importacao(pasta: Path, rel: dict):
    """Grava o relatorio ASSINADO com a chave local (70a rodada: o mesmo modelo das postagens - um
    importacao.json alterado fora do robo nao vale mais)."""
    rel = {**rel, "assinatura": ""}
    rel["assinatura"] = _assinatura_relatorio(rel)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "importacao.json"
    temporario = destino.with_suffix(".json.tmp")
    temporario.write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, destino)


def numero_seguro(valor) -> bool:
    """Numero que a tela pode formatar sem quebrar: float finito, ou inteiro de ate 15 digitos (68a rodada:
    o JSON aceita inteiro de 400 digitos, e math.isfinite/float() estouram com ele). Nunca bool."""
    if isinstance(valor, bool):
        return False
    if isinstance(valor, int):
        return -10**15 <= valor <= 10**15
    return isinstance(valor, float) and math.isfinite(valor) and abs(valor) <= 1e15


_finito = numero_seguro


def ler_importacao(pasta: Path) -> dict | None:
    """O ultimo relatorio salvo, com TODOS os campos que a tela usa conferidos e normalizados (67a
    rodada: um campo de tipo estranho derrubava a pagina). Estrutura central estranha -> None."""
    try:
        rel = json.loads((pasta / "importacao.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(rel, dict) or rel.get("versao") != VERSAO_IMPORTACAO:
        return None
    import hmac
    assinatura = rel.get("assinatura")
    try:
        if not isinstance(assinatura, str) or not hmac.compare_digest(
                assinatura.encode("utf-8"), _assinatura_relatorio(rel).encode("utf-8")):
            return None  # alterado fora do robo (ou de outra versao): nao vale
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(rel.get("aprovados"), list) or not isinstance(rel.get("recusados"), list):
        return None
    rel["aprovados"] = [a for a in rel["aprovados"] if isinstance(a, dict)]
    rel["recusados"] = [r for r in rel["recusados"] if isinstance(r, dict)]
    avisos = rel.get("avisos")
    rel["avisos"] = [a for a in avisos if isinstance(a, str)] if isinstance(avisos, list) else []
    colunas = rel.get("colunas")
    rel["colunas"] = {str(k): str(v) for k, v in colunas.items() if isinstance(v, str)} if isinstance(colunas, dict) else {}
    for campo in ("quando", "arquivo", "id"):
        if not isinstance(rel.get(campo), str):
            rel[campo] = ""
    if rel.get("erro") is not None and not isinstance(rel["erro"], str):
        rel["erro"] = "O relatório salvo está estragado: importe o arquivo de novo."
    inicio = rel.get("inicio")
    if not (isinstance(inicio, int) and not isinstance(inicio, bool) and 0 <= inicio < 10**6):
        rel["inicio"] = 0
    if not (_finito(rel.get("lidos")) and 0 <= rel["lidos"] <= 10**6):
        rel["lidos"] = len(rel["aprovados"]) + len(rel["recusados"])
    rel["enviado"] = rel.get("enviado") is True
    return rel
