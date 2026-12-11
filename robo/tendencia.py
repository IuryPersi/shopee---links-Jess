"""Termometro de tendencia (pedido da dona do perfil, 11/12/2026): uma FOTO por dia das vendas de cada produto
acompanhado, para achar o que esta subindo AGORA - e nao so o que ja vendeu muito um dia.

Sem a API, os numeros vem do painel de afiliados em faixa ("8 mil+ vendas/mes", "10 mil+ vendas"): guardamos o
PISO de cada faixa. Tudo aqui e aproximado e so compara o que foi ANOTADO; nada e estimado nem tirado de fora.
- parte do ultimo mes: vendas do ultimo mes / vendas totais (alta = produto novo ou acelerando);
- comparacao com a foto de 1, 7 e 30 dias antes: vendas do mes, vendas totais e avaliacoes;
- rotulo: "em alta", "estável", "caindo", "em alta (só pela parte do mês)" ou "sem histórico".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from .postagem import item_valido

LIMIAR_PARTE = 0.40      # 40%+ das vendas no ultimo mes: o produto esta subindo agora
LIMIAR_VARIACAO = 0.20   # vendas do mes 20%+ acima (ou abaixo) da foto de 7 a 14 dias antes
MAX_QUANTIDADE = 10 ** 9
MAX_LINHAS = 100
TAM_TEXTO = 20_000
CAMPOS = ("item", "mes", "total", "nota", "avaliacoes")
PERIODOS = (1, 7, 30)

EM_ALTA, ESTAVEL, CAINDO = "em alta", "estável", "caindo"
EM_ALTA_PARTE, SEM_HISTORICO = "em alta (só pela parte do mês)", "sem histórico"
_ORDEM_ROTULO = {EM_ALTA: 0, EM_ALTA_PARTE: 1, ESTAVEL: 2, SEM_HISTORICO: 3, CAINDO: 4}

_UNIDADES = {"mil": 1_000, "k": 1_000, "mi": 1_000_000, "milhao": 1_000_000, "milhoes": 1_000_000}
# 86a rodada (Codex): o texto ORIGINAL so pode ter algarismos ASCII, letras ASCII (e o "ã/õ" de milhão/milhões),
# ponto, virgula, "+" e espaco - antes de normalizar. Assim "８mil" (largura cheia), "²mil" (expoente) e "٨mil"
# (outro sistema de numeros) nunca viram numero.
_PERMITIDOS = frozenset("0123456789.,+ abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZãõÃÕ")
# espaco SO entre o numero e a unidade ("8 mil+"): "8 1mil" nao pode virar 81 mil
_NUM_UNIDADE = re.compile(r"([0-9]{1,4}(?:[.,][0-9]{1,2})?) ?(mil|k|mi|milhao|milhoes) ?\+?")
_INTEIRO = re.compile(r"([0-9]{1,3}(?:\.[0-9]{3})+|[0-9]{1,10}) ?\+?")
_NOTA = re.compile(r"([0-5])(?:[.,]([0-9]{1,2}))?")
_ID = re.compile(r"[1-9][0-9]{0,19}")
_CHAVE = re.compile(r"[A-Za-z]+")
# "chave=valor" ate a proxima "chave=" (o valor pode ter espaco: "mes=8 mil+")
_PAR = re.compile(r"\s*([^\s=]+)=(.*?)(?=\s+[^\s=]+=|\s*$)", re.S)


def _normal(texto: str) -> str | None:
    """Minusculas, sem o til de milhão/milhões e espacos repetidos viram um ("8  Mil+" -> "8 mil+"). None se o
    texto tiver qualquer caractere fora de _PERMITIDOS (nada de normalizar Unicode para dentro do ASCII)."""
    t = re.sub(r"\s+", " ", texto.strip())
    if any(c not in _PERMITIDOS for c in t):
        return None
    return t.lower().replace("ã", "a").replace("õ", "o")


def ler_quantidade(texto) -> int | None:
    """'8mil+' -> 8000 (piso da faixa); '1,2mil' -> 1200; '1mi+' -> 1000000; '998' -> 998; '12.345' -> 12345.
    Qualquer outra forma -> None: nunca chuta um numero."""
    if not isinstance(texto, str) or len(texto) > 30:
        return None
    t = _normal(texto)
    if t is None:
        return None
    m = _NUM_UNIDADE.fullmatch(t)
    if m:
        try:
            valor = int(Decimal(m.group(1).replace(",", ".")) * _UNIDADES[m.group(2)])
        except InvalidOperation:  # pragma: no cover - a expressao ja garante o formato
            return None
    elif _INTEIRO.fullmatch(t):
        valor = int(_INTEIRO.fullmatch(t).group(1).replace(".", ""))
    else:
        return None
    return valor if 0 <= valor <= MAX_QUANTIDADE else None


def ler_nota(texto) -> float | None:
    """'4,9' / '4.9' / '5' -> nota de 0 a 5; outra forma -> None."""
    if not isinstance(texto, str):
        return None
    t = _normal(texto)
    m = _NOTA.fullmatch(t) if t is not None else None
    if not m:
        return None
    nota = float(f"{m.group(1)}.{m.group(2) or 0}")
    return nota if nota <= 5 else None


def ler_linha(linha: str) -> dict:
    """'item=58204057552 mes=6mil+ total=80mil+ nota=4,9 avaliacoes=1,2mil' -> dados da foto. Se algo nao for
    entendido, 'erro' diz o que (e nada da linha e anotado)."""
    campos: dict[str, str] = {}
    texto, pos = linha.strip(), 0
    while pos < len(texto):
        m = _PAR.match(texto, pos)
        if not m or m.end() == pos:
            return {"erro": f"não entendi \"{texto[pos:pos + 40].strip()}\" (use item=, mes=, total=, nota=, "
                            "avaliacoes=)"}
        chave, valor = m.group(1), m.group(2).strip()
        if not _CHAVE.fullmatch(chave) or chave.lower() not in CAMPOS or not valor:
            return {"erro": f"não entendi \"{m.group(0).strip()[:40]}\" (use item=, mes=, total=, nota=, "
                            "avaliacoes=)"}
        chave = chave.lower()
        if chave in campos:
            return {"erro": f"\"{chave}=\" apareceu duas vezes"}
        campos[chave] = valor
        pos = m.end()
    texto_item = campos.get("item", "")
    item = int(texto_item) if _ID.fullmatch(texto_item) else None
    if not item_valido(item):
        return {"erro": "item=: falta o ID do produto (só números, como no endereço da oferta)"}
    dados: dict = {"item": item, "erro": None}
    for chave, destino in (("mes", "vendas_mes"), ("total", "vendas_total"), ("avaliacoes", "avaliacoes")):
        dados[destino] = None
        if chave in campos:
            dados[destino] = ler_quantidade(campos[chave])
            if dados[destino] is None:
                return {"erro": f"{chave}=: não entendi \"{campos[chave][:30]}\" (ex.: 8mil+, 1,2mil, 998)"}
    dados["nota"] = None
    if "nota" in campos:
        dados["nota"] = ler_nota(campos["nota"])
        if dados["nota"] is None:
            return {"erro": f"nota=: não entendi \"{campos['nota'][:10]}\" (de 0 a 5, ex.: 4,9)"}
    if dados["vendas_mes"] is None and dados["vendas_total"] is None and dados["avaliacoes"] is None:
        return {"erro": "falta pelo menos mes=, total= ou avaliacoes="}
    return dados


@dataclass(frozen=True)
class Foto:
    dia: date
    vendas_mes: int | None
    vendas_total: int | None
    avaliacoes: int | None
    nota: float | None


def parte_do_mes(f: Foto) -> float | None:
    """Vendas do ultimo mes / vendas totais (faixas diferentes podem passar de 1: fica em 1)."""
    if f.vendas_mes is None or not f.vendas_total:
        return None
    return min(1.0, f.vendas_mes / f.vendas_total)


def foto_de_antes(fotos: list[Foto], dias: int) -> Foto | None:
    """A foto mais recente com pelo menos `dias` dias antes da ultima e no maximo o dobro disso; mais velha que
    isso ja nao fala desse periodo. `fotos` em ordem de dia."""
    if not fotos:
        return None
    ultima = fotos[-1]
    candidatas = [f for f in fotos[:-1] if dias <= (ultima.dia - f.dia).days <= 2 * dias]
    return candidatas[-1] if candidatas else None


def variacao(antes: int | None, agora: int | None) -> float | None:
    if antes is None or agora is None or antes <= 0:
        return None
    return (agora - antes) / antes


def rotulo(fotos: list[Foto]) -> str:
    """Pela variacao das vendas do mes contra a foto de 7 dias antes; sem ela, so a parte do ultimo mes pode
    dizer "em alta" - e o rotulo avisa que foi so por ela."""
    if not fotos:
        return SEM_HISTORICO
    antes = foto_de_antes(fotos, 7)
    v = variacao(antes.vendas_mes, fotos[-1].vendas_mes) if antes else None
    if v is not None:
        return EM_ALTA if v >= LIMIAR_VARIACAO else CAINDO if v <= -LIMIAR_VARIACAO else ESTAVEL
    p = parte_do_mes(fotos[-1])
    return EM_ALTA_PARTE if p is not None and p >= LIMIAR_PARTE else SEM_HISTORICO


def resumo(fotos: list[Foto]) -> dict:
    """Tudo o que o relatorio mostra de um produto (so o que foi anotado)."""
    ultima = fotos[-1]
    comparacoes = {}
    for dias in PERIODOS:
        antes = foto_de_antes(fotos, dias)
        if antes is None:
            continue
        passados = (ultima.dia - antes.dia).days
        aval = (ultima.avaliacoes - antes.avaliacoes) / passados \
            if ultima.avaliacoes is not None and antes.avaliacoes is not None else None
        comparacoes[dias] = {"desde": antes.dia, "dias": passados,
                             "vendas_mes": (antes.vendas_mes, ultima.vendas_mes,
                                            variacao(antes.vendas_mes, ultima.vendas_mes)),
                             "vendas_total": (antes.vendas_total, ultima.vendas_total),
                             "avaliacoes_por_dia": aval}
    return {"ultima": ultima, "parte": parte_do_mes(ultima), "comparacoes": comparacoes, "rotulo": rotulo(fotos)}


def _qtd(n: int | None) -> str:
    return "?" if n is None else f"{n:,}".replace(",", ".")


def _linha_relatorio(item: int, r: dict, hoje: date | None) -> str:
    u = r["ultima"]
    partes = [f"{item} · {r['rotulo'].upper()}"]
    velha = f" (há {(hoje - u.dia).days} dias)" if hoje and (hoje - u.dia).days > 1 else ""
    foto = f"foto de {u.dia:%d/%m}{velha}: {_qtd(u.vendas_mes)}/mês, {_qtd(u.vendas_total)} no total"
    if r["parte"] is not None:
        foto += f" ({round(100 * r['parte'])}% no último mês)"
    if u.avaliacoes is not None:
        foto += f", {_qtd(u.avaliacoes)} avaliações"
    if u.nota is not None:
        foto += f", nota {u.nota:.1f}".replace(".", ",")
    partes.append(foto)
    for _, c in sorted(r["comparacoes"].items()):
        # 86a rodada (Codex): a data e os dias REAIS da foto comparada (pode ser 12 dias para "7"), e o total
        a, b, v = c["vendas_mes"]
        ta, tb = c["vendas_total"]
        pedacos = []
        if a is not None or b is not None:
            mes = f"mês {_qtd(a)} → {_qtd(b)}"
            if v is not None:
                mes += f" ({'+' if v >= 0 else ''}{round(100 * v)}%)"
            pedacos.append(mes)
        if ta is not None or tb is not None:
            pedacos.append(f"total {_qtd(ta)} → {_qtd(tb)}")
        if c["avaliacoes_por_dia"] is not None:
            pedacos.append(f"{c['avaliacoes_por_dia']:+.0f} avaliações/dia")
        dias = f"{c['dias']} dia{'s' if c['dias'] != 1 else ''}"
        partes.append(f"vs {c['desde']:%d/%m} ({dias}): " + (", ".join(pedacos) or "sem números comparáveis"))
    if not r["comparacoes"]:
        partes.append("sem foto de 1, 7 ou 30 dias antes para comparar")
    return "\n   ".join(partes)


def relatorio(banco, itens: list[int] | None = None, hoje: date | None = None) -> str:
    """Termometro de todos os produtos anotados (ou so `itens`), do mais em alta ao que esta caindo."""
    itens = banco.itens_com_vendas() if itens is None else itens
    linhas, sem_foto = [], []
    for item in itens:
        fotos = [Foto(date.fromisoformat(d), m, t, a, n) for d, m, t, a, n in banco.vendas_anotadas(item)]
        if not fotos:
            sem_foto.append(str(item))
            continue
        r = resumo(fotos)
        v7 = r["comparacoes"].get(7, {}).get("vendas_mes", (None, None, None))[2]
        chave = (_ORDEM_ROTULO[r["rotulo"]], -(v7 if v7 is not None else -1), -(r["parte"] or 0), item)
        linhas.append((chave, _linha_relatorio(item, r, hoje)))
    cab = ["TERMÔMETRO DE TENDÊNCIA (só o que foi anotado; números = piso das faixas do painel, aproximados)",
           f"em alta = vendas do mês {round(100 * LIMIAR_VARIACAO)}%+ acima da foto de 7 a 14 dias antes; sem essa "
           f"foto, {round(100 * LIMIAR_PARTE)}%+ das vendas no último mês"]
    corpo = [txt for _, txt in sorted(linhas)]
    if sem_foto:
        corpo.append("sem foto anotada: " + ", ".join(sem_foto))
    if not corpo:
        corpo.append("nenhuma foto anotada ainda (python -m robo tendencia --texto \"item=... mes=... total=...\")")
    return "\n".join(cab + [""] + corpo)
