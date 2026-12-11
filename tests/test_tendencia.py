"""Termometro de tendencia (11/12/2026): foto diaria das vendas, comparacao com 1/7/30 dias e rotulo.
Sem internet; banco em pasta temporaria; IDs e numeros ficticios."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import robo.__main__ as M  # noqa: E402
from robo import tendencia as T  # noqa: E402
from robo.banco import Banco  # noqa: E402

DIA = 86400
BASE = 1796990000.0  # um instante fixo; os dias saem dele (hora local)


def foto(dias_atras: int, mes=None, total=None, aval=None, nota=None, hoje=date(2026, 12, 11)) -> T.Foto:
    return T.Foto(hoje - timedelta(days=dias_atras), mes, total, aval, nota)


class TestLeitura(unittest.TestCase):
    def test_quantidade_em_faixa_vira_o_piso(self):
        for texto, esperado in [("8mil+", 8000), ("8 mil+", 8000), ("8 Mil+", 8000), ("1,2mil", 1200),
                                ("1.2mil+", 1200), ("10mil", 10000), ("1mi+", 1_000_000), ("1,5mi", 1_500_000),
                                ("2 milhões", 2_000_000), ("8k", 8000), ("998", 998), ("998+", 998),
                                ("12.345", 12345), ("1.234.567", 1_234_567), ("0", 0), ("8 mil +", 8000),
                                ("8 mil+", 8000), ("1,5 Mi+", 1_500_000)]:
            self.assertEqual(T.ler_quantidade(texto), esperado, texto)

    def test_quantidade_estranha_nunca_vira_numero(self):
        for texto in ["", " ", "abc", "mil", "-5", "+5", "1.2", "1,2", "12.34", "1.2345", "8mil++", "8 mil e 500",
                      "٨mil", "8mi l", "8 1mil", "1 2", "1. 234", "8,555mil", "99999mil", "2000mi", "1e3", "0x10",
                      "8kk", None, 8000, "8" * 31,
                      # 86a rodada (Codex): Unicode que o NFKD transformaria em ASCII nunca vira numero
                      "８mil+", "１０mil", "²mil", "8mil²", "⁸mil", "8ｍｉｌ", "8 miĺ", "½mil"]:
            self.assertIsNone(T.ler_quantidade(texto), repr(texto))

    def test_nota(self):
        for texto, esperado in [("4,9", 4.9), ("4.9", 4.9), ("5", 5.0), ("0", 0.0), ("4,85", 4.85)]:
            self.assertEqual(T.ler_nota(texto), esperado, texto)
        for texto in ["5,1", "6", "-1", "4,", "4,999", "abc", "", None, "４,９", "4,⁹", "⁴"]:
            self.assertIsNone(T.ler_nota(texto), repr(texto))

    def test_linha_completa(self):
        d = T.ler_linha("item=55501 mes=6mil+ total=80mil+ nota=4,9 avaliacoes=1,2mil")
        self.assertEqual(d, {"item": 55501, "erro": None, "vendas_mes": 6000, "vendas_total": 80000,
                             "avaliacoes": 1200, "nota": 4.9})
        d = T.ler_linha("  ITEM=55501   total=10mil+ ")  # chave em maiuscula, so uma medida
        self.assertEqual((d["erro"], d["item"], d["vendas_total"], d["vendas_mes"]), (None, 55501, 10000, None))
        # 86a rodada (Codex): valor com espaco entre numero e unidade, como o painel mostra
        d = T.ler_linha("item=55501 mes=8 mil+ total=10 mil+ avaliacoes=1,2 mil nota=4,9")
        self.assertEqual((d["erro"], d["vendas_mes"], d["vendas_total"], d["avaliacoes"], d["nota"]),
                         (None, 8000, 10000, 1200, 4.9))

    def test_linha_com_problema_nao_anota_nada(self):
        casos = {"mes=6mil+ total=80mil+": "item=", "item=0 mes=1": "item=", "item=0123 mes=1": "item=",
                 "item=" + "9" * 21 + " mes=1": "item=", "item=abc mes=1": "item=", "item=55501": "falta",
                 "item=55501 mes=abc": "mes=", "item=55501 total=1.2": "total=", "item=55501 avaliacoes=-3": "avaliacoes=",
                 "item=55501 mes=1 nota=6": "nota=", "item=55501 mes=1 mes=2": "duas vezes",
                 "item=55501 preco=10": "não entendi", "item=55501 mes=": "não entendi", "55501 8mil+": "não entendi",
                 "item=55501 mes=8 1mil": "mes=", "item=55501 mes=6mil+ ruído": "mes=", "ｍｅｓ=1 item=55501": "não entendi",
                 "item=55501 =8mil": "item=", "item=55501 mes==8mil": "mes=", "item=５５５０１ mes=1": "item=",
                 # 87a rodada (sugestao do Codex): repetida com outra caixa, lixo entre campos, "=" depois do valor
                 "item=55501 mes=1 MES=2": "duas vezes", "item=55501 lixo total=10mil+": "item=",
                 "item=55501 mes=8mil+= total=10mil+": "mes="}
        for linha, trecho in casos.items():
            d = T.ler_linha(linha)
            self.assertIn(trecho, d["erro"] or "", linha)
            self.assertNotIn("item", d, linha)


class TestCalculo(unittest.TestCase):
    def test_parte_do_mes(self):
        self.assertEqual(T.parte_do_mes(foto(0, 8000, 10000)), 0.8)
        self.assertEqual(T.parte_do_mes(foto(0, 10000, 10000)), 1.0)
        self.assertEqual(T.parte_do_mes(foto(0, 20000, 10000)), 1.0)  # faixas diferentes: nunca passa de 100%
        for f in (foto(0, None, 10000), foto(0, 8000, None), foto(0, 8000, 0)):
            self.assertIsNone(T.parte_do_mes(f))

    def test_foto_de_antes_so_dentro_do_periodo(self):
        fotos = [foto(20), foto(13), foto(9), foto(6), foto(0)]
        self.assertEqual(T.foto_de_antes(fotos, 7).dia, foto(9).dia)  # a mais recente entre 7 e 14 dias
        self.assertIsNone(T.foto_de_antes(fotos, 1))                   # 6 dias > 2x1: nao serve para "1 dia"
        self.assertIsNone(T.foto_de_antes([foto(3), foto(0)], 1))      # nada entre 1 e 2 dias
        self.assertIsNone(T.foto_de_antes([foto(40), foto(0)], 7))     # velha demais para 7 dias
        self.assertEqual(T.foto_de_antes([foto(40), foto(0)], 30).dia, foto(40).dia)
        self.assertIsNone(T.foto_de_antes([foto(0)], 7))
        self.assertIsNone(T.foto_de_antes([], 7))

    def test_foto_de_antes_1_dia(self):
        self.assertEqual(T.foto_de_antes([foto(2), foto(1), foto(0)], 1).dia, foto(1).dia)

    def test_variacao(self):
        self.assertEqual(T.variacao(5000, 7000), 0.4)
        self.assertEqual(T.variacao(5000, 4000), -0.2)
        for a, b in ((0, 7000), (None, 7000), (5000, None)):
            self.assertIsNone(T.variacao(a, b))

    def test_rotulos(self):
        self.assertEqual(T.rotulo([foto(8, 5000), foto(0, 6000)]), T.EM_ALTA)        # +20%
        self.assertEqual(T.rotulo([foto(8, 5000), foto(0, 5900)]), T.ESTAVEL)        # +18%
        self.assertEqual(T.rotulo([foto(8, 5000), foto(0, 4000)]), T.CAINDO)         # -20%
        self.assertEqual(T.rotulo([foto(8, 5000), foto(0, 4100)]), T.ESTAVEL)        # -18%
        # sem foto de 7 dias: so a parte do ultimo mes pode dizer "em alta", e o rotulo avisa
        self.assertEqual(T.rotulo([foto(0, 4000, 10000)]), T.EM_ALTA_PARTE)
        self.assertEqual(T.rotulo([foto(0, 3900, 10000)]), T.SEM_HISTORICO)
        self.assertEqual(T.rotulo([foto(0, None, None, 500)]), T.SEM_HISTORICO)
        self.assertEqual(T.rotulo([foto(2, 1000, 10000), foto(0, 9000, 10000)]), T.EM_ALTA_PARTE)  # 2 dias != 7
        self.assertEqual(T.rotulo([]), T.SEM_HISTORICO)
        # foto de 7 dias sem vendas do mes: cai para a parte do mes
        self.assertEqual(T.rotulo([foto(8, None, 9000), foto(0, 5000, 10000)]), T.EM_ALTA_PARTE)

    def test_resumo_compara_1_7_e_30_dias(self):
        fotos = [foto(31, 2000, 20000, 900), foto(8, 5000, 24000, 1000), foto(1, 6500, 25000, 1330),
                 foto(0, 7000, 26000, 1400)]
        r = T.resumo(fotos)
        self.assertEqual(set(r["comparacoes"]), {1, 7, 30})
        self.assertEqual(r["comparacoes"][7]["vendas_mes"], (5000, 7000, 0.4))
        self.assertEqual(r["comparacoes"][7]["avaliacoes_por_dia"], 50.0)
        self.assertEqual(r["comparacoes"][1]["avaliacoes_por_dia"], 70.0)
        self.assertEqual(r["comparacoes"][30]["vendas_total"], (20000, 26000))
        self.assertEqual(r["rotulo"], T.EM_ALTA)
        sem_aval = T.resumo([foto(8, 5000), foto(0, 6000, None, 100)])
        self.assertIsNone(sem_aval["comparacoes"][7]["avaliacoes_por_dia"])


class TestBancoERelatorio(unittest.TestCase):
    def setUp(self):
        self.banco = Banco(":memory:")

    def tearDown(self):
        self.banco.fechar()

    def test_uma_foto_por_dia_vale_a_mais_nova(self):
        self.banco.anotar_vendas(55501, "2026-12-10", BASE, 5000, 20000, None, 4.8)
        self.banco.anotar_vendas(55501, "2026-12-11", BASE + DIA, 6000, 21000, 900, 4.8)
        self.banco.anotar_vendas(55501, "2026-12-11", BASE + DIA + 60, 7000, 21000, 950, 4.9)  # corrige
        self.assertEqual(self.banco.vendas_anotadas(55501),
                         [("2026-12-10", 5000, 20000, None, 4.8), ("2026-12-11", 7000, 21000, 950, 4.9)])
        self.assertEqual(self.banco.itens_com_vendas(), [55501])
        self.assertEqual(self.banco.vendas_anotadas(99999), [])

    def test_limpeza_de_antigos_leva_as_fotos_velhas(self):
        self.banco.anotar_vendas(55501, "2026-08-01", BASE - 130 * DIA, 1000, 5000, None, None)
        self.banco.anotar_vendas(55501, "2026-12-11", BASE, 2000, 9000, None, None)
        self.banco.limpar_antigos(BASE - 120 * DIA)
        self.assertEqual([d for d, *_ in self.banco.vendas_anotadas(55501)], ["2026-12-11"])

    def test_relatorio_do_mais_em_alta_ao_que_cai(self):
        for item, linhas in {55501: [("2026-12-03", 5000, 20000), ("2026-12-11", 4000, 21000)],    # caindo
                             55502: [("2026-12-03", 5000, 20000), ("2026-12-11", 7000, 22000)],    # em alta
                             55503: [("2026-12-11", 8000, 10000)],                                 # so a parte
                             55504: [("2026-12-03", 5000, 20000), ("2026-12-11", 5200, 21000)]}.items():  # estavel
            for dia, mes, total in linhas:
                self.banco.anotar_vendas(item, dia, BASE, mes, total, None, None)
        txt = T.relatorio(self.banco, hoje=date(2026, 12, 11))
        ordem = [txt.index(f"\n{i} · ") for i in (55502, 55503, 55504, 55501)]
        self.assertEqual(ordem, sorted(ordem))
        self.assertIn("55502 · EM ALTA\n", txt)
        self.assertIn("vs 03/12 (8 dias): mês 5.000 → 7.000 (+40%), total 20.000 → 22.000", txt)
        self.assertIn("55501 · CAINDO", txt)
        self.assertIn("(80% no último mês)", txt)
        so = T.relatorio(self.banco, [55503, 77777], hoje=date(2026, 12, 11))
        self.assertIn("55503 · EM ALTA (SÓ PELA PARTE DO MÊS)", so)
        self.assertIn("sem foto anotada: 77777", so)
        self.assertNotIn("55502", so)
        self.assertIn("nenhuma foto anotada", T.relatorio(Banco(":memory:"), hoje=date(2026, 12, 11)))

    def test_relatorio_avisa_foto_velha(self):
        self.banco.anotar_vendas(55501, "2026-12-01", BASE, 8000, 10000, None, None)
        self.assertIn("foto de 01/12 (há 10 dias)", T.relatorio(self.banco, hoje=date(2026, 12, 11)))

    def test_relatorio_mostra_a_data_e_os_dias_reais_e_o_total(self):
        """86a rodada (Codex): a foto de 12 dias usada como "7 dias" aparece com a data e os 12 dias; a de 40 dias,
        como 40; e a evolucao do TOTAL aparece mesmo quando so o total foi anotado."""
        for dia, total, aval in (("2026-11-01", 15000, 600), ("2026-11-29", 20000, 1000), ("2026-12-11", 24000, 1600)):
            self.banco.anotar_vendas(55501, dia, BASE, None, total, aval, None)
        self.banco.anotar_vendas(55502, "2026-12-10", BASE, 5000, None, None, None)
        self.banco.anotar_vendas(55502, "2026-12-11", BASE, None, None, 300, None)
        txt = T.relatorio(self.banco, hoje=date(2026, 12, 11))
        self.assertIn("vs 29/11 (12 dias): total 20.000 → 24.000, +50 avaliações/dia", txt)
        self.assertIn("vs 01/11 (40 dias): total 15.000 → 24.000, +25 avaliações/dia", txt)
        self.assertNotIn("? → ?", txt)
        self.assertIn("vs 10/12 (1 dia): mês 5.000 → ?", txt)


class TestComando(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.antes = M.PASTA_DADOS
        M.PASTA_DADOS = Path(self.tmp.name)

    def tearDown(self):
        M.PASTA_DADOS = self.antes
        self.tmp.cleanup()

    def rodar(self, argv, agora=BASE):
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = M.cmd_tendencia(argv, agora=agora)
        return codigo, saida.getvalue()

    def test_anota_e_relata_sem_abrir_link(self):
        codigo, txt = self.rodar(["--texto", "item=55501 mes=5mil+ total=20mil+ avaliacoes=1mil\n\nitem=55502 mes=8mil+ "
                                             "total=10mil+"], agora=BASE - 8 * DIA)
        self.assertEqual(codigo, 0)
        self.assertIn("Pronto: 2 de 2", txt)
        codigo, txt = self.rodar(["--texto", "item=55501 mes=7mil+ total=24mil+ avaliacoes=1,4mil\nitem=x mes=1"])
        self.assertEqual(codigo, 0)
        self.assertIn("[2] X  item=", txt)
        self.assertIn("Pronto: 1 de 2", txt)
        codigo, txt = self.rodar([])
        self.assertEqual(codigo, 0)
        self.assertIn("55501 · EM ALTA\n", txt)
        self.assertIn("+50 avaliações/dia", txt)
        codigo, txt = self.rodar(["--itens", "55502"])
        self.assertEqual(codigo, 0)
        self.assertIn("55502 · EM ALTA (SÓ PELA PARTE DO MÊS)", txt)
        self.assertNotIn("55501", txt)

    def test_nada_anotado_sai_com_1(self):
        codigo, txt = self.rodar(["--texto", "item=abc mes=1\nitem=55501"])
        self.assertEqual(codigo, 1)
        self.assertIn("Pronto: 0 de 2", txt)
        b = Banco(M.PASTA_DADOS / "robo.db")
        self.assertEqual(b.itens_com_vendas(), [])
        b.fechar()

    def test_uso_errado(self):
        for argv in (["--texto", "item=55501 mes=1", "--itens", "55501"], ["--itens", "abc"], ["--itens", ""],
                     ["--itens", "0"], ["--itens", ",".join(["55501"] * (T.MAX_LINHAS + 1))], ["--texto", "   "],
                     ["--itens", "9223372036854775808"], ["--itens", "55501,99999999999999999999"],  # 86a rodada
                     ["--itens", "５５５０１"],
                     ["--texto", "x" * (T.TAM_TEXTO + 1)], ["--outra", "1"], ["--texto"]):
            codigo, txt = self.rodar(argv)
            self.assertEqual(codigo, 1, argv)
            self.assertIn("Uso:", txt, argv)
        codigo, txt = self.rodar(["--texto", "\n".join(["item=55501 mes=1"] * (T.MAX_LINHAS + 1))])
        self.assertEqual(codigo, 1)
        self.assertIn("mais de", txt)


if __name__ == "__main__":
    unittest.main()
