"""Carrega o .env (credenciais) e o config/nicho.json (regras do nicho)."""
from __future__ import annotations

import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

OBRIGATORIAS = {
    "filtros": ["desconto_minimo", "nota_minima", "vendas_minimas", "preco_minimo",
                "preco_maximo", "max_por_tag", "max_por_loja_por_tag"],
    "coleta": ["paginas_por_termo", "itens_por_pagina", "ordenacoes"],
}


def ler_env(caminho: Path | None = None) -> dict[str, str]:
    """KEY=VALOR simples; variavel de ambiente ja definida tem prioridade."""
    caminho = caminho or RAIZ / ".env"
    valores: dict[str, str] = {}
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            valores[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("SHOPEE_APP_ID", "SHOPEE_SECRET"):
        if os.environ.get(k):
            valores[k] = os.environ[k]
    return valores


def ler_conta(pasta: Path | None = None) -> str | None:
    """O ID de afiliado da conta dela (so os digitos), em dados/conta.json - fora do Git, porque o
    repositorio e publico. Arquivo ausente ou estranho = None (o robo nao exige uma conta especifica)."""
    arq = (pasta or RAIZ / "dados") / "conta.json"
    try:
        valor = json.loads(arq.read_text(encoding="utf-8-sig")).get("id_afiliado")
    except (OSError, ValueError, AttributeError):
        return None
    valor = str(valor or "").strip()
    if valor.startswith("an_"):
        valor = valor[3:]
    return valor if valor.isascii() and valor.isdigit() and 1 <= len(valor) <= 20 else None


def id_de_afiliado(texto) -> str | None:
    """'18000000001', 'an_18000000001' ou um LINK da Shopee colado inteiro -> so os digitos (1 a 20, ASCII).
    76a rodada: o link e lido como endereco de verdade - https, host da Shopee, e UM unico utm_source=an_<numero>
    na parte de consulta (nunca no '#', nunca em texto solto). Qualquer outra coisa -> None."""
    import re
    from urllib.parse import parse_qs, urlsplit
    s = str(texto or "").strip()
    m = re.fullmatch(r"(?:an_)?([0-9]{1,20})", s, re.ASCII)
    if m:
        return m.group(1)
    if not s.isascii() or any(c.isspace() for c in s) or not s.lower().startswith("https://"):
        return None
    from .links import endereco_seguro
    # 77a rodada: endereco_seguro (o mesmo dos links) barra barra invertida, usuario@, formas ambiguas e
    # host de fora - 'https://example.com\@shopee.com.br/...' o navegador le como example.com
    if not endereco_seguro(s):
        return None
    try:
        consulta = urlsplit(s).query
    except ValueError:
        return None
    valores = parse_qs(consulta, keep_blank_values=True).get("utm_source", [])
    if len(valores) != 1:
        return None
    m = re.fullmatch(r"an_([0-9]{1,20})", valores[0], re.ASCII)
    return m.group(1) if m else None


def salvar_conta(id_afiliado: str, pasta: Path | None = None) -> str:
    """Grava dados/conta.json (fora do Git) com o ID ja validado. Devolve o ID gravado."""
    valor = id_de_afiliado(id_afiliado)
    if valor is None:
        raise ValueError("ID de afiliado invalido")
    pasta = pasta or RAIZ / "dados"
    pasta.mkdir(parents=True, exist_ok=True)
    temporario = pasta / "conta.json.tmp"
    temporario.write_text(json.dumps({"_comentario": "ID de afiliado da conta (o numero depois de an_ nos links). "
                                                     "Links com a marcacao de outra conta sao recusados. Fora do Git.",
                                      "id_afiliado": valor}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, pasta / "conta.json")
    return valor


def ler_nicho(caminho: Path | None = None) -> dict:
    caminho = caminho or RAIZ / "config" / "nicho.json"
    cfg = json.loads(caminho.read_text(encoding="utf-8-sig"))  # Bloco de Notas salva com BOM
    for secao, chaves in OBRIGATORIAS.items():
        faltam = [k for k in chaves if k not in cfg.get(secao, {})]
        if faltam:
            raise ValueError(f"config/nicho.json: faltam {secao}.{', '.join(faltam)}")
    if not cfg.get("tags"):
        raise ValueError("config/nicho.json: nenhuma tag configurada")
    from .texto import registrar_vocabulario, registrar_vocabulario_legenda, validar_textos_do_config
    validar_textos_do_config(cfg)
    palavras = [p for t in cfg["tags"].values() for p in t.get("palavras", [])]
    registrar_vocabulario(palavras, recomecar=True)
    registrar_vocabulario_legenda(palavras, recomecar=True)
    for tag, t in cfg["tags"].items():
        if not t.get("buscas"):
            raise ValueError(f"config/nicho.json: tag '{tag}' sem termos de busca")
    return cfg
