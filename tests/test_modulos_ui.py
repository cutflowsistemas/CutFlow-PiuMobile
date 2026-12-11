"""Página: todo módulo de fábrica aparece na tela Usuários, nas abas de quem tem acesso limitado e tem ícone da marca;
a regra de esconder telas (index.html) deixa à mostra só o que cada perfil pode abrir."""
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import usuarios

APP = (RAIZ / "app.js").read_text(encoding="utf-8")
PAGINA = (RAIZ / "index.html").read_text(encoding="utf-8")
MARCA = RAIZ / "docs" / "marca" / "svg"
# id da <section> que cada módulo monta dentro de .mid
TELAS = {"producao": "prdboard", "demandas": "dmboard", "custos": "cuboard", "indicadores": "iboard", "fiscal": "fiscalboard"}
DO_CHAO = {"producao", "demandas"}


def const(nome: str) -> str:
    return re.search(r"(?s)const %s=(.*?);\r?\n" % nome, APP).group(1)


class MapasDoAppTests(unittest.TestCase):
    def test_todo_modulo_de_fabrica_tem_rotulo_grupo_icone_e_aba(self):
        grupo = re.search(r"\['Módulos de fábrica',\[([^\]]*)\]\]", const("U_GRP")).group(1)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", grupo)), usuarios.LOCAIS)
        icones = re.search(r"uIc\('i-'\+\(\{([^}]*)\}\[k\]", APP).group(1)
        for m in usuarios.LOCAIS:
            self.assertRegex(const("U_ROT"), r"\b%s:\['[^']+','[^']+'\]" % m)
            self.assertRegex(const("OPER_ROT"), r"\b%s:'[^']+'" % m)
            icone = re.search(r"\b%s:'(\w+)'" % m, icones).group(1)
            self.assertIn('<symbol id="i-%s"' % icone, PAGINA)
        self.assertRegex(const("U_ROT"), r"\bfiscal:\['Fiscal',")
        self.assertRegex(const("OPER_ROT"), r"\bfiscal:'\S+ Fiscal'")

    def test_aparelho_do_chao_so_producao_e_demandas(self):
        self.assertEqual(set(re.findall(r"\['(\w+)',", const("OPER_TELAS"))), DO_CHAO)
        chao = re.search(r'data-uq="([\w,]+)" data-chao="1"', APP).group(1)
        self.assertEqual(set(chao.split(",")), DO_CHAO)


class TelasPorPerfilTests(unittest.TestCase):
    def seletores(self):
        """Seletores das regras [data-papel…]{display:none!important}."""
        css = re.sub(r"(?s)/\*.*?\*/", "", PAGINA)
        grupos = re.findall(r"([^{}]*\[data-papel[^{}]*)\{display:none!important\}", css)
        return [s.strip() for g in grupos for s in g.split(",")]

    def regras_da_mid(self, papel):
        """Os :not(...) de cada regra "[data-papel] .mid>..." que vale para o perfil."""
        out = []
        for s in self.seletores():
            m = re.fullmatch(r'\[data-papel(?:="(\w+)")?\] \.mid>((?::not\([#.][\w-]+\))+)', s)
            if m and m.group(1) in (None, papel):
                out.append(set(re.findall(r"\(([#.][\w-]+)\)", m.group(2))))
        self.assertTrue(out, "nenhuma regra de .mid para " + papel)
        return out

    def escondidas(self, papel):
        fora = set()
        for livres in self.regras_da_mid(papel):
            fora |= {t for t in list(TELAS.values()) + ["planboard", "prodboard", "board"] if "#" + t not in livres}
        return fora

    def modulo_novo_escondido(self, papel):
        """Tela de módulo fora das listas do núcleo (docs/MODULOS.md): só a classe modulo-tela a deixa à mostra."""
        return any(".modulo-tela" not in livres for livres in self.regras_da_mid(papel))

    def test_chao_so_ve_producao_e_demandas(self):
        visiveis = set(TELAS.values()) - self.escondidas("operador")
        self.assertEqual(visiveis, {TELAS[m] for m in DO_CHAO})

    def test_limitado_ve_toda_tela_de_modulo_e_nenhuma_do_nucleo(self):
        fora = self.escondidas("limitado")
        self.assertEqual(set(TELAS.values()) & fora, set())
        self.assertLessEqual({"planboard", "prodboard", "board"}, fora)
        self.assertEqual(set(TELAS), set(usuarios.LOCAIS))

    def test_modulo_novo_aparece_no_limitado_e_nao_no_chao(self):
        self.assertFalse(self.modulo_novo_escondido("limitado"))
        self.assertTrue(self.modulo_novo_escondido("operador"))

    def test_nenhuma_tela_da_pagina_usa_a_classe_de_modulo_novo(self):
        """Tela do núcleo com essa classe apareceria para quem só tem acesso a módulos."""
        self.assertNotRegex(PAGINA, r"""class=["'][^"']*\bmodulo-tela\b""")

    def test_a_moldura_do_programa_some_nos_dois_perfis(self):
        for moldura in (".rail", ".top", ".panel"):
            self.assertIn("[data-papel] " + moldura, self.seletores())

    def test_css_de_modulo_nao_desfaz_o_esconder(self):
        """Nenhuma folha de módulo força a tela de volta: nada de mostrar uma tela com display !important (fora da impressão)
        nem display em seletor de [data-papel]."""
        folhas = [f for m in usuarios.LOCAIS for f in (RAIZ / "local" / m).glob("*.css")]
        self.assertIn(RAIZ / "local" / "fiscal" / "fiscal-fontes.css", folhas)
        telas = re.compile("#(?:%s)\\b" % "|".join(TELAS.values()))
        for folha in folhas:
            for seletor, corpo in regras_de_tela(folha.read_text(encoding="utf-8")):
                if "[data-papel" in seletor.replace(":not([data-papel])", ""):
                    self.assertNotRegex(corpo, r"\bdisplay\s*:", "%s: %s" % (folha.name, seletor))
                if telas.search(re.sub(r":not\([^()]*\)", "", seletor)):
                    self.assertNotRegex(corpo, r"\bdisplay\s*:(?!\s*none)[^;]*!important", "%s: %s" % (folha.name, seletor))

    def test_o_leitor_de_css_pula_so_a_impressao(self):
        css = "/* x{display:none} */a{b:1}@media print{c{d:2}e{f:3}}@media (max-width:9px){g{h:4}}i{j:5}"
        self.assertEqual(list(regras_de_tela(css)), [("a", "b:1"), ("g", "h:4"), ("i", "j:5")])


def regras_de_tela(css: str):
    """(seletor, declarações) de cada regra fora de @media print."""
    css = re.sub(r"(?s)/\*.*?\*/", "", css)
    pilha, inicio = [], 0
    for m in re.finditer(r"[{};]", css):
        if m.group() == "{":
            pilha.append(css[inicio:m.start()].strip())
            inicio = m.end()
        elif m.group() == "}":
            cabeca = pilha.pop()
            if not cabeca.startswith("@") and not any(p.startswith("@media print") for p in pilha):
                yield cabeca, css[inicio:m.start()].strip()
            inicio = m.end()
        elif not pilha or pilha[-1].startswith("@"):
            inicio = m.end()   # @import e afins


@unittest.skipUnless(MARCA.is_dir(), "cópia sem docs/ (mutação)")
class IconesDaMarcaTests(unittest.TestCase):
    def test_cada_modulo_tem_icone_no_mesmo_estilo(self):
        ns = "{http://www.w3.org/2000/svg}"
        estilo = ET.parse(MARCA / "modulo-custos.svg").getroot().find(ns + "style").text
        for m in usuarios.LOCAIS:
            raiz = ET.parse(MARCA / ("modulo-%s.svg" % m)).getroot()
            self.assertEqual((raiz.get("viewBox"), raiz.get("width"), raiz.get("height")), ("0 0 48 48", "512", "512"), m)
            self.assertEqual(raiz.find(ns + "style").text, estilo, m)
            formas = [e for e in raiz if e.tag != ns + "style"]
            self.assertEqual((formas[0].tag, formas[0].get("class"), formas[0].get("rx")), (ns + "rect", "t", "12"), m)
            self.assertTrue({"a", "l"} <= {e.get("class") for e in formas}, m)
            self.assertTrue(all(e.get("class") in ("t", "l", "a", "al", "d") for e in formas), m)


if __name__ == "__main__":
    unittest.main()
