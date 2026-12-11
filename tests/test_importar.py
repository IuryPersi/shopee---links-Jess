"""Importar o arquivo da Shopee (Oferta de produto -> Obter link .csv), conta de afiliado e a tela do
dia a dia sem a API. Arquivos e respostas FALSOS (links ficticios), sem internet."""
from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from robo.config import ler_conta, ler_nicho  # noqa: E402
import robo.postagem as POSTAGEM  # noqa: E402
from robo.importar import (AMBIGUA, MAX_PRODUTOS, TAM_CSV, comissao_do_arquivo, importar,  # noqa: E402
                           nota_do_arquivo, preco_do_arquivo, texto_da_leva, vendas_do_arquivo)
from robo.postagem import MAX_LOTE, ler_lote, montar_postagem  # noqa: E402

_PASTA_CHAVE = tempfile.TemporaryDirectory()
POSTAGEM.PASTA_CHAVE = _PASTA_CHAVE.name

CFG = ler_nicho()
MARCA = "?utm_medium=affiliates&utm_source=an_10000000001"
CAB_EN = "Item Id,Item Name,Price,Sales,Shop Name,Commission Rate,Commission,Product Link,Offer Link"


def linha_en(n, nome, preco, vendas, taxa="10%", loja="Loja Exemplo", oferta=None):
    oferta = oferta if oferta is not None else f"https://s.shopee.com.br/Ofe{n}"
    return (f'{n},"{nome}","{preco}","{vendas}",{loja},{taxa},"R$ 2,99",'
            f'https://shopee.com.br/produto-i.55.{n},{oferta}')


def abridor(mapa):
    def abrir(url, timeout):
        for curto, final in mapa.items():
            if url == curto:
                return 301, final + MARCA
            if url == final + MARCA:
                return 200, None
        raise OSError("sem rede")
    return abrir


class TestValores(unittest.TestCase):
    def test_preco(self):
        for texto, esperado in (("29.9", (29.9, 29.9)), ("29,90", (29.9, 29.9)), ("R$ 29,90", (29.9, 29.9)),
                                ("R$29.90", (29.9, 29.9)), ("1.299,90", (1299.9, 1299.9)), ("1,299.90", (1299.9, 1299.9)),
                                ("1.299", (1299.0, 1299.0)), ("30", (30.0, 30.0)), ("BRL 54,90", (54.9, 54.9)),
                                ("R$ 10,00 - R$ 20,00", (10.0, 20.0)), ("10.5 ~ 12.5", (10.5, 12.5)),
                                ("R$ 10,00 a R$ 15,00", (10.0, 15.0))):
            self.assertEqual(preco_do_arquivo(texto), esperado, texto)
        for texto in ("", None, "grátis", "29,90 (10% OFF)", "R$ 0,10", "999999", "1,2,3", "29,9999", "1e3",
                      "R$ 29,90 R$ 39,90", "29.90.10", "9" * 70, "29,90 frete grátis",
                      "-29,90", "29,90 -", "- 29,90", "R$ -29,90", "29,90 - ", "R$ 20,00 - R$ 10,00",  # 67a rodada
                      "29,90.", "a 29,90", "29,90 a", "~29,90", "29,90 - 39,90 - 49,90"):
            self.assertIsNone(preco_do_arquivo(texto), texto)

    def test_vendas(self):
        for texto, esperado in (("1234", 1234), ("1.234", 1234), ("1,234", 1234), ("1,2mil", 1200), ("1.2k", 1200),
                                ("10k+", 10000), ("+10 mil vendidos", 10000), ("2 mil vendidos", 2000), ("0", 0),
                                ("1,5 mi", 1_500_000), ("750 vendidos", 750)):
            self.assertEqual(vendas_do_arquivo(texto), esperado, texto)
        for texto in ("", None, "muitos", "-5", "1,2,3k", "10 avaliações", "1.2345k", "12345,1 mil", "1.5"):
            self.assertIsNone(vendas_do_arquivo(texto), texto)
        # 69a rodada: com multiplicador o numero e decimal - '0.499k' sao 499 vendas, nao 499 mil
        for texto, esperado in (("0.499k", 499), ("0,499 mil", 499), ("1.25k", 1250), ("0,5 mi", 500_000)):
            self.assertEqual(vendas_do_arquivo(texto), esperado, texto)

    def test_nota_e_comissao(self):
        self.assertEqual(nota_do_arquivo("4.9"), 4.9)
        self.assertEqual(nota_do_arquivo("4,85"), 4.85)
        self.assertEqual(nota_do_arquivo("5/5"), 5.0)
        for texto in ("", "6", "4.9 (1,2mil avaliações)", "ótimo"):
            self.assertIsNone(nota_do_arquivo(texto), texto)
        for texto, esperado in (("10%", 0.10), ("10", 0.10), ("3,5%", 0.035), ("1", 0.01), ("0,5%", 0.005)):
            self.assertAlmostEqual(comissao_do_arquivo(texto), esperado, msg=texto)
        for texto in ("0.1", "0.05", "0,5"):  # sem unidade e menor que 1: 10% ou 0,1%? nao adivinha
            self.assertEqual(comissao_do_arquivo(texto), AMBIGUA, texto)
        # 67a rodada: na coluna "(%)", '0,5' e 0,5% (antes virava 50%)
        self.assertAlmostEqual(comissao_do_arquivo("0,5", coluna_em_percentual=True), 0.005)
        self.assertAlmostEqual(comissao_do_arquivo("12", coluna_em_percentual=True), 0.12)
        for texto in ("", "R$ 2,99", "dez", "150%", "10 %%"):
            self.assertIsNone(comissao_do_arquivo(texto), texto)


class TestImportar(unittest.TestCase):
    def arquivo(self, *linhas, cab=CAB_EN):
        return "\n".join([cab, *linhas])

    def test_arquivo_do_painel_separa_o_padrao_e_ordena_pelos_mais_vendidos(self):
        texto = self.arquivo(
            linha_en(1, "Almofada de Amamentação Macia", "54.9", "2300"),
            linha_en(2, "Toalha de Banho Infantil Capuz", "34.9", "9800"),
            linha_en(3, "Mamadeira Anticólica 260ml", "29.9", "50000"),          # NBCAL
            linha_en(4, "Kit Body Bebê Algodão", "R$ 39,90 - R$ 59,90", "3000"),  # variacoes
            linha_en(5, "Trocador Portátil Impermeável", "9.9", "4000"),         # abaixo de R$ 12
            linha_en(6, "Bolsa Maternidade Mochila", "119.9", "300"),             # poucas vendas
            linha_en(7, "Organizador de Fraldas", "45.9", "1200", taxa="1%"),     # comissao baixa
            linha_en(8, "Almofada de Amamentação Macia", "54.9", "2300", oferta="https://s.shopee.com.br/Ofe1"),
            linha_en(9, "Kit Higiene Bebê", "79.9", "muitos"),                    # vendas ilegiveis
            linha_en(10, "Saia Feminina Midi", "39.9", "5000", oferta="https://exemplo.com/x"),  # fora da Shopee
        )
        rel = importar(texto, CFG)
        self.assertIsNone(rel["erro"])
        self.assertEqual(rel["lidos"], 10)
        self.assertEqual(rel["colunas"]["link"], "Offer Link")  # nunca a "Product Link" (sem a marcacao dela)
        self.assertEqual((rel["colunas"]["preco"], rel["colunas"]["vendas"], rel["colunas"]["comissao"]),
                         ("Price", "Sales", "Commission Rate"))
        self.assertEqual([a["link"] for a in rel["aprovados"]],
                         ["https://s.shopee.com.br/Ofe2", "https://s.shopee.com.br/Ofe1"])  # 9800 antes de 2300
        motivos = {r["nome"]: r["motivo"] for r in rel["recusados"]}
        self.assertIn("NBCAL", motivos["Mamadeira Anticólica 260ml"])
        self.assertIn("variações", motivos["Kit Body Bebê Algodão"])
        self.assertIn("fora da faixa", motivos["Trocador Portátil Impermeável"])
        self.assertIn("300 vendidos", motivos["Bolsa Maternidade Mochila"])
        self.assertIn("comissão", motivos["Organizador de Fraldas"])
        self.assertIn("ilegíveis", motivos["Kit Higiene Bebê"])
        self.assertIn("sem link da Shopee", motivos["Saia Feminina Midi"])
        self.assertTrue(any("repetido" in r["motivo"] for r in rel["recusados"]))
        self.assertEqual(len(rel["recusados"]), 8)
        self.assertTrue(any("nota" in a for a in rel["avisos"]))  # o arquivo nao traz a nota

    def test_cabecalho_em_portugues_com_ponto_e_virgula_e_bom(self):
        texto = ("﻿Nome do produto;Preço;Vendas;Taxa de comissão (%);Avaliação;Link da oferta\n"
                 "Almofada de Amamentação Macia;R$ 54,90;2,3mil;12%;4,9;https://s.shopee.com.br/Pt1\n"
                 "Toalha de Banho Infantil Capuz;R$ 34,90;1.200;8%;4,6;https://s.shopee.com.br/Pt2\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["colunas"]["nota"], "Avaliação")
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Pt1"])
        self.assertIn("nota 4,6", rel["recusados"][0]["motivo"])
        self.assertEqual(rel["aprovados"][0]["vendas"], 2300)
        self.assertEqual(rel["avisos"], [])

    def test_preco_original_nunca_vira_preco(self):  # decisao do dono: o "De" so vem do historico
        texto = ("Item Name,Original Price,Offer Link\n"
                 "Almofada de Amamentação Macia,199.9,https://s.shopee.com.br/Or1\n")
        rel = importar(texto, CFG)
        self.assertNotIn("preco", rel["colunas"])
        self.assertTrue(any("ignorada de propósito" in a for a in rel["avisos"]))
        self.assertIsNone(rel["aprovados"][0]["preco"])
        self.assertIn("PREÇO", texto_da_leva(rel["aprovados"], 0, CFG))

    def test_sem_cabecalho_conhecido_acha_o_link_pelo_conteudo(self):
        texto = ("Coluna A;Coluna B;Coluna C\n"
                 "Almofada de Amamentação Macia;https://shopee.com.br/produto-i.55.1;https://s.shopee.com.br/Ct1\n"
                 "Toalha de Banho Infantil Capuz;https://shopee.com.br/produto-i.55.2;https://s.shopee.com.br/Ct2\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["colunas"]["link"], "Coluna C")  # o link CURTO, nao o endereco do produto
        self.assertEqual(len(rel["aprovados"]), 2)
        self.assertTrue(any("preço" in a for a in rel["avisos"]))
        self.assertTrue(any("vendas" in a for a in rel["avisos"]))
        for linha in texto_da_leva(rel["aprovados"], 0, CFG).splitlines():
            self.assertRegex(linha, r"^https://s\.shopee\.com\.br/Ct[12] PREÇO$")

    def test_arquivo_sem_link_curto_e_recusado_inteiro(self):
        for texto in ("Item Name,Product Link\nAlmofada,https://shopee.com.br/produto-i.55.1\n",
                      "a,b\nc,d\n", "so texto"):
            rel = importar(texto, CFG)
            self.assertIn("Não achei a coluna de links", rel["erro"])
            self.assertEqual(rel["aprovados"], [])

    def test_arquivo_estranho_nunca_levanta(self):
        for texto in ("", "   ", None, 123, "\x00" * 100, "x" * (TAM_CSV + 1), '"' * 5000,
                      "Offer Link\n" + "a" * 140000):
            rel = importar(texto, CFG)
            self.assertTrue(rel["erro"] or rel["aprovados"] == [], repr(texto)[:30])

    def test_limite_de_produtos_por_arquivo(self):
        linhas = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", "9800") for n in range(MAX_PRODUTOS + 7)]
        rel = importar(self.arquivo(*linhas), CFG)
        self.assertLessEqual(rel["lidos"], MAX_PRODUTOS)

    def test_nbcal_no_fim_do_nome_longo_e_barrado_na_importacao(self):
        longo = "Kit Enxoval Bebê Completo Presente Maternidade " + "Conjunto " * 20 + "com Chupeta"
        rel = importar(self.arquivo(linha_en(1, longo, "54.9", "2300")), CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("NBCAL", rel["recusados"][0]["motivo"])

    def test_nome_gigante_nunca_e_cortado_antes_do_nbcal(self):  # 67a rodada: o exemplo do Codex
        gigante = "Kit Enxoval " + "Algodao " * 300 + "com Chupeta"
        rel = importar(self.arquivo(linha_en(1, gigante, "54.9", "2300")), CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("grande demais", rel["recusados"][0]["motivo"])
        quase = "Kit Enxoval " + "Algodao " * 230 + "com Chupeta"  # abaixo do limite: lido inteiro
        self.assertLess(len(quase), 2000)
        rel = importar(self.arquivo(linha_en(1, quase, "54.9", "2300")), CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("NBCAL", rel["recusados"][0]["motivo"])

    def test_sem_coluna_de_nome_todas_as_colunas_de_texto_passam_pelo_nbcal(self):
        texto = ("Coluna A;Coluna B;Coluna C\n"
                 "Mamadeira Anticólica 260ml;x;https://s.shopee.com.br/Nb1\n"
                 "Almofada de Amamentação Macia;x;https://s.shopee.com.br/Nb2\n")
        rel = importar(texto, CFG)
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Nb2"])
        self.assertIn("NBCAL", rel["recusados"][0]["motivo"])

    def test_comissao_na_coluna_percentual(self):  # 67a rodada: '0,5' em "(%)" e 0,5%, nao 50%
        texto = ("Nome do produto;Preço;Vendas;Taxa de comissão (%);Link da oferta\n"
                 "Almofada de Amamentação Macia;54,90;2300;0,5;https://s.shopee.com.br/Cm1\n"
                 "Toalha de Banho Infantil Capuz;34,90;9800;12;https://s.shopee.com.br/Cm2\n")
        rel = importar(texto, CFG)
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Cm2"])
        self.assertAlmostEqual(rel["aprovados"][0]["comissao"], 0.12)
        self.assertIn("0,5%", rel["recusados"][0]["motivo"])

    def test_colunas_repetidas_todas_contam(self):  # 69a rodada: os exemplos do Codex
        texto = ("Item Name;Product Name;Price;Offer Link\n"
                 "Toalha de Banho;Mamadeira;29,90;https://s.shopee.com.br/Teste1\n"
                 "Toalha de Banho Infantil;Toalha Capuz;29,90;https://s.shopee.com.br/Teste2\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["colunas"]["nome"], "Item Name, Product Name")
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Teste2"])
        self.assertIn("NBCAL", rel["recusados"][0]["motivo"])
        texto = ("Item Name,Price,Min Price,Max Price,Offer Link\n"
                 "Toalha de Banho Infantil,29.90,19.90,29.90,https://s.shopee.com.br/V1\n"
                 "Toalha de Banho Capuz,29.90,29.90,29.90,https://s.shopee.com.br/V2\n")
        rel = importar(texto, CFG)
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/V2"])
        self.assertIn("variações", rel["recusados"][0]["motivo"])
        texto = ("Item Name,Price,Offer Link,Trackable Link\n"
                 "Toalha de Banho Infantil,29.90,https://s.shopee.com.br/L1,https://s.shopee.com.br/L2\n")
        self.assertIn("links diferentes", importar(texto, CFG)["recusados"][0]["motivo"])
        texto = ("Item Name,Price,Sales,Vendidos,Offer Link\n"
                 "Toalha de Banho Infantil,29.90,9000,120,https://s.shopee.com.br/S1\n")
        self.assertIn("120 vendidos", importar(texto, CFG)["recusados"][0]["motivo"])  # vale a menor

    def test_nbcal_olha_o_contexto_entre_colunas(self):  # 72a rodada: o exemplo do Codex
        from robo.postagem import bloqueio_do_nome
        self.assertIsNone(bloqueio_do_nome("Garrafinha Silicone", CFG, "maternidade"))
        self.assertIsNone(bloqueio_do_nome("infantil", CFG, "maternidade"))
        self.assertIsNotNone(bloqueio_do_nome("Garrafinha Silicone infantil", CFG, "maternidade"))
        texto = ("Item Name;Categoria;Price;Offer Link\n"
                 "Garrafinha Silicone;infantil;29,90;https://s.shopee.com.br/Ctx1\n"
                 "Toalha de Banho Capuz;banho;29,90;https://s.shopee.com.br/Ctx2\n")
        rel = importar(texto, CFG)
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Ctx2"])
        self.assertEqual(rel["aprovados"][0]["textos"], ["Toalha de Banho Capuz", "banho"])  # guardados inteiros

    def test_revalidacao_usa_os_textos_inteiros_salvos(self):  # 72a rodada
        longo = "Toalha de Banho " + "Algodao " * 30 + "infantil"  # > 200 caracteres
        aprovados = [{"link": "https://s.shopee.com.br/Rv1", "preco": 29.9, "nome": "Toalha de Banho",
                      "nome_original": longo, "textos": [longo, "Garrafinha Silicone"]},
                     {"link": "https://s.shopee.com.br/Rv2", "preco": 29.9, "nome": "Toalha de Banho",
                      "nome_original": "Toalha de Banho", "textos": ["Toalha de Banho", "Loja Boa"]}]
        self.assertGreater(len(longo), 200)
        self.assertEqual(texto_da_leva(aprovados, 0, CFG).splitlines(),
                         ["https://s.shopee.com.br/Rv2 29,90 Toalha de Banho"])

    def test_link_longo_e_recusado_com_o_que_fazer(self):  # 30/11: so o link curto prova a marcacao
        longo = "https://shopee.com.br/Toalha-de-Banho-i.55.1?utm_medium=affiliates&utm_source=an_10000000001"
        texto = (f"Item Name,Price,Offer Link\nToalha de Banho Infantil,29.90,{longo}\n"
                 "Toalha de Banho Capuz,29.90,https://s.shopee.com.br/Cu1\n")
        rel = importar(texto, CFG)
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Cu1"])
        self.assertIn("link longo", rel["recusados"][0]["motivo"])
        self.assertIn("LONGOS", rel["avisos"][0])
        leva = texto_da_leva([{"link": longo, "preco": 29.9, "nome": "Toalha de Banho"},
                              {"link": "https://shope.ee/Abc", "preco": 29.9, "nome": "Toalha de Banho"}], 0, CFG)
        self.assertEqual(leva.splitlines(), ["https://shope.ee/Abc 29,90 Toalha de Banho"])

    def test_celula_do_link_so_com_o_link(self):  # 70a rodada: o exemplo do Codex
        for celula in ("https://s.shopee.com.br/Teste1 acompanha chupeta", "acompanha chupeta",
                       "https://s.shopee.com.br/Teste1.", "veja: https://s.shopee.com.br/Teste1"):
            texto = f'Item Name;Price;Offer Link\nToalha de Banho Infantil;29,90;{celula}\n'
            rel = importar(texto, CFG)
            self.assertEqual(rel["aprovados"], [], celula)
        texto = ('Item Name;Price;Offer Link;Trackable Link\n'
                 'Toalha de Banho Infantil;29,90;https://s.shopee.com.br/T1;acompanha chupeta\n')
        self.assertIn("além do link", importar(texto, CFG)["recusados"][0]["motivo"])

    def test_duas_colunas_de_link_sem_cabecalho_conhecido(self):  # 70a rodada
        texto = ("Coluna A;Preco X;URL antiga;URL atual\n"
                 "Toalha de Banho Infantil;29,90;https://s.shopee.com.br/Antigo;https://s.shopee.com.br/Atual\n"
                 "Toalha de Banho Capuz;29,90;https://s.shopee.com.br/Igual;https://s.shopee.com.br/Igual\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["colunas"]["link"], "URL antiga, URL atual")
        self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/Igual"])
        self.assertIn("links diferentes", rel["recusados"][0]["motivo"])

    def test_nbcal_tambem_na_loja_e_em_colunas_desconhecidas(self):
        texto = ("Item Name,Shop Name,Observação,Price,Offer Link\n"
                 "Toalha de Banho Infantil,Loja Boa,Acompanha chupeta de silicone,29.90,https://s.shopee.com.br/Ob1\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("NBCAL", rel["recusados"][0]["motivo"])

    def test_cabecalho_com_percentual_e_unidade_nao_nome(self):  # 69a rodada
        for cab in ("Commission Rate (%)", "Taxa Comissão (%)", "Comissão (%)", "Commission (%)"):
            texto = (f"Item Name;Price;Sales;Rating;{cab};Offer Link\n"
                     "Almofada de Amamentação Macia;29,90;1000;4,9;0;https://s.shopee.com.br/P0\n"
                     "Toalha de Banho Infantil Capuz;29,90;1000;4,9;0,5;https://s.shopee.com.br/P1\n"
                     "Toalha de Banho Capuz;29,90;1000;4,9;12;https://s.shopee.com.br/P2\n")
            rel = importar(texto, CFG)
            self.assertEqual(rel["colunas"].get("comissao"), cab, cab)
            self.assertEqual([a["link"] for a in rel["aprovados"]], ["https://s.shopee.com.br/P2"], cab)
            self.assertEqual(len(rel["recusados"]), 2, cab)
        # "Comissão" sem "%" pode ser o valor em R$: nao e a taxa (e o arquivo avisa que falta a taxa)
        texto = ("Item Name;Price;Comissão;Offer Link\n"
                 "Toalha de Banho Infantil Capuz;29,90;R$ 2,99;https://s.shopee.com.br/R1\n")
        rel = importar(texto, CFG)
        self.assertNotIn("comissao", rel["colunas"])
        self.assertEqual(len(rel["aprovados"]), 1)
        self.assertTrue(any("taxa de comissão" in a for a in rel["avisos"]))

    def test_comissao_zero_e_recusada(self):  # 68a rodada: zero nunca e "ambiguo"
        self.assertEqual(comissao_do_arquivo("0"), 0.0)
        self.assertEqual(comissao_do_arquivo("0,0"), 0.0)
        texto = ("Item Name,Price,Sales,Commission Rate,Offer Link\n"
                 "Almofada de Amamentação Macia,29.90,1000,0,https://s.shopee.com.br/Z0\n")
        rel = importar(texto, CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("comissão de 0%", rel["recusados"][0]["motivo"])

    def test_coluna_de_maximo_conferida_mesmo_sem_coluna_de_preco(self):  # 71a rodada: o exemplo do Codex
        for maximo in ("acompanha chupeta", "29,90 - 59,90", ""):
            texto = f"Item Name;Max Price;Offer Link\nKit Enxoval;{maximo};https://s.shopee.com.br/Teste1\n"
            rel = importar(texto, CFG)
            self.assertEqual(rel["aprovados"], [], maximo)
            self.assertIn("preço máximo", rel["recusados"][0]["motivo"], maximo)
        texto = "Item Name;Max Price;Offer Link\nToalha de Banho Infantil;29,90;https://s.shopee.com.br/Teste2\n"
        rel = importar(texto, CFG)
        self.assertEqual(len(rel["aprovados"]), 1)
        self.assertIsNone(rel["aprovados"][0]["preco"])  # sem coluna de preco: PRECO na caixa, nunca o maximo

    def test_faixa_na_coluna_de_preco_maximo_e_recusada(self):  # 68a rodada
        texto = ('Item Name,Price,Max Price,Sales,Offer Link\n'
                 'Almofada de Amamentação Macia,29.90,"19.90 - 29.90",2300,https://s.shopee.com.br/Fx1\n')
        rel = importar(texto, CFG)
        self.assertEqual(rel["aprovados"], [])
        self.assertIn("preço máximo ilegível", rel["recusados"][0]["motivo"])

    def test_comissao_sem_unidade_nao_filtra_e_avisa(self):
        texto = ("Item Name,Price,Sales,Commission Rate,Offer Link\n"
                 "Almofada de Amamentação Macia,54.9,2300,0.1,https://s.shopee.com.br/Am1\n")
        rel = importar(texto, CFG)
        self.assertEqual(len(rel["aprovados"]), 1)
        self.assertIsNone(rel["aprovados"][0]["comissao"])
        self.assertTrue(any("sem unidade" in a for a in rel["avisos"]))

    def test_preco_maximo_tem_de_ser_legivel_e_coerente(self):  # 67a rodada
        cab = "Item Name,Price Min,Price Max,Sales,Offer Link"
        casos = {"59.90 (variações)": "preço máximo ilegível", "": "preço máximo ausente",
                 "19.90": "menor que o mínimo", "59.90": "variações"}
        for maximo, motivo in casos.items():
            rel = importar(f'{cab}\nAlmofada de Amamentação Macia,29.90,"{maximo}",2300,https://s.shopee.com.br/Mx1\n',
                           CFG)
            self.assertEqual(rel["aprovados"], [], maximo)
            self.assertIn(motivo, rel["recusados"][0]["motivo"], maximo)
        rel = importar(f"{cab}\nAlmofada de Amamentação Macia,29.90,29.90,2300,https://s.shopee.com.br/Mx1\n", CFG)
        self.assertEqual(rel["aprovados"][0]["preco"], 29.9)

    def test_preco_negativo_ou_faixa_incompleta_e_recusado(self):  # 67a rodada
        for preco in ("-29,90", "29,90 -", "R$ -29,90"):
            rel = importar(self.arquivo(linha_en(1, "Almofada de Amamentação Macia", preco, "2300")), CFG)
            self.assertEqual(rel["aprovados"], [], preco)
            self.assertIn("preço ilegível", rel["recusados"][0]["motivo"], preco)


class TestLeva(unittest.TestCase):
    def test_leva_vira_linhas_que_o_lote_le_igual(self):
        linhas = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(1, 14)]
        rel = importar("\n".join([CAB_EN, *linhas]), CFG)
        self.assertEqual(len(rel["aprovados"]), 13)
        primeira = texto_da_leva(rel["aprovados"], 0, CFG)
        segunda = texto_da_leva(rel["aprovados"], MAX_LOTE, CFG)
        self.assertEqual((len(primeira.splitlines()), len(segunda.splitlines())), (MAX_LOTE, 3))
        itens, ignoradas = ler_lote(primeira)
        self.assertEqual((len(itens), ignoradas), (MAX_LOTE, 0))
        for item in itens:
            self.assertIsNone(item["erro"])
            self.assertEqual((item["preco"], item["nome"]), ("34,90", "Toalha de Banho Infantil Capuz"))
        self.assertEqual(itens[0]["link"], "https://s.shopee.com.br/Ofe13")  # o mais vendido primeiro

    def test_relatorio_adulterado_nao_injeta_linha(self):
        ruins = [{"link": "https://s.shopee.com.br/A1 https://s.shopee.com.br/A2", "preco": 10.0, "nome": "x"},
                 {"link": "javascript:alert(1)", "preco": 10.0}, {"link": 5}, "lixo",
                 {"link": "https://s.shopee.com.br/A3", "preco": True, "nome": "3 Toalhas\nhttps://s.shopee.com.br/Z"},
                 {"link": "https://s.shopee.com.br/A4", "preco": 1e9, "nome": "Toalha de Banho Infantil Capuz"},
                 # 70a rodada: o NBCAL olha o nome INTEIRO salvo antes de limpar ("(com chupeta)" sumiria)
                 {"link": "https://s.shopee.com.br/A5", "preco": 29.9, "nome": "Toalha de Banho (com chupeta)",
                  "nome_original": "Toalha de Banho (com chupeta)"},
                 {"link": "https://s.shopee.com.br/A6", "preco": 29.9, "nome": "Toalha de Banho",
                  "nome_original": "Toalha de Banho com mamadeira"}]
        texto = texto_da_leva(ruins, 0, CFG)
        self.assertEqual(texto.splitlines(), ["https://s.shopee.com.br/A3 PREÇO",  # nome adulterado: omitido
                                              "https://s.shopee.com.br/A4 PREÇO Toalha de Banho Infantil Capuz"])

    def test_do_arquivo_ate_a_mensagem(self):
        texto = "\n".join([CAB_EN, linha_en(1, "Almofada de Amamentação Macia", "54.9", "2300"),
                           linha_en(2, "Mamadeira Anticólica 260ml", "29.9", "50000")])
        rel = importar(texto, CFG)
        itens, _ = ler_lote(texto_da_leva(rel["aprovados"], 0, CFG))
        self.assertEqual(len(itens), 1)  # a mamadeira nem chega a caixa
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        r = montar_postagem(itens[0]["link"], itens[0]["preco"], CFG, nome_digitado=itens[0]["nome"],
                            abrir=abridor({itens[0]["link"]: destino}), confirmado=True, id_afiliado="10000000001")
        self.assertTrue(r["ok"], r["motivos"])
        self.assertIn("Por R$ 54,90", r["mensagem"])


class TestConta(unittest.TestCase):
    def test_link_de_outra_conta_e_recusado(self):
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        curto = "https://s.shopee.com.br/AbC123"
        r = montar_postagem(curto, "54,90", CFG, abrir=abridor({curto: destino}), confirmado=True,
                            id_afiliado="99999999999")
        self.assertFalse(r["ok"])
        self.assertNotIn("mensagem", r)
        self.assertTrue(any("não a sua (an_99999999999)" in m for m in r["motivos"]), r["motivos"])
        r = montar_postagem(curto, "54,90", CFG, abrir=abridor({curto: destino}), confirmado=True,
                            id_afiliado="10000000001")
        self.assertTrue(r["ok"], r["motivos"])

    def test_id_de_afiliado_aceita_numero_an_ou_link(self):  # 30/11
        from robo.config import id_de_afiliado
        for texto, esperado in (("18000000001", "18000000001"), (" an_18000000001 ", "18000000001"),
                                ("https://shopee.com.br/x-i.1.2?utm_medium=affiliates&utm_source=an_18000000001&x=1",
                                 "18000000001"),
                                ("https://shopee.com.br/x?utm_source=an_18000000001", "18000000001")):
            self.assertEqual(id_de_afiliado(texto), esperado, texto)
        for texto in ("", None, "abc", "an_", "an_abc", "1" * 21, "１２３", "18000000001 18000000002",
                      "https://s.shopee.com.br/AbC123", "https://x?utm_source=an_1a",
                      # 76a rodada: nada de fragmento, texto solto, host de fora ou parametro repetido
                      "texto qualquer?utm_source=an_222", "https://exemplo.com/x?utm_source=an_222",
                      "https://shopee.com.br/x#?utm_source=an_222",
                      "https://shopee.com.br/x?utm_source=an_111&utm_source=an_222",
                      "http://shopee.com.br/x?utm_source=an_222", "https://shopee.com.br/x?utm_source=an_",
                      "https://shopee.com.br/x?utm_source=an_222 extra",
                      # 77a rodada: o navegador le estes hosts como OUTRO site
                      "https://example.com\\@shopee.com.br/?utm_source=an_222",
                      "https://example.com@shopee.com.br/?utm_source=an_222",
                      "https://shopee.com.br:8443/?utm_source=an_222",
                      "https://shopee.com.br.example.com/?utm_source=an_222",
                      "https://shopee.com.br/../x?utm_source=an_222"):
            self.assertIsNone(id_de_afiliado(texto), texto)
        # o exemplo do Codex: vale a consulta (an_111), nunca o fragmento (an_222)
        self.assertEqual(id_de_afiliado("https://shopee.com.br/product/55/123?utm_medium=affiliates&utm_source=an_111"
                                        "#?utm_source=an_222"), "111")
        self.assertEqual(id_de_afiliado("https://shopee.com.br/x?utm_source=an_111#detalhes"), "111")

    def test_salvar_conta(self):
        from robo.config import salvar_conta
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(salvar_conta("an_18000000001", Path(tmp)), "18000000001")
            self.assertEqual(ler_conta(Path(tmp)), "18000000001")
            with self.assertRaises(ValueError):
                salvar_conta("nada", Path(tmp))
            self.assertEqual(ler_conta(Path(tmp)), "18000000001")  # o valor ruim nao apaga o certo

    def test_ler_conta(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            self.assertIsNone(ler_conta(pasta))  # sem arquivo
            for conteudo, esperado in (('{"id_afiliado": "18000000001"}', "18000000001"),
                                       ('{"id_afiliado": "an_18000000001"}', "18000000001"),
                                       ('{"id_afiliado": 18000000001}', "18000000001"),
                                       ('{"id_afiliado": "abc"}', None), ('{"id_afiliado": "1" }', "1"),
                                       ('{"id_afiliado": "' + "1" * 21 + '"}', None), ("[1, 2]", None),
                                       ("{quebrado", None), ('{"id_afiliado": "１２３"}', None)):
                (pasta / "conta.json").write_text(conteudo, encoding="utf-8")
                self.assertEqual(ler_conta(pasta), esperado, conteudo)

    def test_postagem_antiga_de_outra_conta_deixa_de_ser_copiavel(self):  # 71a rodada
        from robo.postagem import assinar, registro_confiavel
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        curto = "https://s.shopee.com.br/AbC123"
        r = montar_postagem(curto, "54,90", CFG, abrir=abridor({curto: destino}), confirmado=True)  # sem conta
        self.assertTrue(r["ok"])
        assinar(r)
        self.assertTrue(registro_confiavel(r, CFG))
        self.assertTrue(registro_confiavel(r, CFG, "10000000001"))  # a mesma conta do link
        self.assertFalse(registro_confiavel(r, CFG, "99999999999"))  # conta configurada depois: outra

    def rodar_lote(self, argv, mapa):
        import io
        from contextlib import redirect_stdout
        import robo.__main__ as M
        with tempfile.TemporaryDirectory() as tmp:
            antes = (M.PASTA_SAIDA, M.PASTA_DADOS)
            M.PASTA_SAIDA = M.PASTA_DADOS = Path(tmp)
            (Path(tmp) / "conta.json").write_text('{"id_afiliado": "10000000001"}', encoding="utf-8")
            try:
                with redirect_stdout(io.StringIO()):
                    codigo = M.cmd_lote(argv, abrir=abridor(mapa), pausa=0)
                arq = Path(tmp) / "postagens.json"
                dados = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None
                from robo.banco import Banco
                b = Banco(Path(tmp) / "robo.db")
                anotados = b.con.execute("SELECT COUNT(*) FROM precos_anotados").fetchone()[0]
                b.fechar()
            finally:
                M.PASTA_SAIDA, M.PASTA_DADOS = antes
        return codigo, dados, anotados

    def test_link_do_arquivo_que_abre_outro_produto_e_recusado(self):  # 72a rodada
        curto = "https://s.shopee.com.br/AbC123"
        destino = "https://shopee.com.br/Toalha-de-Banho-Infantil-i.55.456"  # o produto 456
        for modo in ("postar", "anotar"):
            codigo, dados, anotados = self.rodar_lote(
                ["--texto", f"{curto} 29,90 Toalha de Banho Infantil", "--modo", modo, "--confirmo", "nao-e-nbcal",
                 "--esperados", json.dumps({curto: 123})], {curto: destino})
            self.assertEqual(codigo, 1, modo)
            self.assertIn("outro produto (ID 456)", dados["postagens"][0]["motivos"][0], modo)
            self.assertEqual(anotados, 0, modo)  # nenhum preco anotado no produto errado
        codigo, dados, anotados = self.rodar_lote(
            ["--texto", f"{curto} 29,90 Toalha de Banho Infantil", "--confirmo", "nao-e-nbcal",
             "--esperados", json.dumps({curto: 456})], {curto: destino})
        self.assertEqual(codigo, 0)
        self.assertTrue(dados["postagens"][0]["ok"])
        for ruim in ("{", "[1]", json.dumps({"javascript:x": 1}), json.dumps({curto: "1"}), json.dumps({curto: 0}),
                     json.dumps({f"https://s.shopee.com.br/L{n}": n + 1 for n in range(MAX_LOTE + 1)})):
            codigo, dados, _ = self.rodar_lote(["--texto", f"{curto} 29,90", "--esperados", ruim], {curto: destino})
            self.assertEqual((codigo, dados), (1, None), ruim[:30])

    def test_comandos_sem_conta_nao_montam(self):  # 79a rodada
        import io
        from contextlib import redirect_stdout
        import robo.__main__ as M
        curto = "https://s.shopee.com.br/AbC123"
        destino = "https://shopee.com.br/Toalha-de-Banho-Infantil-i.55.456"
        with tempfile.TemporaryDirectory() as tmp:  # sem conta.json
            antes = (M.PASTA_SAIDA, M.PASTA_DADOS)
            M.PASTA_SAIDA = M.PASTA_DADOS = Path(tmp)
            try:
                saida = io.StringIO()
                with redirect_stdout(saida):
                    c1 = M.cmd_postagem(["--link", curto, "--preco", "29,90", "--confirmo", "nao-e-nbcal"],
                                        abrir=abridor({curto: destino}))
                    c2 = M.cmd_lote(["--texto", f"{curto} 29,90", "--confirmo", "nao-e-nbcal"],
                                    abrir=abridor({curto: destino}), pausa=0)
                self.assertEqual((c1, c2), (1, 1))
                self.assertIn("falta a sua conta", saida.getvalue())
                self.assertFalse((Path(tmp) / "postagens.json").exists())
                with redirect_stdout(io.StringIO()):  # anotar continua livre
                    c3 = M.cmd_lote(["--texto", f"{curto} 29,90", "--modo", "anotar"],
                                    abrir=abridor({curto: destino}), pausa=0)
                self.assertEqual(c3, 0)
            finally:
                M.PASTA_SAIDA, M.PASTA_DADOS = antes

    def test_lote_usa_a_conta_de_dados(self):
        import io
        from contextlib import redirect_stdout
        import robo.__main__ as M
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        curto = "https://s.shopee.com.br/AbC123"
        with tempfile.TemporaryDirectory() as tmp:
            antes = (M.PASTA_SAIDA, M.PASTA_DADOS)
            M.PASTA_SAIDA = M.PASTA_DADOS = Path(tmp)
            try:
                (Path(tmp) / "conta.json").write_text('{"id_afiliado": "99999999999"}', encoding="utf-8")
                with redirect_stdout(io.StringIO()):
                    codigo = M.cmd_lote(["--texto", f"{curto} 54,90", "--confirmo", "nao-e-nbcal"],
                                        abrir=abridor({curto: destino}), pausa=0)
                dados = json.loads((Path(tmp) / "postagens.json").read_text(encoding="utf-8"))
            finally:
                M.PASTA_SAIDA, M.PASTA_DADOS = antes
        self.assertEqual(codigo, 1)
        self.assertTrue(any("comissão iria para outra conta" in m for m in dados["postagens"][0]["motivos"]))


class TestTelaDoDiaADia(unittest.TestCase):
    """A tela sem a API: guia, importacao, e a demonstracao FORA da tela principal."""

    @classmethod
    def setUpClass(cls):
        import robo.painel as P
        cls.P = P
        cls.tmp = tempfile.TemporaryDirectory()
        cls.antes = (P.SAIDA, P.PORTA, P.ler_env, P.ler_conta)
        P.SAIDA = Path(cls.tmp.name)
        P.ler_env = lambda: {}  # sem credencial: o dia a dia de hoje
        P.ler_conta = lambda *a: "10000000001"
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), P._Handler)
        cls.porta = cls.srv.server_address[1]
        P.PORTA = cls.porta
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.P.SAIDA, cls.P.PORTA, cls.P.ler_env, cls.P.ler_conta = cls.antes
        cls.tmp.cleanup()

    def setUp(self):
        self.chamadas = []
        self.executar_antes = self.P._executar
        self.P._executar = lambda nome, args=None: self.chamadas.append((nome, args))
        self.P._estado.update(rodando=None, aviso_postagem="")

    def tearDown(self):
        self.P._executar = self.executar_antes
        self.P._estado.update(rodando=None, aviso_postagem="")
        for nome in ("importacao.json", "postagens.json"):
            (Path(self.tmp.name) / nome).unlink(missing_ok=True)

    def post(self, caminho, campos, origem=True):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        h = {"Content-Type": "application/x-www-form-urlencoded"}
        if origem:
            h["Origin"] = f"http://127.0.0.1:{self.porta}"
        c.request("POST", caminho, body=urlencode(campos).encode(), headers=h)
        r = c.getresponse()
        r.read()
        time.sleep(0.3)
        self.P._estado["rodando"] = None
        return r.status, r.getheader("Location")

    def demo_gravada(self):
        pasta = Path(self.tmp.name) / "demo" / "ultima"
        pasta.mkdir(parents=True, exist_ok=True)
        card = {"tag": "casa", "emoji": "🏠", "rotulo": "casa", "nome": "Produto Inventado", "preco_por": 29.9,
                "preco_de": 59.9, "queda_pct": 50, "comprovado": True, "mensagem": "MENSAGEM-FICTICIA",
                "mensagem_feed": "FEED-FICTICIO", "link": "https://s.shopee.com.br/demo-x"}
        (pasta / "achados.json").write_text(json.dumps({"achados": [card], "quando": "2026-10-26T13:02:00"}),
                                            encoding="utf-8")

    def test_tela_padrao_e_o_modo_manual_sem_produto_ficticio(self):
        self.demo_gravada()
        pagina = self.P._pagina("")
        self.assertIn("modo manual", pagina)
        self.assertIn('id="guia"', pagina)
        self.assertIn("Oferta → Oferta de produto", pagina)
        self.assertIn("Importar arquivo da Shopee", pagina)
        self.assertNotIn("MENSAGEM-FICTICIA", pagina)
        self.assertNotIn("Produto Inventado", pagina)
        self.assertNotIn("Atualizar (demonstração)", pagina)
        self.assertIn("/?modo=demo", pagina)  # a demonstracao continua a um clique, em Mais opcoes
        self.assertIn("an_10000000001", pagina)

    def test_guia_aberto_so_antes_da_primeira_postagem(self):
        self.assertIn('<details class="guia" id="guia" open>', self.P._pagina(""))
        (Path(self.tmp.name) / "postagens.json").write_text(
            json.dumps({"versao": 2, "postagens": [{"ok": False, "motivos": ["x"], "link": "", "quando": "x"}]}),
            encoding="utf-8")
        pagina = self.P._pagina("")
        self.assertIn('<details class="guia" id="guia">', pagina)  # recolhido, mas ali

    def test_demonstracao_so_quando_pedida_e_sem_copiar(self):
        self.demo_gravada()
        pagina = self.P._pagina("demo")
        self.assertIn("faixa-demo", pagina)
        self.assertIn("Produto Inventado", pagina)
        self.assertNotIn("MENSAGEM-FICTICIA", pagina)  # nada para copiar
        self.assertNotIn("FEED-FICTICIO", pagina)
        self.assertNotIn("https://s.shopee.com.br/demo-x", pagina)

    def test_importar_arquivo_preenche_a_caixa_e_mostra_o_relatorio(self):
        linhas = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(1, 13)]
        linhas.append(linha_en(99, "Mamadeira <b>Anticólica</b>", "29.9", "50000"))
        status, destino = self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas]), "arquivo": "oferta <x>.csv"})
        self.assertEqual((status, destino), (303, "/?aba=postagem"))
        self.assertEqual(self.chamadas, [])  # importar nao roda nada na rede
        pagina = self.P._pagina("")
        self.assertIn("12 dentro do padrão", pagina)
        self.assertIn("1 fora", pagina)
        self.assertIn("oferta &lt;x&gt;.csv", pagina)
        self.assertNotIn("<b>Anticólica</b>", pagina)
        caixa = pagina.split('name="lote"')[1].split(">", 1)[1].split("</textarea>")[0]
        self.assertEqual(caixa.count("https://s.shopee.com.br/Ofe"), MAX_LOTE)
        self.assertIn("Próxima leva (2 restantes)", pagina)
        ident = self.ident()
        self.post("/importar/proxima", {})  # sem dizer qual importacao/leva: nao mexe
        self.assertEqual(self.caixa().count("https://s.shopee.com.br/Ofe"), MAX_LOTE)
        self.post("/importar/proxima", {"importacao": ident, "leva": "0"})
        self.assertEqual(self.caixa().count("https://s.shopee.com.br/Ofe"), 2)
        self.post("/importar/proxima", {"importacao": ident, "leva": "0"})  # pedido repetido (leva velha): nada
        self.assertEqual(self.caixa().count("https://s.shopee.com.br/Ofe"), 2)
        # montou a leva: ela sai da caixa (o formulario leva a importacao e a leva que estavam na tela)
        self.post("/lote", {"lote": "https://s.shopee.com.br/Ofe1 34,90", "modo": "postar", "importacao": ident,
                            "leva": str(MAX_LOTE)})
        self.assertEqual(len(self.chamadas), 1)
        self.assertNotIn("https://s.shopee.com.br/Ofe", self.caixa())
        self.post("/importar/limpar", {"importacao": "outra", "leva": str(MAX_LOTE)})  # so o que a tela mostrava
        self.assertTrue((Path(self.tmp.name) / "importacao.json").exists())
        self.post("/importar/limpar", {"importacao": ident})  # 68a: sem a leva, nao apaga
        self.assertTrue((Path(self.tmp.name) / "importacao.json").exists())
        self.post("/importar/limpar", {"importacao": ident, "leva": "0"})  # aba antiga (leva 0): nao apaga
        self.assertTrue((Path(self.tmp.name) / "importacao.json").exists())
        self.post("/importar/limpar", {"importacao": ident, "leva": str(MAX_LOTE)})
        self.assertFalse((Path(self.tmp.name) / "importacao.json").exists())

    def ident(self) -> str:
        return json.loads((Path(self.tmp.name) / "importacao.json").read_text(encoding="utf-8"))["id"]

    def caixa(self) -> str:
        return self.P._pagina("").split('name="lote"')[1].split(">", 1)[1].split("</textarea>")[0]

    def test_caixa_do_arquivo_leva_os_produtos_esperados(self):  # 72a rodada
        linhas = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(1, 3)]
        self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas]), "arquivo": "a.csv"})
        ident = self.ident()
        self.post("/lote", {"lote": "https://s.shopee.com.br/Ofe2 34,90", "modo": "postar", "importacao": ident,
                            "leva": "0"})
        args = self.chamadas[-1][1]
        self.assertIn("--esperados", args)
        esperados = json.loads(args[args.index("--esperados") + 1])
        self.assertEqual(esperados, {"https://s.shopee.com.br/Ofe1": 1, "https://s.shopee.com.br/Ofe2": 2})
        self.post("/lote", {"lote": "https://s.shopee.com.br/Ofe2 34,90", "modo": "postar"})  # colado a mao
        self.assertNotIn("--esperados", self.chamadas[-1][1])

    def test_aba_antiga_com_caixa_do_arquivo_nao_monta_nada(self):  # 73a rodada: o cenario do Codex
        linhas = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(1, 13)]
        self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas]), "arquivo": "a.csv"})
        ident = self.ident()
        caixa_a = {"lote": "https://s.shopee.com.br/Ofe12 34,90", "modo": "postar", "importacao": ident, "leva": "0"}
        # (1) outra aba avancou a leva
        self.post("/importar/proxima", {"importacao": ident, "leva": "0"})
        for modo in ("postar", "anotar"):
            self.post("/lote", {**caixa_a, "modo": modo})
            self.assertEqual(self.chamadas, [], modo)
            self.assertIn("Recarregue a página", self.P._estado["aviso_postagem"])
        # (2) outra aba importou outro arquivo
        self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas[:2]]), "arquivo": "b.csv"})
        self.post("/lote", caixa_a)
        self.assertEqual(self.chamadas, [])
        # (3) outra aba descartou o arquivo
        self.post("/importar/limpar", {"importacao": self.ident(), "leva": "0"})
        self.post("/lote", caixa_a)
        self.assertEqual(self.chamadas, [])
        self.post("/lote", {**caixa_a, "importacao": ""})  # vinculo vazio tambem nao vale
        self.assertEqual(self.chamadas, [])
        # colado a mao (sem vinculo) continua funcionando
        self.post("/lote", {"lote": "https://s.shopee.com.br/Ofe12 34,90", "modo": "postar"})
        self.assertEqual(len(self.chamadas), 1)

    def test_aba_antiga_nao_marca_o_arquivo_que_outra_aba_importou(self):  # 67a rodada
        linhas_a = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(1, 3)]
        self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas_a]), "arquivo": "a.csv"})
        id_a = self.ident()
        pagina_a = self.P._pagina("")
        self.assertIn(f'name="importacao" value="{id_a}"', pagina_a)  # o formulario da caixa leva a importacao
        linhas_b = [linha_en(n, "Toalha de Banho Infantil Capuz", "34.9", str(9000 + n)) for n in range(5, 7)]
        self.post("/importar", {"csv": "\n".join([CAB_EN, *linhas_b]), "arquivo": "b.csv"})
        self.assertNotEqual(self.ident(), id_a)
        self.post("/lote", {"lote": "https://s.shopee.com.br/Ofe1 34,90", "modo": "postar", "importacao": id_a,
                            "leva": "0"})
        self.assertEqual(self.chamadas, [])  # 73a: a aba antiga nao monta (pede para recarregar)...
        self.assertIn("https://s.shopee.com.br/Ofe5", self.caixa())  # ...e a B continua na caixa
        self.post("/importar/limpar", {"importacao": id_a})
        self.assertTrue((Path(self.tmp.name) / "importacao.json").exists())

    def test_vitrine_antiga_da_demonstracao_vai_para_a_tela_com_aviso(self):  # 67a rodada
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", "/vitrine/demo")
        r = c.getresponse()
        r.read()
        self.assertEqual((r.status, r.getheader("Location")), (303, "/?modo=demo"))

    def test_salvar_a_conta_pela_tela(self):  # 30/11: sem editar arquivo a mao
        antes = (self.P.ler_conta, self.P.PASTA_DADOS)
        from robo.config import ler_conta as ler_conta_real
        with tempfile.TemporaryDirectory() as dados:
            self.P.ler_conta, self.P.PASTA_DADOS = ler_conta_real, Path(dados)
            try:
                pagina = self.P._pagina("")
                self.assertIn("Falta dizer qual é a sua conta de afiliado", pagina)
                self.assertIn('action="/conta"', pagina)
                self.assertIn("não configurada", pagina.split('<details class="extra">')[1])
                self.post("/conta", {"id": "nada a ver"})
                self.assertIn("Não reconheci", self.P._estado["aviso_postagem"])
                self.assertFalse((Path(dados) / "conta.json").exists())
                status, _ = self.post("/conta", {"id": "an_18000000001"}, origem=False)
                self.assertEqual(status, 403)
                self.assertFalse((Path(dados) / "conta.json").exists())
                link = "https://shopee.com.br/x-i.1.2?utm_medium=affiliates&utm_source=an_18000000001"
                self.post("/conta", {"id": link})  # colou um link dela inteiro
                self.assertIn("an_18000000001", self.P._estado["aviso_postagem"])
                self.assertEqual(ler_conta_real(Path(dados)), "18000000001")
                pagina = self.P._pagina("")
                self.assertNotIn("Falta dizer qual é a sua conta", pagina)
                self.assertIn("Conta de afiliado:</b> an_18000000001", pagina)
                self.assertIn("Trocar a conta", pagina)
            finally:
                self.P.ler_conta, self.P.PASTA_DADOS = antes

    def test_nao_troca_a_conta_no_meio_de_uma_montagem(self):  # 78a rodada
        antes = (self.P.ler_conta, self.P.PASTA_DADOS)
        from robo.config import ler_conta as ler_conta_real
        with tempfile.TemporaryDirectory() as dados:
            self.P.ler_conta, self.P.PASTA_DADOS = ler_conta_real, Path(dados)
            try:
                self.P._estado["rodando"] = "postagem"
                self.post("/conta", {"id": "an_18000000001"})
                self.assertIn("Espere a ação que está rodando", self.P._estado["aviso_postagem"])
                self.assertFalse((Path(dados) / "conta.json").exists())
                self.post("/conta", {"id": "an_18000000001"})  # terminou (post zera o 'rodando'): agora salva
                self.assertEqual(ler_conta_real(Path(dados)), "18000000001")
            finally:
                self.P.ler_conta, self.P.PASTA_DADOS = antes

    def pedir(self, caminho):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", caminho)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_copiar_pede_o_texto_na_hora_e_confere_a_conta(self):  # 79a rodada: aba antiga nao copia
        from datetime import datetime as dt
        from robo.postagem import assinar
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        curto = "https://s.shopee.com.br/AbC123"
        r = montar_postagem(curto, "54,90", CFG, abrir=abridor({curto: destino}), confirmado=True)
        r["quando"], r["ordem"] = dt.now().isoformat(timespec="seconds"), time.time_ns()
        assinar(r)
        curto2, destino2 = "https://s.shopee.com.br/XyZ789", "https://shopee.com.br/Toalha-de-Banho-Infantil-Capuz-i.55.555"
        r2 = montar_postagem(curto2, "25,90", CFG, abrir=abridor({curto2: destino2}), confirmado=True)  # outro produto
        r2["quando"], r2["ordem"] = r["quando"], r["ordem"] + 1
        assinar(r2)
        (Path(self.tmp.name) / "postagens.json").write_text(json.dumps({"versao": 2, "postagens": [r2, r]}),
                                                            encoding="utf-8")
        pagina = self.P._pagina("")
        self.assertNotIn("#publi", pagina)  # o texto copiavel nao fica na pagina
        self.assertIn(f'data-pedir="/mensagem?a={r["assinatura"]}&amp;tipo=link"', pagina)
        self.assertEqual(self.pedir(f"/mensagem?a={r['assinatura']}&tipo=link"), (200, r["mensagem"]))
        self.assertEqual(self.pedir(f"/mensagem?a={r['assinatura']}&tipo=feed"), (200, r["mensagem_feed"]))
        status, texto = self.pedir("/mensagens-de-hoje")
        self.assertEqual((status, texto.count("#publi")), (200, 2))
        for ruim in (f"/mensagem?a={r['assinatura']}&tipo=outro", "/mensagem?a=x&a=y&tipo=link", "/mensagem"):
            self.assertEqual(self.pedir(ruim)[0], 400, ruim)
        self.assertEqual(self.pedir("/mensagem?a=" + "0" * 64 + "&tipo=link")[0], 409)
        antes = self.P.ler_conta
        try:
            self.P.ler_conta = lambda *a: "99999999999"  # outra aba trocou a conta
            self.assertEqual(self.pedir(f"/mensagem?a={r['assinatura']}&tipo=link")[0], 409)
            self.assertEqual(self.pedir("/mensagens-de-hoje")[0], 409)
            self.P.ler_conta = lambda *a: None  # conta apagada: nada e liberado
            self.assertEqual(self.pedir(f"/mensagem?a={r['assinatura']}&tipo=link")[0], 409)
            secao = self.P._pagina("").split('id="postagem"')[1].split('id="conferir"')[0]
            self.assertNotIn("Copiar mensagem</button>", secao)
            self.assertIn("Informe a sua conta de afiliado", secao)
        finally:
            self.P.ler_conta = antes

    def test_sem_conta_so_anota(self):  # 79a rodada: mensagem pronta so com a conta dela
        antes = self.P.ler_conta
        try:
            self.P.ler_conta = lambda *a: None
            self.post("/lote", {"lote": "https://s.shopee.com.br/AbC123 29,90", "modo": "postar"})
            self.assertEqual(self.chamadas, [])
            self.assertIn("informe a sua conta de afiliado", self.P._estado["aviso_postagem"])
            self.post("/lote", {"lote": "https://s.shopee.com.br/AbC123 29,90", "modo": "anotar"})
            self.assertEqual(len(self.chamadas), 1)  # anotar preco nao produz mensagem: segue livre
        finally:
            self.P.ler_conta = antes

    def test_tela_esconde_copiar_de_postagem_de_outra_conta(self):  # 71a rodada
        from datetime import datetime as dt
        from robo.postagem import assinar
        destino = "https://shopee.com.br/Almofada-de-Amamenta%C3%A7%C3%A3o-Macia-i.55.987654"
        curto = "https://s.shopee.com.br/AbC123"
        r = montar_postagem(curto, "54,90", CFG, abrir=abridor({curto: destino}), confirmado=True)
        r["quando"], r["ordem"] = dt.now().isoformat(timespec="seconds"), time.time_ns()
        assinar(r)
        curto2, destino2 = "https://s.shopee.com.br/XyZ789", "https://shopee.com.br/Toalha-de-Banho-Infantil-Capuz-i.55.555"
        r2 = montar_postagem(curto2, "25,90", CFG, abrir=abridor({curto2: destino2}), confirmado=True)  # outro produto
        r2["quando"], r2["ordem"] = r["quando"], r["ordem"] + 1
        assinar(r2)
        (Path(self.tmp.name) / "postagens.json").write_text(json.dumps({"versao": 2, "postagens": [r2, r]}),
                                                            encoding="utf-8")
        secao = self.P._pagina("").split('id="postagem"')[1].split('id="conferir"')[0]
        self.assertIn("Copiar mensagem</button>", secao)  # a conta da tela (an_10000000001) e a do link
        self.assertIn("mensagens de hoje", secao)
        antes = self.P.ler_conta
        self.P.ler_conta = lambda *a: "99999999999"
        try:
            secao = self.P._pagina("").split('id="postagem"')[1].split('id="conferir"')[0]
        finally:
            self.P.ler_conta = antes
        self.assertNotIn("Copiar mensagem</button>", secao)
        self.assertNotIn("mensagens de hoje", secao)
        self.assertIn("é de outra conta de afiliado (an_10000000001)", secao)

    def test_arquivo_com_erro_aparece_sem_quebrar(self):
        self.post("/importar", {"csv": "Item Name,Product Link\nAlmofada,https://shopee.com.br/produto-i.55.1",
                                "arquivo": "errado.csv"})
        pagina = self.P._pagina("")
        self.assertIn("Não achei a coluna de links", pagina)
        caixa = pagina.split('name="lote"')[1].split(">", 1)[1].split("</textarea>")[0]
        self.assertNotIn("https://", caixa)
        (Path(self.tmp.name) / "importacao.json").write_text('{"versao": 1, "aprovados": "x"}', encoding="utf-8")
        self.assertIn('id="postagem"', self.P._pagina(""))
        (Path(self.tmp.name) / "importacao.json").write_text("{quebrado", encoding="utf-8")
        self.assertIn('id="postagem"', self.P._pagina(""))

    def test_importacao_de_outro_site_e_recusada(self):
        status, _ = self.post("/importar", {"csv": CAB_EN, "arquivo": "x.csv"}, origem=False)
        self.assertEqual(status, 403)
        self.assertFalse((Path(self.tmp.name) / "importacao.json").exists())

    def test_arquivo_grande_demais_so_avisa(self):
        antes, self.P.LIMITE_IMPORTACAO = self.P.LIMITE_IMPORTACAO, 1000
        try:
            self.post("/importar", {"csv": "x" * 5000, "arquivo": "grande.csv"})
        finally:
            self.P.LIMITE_IMPORTACAO = antes
        self.assertIn("Não consegui receber o arquivo", self.P._estado["aviso_postagem"])
        self.assertFalse((Path(self.tmp.name) / "importacao.json").exists())

    def gravar_assinado(self, rel):
        """Relatorio com a assinatura local valida (como se o robo tivesse gravado): testa a validacao dos
        campos que vem DEPOIS da assinatura."""
        from robo.importar import salvar_importacao
        salvar_importacao(Path(self.tmp.name), rel)

    def test_relatorio_salvo_adulterado_e_escapado(self):
        rel = {"versao": 1, "quando": "<script>", "arquivo": "<img src=x onerror=alert(1)>", "lidos": "<b>",
               "colunas": {"link": "<script>alert(2)</script>", "outro": "x"}, "avisos": ["<i>aviso</i>"],
               "aprovados": [{"link": "javascript:alert(3)", "preco": 10, "nome": "<b>x</b>",
                              "nome_original": "<svg onload=alert(4)>"}],
               "recusados": [{"nome": "<script>alert(5)</script>", "motivo": "<b>m</b>"}],
               "inicio": "abc", "enviado": "sim"}
        for gravar in (lambda r: (Path(self.tmp.name) / "importacao.json").write_text(json.dumps(r),
                                                                                       encoding="utf-8"),
                       self.gravar_assinado):
            gravar(rel)
            pagina = self.P._pagina("")
            for cru in ("<img src=x", "<script>alert", "<svg onload", "<i>aviso", "<b>m</b>", 'href="javascript:'):
                self.assertNotIn(cru, pagina)
            caixa = pagina.split('name="lote"')[1].split(">", 1)[1].split("</textarea>")[0]
            self.assertNotIn("javascript", caixa)

    def test_relatorio_alterado_fora_do_robo_nao_vale(self):  # 70a rodada: assinado como as postagens
        texto = "\n".join([CAB_EN, linha_en(1, "Toalha de Banho Infantil Capuz", "34.9", "9800")])
        self.post("/importar", {"csv": texto, "arquivo": "a.csv"})
        self.assertIn("https://s.shopee.com.br/Ofe1 34,90", self.caixa())
        arq = Path(self.tmp.name) / "importacao.json"
        rel = json.loads(arq.read_text(encoding="utf-8"))
        rel["aprovados"][0]["preco"] = 3.49  # muda o preco sem a chave
        arq.write_text(json.dumps(rel), encoding="utf-8")
        pagina = self.P._pagina("")
        self.assertNotIn('class="relatorio"', pagina)
        self.assertNotIn("Ofe1", self.caixa())
        sem = {k: v for k, v in rel.items() if k != "assinatura"}
        arq.write_text(json.dumps(sem), encoding="utf-8")
        self.assertNotIn('class="relatorio"', self.P._pagina(""))
        rel["assinatura"] = "é" * 64  # nao-ASCII na assinatura nao derruba
        arq.write_text(json.dumps(rel), encoding="utf-8")
        self.assertIn('id="postagem"', self.P._pagina(""))

    def test_relatorio_com_tipos_estranhos_nao_derruba_a_pagina(self):  # 67a rodada
        estranhos = [
            '{"versao":1,"aprovados":[],"recusados":[],"avisos":1}',
            '{"versao":1,"aprovados":[],"recusados":[],"colunas":[1,2],"lidos":NaN,"inicio":-5}',
            '{"versao":1,"aprovados":[{"link":"https://s.shopee.com.br/Q1","preco":NaN,"vendas":Infinity,'
            '"nota":NaN,"comissao":Infinity,"loja":5,"nome":7}],"recusados":[{"nome":[1],"motivo":{}}],'
            '"quando":5,"arquivo":["x"],"erro":null,"id":3,"enviado":"x","lidos":Infinity}',
            '{"versao":1,"aprovados":[],"recusados":[],"erro":{"a":1}}',
        ]
        gigante = "1" + "0" * 400  # 68a rodada: inteiro que o JSON aceita e o float() nao
        estranhos += [
            '{"versao":1,"aprovados":[],"recusados":[],"lidos":' + gigante + ',"inicio":' + gigante + '}',
            '{"versao":1,"aprovados":[{"link":"https://s.shopee.com.br/Q1","preco":' + gigante + ',"vendas":'
            + gigante + ',"nota":' + gigante + ',"comissao":' + gigante + '}],"recusados":[]}',
        ]
        for conteudo in estranhos:
            (Path(self.tmp.name) / "importacao.json").write_text(conteudo, encoding="utf-8")  # sem assinatura
            self.assertIn('id="postagem"', self.P._pagina(""), conteudo[:80])
            self.gravar_assinado(json.loads(conteudo))  # assinado: a validacao dos campos tem de segurar
            pagina = self.P._pagina("")
            self.assertIn('id="postagem"', pagina, conteudo[:80])
            if "Q1" in conteudo:
                self.assertIn("https://s.shopee.com.br/Q1 PREÇO", self.caixa())  # nunca vira numero
        (Path(self.tmp.name) / "postagens.json").write_text(
            '{"versao":2,"postagens":[{"tipo":"anotacao","ok":false,"nome":"x","preco":' + gigante
            + ',"motivos":[],"quando":"x","link":""}]}', encoding="utf-8")
        self.assertIn('id="postagem"', self.P._pagina(""))

    def test_js_abre_a_caixa_dentro_de_mais_opcoes(self):
        self.assertIn("aba==='conferir'", self.P.JS)
        self.assertIn("p.tagName==='DETAILS'", self.P.JS)
        pagina = self.P._pagina("")
        extra = pagina.split('<details class="extra">')[1]
        self.assertIn('id="conferir"', extra)  # Conferir links agora fica em Mais opcoes
        self.assertIn("Busca automática (quando a Shopee liberar a API)", extra)


if __name__ == "__main__":
    unittest.main()
