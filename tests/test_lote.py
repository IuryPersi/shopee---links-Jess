"""'Montar postagens' em lote + historico dos precos anotados (De/Por comprovado sem API) + lista do dia.
Respostas FALSAS da Shopee, sem internet; banco e saida em pastas temporarias."""
from __future__ import annotations

import http.client
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from robo.banco import Banco  # noqa: E402
from robo.config import ler_nicho  # noqa: E402
import robo.postagem as POSTAGEM  # noqa: E402
from robo.postagem import (MAX_LOTE, assinar, assinatura, ler_lote, mensagens, montar_postagem,  # noqa: E402
                           preco_de_anotado, registro_confiavel)

_PASTA_CHAVE = tempfile.TemporaryDirectory()
POSTAGEM.PASTA_CHAVE = _PASTA_CHAVE.name

DIA = 86400
CFG = ler_nicho()
MARCA = "?utm_medium=affiliates&utm_source=an_10000000001"
CURTO1, CURTO2, CURTO3 = ("https://s.shopee.com.br/AbC123", "https://s.shopee.com.br/XyZ789",
                          "https://s.shopee.com.br/Mmm456")
ALMOFADA = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
TOALHA = "https://shopee.com.br/Toalha-de-Banho-Infantil-Capuz-i.55.555"
MAMADEIRA = "https://shopee.com.br/Mamadeira-Anticolica-260ml-i.55.111"
MAPA = {CURTO1: ALMOFADA, CURTO2: TOALHA, CURTO3: MAMADEIRA}


def abridor(mapa=None):
    """Cada link curto vai (301) para o seu produto + marcacao, que responde 200."""
    mapa = MAPA if mapa is None else mapa

    def abrir(url, timeout):
        for curto, final in mapa.items():
            if url == curto:
                return 301, final + MARCA
            if url == final + MARCA:
                return 200, None
        raise OSError("sem rede")
    return abrir


def historico_de_100(agora):
    """Preco de 100 em 3 dias diferentes, ao longo de 4 dias, antes de hoje."""
    return [(agora - 10 * DIA, 100.0), (agora - 8 * DIA, 100.0), (agora - 6 * DIA, 100.0)]


class TestLerLote(unittest.TestCase):
    def test_formatos_aceitos(self):
        itens, ignoradas = ler_lote(
            f"Achados de hoje:\n{CURTO1} 29,90\n\n{CURTO2} R$ 54,90 Almofada de Amamentação\n"
            f"{CURTO3} - R$54,90 - Toalha Capuz\n")
        self.assertEqual(ignoradas, 1)  # a linha de titulo
        self.assertEqual([(i["link"], i["preco"], i["nome"], i["erro"]) for i in itens], [
            (CURTO1, "29,90", "", None),
            (CURTO2, "R$54,90", "Almofada de Amamentação", None),
            (CURTO3, "R$54,90", "Toalha Capuz", None)])

    def test_erros_por_linha(self):
        itens, _ = ler_lote(f"{CURTO1}\n{CURTO2} barato\n{CURTO1} 10\n{CURTO1} 29,90\n{CURTO2} 5 {CURTO3}")
        erros = [i["erro"] or "" for i in itens]
        self.assertIn("preço", erros[0])
        self.assertIn("preço", erros[1])
        self.assertIsNone(itens[2]["erro"])
        self.assertIn("repetido", erros[3])
        self.assertIn("mais de um link", erros[4])

    def test_limite_de_produtos(self):
        texto = "\n".join(f"https://s.shopee.com.br/L{n} 10,00" for n in range(MAX_LOTE + 3))
        itens, ignoradas = ler_lote(texto)
        self.assertEqual((len(itens), ignoradas), (MAX_LOTE, 3))

    def test_separador_escondido_nao_corta_o_nome(self):  # 62a rodada
        for meio in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " ", "\t", "\x00"):
            itens, ignoradas = ler_lote(f"{CURTO1} 29,90 Kit{meio}Mamadeira")
            self.assertEqual((len(itens), ignoradas), (1, 0), repr(meio))
            self.assertIn("Mamadeira", itens[0]["nome"], repr(meio))
        for invisivel in ("​", "‌", "‍", "⁠", "﻿", "­"):
            itens, _ = ler_lote(f"{CURTO1} 29,90 Kit Mama{invisivel}deira")
            self.assertEqual(itens[0]["nome"], "Kit Mamadeira", repr(invisivel))

    def test_separador_escondido_ponta_a_ponta_barra_nbcal(self):
        sem_nome = "https://shopee.com.br/product/55/222"
        for meio in ("\x0b", " ", "\x1c", "​"):
            itens, _ = ler_lote(f"{CURTO1} 29,90 Kit{meio}Mamadeira" if meio != "​"
                                else f"{CURTO1} 29,90 Kit Mama{meio}deira")
            r = montar_postagem(itens[0]["link"], itens[0]["preco"], CFG, nome_digitado=itens[0]["nome"],
                                abrir=abridor({CURTO1: sem_nome}), confirmado=True)
            self.assertFalse(r["ok"], repr(meio))
            self.assertNotIn("mensagem", r)

    def test_nada_antes_do_link_vira_preco(self):  # 62a rodada
        for linha in (f"1 {CURTO1} 29,90 Almofada", f"1. {CURTO1} 29,90 Almofada", f"2) {CURTO1} 29,90 Almofada",
                      f"• {CURTO1} 29,90 Almofada", f"- {CURTO1} 29,90 Almofada"):
            item = ler_lote(linha)[0][0]
            self.assertEqual((item["preco"], item["nome"], item["erro"]), ("29,90", "Almofada", None), linha)
        for linha in (f"Almofada {CURTO1} 29,90", f"29,90 {CURTO1}", f"R$ 1 {CURTO1} 29,90", f"100 {CURTO1} 29,90"):
            item = ler_lote(linha)[0][0]
            self.assertIn("comece a linha pelo link", item["erro"] or "", linha)
            self.assertEqual(item["preco"], "", linha)

    def test_preco_com_espaco_de_milhar_e_recusado(self):  # 63a rodada: nunca vira R$ 1,00
        for espaco in (" ", " ", " ", " "):
            for linha in (f"{CURTO1} R$ 1{espaco}299,90 Almofada de Amamentação", f"{CURTO1} 1{espaco}299,90",
                          f"{CURTO1} 1{espaco}299 Almofada", f"{CURTO1} R${espaco}2{espaco}500,00",
                          f"{CURTO1} R$ 1{espaco}299,90, Almofada", f"{CURTO1} 1{espaco}299,90.",  # 64a rodada
                          f"{CURTO1} 1{espaco}(299,90)", f"{CURTO1} 1{espaco}29,90", f"{CURTO1} 10 2 Toalhas",
                          f"{CURTO1} R$ 1{espaco}.{espaco}299,90 Almofada Macia",  # 65a rodada
                          f"{CURTO1} 1{espaco}-{espaco}299,90", f"{CURTO1} 1{espaco}.{espaco},{espaco}(299)",
                          f"{CURTO1} 1 | ; 2 Toalhas"):
                item = ler_lote(linha)[0][0]
                self.assertIn("sem espaço", item["erro"] or "", repr(linha))
                self.assertEqual(item["preco"], "", repr(linha))
        item = ler_lote(f"{CURTO1} 1.299,90 Almofada de Amamentação")[0][0]
        self.assertEqual((item["preco"], item["nome"]), ("1.299,90", "Almofada de Amamentação"))
        item = ler_lote(f"{CURTO1} 29,90 Kit 3 Toalhas")[0][0]  # numero pequeno no nome segue normal
        self.assertEqual((item["preco"], item["nome"], item["erro"]), ("29,90", "Kit 3 Toalhas", None))

    def test_preco_enorme_vira_erro_da_linha_sem_derrubar_o_lote(self):  # 62a rodada
        itens, _ = ler_lote(f"{CURTO1} {'9' * 4301}\n{CURTO2} 25,90")
        self.assertIn("preço", itens[0]["erro"])
        self.assertIsNone(itens[1]["erro"])
        from robo.postagem import ler_preco
        for texto in ("9" * 4301, "9" * 41, "0" * 39 + ",9"):
            self.assertIsNone(ler_preco(texto))
        self.assertEqual(ler_preco("0" * 34 + "100,99"), 100.99)  # zeros a esquerda: lido inteiro (45a)

    def test_texto_estranho_nao_quebra(self):
        for texto in ("", None, "\n\n", "nada aqui", "R$ 10", "\x00" * 50):
            itens, _ = ler_lote(texto)
            self.assertEqual(itens, [], texto)
        # link de fora da Shopee entra na lista e e barrado na conferencia do link (nunca vira mensagem)
        self.assertEqual(ler_lote("https://exemplo.com 10")[0][0]["link"], "https://exemplo.com")


class TestPrecoDeAnotado(unittest.TestCase):
    def setUp(self):
        self.agora = time.time()

    def test_sem_anotacao_nao_ha_de(self):
        de, texto = preco_de_anotado(60.0, [], self.agora, CFG)
        self.assertIsNone(de)
        self.assertIn("Primeiro preço", texto)

    def test_queda_comprovada_vira_de(self):
        de, texto = preco_de_anotado(60.0, historico_de_100(self.agora), self.agora, CFG)
        self.assertEqual(de, 100.0)
        self.assertIn("comprovado", texto)

    def test_poucos_dias_nao_comprovam(self):
        for hist in ([(self.agora - 2 * DIA, 100.0)],
                     [(self.agora - 2 * DIA, 100.0), (self.agora - 1 * DIA, 100.0)],
                     # 3 dias, mas juntos (menos de 4 dias entre o primeiro e o ultimo)
                     [(self.agora - 4 * DIA, 100.0), (self.agora - 3 * DIA, 100.0), (self.agora - 2 * DIA, 100.0)],
                     # 3 leituras no MESMO dia
                     [(self.agora - 5 * DIA, 100.0), (self.agora - 5 * DIA + 60, 100.0),
                      (self.agora - 5 * DIA + 120, 100.0)]):
            de, _ = preco_de_anotado(60.0, hist, self.agora, CFG)
            self.assertIsNone(de, hist)

    def test_preco_de_sempre_e_gangorra_nao_viram_de(self):
        sempre = [(self.agora - d * DIA, 60.0) for d in (12, 9, 6, 3)]
        self.assertIsNone(preco_de_anotado(60.0, sempre, self.agora, CFG)[0])
        gangorra = [(self.agora - d * DIA, 100.0 if d % 2 else 60.0) for d in range(12, 1, -1)]
        self.assertIsNone(preco_de_anotado(60.0, gangorra, self.agora, CFG)[0])

    def test_um_dia_digitado_errado_para_cima_nao_infla_o_de(self):
        hist = historico_de_100(self.agora) + [(self.agora - 9 * DIA, 999.0)]
        de, _ = preco_de_anotado(60.0, hist, self.agora, CFG)
        self.assertLessEqual(de, 100.0)

    def test_queda_grande_demais_e_suspeita(self):  # 59,90 digitado como 5,99
        de, texto = preco_de_anotado(5.99, historico_de_100(self.agora), self.agora, CFG)
        self.assertIsNone(de)
        self.assertIn("Confira o preço digitado", texto)

    def test_limite_de_70_por_cento_sem_arredondar(self):  # 62a rodada: 70,001% nao passa
        hist = [(ts, 1000.0) for ts, _ in historico_de_100(self.agora)]
        self.assertIsNone(preco_de_anotado(299.99, hist, self.agora, CFG)[0])
        self.assertEqual(preco_de_anotado(300.0, hist, self.agora, CFG)[0], 1000.0)  # 70% exatos: limite
        r = montar_postagem(CURTO1, "299,99", CFG, abrir=abridor(), confirmado=True,
                            anotacoes=lambda item, agora: hist, agora=self.agora)
        self.assertTrue(r["ok"])
        self.assertNotIn("preco_de", r)
        assinar(r)
        self.assertTrue(registro_confiavel(r, CFG))  # o registro gerado e aceito pela propria validacao

    def test_anotacao_de_hoje_e_futura_nao_conta(self):
        hist = [(self.agora - 30, 100.0), (self.agora + DIA, 100.0)]
        self.assertIsNone(preco_de_anotado(60.0, hist, self.agora, CFG)[0])


class TestMontarComDe(unittest.TestCase):
    def montar(self, preco="60,00", hist=None, **kw):
        agora = time.time()
        hist = historico_de_100(agora) if hist is None else hist
        return montar_postagem(CURTO1, preco, CFG, abrir=abridor(), confirmado=True,
                               anotacoes=lambda item, agora: hist if item == 987654 else [], agora=agora, **kw)

    def test_mensagem_com_de_por(self):
        r = self.montar()
        self.assertTrue(r["ok"], r["motivos"])
        self.assertEqual(r["preco_de"], 100.0)
        self.assertEqual(r["mensagem"].splitlines()[2], "De R$ 100,00 por R$ 60,00 (-40%)")
        self.assertEqual(r["mensagem_feed"].splitlines()[2], "De R$ 100,00 por R$ 60,00 (-40%)")
        assinar(r)
        self.assertTrue(registro_confiavel(r, CFG))

    def test_sem_historico_segue_so_com_por(self):
        r = self.montar(hist=[])
        self.assertNotIn("preco_de", r)
        self.assertEqual(r["mensagem"].splitlines()[2], "Por R$ 60,00")
        self.assertIn("Primeiro preço", r["historico"])
        assinar(r)
        self.assertTrue(registro_confiavel(r, CFG))

    def test_sem_anotacoes_nao_cria_campo_historico(self):  # chamada antiga (sem banco)
        r = montar_postagem(CURTO1, "60,00", CFG, abrir=abridor(), confirmado=True)
        self.assertNotIn("historico", r)
        self.assertNotIn("preco_de", r)

    def test_de_adulterado_nao_vira_mensagem_pronta(self):
        r = self.montar()
        assinar(r)

        def remontado(**troca):  # adulteracao consistente: mensagens remontadas com o "De" falso
            x = {**r, **troca}
            x["mensagem"], x["mensagem_feed"] = mensagens(x["emoji"], x["nome"], x["preco"], x["link"],
                                                          x.get("preco_de"))
            return x
        sem_de = {k: v for k, v in r.items() if k != "preco_de"}
        sem_de["mensagem"], sem_de["mensagem_feed"] = mensagens(r["emoji"], r["nome"], r["preco"], r["link"])
        for ruim in (remontado(preco_de=999.0), remontado(preco_de=59.0), remontado(preco_de=True),
                     {**r, "preco_de": "100"}, {**r, "preco_de": None}, sem_de, {**r, "preco_de": 300.0}):
            self.assertFalse(registro_confiavel(ruim, CFG), ruim.get("preco_de"))
        # assinado de novo (como se a chave vazasse), o "De" absurdo ainda e recusado pelas regras
        for de in (999.0, 59.0, 60.0):
            x = remontado(preco_de=de)
            assinar(x)
            self.assertFalse(registro_confiavel(x, CFG), de)

    def test_nbcal_continua_barrado_com_historico(self):
        r = montar_postagem(CURTO3, "60,00", CFG, abrir=abridor(), confirmado=True,
                            anotacoes=lambda item, agora: historico_de_100(time.time()))
        self.assertFalse(r["ok"])
        self.assertNotIn("mensagem", r)


class TestBancoAnotacoes(unittest.TestCase):
    def test_correcao_em_30_min_troca_o_preco(self):
        b = Banco(":memory:")
        t = 1_800_000_000.0
        b.anotar_preco(1, 5.99, ts=t)
        b.anotar_preco(1, 59.90, ts=t + 600)  # corrigiu o preco digitado errado
        b.anotar_preco(1, 49.90, ts=t + DIA)
        b.anotar_preco(2, 10.0, ts=t)
        self.assertEqual(b.precos_anotados(1, desde=0), [(t + 600, 59.90), (t + DIA, 49.90)])
        self.assertEqual(b.precos_anotados(1, desde=0, ate=t + DIA), [(t + 600, 59.90)])
        b.limpar_antigos(t + 1000)
        self.assertEqual(b.precos_anotados(1, desde=0), [(t + DIA, 49.90)])
        # as anotacoes nunca entram no historico da API
        self.assertEqual(b.historico(1, desde=0), [])
        b.fechar()


class TestComandoLote(unittest.TestCase):
    def setUp(self):
        import robo.__main__ as M
        self.M = M
        self.tmp = tempfile.TemporaryDirectory()
        self.antes = (M.PASTA_SAIDA, M.PASTA_DADOS)
        M.PASTA_SAIDA = M.PASTA_DADOS = Path(self.tmp.name)
        # 30/11 (79a): montar exige a conta - a conta FICTICIA dos testes (a marcacao do abridor)
        (Path(self.tmp.name) / "conta.json").write_text('{"id_afiliado": "10000000001"}', encoding="utf-8")

    def tearDown(self):
        self.M.PASTA_SAIDA, self.M.PASTA_DADOS = self.antes
        self.tmp.cleanup()

    def rodar(self, argv, abrir=None):
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = self.M.cmd_lote(argv, abrir=abrir or abridor(), pausa=0)
        arq = Path(self.tmp.name) / "postagens.json"
        dados = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None
        return codigo, saida.getvalue(), dados

    def anotados(self, item):
        b = Banco(Path(self.tmp.name) / "robo.db")
        try:
            return b.precos_anotados(item, desde=0)
        finally:
            b.fechar()

    def test_monta_varios_e_barra_o_nbcal(self):
        texto = f"{CURTO1} 39,90\n{CURTO2} 25,90\n{CURTO3} 19,90\n{CURTO1} 10"
        codigo, saida, dados = self.rodar(["--texto", texto, "--confirmo", "nao-e-nbcal"])
        self.assertEqual(codigo, 0, saida)
        lista = dados["postagens"]
        self.assertEqual(len(lista), 4)
        # na tela, o mais novo primeiro: a ordem do texto aparece de baixo para cima
        self.assertIn("repetido", lista[0]["motivos"][0])
        self.assertFalse(lista[1]["ok"])  # mamadeira
        self.assertTrue(any("NBCAL" in m for m in lista[1]["motivos"]))
        self.assertTrue(lista[2]["ok"] and lista[3]["ok"])
        for p in (lista[2], lista[3]):
            self.assertTrue(registro_confiavel(p, CFG))
            self.assertIn("Por R$", p["mensagem"])
        self.assertEqual([p for _, p in self.anotados(987654)], [39.90])
        self.assertEqual([p for _, p in self.anotados(555)], [25.90])

    def test_sem_confirmacao_nao_monta_mas_anota(self):
        codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90"])
        self.assertEqual(codigo, 1)
        self.assertFalse(dados["postagens"][0]["ok"])
        self.assertTrue(any("Confirmação" in m for m in dados["postagens"][0]["motivos"]))
        self.assertEqual(len(self.anotados(987654)), 1)

    def test_so_anotar_nao_monta_mensagem(self):
        codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90 Almofada\n{CURTO2} abc", "--modo", "anotar"])
        self.assertEqual(codigo, 0)
        erro, anotado = dados["postagens"]
        self.assertEqual(anotado["tipo"], "anotacao")
        self.assertNotIn("mensagem", anotado)
        self.assertFalse(anotado["ok"])
        self.assertIn("Almofada", anotado["nome"])
        self.assertIn("Primeiro preço", anotado["historico"])
        self.assertIn("preço", erro["motivos"][0])
        self.assertEqual(len(self.anotados(987654)), 1)
        self.assertEqual(self.anotados(555), [])

    def test_anotacoes_de_dias_antes_viram_de_por(self):
        b = Banco(Path(self.tmp.name) / "robo.db")
        for ts, preco in historico_de_100(time.time()):
            b.anotar_preco(987654, preco, ts=ts)
        b.fechar()
        codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 60,00", "--confirmo", "nao-e-nbcal"])
        self.assertEqual(codigo, 0)
        p = dados["postagens"][0]
        self.assertEqual(p["mensagem"].splitlines()[2], "De R$ 100,00 por R$ 60,00 (-40%)")
        self.assertTrue(registro_confiavel(p, CFG))

    def test_correcao_perto_da_meia_noite_nao_conta_o_dia_apagado(self):  # 63a rodada
        meia_noite = datetime(2026, 11, 23, 0, 0, 0).timestamp()
        agora = meia_noite + 5 * 60  # 23/11 00h05
        b = Banco(Path(self.tmp.name) / "robo.db")
        for ts in (meia_noite - 8 * DIA, meia_noite - 4 * DIA, agora - 10 * 60):  # 15/11, 19/11, 22/11 23h55
            b.anotar_preco(987654, 100.0, ts=ts)
        b.fechar()
        banco, anotacoes = self.M._historico_anotado()
        try:
            hist = anotacoes(987654, agora)
            self.assertEqual(len(hist), 2)  # a das 23h55 vai ser substituida pela anotacao de agora
            self.assertIsNone(preco_de_anotado(60.0, hist, agora, CFG)[0])  # 2 dias: sem "De"
            r = montar_postagem(CURTO1, "60,00", CFG, abrir=abridor(), confirmado=True, anotacoes=anotacoes,
                                agora=agora)
            self.assertTrue(r["ok"])
            self.assertNotIn("preco_de", r)
            self.M._anotar(banco, r, agora)
            self.assertEqual(len(banco.precos_anotados(987654, desde=0)), 3)  # a das 23h55 virou a de agora
            # 40 minutos depois, a das 23h55 ja nao seria substituida: o dia 22 conta
            hist40 = anotacoes(987654, agora + 30 * 60)
            self.assertEqual(len(hist40), 2)  # a das 23h55 foi trocada pela de 00h05 (de hoje, nao conta)
        finally:
            banco.fechar()

    def test_preco_com_espaco_nao_substitui_anotacao_certa(self):  # 64a rodada, ponta a ponta
        self.rodar(["--texto", f"{CURTO1} 1.299,90", "--modo", "anotar"])
        for linha in (f"{CURTO1} R$ 1 299,90, Almofada", f"{CURTO1} R$ 1 . 299,90 Almofada Macia"):  # 64a/65a
            codigo, _, dados = self.rodar(["--texto", linha, "--modo", "anotar"])
            self.assertEqual(codigo, 1, linha)
            self.assertIn("sem espaço", dados["postagens"][0]["motivos"][0])
            self.assertEqual([p for _, p in self.anotados(987654)], [1299.90], linha)
        # separador entre o preco e o nome continua aceito
        item = ler_lote(f"{CURTO1} 29,90 - Almofada Macia")[0][0]
        self.assertEqual((item["preco"], item["nome"], item["erro"]), ("29,90", "Almofada Macia", None))

    def test_id_que_nao_cabe_no_banco_nao_derruba_o_lote(self):  # 64a rodada
        gigante = "https://shopee.com.br/product/55/9223372036854775808"
        mapa = {CURTO1: gigante, CURTO2: TOALHA}
        for modo in ("anotar", "postar"):
            (Path(self.tmp.name) / "postagens.json").unlink(missing_ok=True)
            codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90 Almofada Macia\n{CURTO2} 25,90",
                                           "--modo", modo, "--confirmo", "nao-e-nbcal"], abrir=abridor(mapa))
            self.assertEqual(codigo, 0, modo)
            self.assertEqual(len(dados["postagens"]), 2, modo)  # os dois resultados gravados
            self.assertTrue(dados["postagens"][0].get("ok") or dados["postagens"][0].get("tipo") == "anotacao")
        self.assertEqual(len(self.anotados(555)), 1)  # o segundo anotou; o gigante nao
        b = Banco(Path(self.tmp.name) / "robo.db")
        try:
            self.assertEqual(b.con.execute("SELECT COUNT(*) FROM precos_anotados").fetchone()[0], 1)
        finally:
            b.fechar()

    def test_erro_inesperado_num_produto_vira_erro_da_linha(self):
        import robo.postagem as P
        antes = P.preco_de_anotado
        P.preco_de_anotado = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
        try:
            codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90\n{CURTO2} 25,90", "--modo", "anotar"])
        finally:
            P.preco_de_anotado = antes
        self.assertEqual(codigo, 1)
        self.assertEqual(len(dados["postagens"]), 2)
        self.assertTrue(all("não deu para processar" in p["motivos"][0] for p in dados["postagens"]))

    def test_arquivo_estragado_nao_perde_a_leva_nova(self):  # 88a rodada
        for conteudo in ('{"versao": 2, "postagens": 1}', '{"versao": 2, "postagens": {"a": 1}}', '{"versao": 2}',
                         '[]', '{quebrado', '{"versao": 1, "postagens": [{}]}'):
            (Path(self.tmp.name) / "postagens.json").write_text(conteudo, encoding="utf-8")
            codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90", "--confirmo", "nao-e-nbcal"])
            self.assertEqual((codigo, len(dados["postagens"])), (0, 1), conteudo)
            self.assertTrue(dados["postagens"][0]["ok"], conteudo)
        (Path(self.tmp.name) / "postagens.json").write_text(  # 89a rodada: meio caractere, que o UTF-8 recusa
            '{"versao": 2, "postagens": [{"ok": false, "motivos": ["\\ud800"]}]}', encoding="utf-8")
        codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90", "--confirmo", "nao-e-nbcal"])
        self.assertEqual((codigo, [p["ok"] for p in dados["postagens"]]), (0, [True, False]))

    def test_link_que_nao_abre_nao_anota(self):
        codigo, _, dados = self.rodar(["--texto", f"{CURTO1} 39,90", "--modo", "anotar"], abrir=abridor({}))
        self.assertEqual(codigo, 1)
        self.assertFalse(dados["postagens"][0].get("tipo"))
        self.assertEqual(self.anotados(987654), [])

    def test_shopee_parada_pausa_a_conferencia(self):
        chamadas = []

        def abrir(url, timeout):
            chamadas.append(url)
            raise OSError("sem rede")
        texto = "\n".join(f"https://s.shopee.com.br/L{n} 10,00" for n in range(6))
        codigo, _, dados = self.rodar(["--texto", texto, "--confirmo", "nao-e-nbcal"], abrir=abrir)
        self.assertEqual(codigo, 1)
        self.assertEqual(len(dados["postagens"]), 6)
        pausados = [p for p in dados["postagens"] if any("pausada" in m for m in p["motivos"])]
        self.assertEqual(len(pausados), 3)
        self.assertEqual(len({u for u in chamadas}), 3)

    def test_argumentos_errados(self):
        for argv in ([], ["--texto"], ["--texto", ""], ["--texto", "x", "--modo", "apagar"],
                     ["--texto", "x", "--outro", "y"], ["--texto", "a" * 7000]):
            codigo, _, dados = self.rodar(argv)
            self.assertEqual((codigo, dados), (1, None), argv[:2])
        codigo, saida, dados = self.rodar(["--texto", "nenhum link aqui"])
        self.assertEqual((codigo, dados), (1, None))
        self.assertIn("NAO ACHEI", saida)

    def test_texto_com_quebra_de_linha_chega_inteiro_no_processo(self):
        # o painel passa o texto como UM argumento: no Windows a quebra de linha tem de sobreviver
        texto = f"{CURTO1} 39,90 Almofada \"Macia\"\n{CURTO2} R$ 25,90"
        r = subprocess.run([sys.executable, "-c", "import sys; sys.stdout.write(repr(sys.argv[1]))", texto],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout, repr(texto))


class TestTelaLote(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import robo.painel as P
        cls.P = P
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saida_antes, P.SAIDA = P.SAIDA, Path(cls.tmp.name)
        cls.conta_antes, P.ler_conta = P.ler_conta, lambda *a: "10000000001"  # a conta FICTICIA dos testes, nunca a real
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), P._Handler)
        cls.porta = cls.srv.server_address[1]
        cls.porta_antes, P.PORTA = P.PORTA, cls.porta
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.P.SAIDA, cls.P.PORTA, cls.P.ler_conta = cls.saida_antes, cls.porta_antes, cls.conta_antes
        cls.tmp.cleanup()

    def setUp(self):
        self.chamadas = []
        self.executar_antes = self.P._executar
        self.P._executar = lambda nome, args=None: self.chamadas.append((nome, args))
        self.P._estado.update(rodando=None, aviso_postagem="")

    def tearDown(self):
        self.P._executar = self.executar_antes
        self.P._estado.update(rodando=None, aviso_postagem="")
        (Path(self.tmp.name) / "postagens.json").unlink(missing_ok=True)

    def post(self, campos: dict, origem=True):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        h = {"Content-Type": "application/x-www-form-urlencoded"}
        if origem:
            h["Origin"] = f"http://127.0.0.1:{self.porta}"
        c.request("POST", "/lote", body=urlencode(campos).encode(), headers=h)
        r = c.getresponse()
        r.read()
        time.sleep(0.4)
        self.P._estado["rodando"] = None
        return r.status, r.getheader("Location")

    def test_formulario_vira_comando_sem_shell(self):
        texto = f"{CURTO1} 39,90\r\n{CURTO2} 25,90 Toalha"
        status, destino = self.post({"lote": texto, "tag": "bebe", "modo": "postar", "confirmo": "nao-e-nbcal"})
        self.assertEqual((status, destino), (303, "/?aba=postagem"))
        self.assertEqual(self.chamadas, [("postagem", ["lote", "--texto", f"{CURTO1} 39,90\n{CURTO2} 25,90 Toalha",
                                                       "--tag", "bebe", "--modo", "postar",
                                                       "--confirmo", "nao-e-nbcal"])])
        self.chamadas.clear()
        self.post({"lote": texto, "modo": "anotar", "confirmo": "on"})
        self.assertEqual(self.chamadas[0][1][-2:], ["--modo", "anotar"])

    def test_sem_link_modo_estranho_ou_texto_grande_so_avisa(self):
        self.post({"lote": "nada", "modo": "postar"})
        self.assertIn("Não achei nenhum link", self.P._estado["aviso_postagem"])
        self.post({"lote": f"{CURTO1} 10", "modo": "apagar"})
        self.assertIn("Escolha", self.P._estado["aviso_postagem"])
        self.post({"lote": f"{CURTO1} 10 " + "a" * 7000, "modo": "postar"})
        self.assertIn("grande demais", self.P._estado["aviso_postagem"])
        self.assertEqual(self.chamadas, [])

    def test_post_de_outro_site_e_recusado(self):
        status, _ = self.post({"lote": f"{CURTO1} 10", "modo": "postar"}, origem=False)
        self.assertEqual(status, 403)
        self.assertEqual(self.chamadas, [])

    def _gravar(self, postagens):
        (Path(self.tmp.name) / "postagens.json").write_text(
            json.dumps({"versao": 2, "postagens": postagens}), encoding="utf-8")

    def _pronta(self, link, preco, hist, quando, mapa=None, nome=""):
        r = montar_postagem(link, preco, CFG, abrir=abridor(mapa), confirmado=True, anotacoes=lambda item, agora: hist,
                            nome_digitado=nome)
        self.assertTrue(r["ok"], r["motivos"])
        r["quando"], r["ordem"] = quando, time.time_ns()
        assinar(r)
        return r

    def secao(self):
        return self.P._pagina("demo").split('id="postagem"')[1].split('id="conferir"')[0]

    def lista_do_dia(self) -> str | None:
        """O texto que o botao 'Copiar as N mensagens de hoje' recebe do robo (79a: pedido na hora)."""
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", "/mensagens-de-hoje")
        r = c.getresponse()
        texto = r.read().decode("utf-8")
        return texto if r.status == 200 else None

    def test_mudar_a_data_ou_a_ordem_no_arquivo_nao_engana_a_lista(self):  # 62a rodada
        hoje = datetime.now().isoformat(timespec="seconds")
        primeira = self._pronta(CURTO1, "39,90", [], hoje)
        segunda = self._pronta(CURTO2, "25,90", [], hoje)
        antiga = self._pronta(CURTO2, "24,90", [], "2020-01-01T10:00:00")
        self._gravar([segunda, primeira, {**antiga, "quando": hoje}])
        secao = self.secao()
        self.assertIn("Copiar as 2 mensagens de hoje", secao)  # a antiga com data trocada nao conta
        self.assertIn("Registro não confere", secao)
        lista = self.lista_do_dia()
        self.assertLess(lista.index("R$ 39,90"), lista.index("R$ 25,90"))
        self.assertNotIn("R$ 24,90", lista)
        self._gravar([primeira, segunda])  # reordenar o arquivo nao muda a ordem copiada
        lista = self.lista_do_dia()
        self.assertLess(lista.index("R$ 39,90"), lista.index("R$ 25,90"))
        self._gravar([{**primeira, "ordem": segunda["ordem"] + 1}, segunda])  # trocar a ordem quebra a assinatura
        self.assertNotIn("mensagens de hoje", self.secao())
        self.assertNotIn("R$ 39,90", self.lista_do_dia())
        sem_lista = {k: v for k, v in primeira.items() if k != "assinados"}
        self.assertFalse(registro_confiavel(sem_lista, CFG))

    def test_registro_antigo_sem_data_assinada_vale_mas_fica_fora_da_lista(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        antigos = []
        for link, preco in ((CURTO1, "39,90"), (CURTO2, "25,90")):
            r = montar_postagem(link, preco, CFG, abrir=abridor(), confirmado=True)
            r["quando"] = hoje
            r["assinatura"] = assinatura(r)  # como a versao de 26/10 assinava
            antigos.append(r)
        self._gravar(antigos)
        secao = self.secao()
        self.assertEqual(secao.count("Copiar mensagem</button>"), 2)
        self.assertNotIn("mensagens de hoje", secao)

    def test_lista_do_dia_e_de_por_na_tela(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        com_de = self._pronta(CURTO1, "60,00", historico_de_100(time.time()), hoje)
        sem_de = self._pronta(CURTO2, "25,90", [], hoje)
        de_ontem = "https://s.shopee.com.br/Ontem1"  # outro produto: so a DATA o tira da lista (nao a troca da 88a)
        ontem = self._pronta(de_ontem, "24,90", [], "2020-01-01T10:00:00", {de_ontem: TOALHA.replace(".555", ".556")})
        anotado = {"tipo": "anotacao", "ok": False, "nome": "<b>Toalha</b>", "preco": 25.9, "motivos": [],
                   "historico": "<script>x</script>", "quando": hoje, "link": CURTO2}
        self._gravar([sem_de, com_de, ontem, anotado])
        secao = self.secao()
        self.assertIn("De R$ 100,00 por R$ 60,00 (-40%)", secao)
        self.assertIn("Copiar as 2 mensagens de hoje", secao)
        lista = self.lista_do_dia()
        self.assertLess(lista.index("R$ 60,00"), lista.index("R$ 25,90"))  # na ordem em que foram montadas
        self.assertNotIn("R$ 24,90", lista)  # a de outro dia fica fora da lista do dia
        self.assertNotIn("#publi", secao)  # 79a: o texto copiavel (que comeca com #publi) nao fica na pagina
        self.assertIn("#publi", lista)
        self.assertIn("preço anotado", secao)
        self.assertNotIn("<b>Toalha", secao)
        self.assertNotIn("<script>x", secao)

    def pedir(self, p, tipo="link"):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", f"/mensagem?a={p['assinatura']}&tipo={tipo}")
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_preco_corrigido_troca_a_mensagem_antiga(self):  # 88a rodada: a errada continuava na copia do dia
        hoje = datetime.now().isoformat(timespec="seconds")
        errada = self._pronta(CURTO1, "34,98", [], hoje)
        outra = self._pronta(CURTO2, "25,90", [], hoje)
        certa = self._pronta(CURTO1, "49,99", [], hoje)
        for ordem_no_arquivo in ([certa, outra, errada], [errada, certa, outra]):  # reordenar nao muda nada
            self._gravar(ordem_no_arquivo)
            secao = self.secao()
            self.assertIn("Copiar as 2 mensagens de hoje", secao)
            self.assertEqual(secao.count("Copiar mensagem</button>"), 2)
            self.assertIn("Trocada pela mensagem de", secao)
            self.assertIn("Se já postou esta, corrija o preço", secao)
            self.assertNotIn(errada["assinatura"], secao)
            lista = self.lista_do_dia()
            self.assertEqual(lista.count("#publi"), 2)
            self.assertIn("R$ 49,99", lista)
            self.assertNotIn("R$ 34,98", lista)
            for tipo in ("link", "feed"):  # uma aba antiga tambem nao copia mais a errada
                self.assertEqual(self.pedir(errada, tipo)[0], 409)
                self.assertEqual(self.pedir(certa, tipo)[0], 200)

    def test_so_o_preco_errado_de_hoje_nao_deixa_lista(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        errada, certa = self._pronta(CURTO1, "34,98", [], hoje), self._pronta(CURTO1, "49,99", [], hoje)
        self._gravar([certa, errada])
        self.assertNotIn("mensagens de hoje", self.secao())  # sobrou uma: so o botao do cartao
        self.assertEqual(self.lista_do_dia(), certa["mensagem"])

    def test_outro_link_do_mesmo_produto(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        curto4 = "https://s.shopee.com.br/Canal2"
        mapa = {CURTO1: ALMOFADA, curto4: ALMOFADA}
        um, dois = self._pronta(CURTO1, "39,90", [], hoje, mapa), self._pronta(curto4, "39,90", [], hoje, mapa)
        self.assertEqual(um["item"], dois["item"])
        self._gravar([dois, um])  # mesmo preco, um link para cada canal: as duas valem
        self.assertEqual(self.lista_do_dia().count("#publi"), 2)
        tres = self._pronta(curto4, "44,90", [], hoje, mapa)  # preco novo: as duas antigas saem, com qualquer link
        self._gravar([tres, dois, um])
        self.assertEqual(self.lista_do_dia(), tres["mensagem"])
        nome_certo = self._pronta(curto4, "39,90", [], hoje, mapa, "Almofada de Amamentação")  # corrigiu so o nome
        self.assertNotEqual(nome_certo["nome"], um["nome"])
        self._gravar([nome_certo, um])
        self.assertEqual(self.lista_do_dia(), nome_certo["mensagem"])
        self.assertNotIn("corrija o preço", self.secao())
        com_de = self._pronta(curto4, "60,00", historico_de_100(time.time()), hoje, mapa)
        sem_de = self._pronta(CURTO1, "60,00", [], hoje, mapa)  # o "De" nao se comprova mais: a antiga sai
        self.assertIn("De R$ 100,00", com_de["mensagem"])
        self._gravar([sem_de, com_de])
        self.assertEqual(self.lista_do_dia(), sem_de["mensagem"])

    def test_refeita_com_o_mesmo_link_e_preco_vale_a_mais_nova(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        velha, nova = self._pronta(CURTO1, "39,90", [], hoje), self._pronta(CURTO1, "39,90", [], hoje)
        self._gravar([nova, velha])
        secao = self.secao()
        self.assertEqual(secao.count("Copiar mensagem</button>"), 1)
        self.assertIn("Trocada pela mensagem de", secao)
        self.assertNotIn("corrija o preço", secao)  # o preco e o mesmo: nada para corrigir no que ja foi postado
        self.assertEqual(self.pedir(velha)[0], 409)
        self.assertEqual(self.pedir(nova)[0], 200)

    def test_so_mensagem_que_confere_troca_outra(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        boa, nova = self._pronta(CURTO1, "39,90", [], hoje), self._pronta(CURTO1, "49,90", [], hoje)
        de_outra_conta = assinar({**nova, "afiliado": "an_99999999999"})
        so_anotou = {"tipo": "anotacao", "ok": False, "nome": "Almofada", "preco": 49.9, "motivos": [], "item": boa["item"],
                     "quando": hoje, "ordem": time.time_ns(), "link": CURTO1}
        falhou = {"ok": False, "motivos": ["Link: sem resposta"], "link": CURTO1, "item": boa["item"], "preco": 49.9,
                  "quando": hoje, "ordem": time.time_ns()}
        for mais_nova in ({**nova, "preco": 59.9}, de_outra_conta, so_anotou, falhou):
            self._gravar([mais_nova, boa])
            self.assertEqual(self.pedir(boa)[0], 200)
            self.assertIn("R$ 39,90", self.lista_do_dia())
            self.assertNotIn("Trocada pela", self.secao())

    def test_mensagem_de_outro_dia_com_outro_preco_tambem_sai(self):
        hoje = datetime.now().isoformat(timespec="seconds")
        antiga = self._pronta(CURTO1, "34,98", [], "2020-01-01T10:00:00")
        sem_data = montar_postagem(CURTO1, "33,90", CFG, abrir=abridor(), confirmado=True)
        sem_data["quando"] = "2019-12-01T10:00:00"
        sem_data["assinatura"] = assinatura(sem_data)  # como a versao de 26/10 assinava (sem a ordem)
        nova = self._pronta(CURTO1, "49,99", [], hoje)
        self._gravar([nova, antiga, sem_data])
        secao = self.secao()
        self.assertEqual(secao.count("Copiar mensagem</button>"), 1)
        self.assertEqual(secao.count("Trocada pela mensagem de"), 2)
        self.assertNotIn("corrija o preço", secao)  # o post de outro dia tinha o preco daquele dia
        self.assertEqual([self.pedir(p)[0] for p in (nova, antiga, sem_data)], [200, 409, 409])
        self._gravar([antiga, sem_data])  # sem a nova, vale a mais nova das que sobraram
        self.assertEqual([self.pedir(p)[0] for p in (antiga, sem_data)], [200, 409])

    def test_trocadas_sem_ordem_assinada_empate_e_sem_id(self):
        def msg(link, texto, item=7, **mais):
            return {"item": item, "link": link, "mensagem_feed": texto, **mais}
        trocadas = self.P._trocadas
        um, dois = msg("a", "R$ 20"), msg("b", "R$ 10")  # as duas de antes da 62a rodada: vale a 1a do arquivo
        self.assertEqual(trocadas([um, dois]), {id(dois): um})
        self.assertEqual(trocadas([dois, um]), {id(um): dois})
        solta = msg("b", "R$ 10", ordem=999)  # ordem fora da assinatura nao conta
        self.assertEqual(trocadas([um, solta]), {id(solta): um})
        x, y = (msg(link, texto, ordem=5, assinados=["ordem"]) for link, texto in (("a", "R$ 20"), ("b", "R$ 10")))
        self.assertEqual(trocadas([x, y]), {id(y): x})  # empate: a posicao no arquivo
        a1, a2, b = msg("a", "R$ 20", None), msg("a", "R$ 10", None), msg("b", "R$ 10", None)
        self.assertEqual(trocadas([a1, a2, b]), {id(a2): a1})  # sem ID, cada link e um produto
        g1, g2 = msg("a", "R$ 20", 2 ** 70), msg("b", "R$ 10", 2 ** 70)  # ID que nao cabe no banco
        self.assertEqual(trocadas([g1, g2]), {id(g2): g1})
        self.assertEqual(trocadas([]), {})

    def test_arquivo_estragado_nao_derruba_a_tela(self):
        boa = self._pronta(CURTO1, "39,90", [], datetime.now().isoformat(timespec="seconds"))
        for postagens in (1, "x", {"a": 1}, None, True, 1.5):
            self._gravar(postagens)
            self.assertIn('id="form-importar"', self.secao(), repr(postagens))
            self.assertIsNone(self.lista_do_dia(), repr(postagens))
        self._gravar([{"ok": False, "motivos": 1}, {"ok": False, "motivos": {"a": 1}}, {"ok": False}, 7, None,
                      {**boa, "avisos": 5}])
        secao = self.secao()
        self.assertEqual(secao.count("não montou"), 3)
        self.assertEqual(secao.count("Copiar mensagem</button>"), 1)
        self.assertEqual(self.lista_do_dia(), boa["mensagem"])
        self._gravar([{"ok": False, "motivos": ["\ud800"]}, boa])  # 89a rodada: meio caractere, que o UTF-8 recusa
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", "/")
        r = c.getresponse()
        pagina = r.read().decode("utf-8")
        self.assertEqual((r.status, pagina.count("Copiar mensagem</button>")), (200, 1))

    def test_propriedade_vale_so_o_texto_mais_novo_de_cada_produto(self):
        import random
        sorteio = random.Random(88)
        for _ in range(400):
            todas = [{"item": sorteio.choice([1, 2, 3]), "link": sorteio.choice("abc"),
                      "mensagem_feed": sorteio.choice(["Kit por R$ 10", "Kit por R$ 20", "Outro nome por R$ 10"]),
                      "ordem": n, "assinados": ["quando", "ordem"]} for n in range(sorteio.randint(0, 9))]
            misturadas = sorteio.sample(todas, len(todas))
            trocadas = self.P._trocadas(misturadas)
            valem = [p for p in misturadas if id(p) not in trocadas]
            self.assertEqual(sorted(p["ordem"] for p in valem),  # a posicao no arquivo nao muda nada
                             sorted(p["ordem"] for p in todas if id(p) not in self.P._trocadas(todas)))
            for item in {p["item"] for p in todas}:
                do_item = [p for p in todas if p["item"] == item]
                nova = max(do_item, key=lambda p: p["ordem"])
                ficaram = [p for p in valem if p["item"] == item]
                self.assertIn(nova, ficaram)
                self.assertEqual({p["mensagem_feed"] for p in ficaram}, {nova["mensagem_feed"]})
                for p in ficaram:  # nenhuma que vale tem outra mais nova com o mesmo link (nem uma que ja saiu)
                    self.assertFalse([q for q in do_item if q["link"] == p["link"] and q["ordem"] > p["ordem"]])
                for p in do_item:
                    if id(p) in trocadas:
                        self.assertIs(trocadas[id(p)], nova)

    def test_uma_so_de_hoje_nao_mostra_o_botao_da_lista(self):
        self._gravar([self._pronta(CURTO1, "39,90", [], datetime.now().isoformat(timespec="seconds"))])
        self.assertNotIn("mensagens de hoje", self.secao())

    def test_anotacao_com_ok_forjado_nao_vira_mensagem(self):
        self._gravar([{"tipo": "anotacao", "ok": True, "nome": "X", "mensagem": "falsa", "link": CURTO1,
                       "preco": 10.0, "quando": datetime.now().isoformat(timespec="seconds")}])
        secao = self.secao()
        self.assertNotIn("Copiar mensagem</button>", secao)
        self.assertIn("Registro não confere", secao)


if __name__ == "__main__":
    unittest.main()
