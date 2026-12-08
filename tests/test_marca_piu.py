"""Marca Piu Core: o desenho único (installer/marca_piu.py) bate com os SVGs, o ícone, a página, o login; o tema Piu Core
existe nos três lugares da lista de temas e a Montserrat sai do servidor."""
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "installer"))
import icone
import login_page
import marca_piu

PAGINA = (RAIZ / "index.html").read_text(encoding="utf-8")
APP = (RAIZ / "app.js").read_text(encoding="utf-8")
TEMA = RAIZ / "tema.js"   # aplica o tema salvo antes do 1º desenho (a CSP barra script inline)


class DesenhoTests(unittest.TestCase):
    def test_simbolo_tem_quatro_poligonos_fechados(self):
        pols = marca_piu.poligonos()
        self.assertEqual(len(pols), 4)
        self.assertEqual(marca_piu.SIMBOLO.count("Z"), 4)
        xs = [x for p in pols for x, _ in p]
        ys = [y for p in pols for _, y in p]
        self.assertEqual((min(xs), max(xs), min(ys), max(ys)), (243.0, 1273.5, 137.0, 728.5))
        self.assertTrue(all(len(p) >= 4 for p in pols))

    def test_core_cabe_na_faixa_da_palavra_do_manual(self):
        nums = [float(v) for v in re.findall(r"-?\d+\.?\d*", marca_piu.CORE)]
        x = [n for n in nums if n > 1000]          # só as abscissas (os raios e as flags dos arcos são menores)
        self.assertGreaterEqual(min(x) - 62, marca_piu.CORE_X - 0.1)    # o C começa 62 antes do centro
        self.assertEqual(max(x), marca_piu.CORE_FIM)
        self.assertEqual(max(n for n in nums if 380 < n < 520), 510.5)   # base das letras: a da palavra MOBILE
        self.assertEqual(min(n for n in nums if 380 < n < 520), 392.0)   # topo
        self.assertEqual(marca_piu.CORE.count("M"), 9)   # C, O, R (haste, bojo, perna) e E (haste e três barras)

    def test_svgs_do_repositorio_sao_os_gerados(self):
        for nome, gera in marca_piu.ARQUIVOS.items():
            self.assertEqual((RAIZ / "docs" / "marca" / "svg" / nome).read_text(encoding="utf-8"), gera(), nome)

    def test_horizontal_branco_sobre_preto_e_preto_sobre_cinza(self):
        neg = marca_piu.svg_horizontal(marca_piu.BRANCO, marca_piu.PRETO)
        pos = marca_piu.svg_horizontal(marca_piu.PRETO, marca_piu.FOG)
        self.assertIn('fill="#FFFFFF"', neg)
        self.assertIn('fill="#000000"', neg)
        self.assertIn('fill="#EBEBEB"', pos)
        self.assertIn('aria-label="PIÚ CORE"', neg)
        self.assertNotIn("<rect", marca_piu.svg_horizontal(marca_piu.PRETO))   # sem fundo quando não pedem

    def test_icone_svg_e_quadrado_com_simbolo_a_62_por_cento(self):
        svg = marca_piu.svg_icone()
        self.assertIn('viewBox="0 0 1000 1000"', svg)
        self.assertIn("scale(0.6207)", svg)
        self.assertNotIn(" rx=", svg)    # sem cantos: o sistema operacional aplica a máscara


class IconeIcoTests(unittest.TestCase):
    def test_ico_tem_quatro_tamanhos_png(self):
        dados = icone.ico()
        self.assertEqual(struct.unpack("<HHH", dados[:6]), (0, 1, 4))
        tamanhos = [struct.unpack("<BB", dados[6 + 16 * i:8 + 16 * i]) for i in range(4)]
        self.assertEqual([t[0] for t in tamanhos], [16, 32, 48, 0])    # 256 grava 0
        self.assertEqual(dados.count(b"\x89PNG"), 4)
        self.assertEqual(dados.count(b"IEND"), 4)

    def test_pixel_do_simbolo_e_branco_e_o_fundo_e_preto(self):
        self.assertEqual(icone.sample(600, 500), (255, 255, 255))   # haste do P
        self.assertEqual(icone.sample(20, 20), (0, 0, 0))
        self.assertEqual(icone.sample(980, 980), (0, 0, 0))

    def test_enrolamento_nao_zero_ve_buraco_so_com_sentido_oposto(self):
        quad = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(icone._dentro(5, 5, quad))
        self.assertTrue(icone._dentro(5, 5, quad[::-1]))
        self.assertFalse(icone._dentro(15, 5, quad))
        self.assertFalse(icone._dentro(5, 15, quad))

    def test_gera_arquivo(self):
        with tempfile.TemporaryDirectory() as d:
            alvo = Path(d) / "i.ico"
            alvo.write_bytes(icone.ico((16,)))
            self.assertEqual(struct.unpack("<HHH", alvo.read_bytes()[:6]), (0, 1, 1))


class PaginasTests(unittest.TestCase):
    def test_pagina_usa_o_desenho_unico(self):
        self.assertIn(marca_piu.SIMBOLO, PAGINA)
        self.assertIn(marca_piu.CORE, PAGINA)
        self.assertIn("<title>Piu Core</title>", PAGINA)
        self.assertIn('<use href="#i-piu-core"/>', PAGINA)
        self.assertNotIn("Cut<b>Flow</b>", PAGINA)

    def test_login_usa_o_desenho_unico(self):
        fonte = Path(login_page.__file__).read_text(encoding="utf-8")
        self.assertIn(marca_piu.SIMBOLO, fonte)
        self.assertIn(marca_piu.CORE, fonte)
        self.assertIn("Piu Core", fonte)
        self.assertNotIn("Cut" + "Flow", fonte)
        self.assertNotIn("#38bdf8", login_page.CSS)    # sem o azul do Piu Core

    def test_login_com_montserrat_servida_pelo_servidor(self):
        self.assertIn('url("/piu-montserrat.woff")', login_page.CSS)
        self.assertTrue((RAIZ / "piu-montserrat.woff").read_bytes().startswith(b"wOFF"))


class TemaPiuCoreTests(unittest.TestCase):
    def ids_do_app(self):
        bloco = re.search(r"const TEMAS=\[(.*?)\];", APP, re.S).group(1)
        return re.findall(r"\{id:'(\w*)'", bloco)

    def test_id_esta_nos_tres_lugares(self):
        ids = [i for i in self.ids_do_app() if i]
        self.assertIn("piucore", ids)
        tema = TEMA.read_text(encoding="utf-8")
        regex = re.search(r"\^\(([^)]*)\)\$/\.test\(t\)", tema).group(1).split("|")
        self.assertEqual(sorted(regex), sorted(ids))     # a regex do tema.js aceita todos os temas do app, e só eles
        barra = re.search(r"\{lima:[^}]*\}\[t\]", tema).group(0)
        for i in ids:
            self.assertIn(i + ":'#", barra, i)           # cada tema tem a cor da barra do navegador
        self.assertLess(PAGINA.index('<script src="/tema.js"></script>'), PAGINA.index("<style"))   # síncrono, antes do 1º desenho
        for i in ids:
            self.assertRegex(PAGINA, r'html\[data-tema="%s"\]\{' % i)

    def test_tokens_do_piu_core_seguem_o_manual(self):
        css = re.search(r'html\[data-tema="piucore"\]\{([^}]*)\}', PAGINA).group(1)
        tokens = dict(p.split(":", 1) for p in css.split(";") if ":" in p)
        esperado = {"--bg": "#ebebeb", "--sf": "#ffffff", "--tx": "#000000", "--mu": "#58585b", "--ln": "#dad9d9",
                    "--ac": "#000000", "--on": "#ffffff", "--ok": "#2f6b4f", "--warn": "#9a6a12", "--bad": "#a33a2f",
                    "--r": "0", "--r2": "0", "--r3": "0", "--pill": "0"}
        for k, v in esperado.items():
            self.assertEqual(tokens[k], v, k)
        self.assertIn("color-scheme:light", css)
        self.assertTrue(tokens["--sans"].startswith('"Montserrat"'))

    def test_cartao_do_tema_bate_com_os_tokens(self):
        cartao = re.search(r"\{id:'piucore',nome:'Piu Core',cores:\[([^\]]*)\],bar:'([^']*)'\}", APP)
        self.assertEqual(re.findall(r"'(#\w+)'", cartao.group(1)), ["#ebebeb", "#58585b", "#000000", "#000000"])
        self.assertEqual(cartao.group(2), "#ebebeb")

    def test_montserrat_declarada_so_para_o_servidor_local(self):
        self.assertIn('src:url("/piu-montserrat.woff") format("woff")', PAGINA)
        self.assertNotIn("fonts.googleapis.com", PAGINA)

    def test_outros_temas_continuam_sem_montserrat_nem_raio_zero(self):
        for tema in ("lima", "claro"):
            css = re.search(r'html\[data-tema="%s"\]\{([^}]*)\}' % tema, PAGINA).group(1)
            self.assertNotIn("Montserrat", css)
            self.assertNotIn("--r:0", css)


if __name__ == "__main__":
    unittest.main()
