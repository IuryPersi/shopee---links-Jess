"""'Montar postagem': enquanto a Open API nao e liberada, a pessoa acha a promocao na Shopee, gera o
link no painel de afiliados (Link personalizado) e cola aqui o link e o preco que esta vendo.

O robo:
  1. confere o link na Shopee real com as MESMAS regras do 'Conferir links' - so monta a mensagem
     se o nivel for OK (endereco de produto + marcacao de afiliado posta pela Shopee);
  2. pega o nome que a Shopee pos no endereco (ou o nome digitado) e barra NBCAL, falsificacao e
     proibidos com os MESMOS bloqueios do nicho - os dois nomes passam pelo bloqueio;
  3. limpa o nome com o mesmo filtro da rodada (so palavras do vocabulario, nenhum numero ou
     promessa do vendedor);
  4. monta a mensagem no formato de sempre, so com "Por R$ Y": o "De R$ X" so existe quando o
     historico do robo comprova a queda (decisao do dono, 17/10), e aqui nao ha historico.
O preco e o que a pessoa digitou: a mensagem avisa que pode mudar, e a tela pede para conferir no app.

Historico das anotacoes (23/11): cada preco digitado com link conferido fica anotado (banco, tabela
propria). Quando as anotacoes DELA comprovam a queda - com as MESMAS regras do detector de desconto
falso da rodada automatica (3 dias distintos ao longo de 4+ dias, referencia conservadora, gangorra e
"subiu antes" de fora) - a mensagem ganha "De R$ X por R$ Y". Sem isso, so "Por R$ Y".
"""
from __future__ import annotations

import re
import time

from .curadoria import menciona_sem_contexto, raiz_de_alimentacao, verificar_atencao, verificar_bloqueio
from .links import examinar_link, links_do_texto, nivel_do_exame, texto_do_exame
from .precos import RegrasPreco, avaliar
from .texto import nome_curto, reais

VERSAO_POSTAGEM = 2  # 45a rodada: mensagens montadas antes da correcao do bloqueio NBCAL nao valem mais
MAX_POSTAGENS = 40
MAX_LOTE = 10  # produtos por vez no "Montar postagens"
TAM_LOTE = 6000  # caracteres do texto colado
# queda acima disso nao vira "De": e mais provavel um preco digitado errado do que uma promocao
QUEDA_MAX_DE = 0.70
_TAM_NOME_DIGITADO = 150
_PRECO = re.compile(r"(?:R\$\s*)?([0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:[,.]([0-9]{1,2}))?", re.ASCII)


def ler_preco(texto) -> float | None:
    """'29,90', 'R$ 29,90', '1.299,90', '29.90', '30' -> float. Qualquer outra coisa -> None.
    Faixa aceita: de R$ 0,50 a R$ 100.000,00."""
    t = str(texto or "").strip().replace(" ", " ")
    if len(t) > 40:  # 62a rodada: 4.301 digitos derrubavam o int() (e o lote inteiro)
        return None
    m = _PRECO.fullmatch(t)
    if not m:
        return None
    inteiro, centavos = m.group(1), m.group(2)  # '29.90': inteiro=29, centavos=90; '1.299': mil
    try:
        valor = int(inteiro.replace(".", "")) + (int(centavos.ljust(2, "0")) / 100 if centavos else 0)
    except ValueError:
        return None
    return round(valor, 2) if 0.5 <= valor <= 100_000 else None


def _tags_validas(cfg: dict) -> dict:
    return {k: v for k, v in (cfg.get("tags") or {}).items() if not k.startswith("_") and isinstance(v, dict)}


# 54a rodada: a confirmacao vale em TODA tag - um copo de transicao sem palavra de bebe no titulo
# passava escolhendo 'cozinha'. Montar postagem e manual: a pessoa confirma cada produto.
TAGS_COM_CONFIRMACAO = ("bebe", "maternidade", "casa", "feminino", "cozinha", "limpeza")
CONFIRMACAO_EM_TODA_TAG = True
TEXTO_CONFIRMACAO = ("Confirmo que o produto NÃO é mamadeira, bico, chupeta, protetor de mamilo, copo ou caneca "
                     "de transição/treinamento nem alimento ou leite infantil (NBCAL)")
TEXTO_CONFIRMACAO_LOTE = ("Confirmo que NENHUM dos produtos colados é mamadeira, bico, chupeta, protetor de mamilo, "
                          "copo ou caneca de transição/treinamento nem alimento ou leite infantil (NBCAL)")


_SEM_DE = {
    "preco_de_sempre": "Pelas suas anotações, este é o preço de sempre: a mensagem sai sem \"De\".",
    "preco_recorrente": "Pelas suas anotações, já esteve neste preço (ou perto) no mês: a mensagem sai sem \"De\".",
    "subiu_antes": "Pelas suas anotações, o preço subiu antes de baixar: a mensagem sai sem \"De\".",
    "variacao_isca": "Pelas suas anotações, a queda não se confirma: a mensagem sai sem \"De\".",
}


def queda_do_de(preco: float, preco_de: float) -> float:
    """A queda que a mensagem anuncia: calculada com os valores que aparecem nela (geracao e validacao)."""
    return 1 - preco / preco_de


def preco_de_anotado(preco: float, anotacoes: list, agora: float, cfg: dict) -> tuple[float | None, str]:
    """(preco_de ou None, explicacao para a tela). `anotacoes` = [(ts, preco)] digitados ANTES,
    para este produto. Usa o detector da rodada automatica (precos.avaliar) sem afrouxar nada."""
    dias = len({time.localtime(ts)[:3] for ts, _ in anotacoes if ts < agora - 60})
    if not dias:
        return None, ("Primeiro preço anotado deste produto. O \"De\" só aparece depois de anotar o preço "
                      "em pelo menos 3 dias diferentes, ao longo de 4 dias ou mais, e ele cair de verdade.")
    regras = RegrasPreco.de_dict(cfg.get("regras_preco"))
    v = avaliar(preco, [(ts, p, p) for ts, p in anotacoes], agora, regras, aceitar_sem_historico=True)
    if v.confirmado and v.preco_normal and v.queda_real:
        queda = queda_do_de(preco, v.preco_normal)  # 62a: o MESMO calculo da validacao, sem arredondar
        if queda > QUEDA_MAX_DE:
            return None, (f"Queda de {round(queda * 100)}% contra as suas anotações: grande demais. "
                          "Confira o preço digitado; a mensagem sai sem \"De\".")
        return v.preco_normal, (f"\"De\" comprovado pelas suas anotações em {dias} dias: "
                                f"{round(queda * 100)}% abaixo do preço de referência.")
    if v.status in _SEM_DE:
        return None, _SEM_DE[v.status]
    return None, (f"Preço anotado em {dias} dia(s) antes de hoje. O \"De\" só aparece com pelo menos 3 dias "
                  "diferentes, ao longo de 4 dias ou mais, e uma queda de verdade.")


def bloqueio_do_nome(nome: str, cfg: dict, tag: str = "maternidade") -> str | None:
    """O motivo de o nome NAO poder ser divulgado (NBCAL, falsificacao, proibidos), ou None. As mesmas
    travas do manual desde a 52a rodada: bloqueios e combinados, mencao sem contexto (49a), raiz de
    alimentacao infantil em toda tag (marcas e exclusivas) e, em bebe/maternidade, a raiz ampla."""
    bloqueios = cfg.get("bloqueios") or {}
    combinados = cfg.get("bloqueios_combinados")
    bloqueio = (verificar_bloqueio(nome, bloqueios, combinados)
                or menciona_sem_contexto(nome, combinados))  # 49a: trava rigida no manual
    if not bloqueio:  # 51a/52a: trava por raiz no manual (marcas e exclusivas em toda tag)
        raiz_achada = (raiz_de_alimentacao(nome, combinados, toda_tag=True)
                       or (raiz_de_alimentacao(nome, combinados) if tag in ("bebe", "maternidade") else None))
        if raiz_achada:
            bloqueio = (f"item de alimentação infantil ('{raiz_achada}') não pode ser divulgado com "
                        "desconto (NBCAL); escolha outro produto")
    return bloqueio or None


def montar_postagem(link: str, preco_texto: str, cfg: dict, nome_digitado: str = "",
                    tag: str = "maternidade", abrir=None, confirmado: bool = False,
                    anotacoes=None, agora: float | None = None, exame: dict | None = None,
                    id_afiliado: str | None = None) -> dict:
    """Resultado SEMPRE com 'ok' e 'motivos'. So ha 'mensagem' quando ok=True. Nas tags de bebe e
    maternidade a pessoa tem de CONFIRMAR que o produto nao e NBCAL (52a rodada: nenhuma lista de
    palavras cobre todos os titulos reais; as travas automaticas continuam valendo antes disso).
    `anotacoes(item_id, agora) -> [(ts, preco)]` da os precos ja anotados deste produto que a anotacao
    de `agora` nao vai substituir (None = sem historico). `id_afiliado` (so os digitos, de
    dados/conta.json): quando existe, o link tem de ter a marcacao DESSA conta - link gerado por outra
    pessoa daria a comissao a ela."""
    exame = exame if exame is not None else examinar_link(link, abrir=abrir)
    agora = time.time() if agora is None else agora
    preco = ler_preco(preco_texto)
    nome_digitado = " ".join(str(nome_digitado or "").split())  # INTEIRO: o bloqueio le tudo (44a rodada)
    tags = _tags_validas(cfg)
    tag = tag if tag in tags else "maternidade" if "maternidade" in tags else next(iter(tags), "")
    emoji = str(tags.get(tag, {}).get("emoji") or "🛍️")
    motivos: list[str] = []

    link_ok = nivel_do_exame(exame) == "ok"
    if not link_ok:
        motivos.append(f"Link: {texto_do_exame(exame)}")
    elif id_afiliado and exame.get("afiliado") != f"an_{id_afiliado}":
        motivos.append(f"Link: a marcação de afiliado deste link é {exame.get('afiliado')}, não a sua "
                       f"(an_{id_afiliado}): a comissão iria para outra conta. Gere o link na sua conta "
                       "(painel de afiliados: Oferta de produto ou Link personalizado).")
    if preco is None:
        motivos.append("Preço: digite o preço que está na Shopee, por exemplo 29,90.")
    nome_endereco = exame.get("nome_inteiro") or exame.get("nome") or ""  # inteiro, nunca cortado
    if link_ok and not nome_endereco and not nome_digitado:
        motivos.append("Nome: o endereço do link não traz o nome do produto; digite o nome no campo Nome.")
    if (CONFIRMACAO_EM_TODA_TAG or tag in TAGS_COM_CONFIRMACAO) and confirmado is not True:
        motivos.append(f"Confirmação: marque \"{TEXTO_CONFIRMACAO}\".")
    if len(nome_digitado) > _TAM_NOME_DIGITADO:  # recusa em vez de cortar: cortar esconderia o fim
        motivos.append(f"Nome: use no máximo {_TAM_NOME_DIGITADO} caracteres no nome digitado.")

    for candidato in (nome_endereco, nome_digitado):  # os DOIS nomes passam pelo bloqueio
        if candidato:
            bloqueio = bloqueio_do_nome(candidato, cfg, tag)
            if bloqueio:
                motivos.append(f"Produto: {bloqueio}.")
                break
    avisos = [a for a in {verificar_atencao(n, cfg.get("atencao") or {}) for n in (nome_endereco, nome_digitado) if n} if a]

    base = nome_digitado or nome_endereco
    nome = nome_curto(base) if base else ""
    if base and nome == "Produto":  # o filtro do vocabulario nao deixou nada de pe
        motivos.append("Nome: depois de limpar promessas e números, não sobrou nome. Digite um nome simples, "
                       "por exemplo: Almofada de Amamentação.")
    resultado = {"versao": VERSAO_POSTAGEM, "link": link, "preco": preco, "tag": tag, "emoji": emoji,
                 "nome": nome, "nome_endereco": nome_endereco, "nome_digitado": nome_digitado,
                 "item": exame.get("item"), "afiliado": exame.get("afiliado") if nivel_do_exame(exame) == "ok" else None,
                 "conferencia": texto_do_exame(exame), "confirmado_nbcal": confirmado is True,
                 "avisos": avisos, "motivos": motivos, "ok": not motivos}
    if motivos:
        return resultado
    preco_de = None
    if anotacoes is not None and item_valido(exame.get("item")):
        preco_de, resultado["historico"] = preco_de_anotado(preco, list(anotacoes(exame["item"], agora) or []),
                                                            agora, cfg)
    if preco_de is not None:
        resultado["preco_de"] = preco_de
    resultado["mensagem"], resultado["mensagem_feed"] = mensagens(emoji, nome, preco, link, preco_de)
    return resultado


def linha_de_preco(preco: float, preco_de: float | None = None) -> str:
    if preco_de is None:
        return f"Por {reais(preco)}"
    return f"De {reais(preco_de)} por {reais(preco)} (-{round(queda_do_de(preco, preco_de) * 100)}%)"


def mensagens(emoji: str, nome: str, preco: float, link: str, preco_de: float | None = None) -> tuple[str, str]:
    """(mensagem com link, versao para o feed). A tela REMONTA com isto e so mostra o registro que
    bater (46a rodada: um JSON adulterado com 'ok' e mensagem qualquer nao vira 'Copiar mensagem')."""
    corpo = ["#publi · link de afiliado", f"{emoji} {nome}", linha_de_preco(preco, preco_de)]
    return ("\n".join(corpo + [f"👉 {link}", "Preço pode mudar a qualquer momento."]),
            "\n".join(corpo + ["🔗 Link nos stories", "Preço pode mudar a qualquer momento."]))


_SEPARADOR = re.compile(r"^[-–—|;:=>/]+$")
_COMECA_POR_NUMERO = re.compile(r"[\W_]*\d")  # '299,90', '299,90,', '(299', '½'... (qualquer digito Unicode)
ID_MAXIMO = 2 ** 63 - 1  # 64a rodada: o banco (SQLite) guarda inteiro de ate 64 bits


def item_valido(item) -> bool:
    """ID de produto que cabe no banco: inteiro (nao bool) entre 1 e 2^63-1."""
    return isinstance(item, int) and not isinstance(item, bool) and 0 < item <= ID_MAXIMO
_NUMERACAO = re.compile(r"^(?:[0-9]{1,2}[.)º°:-]?|[•*·▪►-])$")  # "1.", "2)", "•" antes do link


def _limpar_linha(linha: str) -> str:
    """62a rodada: so '\\n' separa produtos. Qualquer outro separador ou controle (tabulacao vertical,
    U+2028, \\x1c...) vira ESPACO dentro da linha - nunca corta o nome ('Kit<VT>Mamadeira' segue
    'Kit Mamadeira' e o bloqueio NBCAL ve tudo). Caracteres invisiveis de formato (largura zero)
    somem, para 'Mama<ZWSP>deira' continuar 'Mamadeira'."""
    import unicodedata
    saida = []
    for ch in linha:
        cat = unicodedata.category(ch)
        if cat == "Cf":
            continue
        saida.append(" " if cat in ("Cc", "Zl", "Zp", "Zs") or ch.isspace() else ch)
    return "".join(saida)


def ler_lote(texto: str) -> tuple[list[dict], int]:
    """Texto colado no 'Montar postagens': um produto por linha, `LINK PRECO [NOME]` (o preco logo
    DEPOIS do link; 'R$' opcional; tracos e barras entre eles sao ignorados; antes do link so cabe
    uma numeracao como '1.' ou '•'). Devolve ([{"linha", "link", "preco", "nome", "erro"}],
    linhas_ignoradas). Linha sem link e ignorada (titulo, texto solto); no maximo MAX_LOTE produtos,
    e o mesmo link so uma vez."""
    itens: list[dict] = []
    ignoradas = 0
    vistos: set = set()
    linhas = str(texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for n, linha in enumerate(linhas, 1):
        linha = _limpar_linha(linha)
        palavras = linha.split()
        if not palavras:
            continue
        pos = next((i for i, p in enumerate(palavras) if links_do_texto(p, limite=1)), None)
        if pos is None:
            ignoradas += 1
            continue
        if len(itens) >= MAX_LOTE:
            ignoradas += 1
            continue
        link = links_do_texto(palavras[pos], limite=1)[0]
        item = {"linha": n, "link": link, "preco": "", "nome": "", "erro": None}
        itens.append(item)
        if len(links_do_texto(linha, limite=2)) > 1:
            item["erro"] = f"Linha {n}: tem mais de um link. Use uma linha para cada produto."
            continue
        if link in vistos:
            item["erro"] = f"Linha {n}: link repetido."
            continue
        if not all(_NUMERACAO.fullmatch(p) for p in palavras[:pos]):  # 62a: nada antes do link vira preco
            item["erro"] = (f"Linha {n}: comece a linha pelo link, depois o preço e o nome, por exemplo: "
                            f"https://s.shopee.com.br/… 29,90 Almofada")
            continue
        resto = palavras[pos + 1:]
        while resto and _SEPARADOR.fullmatch(resto[0]):
            resto.pop(0)
        if len(resto) >= 2 and resto[0].upper() == "R$":
            resto = [resto[0] + resto[1]] + resto[2:]
        if not resto or ler_preco(resto[0]) is None:
            item["erro"] = (f"Linha {n}: escreva o preço logo depois do link, por exemplo: "
                            f"https://s.shopee.com.br/… 29,90")
            continue
        # 63a-65a: 'R$ 1 299,90', 'R$ 1 . 299,90'... nunca vira R$ 1,00 - o RESTO da linha depois do preco
        # (espacos e pontuacao incluidos, em quantas palavras for) nao pode comecar por numero
        if _COMECA_POR_NUMERO.match(" ".join(resto[1:])):
            item["erro"] = (f"Linha {n}: escreva o preço sem espaço, por exemplo 1.299,90 (e o nome não pode "
                            "começar por número).")
            continue
        vistos.add(link)  # so a linha valida "ocupa" o link: corrigir na linha de baixo funciona
        item["preco"] = resto[0]
        nome = resto[1:]
        while nome and _SEPARADOR.fullmatch(nome[0]):
            nome.pop(0)
        item["nome"] = " ".join(nome)
    return itens, ignoradas


PASTA_CHAVE = None  # testes trocam; o padrao e <raiz>/dados (fora do Git)
_CAMPOS_ASSINADOS = ("versao", "link", "preco", "tag", "emoji", "nome", "nome_endereco", "nome_digitado",
                     "item", "afiliado", "mensagem", "mensagem_feed", "ok", "confirmado_nbcal")
# Campos novos (23/11) entram na assinatura pela lista `assinados`, gravada no proprio registro e
# assinada junto: os registros de antes (sem a lista) seguem valendo, e tirar a lista ou um campo dela
# quebra a assinatura. `quando` e `ordem` assinados (62a rodada): so eles poem um registro na lista
# do dia e na ordem dela - mudar a data no arquivo ou reordenar nao muda nada.
CAMPOS_EXTRAS = ("preco_de", "quando", "ordem")


def assinar(p: dict) -> dict:
    """Assina o registro pronto (com os campos extras que ele tiver). Chamar DEPOIS de 'quando'/'ordem'."""
    p["assinados"] = [k for k in CAMPOS_EXTRAS if k in p]
    p["assinatura"] = assinatura(p)
    return p


def _chave() -> bytes:
    """Chave local das postagens (dados/postagem.chave, criada na primeira vez, fora do Git)."""
    import secrets
    from pathlib import Path
    from .config import RAIZ
    pasta = Path(PASTA_CHAVE) if PASTA_CHAVE else RAIZ / "dados"
    arq = pasta / "postagem.chave"
    try:
        chave = bytes.fromhex(arq.read_text(encoding="ascii").strip())
        if len(chave) >= 32:
            return chave
    except (OSError, ValueError):
        pass
    pasta.mkdir(parents=True, exist_ok=True)
    chave = secrets.token_bytes(32)
    arq.write_text(chave.hex(), encoding="ascii")
    return chave


def hmac_local(texto: str) -> str:
    """HMAC-SHA256 com a mesma chave local (dados/postagem.chave). Quem usa poe um prefixo proprio no texto
    (ex.: 'importacao:'), para uma assinatura nunca valer no lugar de outra."""
    import hashlib
    import hmac
    return hmac.new(_chave(), texto.encode("utf-8"), hashlib.sha256).hexdigest()


def assinatura(p: dict) -> str:
    """HMAC dos campos que a tela mostra/copia (48a rodada: adulterar preco, link ou emoji e
    remontar as mensagens nao basta - sem a assinatura certa, o registro nao vira mensagem pronta)."""
    import hashlib
    import hmac
    import json
    campos = {k: p.get(k) for k in _CAMPOS_ASSINADOS}
    if "assinados" in p:
        extras = p["assinados"]
        campos["assinados"] = extras
        for k in (extras if isinstance(extras, list) else []):
            campos[str(k)] = p.get(str(k))
    dados = json.dumps(campos, ensure_ascii=False, sort_keys=True, default=str)
    return hmac.new(_chave(), dados.encode("utf-8"), hashlib.sha256).hexdigest()


def registro_confiavel(p: dict, cfg: dict, id_afiliado: str | None = None) -> bool:
    """O registro salvo e um 'ok' de verdade: assinatura local certa, link seguro, ID de afiliado
    valido, nome que passa nos bloqueios HOJE, preco na faixa e mensagens identicas as remontadas.
    71a rodada: com a conta configurada (dados/conta.json), o afiliado do registro tem de ser ELA - uma
    postagem montada antes de configurar, com link de outra conta, nao fica copiavel."""
    import hmac
    from .links import _ID_AFILIADO, endereco_seguro, pagina_de_erro
    try:
        if not isinstance(p.get("assinatura"), str) or not hmac.compare_digest(p["assinatura"], assinatura(p)):
            return False
        if id_afiliado and p.get("afiliado") != f"an_{id_afiliado}":
            return False
        preco, nome, link = p.get("preco"), str(p.get("nome") or ""), str(p.get("link") or "")
        if p.get("ok") is not True or not isinstance(preco, (int, float)) or isinstance(preco, bool):
            return False
        if not (0.5 <= preco <= 100_000) or not endereco_seguro(link) or pagina_de_erro(link):
            return False
        # 47a rodada (risco): o nome tem de ser exatamente o que o limpador produz - um nome com
        # "De R$ 99,90 - 60% OFF" escrito a mao no arquivo nao passa
        if not nome or nome == "Produto" or nome_curto(nome) != nome:
            return False
        if p.get("confirmado_nbcal") is not True:  # 54a: em toda tag
            return False
        if not isinstance(p.get("afiliado"), str) or not _ID_AFILIADO.fullmatch(p["afiliado"]):
            return False
        bloqueios, combinados = cfg.get("bloqueios") or {}, cfg.get("bloqueios_combinados")
        for n in (nome, str(p.get("nome_endereco") or ""), str(p.get("nome_digitado") or "")):
            if n and (verificar_bloqueio(n, bloqueios, combinados) or menciona_sem_contexto(n, combinados)):
                return False
            if n and raiz_de_alimentacao(n, combinados, toda_tag=True):
                return False
            if n and p.get("tag") in ("bebe", "maternidade") and raiz_de_alimentacao(n, combinados):
                return False
        extras = p.get("assinados", [])
        if not isinstance(extras, list) or any(k not in CAMPOS_EXTRAS for k in extras) or len(set(extras)) != len(extras):
            return False
        if any(k in p and k not in extras for k in CAMPOS_EXTRAS if k != "quando"):
            return False  # campo novo fora da assinatura (o 'quando' dos registros antigos nunca foi assinado)
        preco_de = p.get("preco_de")
        if "preco_de" in p:  # "De" so com numero de verdade, acima do preco e dentro da queda aceita
            if not isinstance(preco_de, (int, float)) or isinstance(preco_de, bool):
                return False
            if not (preco < preco_de <= 100_000) or queda_do_de(preco, preco_de) > QUEDA_MAX_DE:
                return False
        return (p.get("mensagem"), p.get("mensagem_feed")) == mensagens(str(p.get("emoji") or ""), nome, preco,
                                                                         link, preco_de)
    except Exception:  # noqa: BLE001 - registro estranho nunca vira mensagem pronta
        return False
