"""Painel local para testar o robo na pratica: http://127.0.0.1:8031

So escuta em 127.0.0.1 (nao aparece na rede). Botoes rodam os mesmos comandos do terminal
(demo, diagnostico, rodar) num processo separado, um de cada vez, e mostram a saida.
Credenciais NAO passam por aqui: ficam no arquivo .env, editado a mao.

Uso:  py -3.12 -m robo.painel   (ou dois cliques em PAINEL.bat)
"""
from __future__ import annotations

import html
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import RAIZ, id_de_afiliado, ler_conta, ler_env, ler_nicho, salvar_conta
from .importar import (VERSAO_IMPORTACAO, importar, ler_importacao, numero_seguro, salvar_importacao,
                       texto_da_leva)
from .postagem import (MAX_LOTE, MAX_POSTAGENS, TAM_LOTE, TEXTO_CONFIRMACAO_LOTE, VERSAO_POSTAGEM, linha_de_preco,
                       registro_confiavel)
from .links import (ESTADOS_EXAME, ICONES, MAX_LINKS_COLADOS, VERSAO_CONFERENCIA, endereco_seguro, links_do_texto,
                    nivel_do_exame, texto_do_exame)
from .texto import milhar, reais

PORTA = 8031
SAIDA = RAIZ / "saida"
PASTA_DADOS = RAIZ / "dados"  # conta.json (testes trocam)
COMANDOS = {
    "demo": ("Gerar demonstração", ["demo"]),
    "diagnostico": ("Testar conexão com a Shopee", ["diagnostico"]),
    "rodar": ("Atualizar com a conta Shopee", ["rodar"]),
    "resumo": ("Tamanho do histórico", ["resumo"]),
}

_estado = {"rodando": None, "inicio": None, "saida": "", "codigo": None, "ultimo": None,
           "qtd_links": 0, "aviso_conferir": "", "aviso_postagem": ""}
_trava = threading.Lock()
LIMITE_CORPO = 64_000  # bytes do formulario do "Conferir links" (o campo aceita ate 12.000 caracteres)
LIMITE_IMPORTACAO = 3_000_000  # bytes do formulario com o arquivo da Shopee (300 mil caracteres, codificados)
LIMITE_DESCARTE = 8_000_000  # corpo grande demais ate este tamanho e lido e jogado fora antes de responder
PRAZO_CORPO = 10.0  # segundos para o formulario chegar INTEIRO (40a rodada: envio lento prendia a linha)


def reservar(nome: str) -> bool:
    """Reserva ATOMICA: verifica e marca como rodando sob a mesma trava (29a rodada do
    Codex: dois POSTs simultaneos podiam iniciar dois processos)."""
    with _trava:
        if _estado["rodando"] is not None:
            return False
        _estado.update(rodando=nome, inicio=time.time(), saida="", codigo=None)
        return True


def _executar(nome: str, args: list[str] | None = None):
    """Roda `python -m robo <args>` (lista, sem shell) e guarda a saida para a tela."""
    if args is None:
        _, args = COMANDOS[nome]
    try:
        proc = subprocess.Popen([sys.executable, "-m", "robo", *args], cwd=str(RAIZ),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        for linha in iter(proc.stdout.readline, b""):
            with _trava:
                _estado["saida"] += linha.decode("utf-8", "replace")
        codigo = proc.wait()
    except Exception as e:  # noqa: BLE001 - mostrar no painel, nunca derrubar o servidor
        codigo = -1
        with _trava:
            _estado["saida"] += f"\nfalhou ao iniciar: {e}"
    with _trava:
        _estado.update(rodando=None, codigo=codigo, ultimo=nome)


CSS = """
:root{--fundo:#0e0b0c;--papel:#1a1416;--papel2:#221a1d;--linha:#33282c;--texto:#fbf4ee;--fraco:#b3a39d;
--brasa:#ff4d2e;--brasa2:#ff7a45;--ok:#3ddc84;--aviso:#f5c451}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--fundo);color:var(--texto);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.topo{position:sticky;top:0;z-index:5;background:linear-gradient(180deg,#0e0b0c 70%,#0e0b0ccc);backdrop-filter:blur(6px);
border-bottom:1px solid var(--linha)}
.topo .in{max-width:1180px;margin:0 auto;padding:16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:clamp(26px,5vw,40px);line-height:1;margin:0;letter-spacing:-.03em;font-weight:900}
h1 em{color:var(--brasa);font-style:normal}
.quando{color:var(--fraco);font-size:13px;margin-top:4px}
.esp{flex:1}
form{display:inline;margin:0}
.atualizar{background:var(--brasa);color:#1a0703;border:0;border-radius:999px;padding:12px 20px;font:inherit;font-weight:900;
cursor:pointer;box-shadow:0 6px 24px #ff4d2e40}
.atualizar:disabled{opacity:.55;cursor:wait}
.chips{max-width:1180px;margin:0 auto;padding:12px 16px 0;display:flex;gap:8px;overflow-x:auto}
.chips button{flex:none;background:var(--papel);color:var(--texto);border:1px solid var(--linha);border-radius:999px;padding:8px 14px;
font:inherit;font-size:14px;cursor:pointer}
.chips button.ativo{background:var(--texto);color:#140c0e;border-color:var(--texto);font-weight:800}
main{max-width:1180px;margin:0 auto;padding:8px 16px 60px}
h2{font-size:15px;color:var(--fraco);text-transform:uppercase;letter-spacing:.08em;margin:22px 0 12px;font-weight:700}
.grade{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}
.card{background:var(--papel);border:1px solid var(--linha);border-radius:18px;overflow:hidden;display:flex;flex-direction:column}
.card[hidden]{display:none}
.foto{position:relative;aspect-ratio:1;background:var(--papel2)}
.foto img{width:100%;height:100%;object-fit:cover;display:block}
.semfoto{display:grid;place-items:center;height:100%;color:var(--fraco);font-size:40px}
.pct{position:absolute;top:10px;left:10px;background:var(--brasa);color:#1a0703;font-weight:900;font-size:20px;padding:4px 10px;border-radius:10px}
.selo{position:absolute;top:10px;right:10px;background:#000b;color:var(--ok);font-weight:800;font-size:11px;padding:4px 8px;border-radius:8px;letter-spacing:.04em}
.corpo{padding:12px 14px 14px;display:flex;flex-direction:column;gap:6px;flex:1}
.nome{font-weight:700;font-size:15px;line-height:1.3;margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.de{color:var(--fraco);font-size:14px;margin:2px 0 0}
.de s{text-decoration:line-through}
.apartir{display:block;font-size:12px;font-weight:600;color:var(--fraco);letter-spacing:0}
.aviso-card{margin:0;color:var(--aviso);font-size:12px;line-height:1.35}
.conferido{margin:0;color:var(--ok);font-size:12px}
.por{font-size:26px;font-weight:900;margin:0;letter-spacing:-.02em}
.prova{color:var(--fraco);font-size:13px;margin:0}
.copiar{margin-top:auto;background:var(--brasa);color:#1a0703;border:0;border-radius:12px;padding:12px;font:inherit;font-weight:900;cursor:pointer}
.copiar.feito{background:var(--ok);color:#04150b}
.mini{display:flex;gap:6px}
.mini a,.mini button{flex:1;text-align:center;background:transparent;color:var(--texto);border:1px solid var(--linha);border-radius:10px;
padding:8px;font:inherit;font-size:13px;font-weight:700;cursor:pointer;text-decoration:none}
.vazio{background:var(--papel);border:1px dashed var(--linha);border-radius:18px;padding:22px;color:var(--fraco)}
.aviso{background:#2a2010;border:1px solid #5a4313;color:var(--aviso);border-radius:14px;padding:14px 16px;margin:16px 0 0}
.aviso ol{margin:6px 0 0 18px;padding:0;color:var(--texto)}
.rodando{background:#102a1b;border:1px solid #1d5a37;color:var(--ok);border-radius:14px;padding:12px 16px;margin:16px 0 0}
details.extra{margin-top:30px;color:var(--fraco)}
details.extra summary{cursor:pointer}
details.extra button{background:transparent;color:var(--texto);border:1px solid var(--linha);border-radius:10px;padding:8px 12px;font:inherit;cursor:pointer;margin:8px 8px 0 0}
pre{background:#000;border:1px solid var(--linha);border-radius:12px;padding:12px;white-space:pre-wrap;word-break:break-word;max-height:300px;overflow:auto;font-size:12px}
details.conferir{background:var(--papel);border:1px solid var(--linha);border-radius:18px;padding:14px 16px;margin:16px 0 0}
details.conferir summary{cursor:pointer;font-weight:900;font-size:17px}
.dica{color:var(--fraco);font-size:13px;margin:8px 0 10px}
.dica a{color:var(--texto)}
.form-conferir{display:flex;flex-direction:column;gap:10px;align-items:flex-start}
.form-conferir textarea,.form-conferir input,.form-conferir select{width:100%;background:#000;color:var(--texto);border:1px solid var(--linha);border-radius:12px;
padding:10px;font:13px/1.45 ui-monospace,Consolas,monospace;resize:vertical}
.res{list-style:none;margin:14px 0 0;padding:0;display:flex;flex-direction:column;gap:8px}
.res li{display:grid;grid-template-columns:28px 1fr auto;gap:10px;align-items:center;background:var(--papel2);
border:1px solid var(--linha);border-radius:12px;padding:10px 12px}
.res .ic{font-size:20px;font-weight:900;text-align:center}
.res .r-ok .ic{color:var(--ok)}.res .r-aviso .ic{color:var(--aviso)}.res .r-erro .ic{color:var(--brasa)}
.res .txt p{margin:0}
.res .lk{color:var(--fraco);font-size:12px;word-break:break-all}
.res .hist{color:var(--fraco);font-size:12px}
.res .mini{min-width:150px}
@media (max-width:600px){.res li{grid-template-columns:24px 1fr}.res .mini{grid-column:2}}
code{background:#000;padding:1px 6px;border-radius:5px}
.botoes{display:flex;gap:10px;flex-wrap:wrap}
.secundario{background:transparent;color:var(--texto);border:1px solid var(--linha);border-radius:999px;padding:12px 20px;
font:inherit;font-weight:700;cursor:pointer}
.secundario:disabled{opacity:.55;cursor:wait}
.guia{background:var(--papel);border:1px solid var(--linha);border-radius:18px;padding:14px 16px;margin:16px 0 0}
.guia summary{cursor:pointer;font-weight:900;font-size:17px}
.passos{margin:10px 0 4px;padding-left:22px;display:flex;flex-direction:column;gap:8px}
.passos a,.guia a{color:var(--texto)}
.conta{color:var(--ok)}
.modo{background:#14201a;border:1px solid #1d5a37;border-radius:14px;padding:12px 16px;margin:16px 0 0}
.modo b{color:var(--ok)}
.faixa-demo{background:#3a0d07;border:2px solid var(--brasa);color:#ffd9cf;border-radius:14px;padding:14px 16px;
margin:16px 0 0;font-weight:800}
.importar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:4px 0 12px}
.botao-arquivo{display:inline-flex;align-items:center;gap:8px;background:var(--texto);color:#140c0e;border-radius:999px;
padding:12px 18px;font-weight:900;cursor:pointer}
.botao-arquivo.desligado{opacity:.55;cursor:wait}
.relatorio{background:var(--papel2);border:1px solid var(--linha);border-radius:12px;padding:12px 14px;margin:0 0 12px}
.relatorio p{margin:0 0 6px}
.relatorio ul{margin:6px 0 0 18px;padding:0;color:var(--fraco);font-size:13px}
.relatorio details{margin-top:6px;color:var(--fraco);font-size:13px}
.relatorio summary{cursor:pointer}
.relatorio form{display:inline}
.relatorio .secundario{padding:8px 14px;font-size:13px;margin:6px 6px 0 0}
"""

JS = """
async function copiar(t){try{await navigator.clipboard.writeText(t);return true}catch(e){
  const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();
  document.execCommand('copy');a.remove();return true}}
function feito(b){const antes=b.textContent;b.textContent='Copiado ✓';b.classList.add('feito');
  setTimeout(()=>{b.textContent=antes;b.classList.remove('feito')},1500)}
document.querySelectorAll('[data-pedir]').forEach(b=>b.addEventListener('click',()=>{
  let x=null;try{x=new XMLHttpRequest();x.open('GET',b.dataset.pedir,false);x.send()}catch(e){x=null}
  if(!x||x.status!==200){alert(x&&x.responseText?x.responseText:'Não consegui falar com o robô: confira se a janela preta está aberta.');
    location.reload();return}
  copiar(x.responseText).then(()=>feito(b))}));
document.querySelectorAll('[data-copiar]').forEach(b=>b.addEventListener('click',async()=>{
  await copiar(b.dataset.copiar);const antes=b.textContent;b.textContent='Copiado ✓';b.classList.add('feito');
  setTimeout(()=>{b.textContent=antes;b.classList.remove('feito')},1500)}));
{const aba=new URLSearchParams(location.search).get('aba');
  if(aba==='conferir'||aba==='postagem'){const c=document.getElementById(aba);if(c){
    for(let p=c;p;p=p.parentElement){if(p.tagName==='DETAILS')p.open=true}c.scrollIntoView()}}}
{const arq=document.getElementById('arquivo-csv');if(arq){arq.addEventListener('change',()=>{
  const f=arq.files&&arq.files[0];if(!f)return;
  if(f.size>300000){alert('Arquivo grande demais: na Shopee, marque menos produtos de cada vez.');arq.value='';return}
  const r=new FileReader();r.onload=()=>{let t;
    try{t=new TextDecoder('utf-8',{fatal:true}).decode(r.result)}catch(e){t=new TextDecoder('windows-1252').decode(r.result)}
    document.getElementById('csv-texto').value=t;
    document.getElementById('csv-nome').value=f.name;document.getElementById('form-importar').submit()};
  r.readAsArrayBuffer(f)})}}
document.querySelectorAll('.chips button').forEach(ch=>ch.addEventListener('click',()=>{
  document.querySelectorAll('.chips button').forEach(x=>x.classList.remove('ativo'));ch.classList.add('ativo');
  const tag=ch.dataset.tag;document.querySelectorAll('.card').forEach(c=>{c.hidden=!!tag&&c.dataset.tag!==tag})}));
"""


def _esperados_da_leva(id_importacao, leva) -> dict[str, int] | None:
    """{link: ID do produto no arquivo} da leva que o formulario mostrava, lido sob a trava (com a
    assinatura conferida por ler_importacao). None = o formulario diz que veio de um arquivo, mas esse
    arquivo/leva nao e mais o atual (73a rodada: aba antiga) - quem chama recusa o lote."""
    from .postagem import item_valido
    with _trava:
        imp = ler_importacao(SAIDA)
    if not imp or imp.get("erro") or not imp.get("id"):
        return None
    if not (isinstance(id_importacao, str) and id_importacao == imp["id"] and leva == str(imp["inicio"])):
        return None
    esperados = {}
    for a in imp["aprovados"][imp["inicio"]:imp["inicio"] + MAX_LOTE]:
        link, item = a.get("link"), a.get("item")
        if isinstance(link, str) and item_valido(item):
            esperados[link] = item
    return esperados


def _marcar_importacao(id_importacao, leva, enviado: bool = False, proxima: bool = False):
    """Leva do arquivo da Shopee: 'enviado' = saiu da caixa para montar; 'proxima' = os 10 seguintes.
    67a rodada: so mexe se o formulario for DESSA importacao e DESSA leva (id + inicio que a tela mandou):
    uma aba antiga nunca marca nem avanca o arquivo que outra aba importou depois."""
    with _trava:
        imp = ler_importacao(SAIDA)
        if not imp or imp.get("erro") or not imp.get("id"):
            return
        inicio = imp["inicio"]
        if not (isinstance(id_importacao, str) and id_importacao == imp["id"] and leva == str(inicio)):
            return
        if proxima:
            if inicio + MAX_LOTE >= len(imp["aprovados"]):
                return
            imp["inicio"], imp["enviado"] = inicio + MAX_LOTE, False
        elif enviado:
            if imp.get("enviado") is True:
                return
            imp["enviado"] = True
        salvar_importacao(SAIDA, imp)


_INICIOS_MOTIVO = ("PAROU", "FALHOU", "Faltam credenciais", "RESULTADO", "NAO RODEI", "ATENCAO")


def _motivo(saida: str) -> str:
    """A linha que explica o que deu errado, em portugues, para mostrar no topo da tela."""
    linhas = [ln.strip() for ln in (saida or "").splitlines() if ln.strip()]
    for ln in reversed(linhas):
        if ln.startswith(_INICIOS_MOTIVO) or "] " in ln and "FALHOU" in ln:
            return ln.split("->", 1)[-1].strip() if "->" in ln else ln
    return linhas[-1] if linhas else ""


def _ler_achados(modo: str) -> dict | None:
    import json
    arq = SAIDA / ("demo/ultima" if modo == "demo" else "ultima") / "achados.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ler_conferencia() -> dict | None:
    """O resultado do ultimo "Conferir links" (gravado por `python -m robo conferir`). Arquivo de
    outra versao volta marcado como `antigo` (40a rodada): os links sao reaproveitados para conferir
    de novo, mas nenhum resultado dele vai para a tela."""
    import json
    try:
        dados = json.loads((SAIDA / "conferencia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict) or not isinstance(dados.get("resultados"), list):
        return None
    if dados.get("versao") != VERSAO_CONFERENCIA:
        links = [str(r.get("link")) for r in dados["resultados"] if isinstance(r, dict) and r.get("link")]
        return {"antigo": True, "links": links[:MAX_LINKS_COLADOS], "resultados": []}
    return dados


_CLASSE_EXAME = {"ok": "r-ok", "aviso": "r-aviso", "erro": "r-erro", "espera": "r-aviso"}


def _ler_postagens() -> list[dict]:
    """As ultimas postagens montadas (gravadas por `python -m robo postagem`); so da versao atual."""
    import json
    try:
        dados = json.loads((SAIDA / "postagens.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(dados, dict) or dados.get("versao") != VERSAO_POSTAGEM:
        return []
    return [p for p in _lista(dados.get("postagens")) if isinstance(p, dict)][:MAX_POSTAGENS]


def _lista(valor) -> list:
    """88a rodada: campo que devia ser lista, num arquivo estragado, vira lista vazia (a tela nao cai)."""
    return valor if isinstance(valor, list) else []


_ROTULOS_COLUNA = {"link": "link", "preco": "preço", "preco_max": "preço máximo", "nome": "nome", "vendas": "vendas",
                   "nota": "nota", "comissao": "comissão", "item": "ID", "loja": "loja"}


def _num(valor) -> bool:
    """Numero que a tela formata sem quebrar (o JSON aceita NaN, Infinity e inteiro de 400 digitos)."""
    return numero_seguro(valor)


def _entra_na_lista_do_dia(p: dict, hoje) -> bool:
    """62a rodada: so entra na lista do dia quem tem data e ordem ASSINADAS e e de hoje."""
    assinados = p.get("assinados") or []
    if not ("quando" in assinados and "ordem" in assinados and isinstance(p.get("ordem"), int)):
        return False
    try:
        return datetime.fromisoformat(str(p.get("quando"))).date() == hoje
    except ValueError:
        return False


def _trocadas(prontas: list[dict]) -> dict[int, dict]:
    """{id(mensagem antiga): a mais nova do mesmo produto}. 88a rodada: montar o produto de novo para corrigir o
    preco deixava a mensagem errada valendo, junto com a certa, na copia do dia. De cada produto manda a mais nova:
    sai a antiga que diz OUTRA coisa (preco, "De" ou nome) e a que tem o MESMO link de uma mais nova (foi refeita).
    So quando a unica diferenca e o link as duas valem (um link para cada canal). `prontas` = so as que conferem
    agora (registro_confiavel): registro alterado, de outra conta, so anotado ou que falhou nunca tira uma boa."""
    def ordem(p: dict) -> int:  # a assinada; as de antes da 62a rodada nao tem e contam como as mais antigas
        assinada = "ordem" in (p.get("assinados") or []) and isinstance(p.get("ordem"), int)
        return p["ordem"] if assinada else -1
    novas: dict = {}
    links: set = set()
    trocadas: dict[int, dict] = {}
    for p in sorted(prontas, key=ordem, reverse=True):  # empate (sem ordem): a do arquivo, que e da nova para a velha
        produto = p["item"] if isinstance(p.get("item"), int) else p.get("link")  # sem ID: o link diz qual e
        nova = novas.setdefault(produto, p)
        mesmo_texto = p.get("mensagem_feed") == nova.get("mensagem_feed")  # a do feed e a mensagem sem o link
        if nova is not p and (not mesmo_texto or (produto, p.get("link")) in links):
            trocadas[id(p)] = nova
        links.add((produto, p.get("link")))
    return trocadas


def _postagens_liberadas() -> list[dict]:
    """As postagens que PODEM ser copiadas AGORA: conta configurada, registro que confere de novo (assinatura,
    regras de hoje, conta atual) e que nenhuma mais nova do mesmo produto trocou (88a rodada). Usada pelos botoes
    de copiar a cada clique (79a rodada: uma aba antiga nunca copia o que deixou de valer - o texto nao fica na
    pagina)."""
    try:
        cfg = ler_nicho()
    except Exception:  # noqa: BLE001 - sem as regras, nada e liberado
        return []
    conta = ler_conta(PASTA_DADOS)
    if not conta:
        return []
    prontas = [p for p in _ler_postagens() if p.get("ok") is True and registro_confiavel(p, cfg, conta)]
    trocadas = _trocadas(prontas)
    return [p for p in prontas if id(p) not in trocadas]


_NAO_VALE_MAIS = ("Esta mensagem não vale mais (há uma mais nova deste produto, a conta foi trocada, o arquivo foi "
                  "alterado ou a regra é nova). A página vai recarregar.")


def _momento(p: dict) -> datetime | None:
    """O 'quando' do registro, ou None se nao for uma data."""
    try:
        return datetime.fromisoformat(str(p.get("quando")))
    except ValueError:
        return None


def _texto_da_troca(p: dict, nova: dict) -> str:
    """Por que a mensagem antiga nao vale mais, para o cartao dela (sem botao de copiar)."""
    quando, quando_nova = _momento(p), _momento(nova)
    texto = f"Trocada pela mensagem de {quando_nova:%d/%m %H:%M}" if quando_nova else "Trocada por uma mensagem mais nova"
    if p.get("preco") == nova.get("preco"):
        return texto + "."
    texto += f" ({linha_de_preco(nova['preco'], nova.get('preco_de'))})."
    if quando and quando_nova and quando.date() == quando_nova.date():  # post de outro dia tinha o preco daquele dia
        texto += " Se já postou esta, corrija o preço."
    return texto


def _texto_para_copiar(caminho: str) -> tuple[int, str]:
    """GET /mensagem?a=<assinatura>&tipo=link|feed e GET /mensagens-de-hoje: (status, texto)."""
    from urllib.parse import parse_qs
    partes = urlsplit(caminho)
    liberadas = _postagens_liberadas()
    if partes.path == "/mensagens-de-hoje":
        hoje = datetime.now().date()
        do_dia = sorted((p["ordem"], p["mensagem"]) for p in liberadas if _entra_na_lista_do_dia(p, hoje))
        if not do_dia:
            return 409, _NAO_VALE_MAIS
        return 200, "\n\n".join(m for _, m in do_dia)
    consulta = parse_qs(partes.query, keep_blank_values=True)
    assinatura, tipo = consulta.get("a", [""]), consulta.get("tipo", [""])
    if len(assinatura) != 1 or len(tipo) != 1 or tipo[0] not in ("link", "feed"):
        return 400, "Pedido estranho."
    for p in liberadas:
        if p.get("assinatura") == assinatura[0]:
            texto = p.get("mensagem") if tipo[0] == "link" else p.get("mensagem_feed")
            if isinstance(texto, str) and texto:
                return 200, texto
    return 409, _NAO_VALE_MAIS


def _relatorio_importacao(imp: dict | None, trava: str) -> tuple[str, str, str]:
    """(quadro do ultimo arquivo importado, texto da leva para a caixa, campos ocultos que ligam o
    formulario a ESTA importacao e leva). Tudo o que vem do arquivo salvo e escapado; as linhas da
    caixa sao refeitas e conferidas por texto_da_leva."""
    e = html.escape
    if not imp:
        return "", "", ""
    quando = ""
    try:
        quando = datetime.fromisoformat(str(imp.get("quando"))).strftime("%d/%m às %H:%M")
    except ValueError:
        pass
    arquivo = e(" ".join(str(imp.get("arquivo") or "arquivo da Shopee").split())[:80])
    ocultos = (f'<input type="hidden" name="importacao" value="{e(imp["id"])}">'
               f'<input type="hidden" name="leva" value="{int(imp["inicio"])}">')
    descartar = (f'<form method="post" action="/importar/limpar">{ocultos}<button class="secundario"{trava}>'
                 'Descartar arquivo</button></form>')
    if imp.get("erro"):
        return (f'<div class="relatorio"><p><b>📄 {arquivo}</b> · {e(quando)}</p>'
                f'<p class="aviso-card">{e(str(imp["erro"]))}</p>{descartar}</div>'), "", ""
    aprovados = imp["aprovados"]
    recusados = imp["recusados"]
    inicio = max(0, min(imp["inicio"], max(0, len(aprovados) - 1)))
    enviado = imp["enviado"]
    leva = aprovados[inicio:inicio + MAX_LOTE]
    try:
        cfg = ler_nicho()
    except Exception:  # noqa: BLE001 - sem as regras nao da para conferir o NBCAL: nada vai para a caixa
        cfg = None
    texto = "" if enviado or cfg is None else texto_da_leva(aprovados, inicio, cfg)
    lidos = imp.get("lidos") if _num(imp.get("lidos")) else len(aprovados) + len(recusados)
    colunas = (imp.get("colunas") or {}) if isinstance(imp.get("colunas"), dict) else {}
    achadas = ", ".join(f'{_ROTULOS_COLUNA[c]} = "{e(str(v)[:40])}"' for c, v in colunas.items() if c in _ROTULOS_COLUNA)
    avisos = "".join(f"<li>{e(str(a)[:300])}</li>" for a in (imp.get("avisos") or [])[:10])
    if not aprovados:
        situacao = "Nenhum produto do arquivo ficou dentro do padrão (veja os motivos abaixo)."
    elif enviado:
        situacao = (f"A leva {inicio + 1} a {inicio + len(leva)} já foi enviada para montar. As mensagens aparecem "
                    "na lista abaixo.")
    else:
        situacao = (f"Na caixa abaixo: {inicio + 1} a {inicio + len(leva)} de {len(aprovados)}, os mais vendidos "
                    "primeiro. Revise, marque a confirmação e clique em <b>Montar postagens</b>.")
    proxima = ""
    if inicio + MAX_LOTE < len(aprovados):
        proxima = (f'<form method="post" action="/importar/proxima">{ocultos}<button class="secundario"{trava}>'
                   f'Próxima leva ({len(aprovados) - inicio - MAX_LOTE} restantes)</button></form>')

    def detalhe(a: dict) -> str:
        partes = [reais(a["preco"]) if _num(a.get("preco")) else "preço: confira"]
        if _num(a.get("vendas")):
            partes.append(f"{milhar(int(a['vendas']))} vendidos")
        if _num(a.get("nota")):
            partes.append(f"⭐ {str(round(a['nota'], 1)).replace('.', ',')}")
        if _num(a.get("comissao")):
            partes.append(f"comissão {str(round(a['comissao'] * 100, 1)).replace('.', ',')}%")
        if a.get("loja"):
            partes.append(str(a["loja"])[:60])
        nome = str(a.get("nome_original") or a.get("nome") or "")[:120]
        return f"<li><b>{e(nome)}</b> · {e(' · '.join(partes))}</li>"
    lista_ok = "".join(detalhe(a) for a in aprovados[:200])
    lista_fora = "".join(f'<li><b>{e(str(r.get("nome", ""))[:90])}</b>: {e(str(r.get("motivo", ""))[:200])}</li>'
                         for r in recusados[:200])
    return (f"""<div class="relatorio"><p><b>📄 {arquivo}</b> · {e(quando)} · {int(lidos)} produto(s) lido(s) ·
<b class="conta">{len(aprovados)} dentro do padrão</b> · {len(recusados)} fora</p>
<p>{situacao}</p>{f'<ul>{avisos}</ul>' if avisos else ''}
{f'<details><summary>Dentro do padrão ({len(aprovados)})</summary><ul>{lista_ok}</ul></details>' if lista_ok else ''}
{f'<details><summary>Fora do padrão ({len(recusados)}): por quê</summary><ul>{lista_fora}</ul></details>' if lista_fora else ''}
<details><summary>Colunas que o robô leu no arquivo</summary><p>{achadas or "nenhuma"}</p></details>
{proxima}{descartar}</div>"""), texto, (ocultos if texto else "")


def _secao_postagem(est: dict) -> str:
    """Caixa "Montar postagem": link gerado a mao + preco -> mensagem pronta, so com o link
    conferido (nivel OK) e o produto fora dos bloqueios. Tudo o que vem do arquivo e escapado."""
    e = html.escape
    rodando = est["rodando"]
    cfg_tags = {}
    try:
        cfg_tags = {k: v for k, v in (ler_nicho().get("tags") or {}).items()
                    if not k.startswith("_") and isinstance(v, dict)}
    except Exception:  # noqa: BLE001 - config estragada nao derruba a tela
        cfg_tags = {}
    opcoes = "".join(f'<option value="{e(k)}"{" selected" if k == "maternidade" else ""}>'
                     f'{e(str(v.get("emoji", "")))} {e(str(v.get("rotulo", k)))}</option>' for k, v in cfg_tags.items())
    cartoes = []
    try:
        cfg = ler_nicho()
    except Exception:  # noqa: BLE001
        cfg = {}
    hoje = datetime.now().date()
    de_hoje: list[tuple[int, str]] = []
    conta = ler_conta(PASTA_DADOS)
    postagens = _ler_postagens()
    prontas = [p for p in postagens if conta and p.get("ok") is True and registro_confiavel(p, cfg, conta)]
    conferem, trocadas = {id(p) for p in prontas}, _trocadas(prontas)
    for p in postagens:
        trocada_por = trocadas.get(id(p))
        if p.get("ok") is True and not conta:  # 79a rodada: sem a conta dela, nenhuma mensagem fica copiavel
            p = {**p, "ok": False, "tipo": None, "motivos": [
                "Informe a sua conta de afiliado (campo no guia, acima) para liberar esta mensagem."]}
        elif p.get("ok") is True and id(p) not in conferem:  # 46a: so o que confere de novo
            if registro_confiavel(p, cfg) and p.get("afiliado") != f"an_{conta}":
                motivo = (f"Este link é de outra conta de afiliado ({p.get('afiliado')}), não da sua (an_{conta}): "
                          "gere o link na sua conta e monte de novo.")
            else:
                motivo = "Registro não confere (arquivo alterado ou regra nova): monte esta postagem de novo."
            p = {**p, "ok": False, "tipo": None, "motivos": [motivo]}
        momento = _momento(p)
        quando = momento.strftime("%d/%m %H:%M") if momento else ""
        historico = f'<p class="hist">{e(str(p["historico"]))}</p>' if isinstance(p.get("historico"), str) else ""
        preco_txt = e(reais(p["preco"])) if _num(p.get("preco")) else ""  # 68a: numero gigante nao quebra
        if trocada_por is not None:  # 88a rodada: ja ha uma mais nova deste produto - sem botao de copiar
            cartoes.append(f"""<li class="r-aviso"><span class="ic">↻</span><div class="txt">
<p><b>{e(str(p.get("emoji", "")))} {e(str(p.get("nome", "")))}</b> · {preco_txt}</p>
<p class="lk">{e(quando)} · {e(_texto_da_troca(p, trocada_por))}</p></div><div></div></li>""")
        elif p.get("tipo") == "anotacao" and p.get("ok") is not True:  # so anotou o preco: sem mensagem
            cartoes.append(f"""<li class="r-aviso"><span class="ic">📝</span><div class="txt">
<p><b>{e(str(p.get("nome", "")))}</b> · {preco_txt} · preço anotado</p>
<p class="lk">{e(quando)}</p>{historico}</div><div></div></li>""")
        elif p.get("ok") is True and isinstance(p.get("mensagem"), str):
            # 62a rodada: so entra na lista do dia quem tem data e ordem ASSINADAS (mudar a data no
            # arquivo quebra a assinatura; registro antigo, sem elas, fica so no seu cartao)
            assinados = p.get("assinados") or []
            if _entra_na_lista_do_dia(p, hoje):
                de_hoje.append((p["ordem"], p["mensagem"]))
            avisos = "".join(f'<p class="aviso-card">⚠ {e(str(a))}</p>' for a in _lista(p.get("avisos")))
            link = str(p.get("link") or "")
            abrir = (f'<a href="{e(link)}" target="_blank" rel="noopener noreferrer">Abrir</a>'
                     if endereco_seguro(link) else "")
            valor = e(linha_de_preco(p["preco"], p.get("preco_de")))  # ja conferido em registro_confiavel
            cartoes.append(f"""<li class="r-ok"><span class="ic">✓</span><div class="txt">
<p><b>{e(str(p.get("emoji", "")))} {e(str(p.get("nome", "")))}</b> · {valor}</p>
<p class="hist">{e(quando)} · link conferido · confira o preço no app antes de postar</p>{historico}{avisos}</div>
<div class="mini"><button type="button" data-pedir="/mensagem?a={e(p["assinatura"])}&amp;tipo=link">Copiar mensagem</button>
<button type="button" data-pedir="/mensagem?a={e(p["assinatura"])}&amp;tipo=feed">Feed</button>{abrir}</div></li>""")
        else:
            motivos = "".join(f"<p>{e(str(m))}</p>" for m in (_lista(p.get("motivos")) or ["não montou"]))
            cartoes.append(f"""<li class="r-erro"><span class="ic">✗</span><div class="txt">{motivos}
<p class="lk">{e(quando)} · {e(str(p.get("link") or ""))}</p></div><div></div></li>""")
    andando = (f'<div class="rodando">Conferindo os links na Shopee… {int(time.time() - est["inicio"])}s</div>'
               if rodando == "postagem" else "")
    aviso = f'<p class="aviso-card">{e(est["aviso_postagem"])}</p>' if est.get("aviso_postagem") else ""
    trava = " disabled" if rodando else ""
    # lista do dia: as mensagens prontas de hoje, na ordem em que foram montadas, uma depois da outra. 79a
    # rodada: o TEXTO nao fica na pagina - o botao pede ao robo na hora, que confere conta e assinatura de novo
    todas = (f'<p><button type="button" class="atualizar" data-pedir="/mensagens-de-hoje">'
             f'Copiar as {len(de_hoje)} mensagens de hoje</button></p>' if len(de_hoje) > 1 else "")
    exemplo = "https://s.shopee.com.br/AbC123 29,90\nhttps://s.shopee.com.br/XyZ789 R$ 54,90 Almofada de Amamentação"
    relatorio, preenchido, ocultos = _relatorio_importacao(ler_importacao(SAIDA), trava)
    return f"""<details class="conferir" id="postagem" open><summary>Montar postagens</summary>
<form method="post" action="/importar" id="form-importar" class="importar">
<textarea name="csv" id="csv-texto" hidden></textarea><input type="hidden" name="arquivo" id="csv-nome">
<label class="botao-arquivo{' desligado' if rodando else ''}"><input type="file" id="arquivo-csv" accept=".csv,text/csv"
style="display:none"{trava}>📄 Importar arquivo da Shopee</label>
<span class="dica">o arquivo .csv que a Shopee baixa em <b>Oferta de produto → Obter link</b></span></form>
{relatorio}
<p class="dica">Ou cole aqui <b>um produto por linha</b>: o link, o preço que está vendo e, se o link não trouxer, o nome
(até {MAX_LOTE} por vez). O robô confere cada link na Shopee e monta as mensagens. Mamadeira, bico, chupeta e fórmula são
barrados (NBCAL). Para só acompanhar o preço de um produto, sem postar, use <b>Só anotar os preços</b>.</p>
<form method="post" action="/lote" class="form-conferir">
<textarea name="lote" rows="6" required maxlength="{TAM_LOTE}" placeholder="{e(exemplo)}">{e(preenchido)}</textarea>{ocultos}
<select name="tag">{opcoes}</select>
<label class="dica" style="display:flex;gap:8px;align-items:flex-start"><input type="checkbox" name="confirmo"
value="nao-e-nbcal" style="width:auto;margin-top:3px"> <span>{e(TEXTO_CONFIRMACAO_LOTE)}. Obrigatório para montar
as mensagens.</span></label>
<div class="botoes"><button class="atualizar" name="modo" value="postar"{trava}>Montar postagens</button>
<button class="secundario" name="modo" value="anotar"{trava}>Só anotar os preços</button></div></form>
{aviso}{andando}{todas}{f'<ul class="res">{"".join(cartoes)}</ul>' if cartoes else ""}
</details>"""


def _secao_conferir(est: dict) -> str:
    """Caixa "Conferir links": cola links gerados a mao no painel de afiliados e ve para onde levam.
    Tudo o que vem do arquivo e escapado; "Abrir" so existe para link https da Shopee."""
    e = html.escape
    rodando = est["rodando"]
    conf = _ler_conferencia()
    linhas, colados = [], []
    for r in (conf or {}).get("resultados", [])[:MAX_LINKS_COLADOS]:
        if not isinstance(r, dict) or r.get("estado") not in ESTADOS_EXAME:
            continue
        link = str(r.get("link") or "")
        colados.append(link)
        abrir = (f'<a href="{e(link)}" target="_blank" rel="noopener noreferrer">Abrir</a>'
                 if endereco_seguro(link) else "")
        nivel = nivel_do_exame(r)
        linhas.append(f"""<li class="{_CLASSE_EXAME[nivel]}"><span class="ic">{ICONES[nivel]}</span>
<div class="txt"><p>{e(texto_do_exame(r))}</p><p class="lk">{e(link)}</p></div>
<div class="mini"><button type="button" data-copiar="{e(link)}">Copiar</button>{abrir}</div></li>""")
    quando = ""
    if conf and conf.get("quando"):
        try:
            quando = datetime.fromisoformat(str(conf["quando"])).strftime(" · conferido %d/%m às %H:%M")
        except ValueError:
            quando = ""
    resultado = (f'<ul class="res">{"".join(linhas)}</ul>' if linhas else "")
    if conf and conf.get("antigo"):
        colados = list(conf.get("links") or [])
        resultado = ('<p class="aviso-card">A última conferência foi feita por uma versão anterior do robô. '
                     'Os links estão na caixa: clique em <b>Conferir links</b> para conferir de novo.</p>')
    aviso = f'<p class="aviso-card">{e(est["aviso_conferir"])}</p>' if est.get("aviso_conferir") else ""
    andando = (f'<div class="rodando">Conferindo {est["qtd_links"]} link(s) na Shopee… '
               f'{int(time.time() - est["inicio"])}s</div>') if rodando == "conferir" else ""
    trava = " disabled" if rodando else ""
    # 27/11: o "Montar postagens" ja confere cada link; esta caixa so abre quando tem algo para mostrar
    aberto = " open" if (aviso or andando) else ""
    return f"""<details class="conferir" id="conferir"{aberto}><summary>Conferir links{e(quando)}</summary>
<p class="dica">Gere os links no <a href="https://affiliate.shopee.com.br/" target="_blank" rel="noopener noreferrer">painel
de afiliados</a> (<b>Link personalizado</b>) e cole aqui, um por linha (até {MAX_LINKS_COLADOS}). O robô abre cada um na
Shopee e diz para onde ela leva o link (o produto e o nome que estão no endereço) e se ela põe a marcação de afiliado.
Se o produto existe e está à venda, só abrindo para ver.</p>
<form method="post" action="/conferir" class="form-conferir">
<textarea name="links" rows="4" maxlength="12000" placeholder="https://s.shopee.com.br/…">{e(chr(10).join(colados))}</textarea>
<button class="atualizar"{trava}>Conferir links</button></form>
{aviso}{andando}{resultado}
</details>"""


def _card(a: dict, demo: bool = False) -> str:
    """Cartao de um achado. Na demonstracao (27/11): sem copiar, sem link e com o aviso de ficticio -
    antes, a tela abria com 11 produtos inventados e botoes 'Copiar mensagem' de links falsos."""
    e = html.escape
    foto = (f'<img src="{e(a["imagem"])}" alt="" loading="lazy" referrerpolicy="no-referrer">' if a.get("imagem")
            else f'<div class="semfoto">{e(a.get("emoji", "🛍️"))}</div>')
    pct = f'<span class="pct">-{a["queda_pct"]}%</span>' if a.get("comprovado") else ""
    selo = '<span class="selo">⚡ CAIU FORTE</span>' if a.get("relampago") else (
        f'<span class="selo">{e(a["selo"])}</span>' if a.get("selo") else "")
    variacoes = bool(a.get("variacoes"))
    if a.get("comprovado"):
        rotulo_de = "Opção mais barata: de" if variacoes else "De"
        de = f'<p class="de"><span class="sem-risco">{rotulo_de}</span> <s>{e(reais(a["preco_de"]))}</s></p>'
    else:
        de = ""
    a_partir = '<span class="apartir">a partir de</span>' if variacoes else ""
    aviso = f'<p class="aviso-card">⚠ {e(a["aviso"])}</p>' if a.get("aviso") else ""
    if a.get("link_conferido"):
        aviso += '<p class="conferido">✓ link conferido: abre o produto na Shopee</p>'
    prova = []
    if a.get("nota") is not None:
        prova.append(f'⭐ {str(round(a["nota"], 1)).replace(".", ",")}')
    if a.get("vendas"):
        prova.append(f'{e(milhar(a["vendas"]))} vendidos')
    link = a.get("link") or ""
    if demo:
        acoes = '<p class="aviso-card">Demonstração: produto, preço e link fictícios. Não poste.</p>'
    else:
        acoes = f"""<button type="button" class="copiar" data-copiar="{e(a['mensagem'])}">Copiar mensagem</button>
<div class="mini"><button type="button" data-copiar="{e(link)}">Link</button>
<button type="button" data-copiar="{e(a['mensagem_feed'])}">Feed</button>
<a href="{e(link)}" target="_blank" rel="noopener noreferrer">Abrir</a></div>"""
    return f"""<article class="card" data-tag="{e(a['tag'])}">
<div class="foto">{foto}{pct}{selo}</div>
<div class="corpo">
<p class="nome" title="{e(a.get('titulo', ''))}">{e(a['emoji'])} {e(a['nome'])}</p>
{de}<p class="por">{a_partir}{e(reais(a['preco_por']))}</p>
<p class="prova">{' · '.join(prova)}</p>
{aviso}
{acoes}
</div></article>"""


def _secao_guia(aberto: bool) -> str:
    """Como pegar os links e o que e um produto bom (respostas do dono em 27/11: "como pego os links?",
    "vem quanto em quanto tempo?", "sao ofertas validas?"). Os numeros vem do config/nicho.json."""
    e = html.escape
    try:
        f = ler_nicho().get("filtros") or {}
    except Exception:  # noqa: BLE001 - config estragada nao derruba a tela
        f = {}
    vendas = milhar(int(f.get("vendas_minimas", 500)))
    nota = str(f.get("nota_minima", 4.8)).replace(".", ",")
    faixa = f'{reais(float(f.get("preco_minimo", 12)))} a {reais(float(f.get("preco_maximo", 300)))}'
    comissao = str(round(float(f.get("comissao_minima", 0.03)) * 100, 1)).replace(".0", "").replace(".", ",")
    conta = ler_conta(PASTA_DADOS)
    conta_txt = (f'<p class="dica conta">✓ Só entram links com a <b>sua</b> marcação de afiliado (an_{e(conta)}): link '
                 'gerado por outra pessoa daria a comissão a ela. (Trocar a conta: Mais opções.)</p>' if conta else
                 f'<p class="dica"><b>Falta dizer qual é a sua conta de afiliado:</b> sem ela o robô não monta as '
                 f'mensagens (só anota preços), porque não teria como recusar link de outra pessoa, que daria a comissão '
                 f'a ela.</p>{_form_conta("Salvar a minha conta")}')
    return f"""<details class="guia" id="guia"{' open' if aberto else ''}><summary>Como pegar os links e escolher
bons produtos</summary>
<ol class="passos">
<li><b>No computador</b>, abra o <a href="https://affiliate.shopee.com.br/" target="_blank" rel="noopener noreferrer">painel
de afiliados</a> e vá em <b>Oferta → Oferta de produto</b>. Escolha a categoria (ex.: Mãe e Bebê) e prefira os mais
vendidos.</li>
<li><b>Marque os produtos</b>, escolha o link <b>curto</b> e clique em <b>Obter link</b>. A Shopee baixa um arquivo
<b>.csv</b> com os seus links.</li>
<li>Aqui, clique em <b>📄 Importar arquivo da Shopee</b> e escolha esse arquivo. O robô separa os produtos dentro do
padrão e põe na caixa, os mais vendidos primeiro.</li>
<li>Revise a caixa, marque a confirmação e clique em <b>Montar postagens</b>. O robô confere cada link na Shopee e monta as
mensagens: é só <b>Copiar</b> e postar (confira o preço no app antes).</li>
</ol>
<p class="dica"><b>Achou um produto no app?</b> Copie o link dele, gere o seu link em <b>Oferta → Link personalizado</b> e
cole na caixa com o preço que está vendo: <code>https://s.shopee.com.br/… 29,90</code>.</p>
<p class="dica"><b>Produto bom</b> (o mesmo padrão da busca automática): {e(vendas)} ou mais vendidos, nota {e(nota)} ou mais,
preço de {e(faixa)} e comissão de {e(comissao)}% ou mais. Mamadeira, bico, chupeta, protetor de mamilo, copo de transição e
fórmula, nunca (NBCAL). Quando o arquivo da Shopee traz esses dados, o robô confere sozinho; quando não traz, ele avisa
e você confere no app.</p>
<p class="dica"><b>De quanto em quanto tempo?</b> Sem a API da Shopee, nada chega sozinho: faça uma leva quando quiser
(por exemplo, de manhã e à noite). Cada preço fica anotado; quando um produto cai de verdade (anotado em 3 dias
diferentes, ao longo de 4 dias ou mais), a mensagem sai com "De R$ X por R$ Y". O "de" que a loja mostra nunca é usado.</p>
<p class="dica"><b>Para postar pelo celular:</b> clique em <b>Copiar as N mensagens de hoje</b> e cole numa conversa sua no
WhatsApp Web (ou no Telegram). No celular, é só copiar cada mensagem de lá e postar. No Instagram, marque "parceria paga".</p>
{conta_txt}
</details>"""


def _secao_conta() -> str:
    """Mais opcoes: a conta de afiliado que o robo exige nos links (dados/conta.json), com troca."""
    conta = ler_conta(PASTA_DADOS)
    atual = f"an_{html.escape(conta)}" if conta else "não configurada (o robô aceita link de qualquer conta)"
    return (f'<div class="relatorio caixa-conta" id="conta"><p><b>Conta de afiliado:</b> {atual}</p>'
            f'{_form_conta("Trocar a conta" if conta else "Salvar a minha conta")}</div>')


def _form_conta(rotulo: str) -> str:
    return f"""<form method="post" action="/conta" class="form-conferir" style="margin-top:6px">
<input name="id" required maxlength="600" placeholder="O número depois de an_ num link seu (ou cole um link seu inteiro)">
<button class="secundario">{html.escape(rotulo)}</button></form>"""


def _quadro_api() -> str:
    return """<div class="aviso"><b>Busca automática (quando a Shopee liberar a API):</b><ol>
<li>No computador, abra <a href="https://affiliate.shopee.com.br/open_api" target="_blank" rel="noopener noreferrer"
style="color:var(--texto)">affiliate.shopee.com.br/open_api</a>. Se aparecer o <b>App ID</b> e a <b>senha</b> (em
<b>Meu API</b>), a API foi liberada. Se aparecer "--", ainda não: o pedido foi feito em 22/10. Se demorar, cobre pelo
chat do suporte de afiliados em vez de mandar o formulário de novo.</li>
<li>Abra o arquivo <code>W:\\Robo Shopee\\.env</code> no Bloco de Notas e cole: <code>SHOPEE_APP_ID=</code> o ID e
<code>SHOPEE_SECRET=</code> a senha. Salve. Nunca mande a senha por chat ou WhatsApp.</li>
<li>Aqui, clique em <b>Testar conexão com a Shopee</b>. Com <b>TUDO CERTO</b>, o botão <b>Atualizar achados</b> busca os
produtos sozinho, com os mesmos filtros.</li></ol></div>"""


def _pagina(modo: str = "") -> str:
    """Tres jeitos (27/11): 'manual' (sem achados da API: o dia a dia de hoje), 'real' (achados da conta)
    e 'demo' (SO quando pedido, com faixa de aviso e sem copiar - antes ela abria por padrao)."""
    e = html.escape
    env = ler_env()
    tem_cred = bool(env.get("SHOPEE_APP_ID") and env.get("SHOPEE_SECRET"))
    tem_achados = (SAIDA / "ultima" / "achados.json").exists()
    if modo not in ("demo", "real") or (modo == "real" and not tem_achados):
        modo = "real" if tem_achados else "manual"
    dados = (_ler_achados(modo) if modo != "manual" else None) or {"achados": [], "quando": None}
    with _trava:
        est = dict(_estado)
    rodando = est["rodando"]
    lista = [a for a in (dados.get("achados") or []) if isinstance(a, dict)]
    comprovados = [a for a in lista if a.get("comprovado")]
    novos = [a for a in lista if not a.get("comprovado")]
    quando = dados.get("quando")
    try:
        quando_txt = datetime.fromisoformat(quando).strftime("atualizado %d/%m às %H:%M") if quando else "ainda não atualizado"
    except (TypeError, ValueError):
        quando_txt = "ainda não atualizado"
    demo = modo == "demo"
    if demo:
        subtitulo = 'DEMONSTRAÇÃO · produtos e links fictícios · <a href="/" style="color:var(--fraco)">voltar</a>'
    elif modo == "real":
        subtitulo = f'{e(quando_txt)} · sua conta Shopee'
    elif tem_cred:
        subtitulo = "conta ligada à Shopee · clique em Atualizar achados"
    else:
        subtitulo = "modo manual · você escolhe os produtos, o robô confere e monta as mensagens"
    trava = " disabled" if rodando else ""
    botao_topo = (f'<form method="post" action="/executar/rodar"><button class="atualizar"{trava}>Atualizar achados'
                  '</button></form>' if tem_cred else "")
    tags = []
    for a in lista:
        if a.get("tag") not in [t[0] for t in tags]:
            tags.append((a.get("tag"), a.get("emoji", ""), a.get("rotulo", "")))
    chips = (['<button type="button" class="ativo" data-tag="">Todos</button>'] + [
        f'<button type="button" data-tag="{e(str(t))}">{e(str(em))} {e(str(r))}</button>' for t, em, r in tags]
             if lista else [])
    bloco1 = bloco2 = ""
    if modo != "manual":
        if comprovados:
            bloco1 = (f'<h2>Desconto comprovado · {len(comprovados)}</h2><div class="grade">'
                      f'{"".join(_card(a, demo) for a in comprovados)}</div>')
        else:
            bloco1 = ('<h2>Desconto comprovado</h2><div class="vazio">Nenhum ainda. O "de/por" só aparece quando o robô '
                      'já acompanhou o preço por alguns dias e viu a queda de verdade. Atualize umas 3 vezes por dia na '
                      'primeira semana.</div>')
        bloco2 = (f'<h2>Novidades (sem histórico ainda: só o preço atual) · {len(novos)}</h2>'
                  f'<div class="grade">{"".join(_card(a, demo) for a in novos)}</div>') if novos else ""
    if demo:
        aviso = ('<div class="faixa-demo">DEMONSTRAÇÃO: os produtos, preços e links abaixo são INVENTADOS, só para '
                 'mostrar como a busca automática vai ficar. Não poste nada daqui.</div>')
    elif modo == "manual" and not tem_cred:
        aviso = ('<div class="modo"><b>Pronto para usar no modo manual.</b> A busca automática depende de a Shopee '
                 'liberar a API da conta (veja em Mais opções). Até lá: pegue os links no painel de afiliados e '
                 'monte as postagens aqui, como no passo a passo abaixo.</div>')
    else:
        aviso = ""
    status = (f'<div class="rodando">Buscando ofertas… {int(time.time() - est["inicio"])}s '
              f'(pode levar uns minutos)</div>') if rodando and rodando not in ("conferir", "postagem") else ""
    # postagem que nao montou sai com codigo 1, mas o motivo ja aparece na propria caixa
    if not rodando and est["codigo"] not in (None, 0) and est["ultimo"] != "postagem":
        titulo = ("A conferência dos links não deu certo." if est["ultimo"] == "conferir"
                  else "A última atualização não deu certo.")
        status = (f'<div class="aviso"><b>{titulo}</b><br>'
                  f'{e(_motivo(est["saida"]) or "código " + str(est["codigo"]))}</div>')
    recarregar = '<meta http-equiv="refresh" content="3">' if rodando else ""
    outros = []
    for nome, (rot, _) in COMANDOS.items():
        des = " disabled" if rodando or (nome in ("diagnostico", "rodar") and not tem_cred) else ""
        outros.append(f'<form method="post" action="/executar/{nome}"><button{des}>{e(rot)}</button></form>')
    if demo:
        troca = ('<p><a href="/" style="color:var(--texto)">Voltar para a tela do dia a dia</a></p>')
    elif (SAIDA / "demo" / "ultima" / "achados.json").exists():
        troca = ('<p><a href="/?modo=demo" style="color:var(--texto)">Ver a demonstração da busca automática '
                 '(produtos fictícios)</a></p>')
    else:
        troca = ""
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{recarregar}
<title>Achadinhos de hoje</title><style>{CSS}</style></head><body>
<div class="topo"><div class="in">
<div><h1>Achadinhos <em>de hoje</em></h1><div class="quando">{subtitulo}</div></div>
<div class="esp"></div>
{botao_topo}
</div></div>
{f'<nav class="chips">{"".join(chips)}</nav>' if chips else ''}
<main>
{aviso}{status}
{_secao_guia(aberto=modo == "manual" and not _ler_postagens())}
{_secao_postagem(est)}
{bloco1}
{bloco2}
<details class="extra"><summary>Mais opções e detalhes técnicos</summary>
{'' if tem_cred else _quadro_api()}
{_secao_conta()}
{_secao_conferir(est)}
{troca}
<div>{''.join(outros)}</div>
<pre>{e(est["saida"] or "nada rodou ainda nesta sessão")}</pre>
</details>
</main><script>{JS}</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    timeout = 15  # 39a rodada: conexao que nao manda o corpo nao prende a linha para sempre

    def log_message(self, *_):  # silencioso no console
        pass

    def _responder(self, corpo: bytes, tipo: str = "text/html; charset=utf-8", status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self._cabecalhos_seguranca()
        self.end_headers()
        self.wfile.write(corpo)

    def _cabecalhos_seguranca(self):
        # 29a rodada do Codex: nada de ser enquadrado por outro site (clickjacking)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _origem_confiavel(self, exigir_origem: bool) -> bool:
        """So o proprio painel conversa com ele: Host local (contra DNS rebinding) e, no POST,
        Origin/Referer do proprio painel (contra um site qualquer mandar "rodar" - CSRF)."""
        locais = {f"127.0.0.1:{PORTA}", f"localhost:{PORTA}"}
        if self.headers.get("Host", "") not in locais:
            return False
        if not exigir_origem:
            return True
        origem = self.headers.get("Origin") or ""
        if origem:
            return origem in {f"http://{h}" for h in locais}
        # sem Origin: Referer comparado pela ORIGEM exata (29a rodada: o prefixo aceitava :80310)
        partes = urlsplit(self.headers.get("Referer") or "")
        return partes.scheme == "http" and partes.netloc in locais

    def do_GET(self):  # noqa: N802
        if not self._origem_confiavel(exigir_origem=False):
            return self._responder(b"proibido", "text/plain", 403)
        if self.path.split("?")[0] in ("/", "/index.html"):
            modo = "demo" if "modo=demo" in self.path else ("real" if "modo=real" in self.path else "")
            return self._responder(_pagina(modo).encode("utf-8", "replace"))  # 89a: "\ud800" num arquivo estragado
        if self.path.split("?")[0] in ("/mensagem", "/mensagens-de-hoje"):  # 79a: texto so na hora de copiar
            status, texto = _texto_para_copiar(self.path)
            return self._responder(texto.encode("utf-8"), "text/plain; charset=utf-8", status)
        if self.path == "/vitrine/demo":  # 67a rodada: a demonstracao so na tela, com aviso e sem copiar
            self.send_response(303)
            self.send_header("Location", "/?modo=demo")
            self._cabecalhos_seguranca()
            self.end_headers()
            return None
        if self.path == "/vitrine/real":
            arq = SAIDA / "ultima" / "vitrine.html"
            if arq.exists():
                return self._responder(arq.read_bytes())
            return self._responder("Ainda não há vitrine. Rode primeiro.".encode("utf-8"), status=404)
        return self._responder(b"nao encontrado", "text/plain", 404)

    def _ler_corpo(self, tamanho: int) -> bytes | None:
        """O corpo inteiro dentro de PRAZO_CORPO segundos no TOTAL (nao so por pedaco); None se
        nao chegar a tempo ou a conexao fechar antes."""
        fim = time.monotonic() + PRAZO_CORPO
        partes, falta = [], tamanho
        try:
            while falta > 0:
                restante = fim - time.monotonic()
                if restante <= 0:
                    return None
                self.connection.settimeout(restante)
                pedaco = self.rfile.read1(min(falta, 65536))
                if not pedaco:
                    return None
                partes.append(pedaco)
                falta -= len(pedaco)
        except OSError:  # inclui o timeout
            return None
        finally:
            try:
                self.connection.settimeout(self.timeout)
            except OSError:
                pass
        return b"".join(partes)

    def _ler_campo(self, campo: str) -> str | None:
        """Um campo do formulario (x-www-form-urlencoded). None se o corpo passar do limite ou nao
        chegar inteiro a tempo."""
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if tamanho < 0 or tamanho > LIMITE_CORPO:
            return None
        corpo = self._ler_corpo(tamanho) if tamanho else b""
        if corpo is None:
            return None
        return parse_qs(corpo.decode("utf-8", "replace"), keep_blank_values=True).get(campo, [""])[0]

    def _conferir(self):
        """POST /conferir: tira os links do texto colado e roda `python -m robo conferir LINKS...`
        no mesmo esquema dos outros botoes (um de cada vez, processo separado, sem shell)."""
        texto = self._ler_campo("links")
        links = links_do_texto(texto) if texto is not None else []
        if texto is None:
            aviso = (f"Não consegui ler o texto colado (grande demais ou chegou incompleto): cole até "
                     f"{MAX_LINKS_COLADOS} links por vez e tente de novo.")
        elif not links:
            aviso = "Não achei nenhum link no texto colado (o link começa com https://s.shopee.com.br/…)."
        elif reservar("conferir"):
            aviso = ""
            with _trava:
                _estado.update(qtd_links=len(links), aviso_conferir="")
            threading.Thread(target=_executar, args=("conferir", ["conferir", *links]), daemon=True).start()
            time.sleep(0.3)
        else:
            aviso = "Já tem outra ação rodando; espere terminar e confira de novo."
        if aviso:
            with _trava:
                _estado["aviso_conferir"] = aviso
        self.send_response(303)
        # sem '#': com '#conferir' a recarga automatica virava so um pulo na pagina e o
        # "Conferindo..." ficava parado (achado no teste da tela em 20/10)
        self.send_header("Location", "/?aba=conferir")
        self._cabecalhos_seguranca()
        self.end_headers()

    def _ler_formulario(self, limite: int | None = None) -> dict | None:
        """Todos os campos do formulario (x-www-form-urlencoded), com o mesmo limite e prazo total."""
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if tamanho < 0 or tamanho > (LIMITE_CORPO if limite is None else limite):
            if 0 < tamanho <= LIMITE_DESCARTE:
                self._ler_corpo(tamanho)  # le e descarta: fechar com dados nao lidos anula a conexao no Windows
            return None
        corpo = self._ler_corpo(tamanho) if tamanho else b""
        if corpo is None:
            return None
        return {k: v[0] for k, v in parse_qs(corpo.decode("utf-8", "replace"), keep_blank_values=True).items()}

    def _postagem(self):
        """POST /postagem: link + preco (+ nome, tag) viram `python -m robo postagem ...` (lista, sem
        shell, um de cada vez). O link e o primeiro link valido do campo (links_do_texto)."""
        campos = self._ler_formulario()
        aviso = ""
        if campos is None:
            aviso = "Não consegui ler o formulário (grande demais ou chegou incompleto). Tente de novo."
        else:
            links = links_do_texto(campos.get("link", ""), limite=1)
            preco = " ".join(campos.get("preco", "").split())  # inteiro: cortar mudava o valor (45a)
            nome = " ".join(campos.get("nome", "").split())  # inteiro: o limite e checado, nunca cortado
            tag = campos.get("tag", "maternidade")
            tag = tag if len(tag) <= 40 else "maternidade"
            if not ler_conta(PASTA_DADOS):  # 79a: mensagem pronta so com a conta dela
                aviso = "Antes de montar a mensagem, informe a sua conta de afiliado (campo no guia, acima)."
            elif not links:
                aviso = "Cole o link de afiliado (começa com https://s.shopee.com.br/…)."
            elif not preco or len(preco) > 20:
                aviso = "Digite o preço que está na Shopee, por exemplo 29,90."
            elif len(nome) > 150:  # 44a rodada: cortar escondia o fim do nome do bloqueio NBCAL
                aviso = "O nome passou de 150 caracteres: escreva um nome mais curto."
            elif reservar("postagem"):
                args = ["postagem", "--link", links[0], "--preco", preco, "--tag", tag]
                if nome:
                    args += ["--nome", nome]
                if campos.get("confirmo") == "nao-e-nbcal":  # caixa marcada pela pessoa
                    args += ["--confirmo", "nao-e-nbcal"]
                threading.Thread(target=_executar, args=("postagem", args), daemon=True).start()
                time.sleep(0.3)
            else:
                aviso = "Já tem outra ação rodando; espere terminar e tente de novo."
        with _trava:
            _estado["aviso_postagem"] = aviso
        self.send_response(303)
        self.send_header("Location", "/?aba=postagem")
        self._cabecalhos_seguranca()
        self.end_headers()

    def _lote(self):
        """POST /lote: varios produtos (um por linha) viram `python -m robo lote --texto ...` (lista,
        sem shell, um de cada vez). 'anotar' so guarda os precos; 'postar' monta as mensagens."""
        campos = self._ler_formulario()
        aviso = ""
        if campos is None:
            aviso = "Não consegui ler o formulário (grande demais ou chegou incompleto). Tente de novo."
        else:
            texto = campos.get("lote", "").replace("\r\n", "\n").replace("\r", "\n")
            modo = campos.get("modo", "postar")
            tag = campos.get("tag", "maternidade")
            tag = tag if len(tag) <= 40 else "maternidade"
            # 73a rodada: caixa que veio do arquivo da Shopee leva o vinculo; vinculo que nao confere mais
            # (outra aba importou, avancou ou descartou) RECUSA - nunca monta sem conferir o produto esperado
            vinculado = "importacao" in campos or "leva" in campos
            esperados = _esperados_da_leva(campos.get("importacao"), campos.get("leva")) if vinculado else {}
            if modo == "postar" and not ler_conta(PASTA_DADOS):  # 79a: mensagem pronta so com a conta dela
                aviso = ("Antes de montar as mensagens, informe a sua conta de afiliado (campo no guia, acima). "
                         "\"Só anotar os preços\" funciona sem ela.")
            elif vinculado and esperados is None:
                aviso = ("Esta caixa veio de um arquivo da Shopee que mudou depois (outra aba importou, avançou ou "
                         "descartou). Recarregue a página e confira a caixa de novo.")
            elif len(texto) > TAM_LOTE:
                aviso = f"Texto grande demais: cole até {MAX_LOTE} produtos por vez."
            elif modo not in ("postar", "anotar"):
                aviso = "Escolha Montar postagens ou Só anotar os preços."
            elif not links_do_texto(texto, limite=1):
                aviso = "Não achei nenhum link. Cole um produto por linha: o link e o preço (ex.: https://s.shopee.com.br/… 29,90)."
            elif reservar("postagem"):
                args = ["lote", "--texto", texto, "--tag", tag, "--modo", modo]
                if campos.get("confirmo") == "nao-e-nbcal":  # caixa marcada pela pessoa
                    args += ["--confirmo", "nao-e-nbcal"]
                if esperados:  # 72a: o produto que cada link do arquivo TEM de abrir
                    import json
                    args += ["--esperados", json.dumps(esperados, separators=(",", ":"))]
                threading.Thread(target=_executar, args=("postagem", args), daemon=True).start()
                # a leva do arquivo saiu da caixa: nao volta a aparecer (so a leva DESTE formulario)
                _marcar_importacao(campos.get("importacao"), campos.get("leva"), enviado=True)
                time.sleep(0.3)
            else:
                aviso = "Já tem outra ação rodando; espere terminar e tente de novo."
        self._voltar_para_postagem(aviso)

    def _voltar_para_postagem(self, aviso: str):
        with _trava:
            _estado["aviso_postagem"] = aviso
        self.send_response(303)
        self.send_header("Location", "/?aba=postagem")
        self._cabecalhos_seguranca()
        self.end_headers()

    def _importar(self):
        """POST /importar: o arquivo da Shopee (lido no navegador e enviado como texto) vira o relatorio
        em saida/importacao.json e a primeira leva vai para a caixa. Nao roda nada na rede."""
        campos = self._ler_formulario(LIMITE_IMPORTACAO)
        if campos is None:
            return self._voltar_para_postagem("Não consegui receber o arquivo (grande demais ou chegou incompleto). "
                                              "Na Shopee, marque menos produtos e tente de novo.")
        try:
            rel = importar(campos.get("csv", ""), ler_nicho())
        except Exception:  # noqa: BLE001 - arquivo estranho nunca derruba o painel
            rel = {"versao": VERSAO_IMPORTACAO, "erro": "Não consegui ler o arquivo.", "aprovados": [],
                   "recusados": []}
        import secrets
        rel.update(quando=datetime.now().isoformat(timespec="seconds"), inicio=0, enviado=False,
                   arquivo=" ".join(campos.get("arquivo", "").split())[:80], id=secrets.token_hex(8))
        with _trava:
            salvar_importacao(SAIDA, rel)
        self._voltar_para_postagem("")

    def _conta(self):
        """POST /conta: o ID de afiliado dela (so digitos, 'an_...' ou um link dela inteiro) vira
        dados/conta.json. Valor estranho so avisa; nada e gravado."""
        campos = self._ler_formulario()
        valor = id_de_afiliado((campos or {}).get("id", ""))
        if valor is None:
            return self._voltar_para_postagem("Não reconheci o ID de afiliado: cole o número que vem depois de an_ "
                                              "num link seu (só números), ou o link inteiro.")
        with _trava:  # 78a rodada: na mesma trava do reservar - nunca no meio de uma montagem
            rodando = _estado["rodando"] is not None
            if not rodando:
                salvar_conta(valor, PASTA_DADOS)
        if rodando:
            return self._voltar_para_postagem("Espere a ação que está rodando terminar e salve a conta de novo.")
        self._voltar_para_postagem(f"Conta de afiliado salva: an_{valor}. Daqui em diante, só entram links dela.")

    def _importacao_proxima(self):
        campos = self._ler_formulario() or {}
        _marcar_importacao(campos.get("importacao"), campos.get("leva"), proxima=True)
        self._voltar_para_postagem("")

    def _importacao_limpar(self):
        campos = self._ler_formulario() or {}
        with _trava:  # so descarta o arquivo E a leva que a tela mostrava (68a: aba antiga nao apaga)
            imp = ler_importacao(SAIDA)
            mesma = (imp is not None and bool(imp.get("id")) and campos.get("importacao") == imp["id"]
                     and campos.get("leva") == str(imp["inicio"]))
            if imp is None or mesma:  # relatorio ilegivel tambem pode ser descartado
                (SAIDA / "importacao.json").unlink(missing_ok=True)
        self._voltar_para_postagem("")

    def do_POST(self):  # noqa: N802
        if not self._origem_confiavel(exigir_origem=True):
            # le o corpo pequeno antes de recusar: fechar com dados nao lidos vira conexao anulada no
            # Windows e o cliente nem ve o 403 (teste intermitente em 26/10); nada do corpo e usado
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                tamanho = 0
            if 0 < tamanho <= LIMITE_CORPO:
                self._ler_corpo(tamanho)
            return self._responder(b"proibido", "text/plain", 403)
        if self.path == "/conferir":
            return self._conferir()
        if self.path == "/postagem":  # formulario de um produto (versao anterior da tela; segue valendo)
            return self._postagem()
        if self.path == "/lote":
            return self._lote()
        if self.path == "/importar":
            return self._importar()
        if self.path == "/importar/proxima":
            return self._importacao_proxima()
        if self.path == "/importar/limpar":
            return self._importacao_limpar()
        if self.path == "/conta":
            return self._conta()
        nome = self.path.rsplit("/", 1)[-1]
        if self.path.startswith("/executar/") and nome in COMANDOS:
            if reservar(nome):
                threading.Thread(target=_executar, args=(nome,), daemon=True).start()
                time.sleep(0.3)
        self.send_response(303)
        # a demonstracao so aparece quando pedida (27/11): quem gera vai direto para ela
        self.send_header("Location", "/?modo=demo" if self.path == "/executar/demo" else "/")
        self._cabecalhos_seguranca()
        self.end_headers()


class _Servidor(ThreadingHTTPServer):
    """A porta e SO do painel. No Windows o padrao (SO_REUSEADDR) deixava subir DOIS paineis na mesma
    porta (dois cliques no PAINEL.bat), e o navegador falava com qualquer um (teste de 20/10)."""
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: ninguem mais escuta nesta porta
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _painel_ja_aberto(url: str) -> bool | None:
    """True = o painel ja responde neste endereco; False = a porta e de OUTRO programa;
    None = ninguem respondeu."""
    try:
        with urllib.request.urlopen(url + "/", timeout=3) as r:
            return "Achadinhos de hoje" in r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError:
        return False
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    """`--abrir` (o PAINEL.bat usa) abre o navegador so DEPOIS de o painel estar escutando (antes,
    o navegador abria primeiro e a pagina aparecia "fora do ar"). Se o painel ja estiver aberto,
    so abre o navegador nele, sem erro."""
    abrir = "--abrir" in (sys.argv[1:] if argv is None else argv)
    url = f"http://127.0.0.1:{PORTA}"
    try:
        servidor = _Servidor(("127.0.0.1", PORTA), _Handler)
    except OSError:
        situacao = _painel_ja_aberto(url)
        if situacao:
            print(f"O painel já está aberto: {url}", flush=True)
            if abrir:
                webbrowser.open(url)
            return 0
        print(f"A porta {PORTA} está ocupada por outro programa; o painel não abriu.", flush=True)
        return 2
    print(f"Painel no ar: {url}  - deixe esta janela aberta enquanto usa (fechar a janela desliga o painel).",
          flush=True)
    if abrir:
        webbrowser.open(url)  # o servidor ja escuta: o pedido do navegador espera na fila
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
