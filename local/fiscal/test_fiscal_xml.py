"""Leitura dos XMLs fiscais: o leitor genérico, NF-e, NFC-e, CT-e, NFS-e nacional e eventos de cancelamento.

Porte dos casos de leitura de engine.test.ts, nfse.test.ts, units.test.ts (CT-e) e security.test.ts (DOCTYPE).
Os valores esperados foram conferidos no leitor original (fast-xml-parser 5.12.0 + nfe-parser.ts) pelo Node.
"""
import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))

from fiscal_apoio import cnpj

import fiscal_nfe as nfe
import fiscal_nfse as nfse_mod
import fiscal_num as num
import fiscal_xml as fx

CLIENTE = cnpj("112223330001")
FORN = cnpj("112233440001")
CHAVE = "41261011223344000186550010000042361000332370"


def ms(texto):
    return num.parse_date(texto)


# ---------- NF-e ----------

IBSCBS = ("<IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib><gIBSCBS><vBC>90.65</vBC>"
          "<gIBSUF><pIBSUF>0.1000</pIBSUF><vIBSUF>0.09</vIBSUF></gIBSUF>"
          "<gIBSMun><pIBSMun>0.0500</pIBSMun><vIBSMun>0.05</vIBSMun></gIBSMun><vIBS>0.14</vIBS>"
          "<gCBS><pCBS>0.9000</pCBS><vCBS>0.82</vCBS></gCBS></gIBSCBS></IBSCBS>")
ICMS00 = "<ICMS00><orig>0</orig><CST>00</CST><vBC>100.00</vBC><pICMS>12.00</pICMS><vICMS>12.00</vICMS></ICMS00>"


def det(n=1, icms=ICMS00, ibscbs=IBSCBS, qcom="2.0000"):
    return ('<det nItem="%d"><prod><cProd>007</cProd><xProd>Cadeira &amp; mesa</xProd><NCM>09401610</NCM>'
            "<CFOP>5102</CFOP><uCom>UN</uCom><qCom>%s</qCom><vUnCom>50.00</vUnCom><vProd>100.00</vProd></prod>"
            "<imposto><ICMS>%s</ICMS><PIS><PISAliq><CST>01</CST><vPIS>1.65</vPIS></PISAliq></PIS>"
            "<COFINS><COFINSAliq><CST>02</CST><vCOFINS>7.60</vCOFINS></COFINSAliq></COFINS>%s</imposto></det>"
            % (n, qcom, icms, ibscbs))


IDE = ("<ide><cUF>41</cUF><natOp>VENDA</natOp><mod>55</mod><serie>001</serie><nNF>4236</nNF>"
       "<dhEmi>2026-10-20T10:00:00-03:00</dhEmi><dhSaiEnt>2026-10-21T08:30:00-03:00</dhSaiEnt><tpNF>1</tpNF></ide>")
EMIT = ("<emit><CNPJ>%s</CNPJ><xNome>Fornecedor</xNome><enderEmit><xLgr>Rua A</xLgr><nro>10</nro><xCpl>Sala 2</xCpl>"
        "<xBairro>Centro</xBairro><cMun>4115200</cMun><xMun>Maringá</xMun><UF>PR</UF><CEP>87000000</CEP></enderEmit>"
        "<IE>0012</IE><CRT>3</CRT></emit>" % FORN)
DEST = ("<dest><CNPJ>%s</CNPJ><xNome>Cliente</xNome><enderDest><cMun>4106902</cMun><xMun>Curitiba</xMun>"
        "<UF>PR</UF></enderDest><IE>99</IE></dest>" % CLIENTE)
TOTAL = ("<total><ICMSTot><vBC>100.00</vBC><vICMS>12.00</vICMS><vProd>100.00</vProd><vFrete>1.00</vFrete>"
         "<vSeg>2.00</vSeg><vDesc>3.00</vDesc><vIPI>4.00</vIPI><vPIS>1.65</vPIS><vCOFINS>7.60</vCOFINS>"
         "<vOutro>5.00</vOutro><vNF>109.00</vNF></ICMSTot><IBSCBSTot><gIBS><vIBS>0.14</vIBS></gIBS>"
         "<gCBS><vCBS>0.82</vCBS></gCBS></IBSCBSTot></total>"
         "<transp><modFrete>9</modFrete></transp><infAdic><infCpl> Pedido 123 </infCpl></infAdic>")
PROT = ("<protNFe><infProt><chNFe>%s</chNFe><dhRecbto>2026-10-20T10:01:00-03:00</dhRecbto>"
        "<nProt>141260000004236</nProt><cStat>100</cStat></infProt></protNFe>" % CHAVE)


def inf_nfe(corpo, chave=CHAVE):
    return '<NFe><infNFe Id="NFe%s" versao="4.00">%s</infNFe></NFe>' % (chave, corpo)


def nota(dets=None, ide=IDE, emit=EMIT, dest=DEST, total=TOTAL, prot=PROT, chave=CHAVE):
    corpo = ide + emit + dest + (det() if dets is None else dets) + total
    return ('<?xml version="1.0" encoding="UTF-8"?><nfeProc versao="4.00" xmlns="http://www.portalfiscal.inf.br/nfe">'
            "%s%s</nfeProc>" % (inf_nfe(corpo, chave), prot))


def ler(xml):
    return nfe.parse_fiscal_xml(xml)


# ---------- CT-e ----------

CNPJ_TRANSP = "11222333000181"
CNPJ_CLI = "22333444000190"
CHAVE_CTE = "41261011222333000181570010000001231000001234"


def cte(extra="", dest=None):
    if dest is None:
        dest = ("<dest><CNPJ>%s</CNPJ><xNome>Cliente Beta</xNome><enderDest><xLgr>Rua B</xLgr><cMun>4106902</cMun>"
                "<xMun>Curitiba</xMun><UF>PR</UF></enderDest></dest>" % CNPJ_CLI)
    return """<?xml version="1.0"?>
<cteProc xmlns="http://www.portalfiscal.inf.br/cte" versao="4.00"><CTe><infCte Id="CTe%s" versao="4.00">
<ide><cUF>41</cUF><CFOP>6353</CFOP><natOp>Prestação de serviço de transporte</natOp><mod>57</mod><serie>1</serie><nCT>123</nCT><dhEmi>2026-10-20T10:00:00-03:00</dhEmi></ide>
<compl><xObs>Observação do frete</xObs></compl>
<emit><CNPJ>%s</CNPJ><IE>123</IE><xNome>Transportadora Alfa</xNome><enderEmit><xLgr>Rua A</xLgr><nro>1</nro><xBairro>Centro</xBairro><cMun>4115200</cMun><xMun>Maringá</xMun><CEP>87000000</CEP><UF>PR</UF></enderEmit></emit>
%s
<vPrest><vTPrest>1500.00</vTPrest></vPrest>
<imp><ICMS><ICMS00><CST>00</CST><vBC>1500.00</vBC><vICMS>180.00</vICMS></ICMS00></ICMS>%s</imp>
</infCte></CTe><protCTe><infProt><nProt>141260000000001</nProt><cStat>100</cStat><dhRecbto>2026-10-20T10:01:00-03:00</dhRecbto></infProt></protCTe></cteProc>""" % (
        CHAVE_CTE, CNPJ_TRANSP, dest, extra)


# ---------- NFS-e ----------

PREST = cnpj("778899110001")
CHAVE_NFSE = "4115200" + "2" + PREST + "0000000000501" + "2610" + "003967" + "0000"


def nfse(valores="<vBC>1000.00</vBC><pAliqAplic>5.00</pAliqAplic><vISSQN>50.00</vISSQN><vTotalRet>65.00</vTotalRet>"
                 "<vLiq>935.00</vLiq>",
         v_servico="<vServPrest><vServ>1000.00</vServ></vServPrest>",
         trib_mun="<tribISSQN>1</tribISSQN><tpRetISSQN>2</tpRetISSQN><pAliq>5.00</pAliq>",
         trib_fed="<vRetIRRF>15.00</vRetIRRF>", simples="1", ibs=None, data="<dhEmi>2026-10-15T10:00:00-03:00</dhEmi>",
         inf_extra="<xTribNac>Consultoria</xTribNac>"):
    if ibs is None:
        ibs = "<IBSCBS><cIndOp>100301</cIndOp><gIBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib></gIBSCBS></IBSCBS>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?><NFSe xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.00">'
        '<infNFSe Id="NFS%s"><xLocEmi>Maringá</xLocEmi><nNFSe>501</nNFSe><cLocIncid>4115200</cLocIncid>'
        "<xLocIncid>Maringá</xLocIncid>%s<cStat>100</cStat><dhProc>2026-10-15T10:05:00-03:00</dhProc>"
        "<nDFSe>000000501</nDFSe><emit><CNPJ>%s</CNPJ><IM>12345</IM><xNome>Consultoria Alfa</xNome><enderNac>"
        "<xLgr>Rua das Flores</xLgr><nro>100</nro><xBairro>Centro</xBairro><cMun>4115200</cMun><UF>PR</UF>"
        "<CEP>87000000</CEP></enderNac></emit><valores>%s</valores>%s<DPS versao=\"1.00\"><infDPS Id=\"DPS1\">%s"
        "<serie>1</serie><dCompet>2026-10-15</dCompet><prest><CNPJ>%s</CNPJ><regTrib><opSimpNac>%s</opSimpNac>"
        "</regTrib></prest><toma><CNPJ>%s</CNPJ><xNome>Empresa Exemplo</xNome><end><endNac><cMun>4115200</cMun>"
        "<CEP>87000001</CEP></endNac><xLgr>Av. Brasil</xLgr><nro>500</nro><xBairro>Zona 1</xBairro></end></toma>"
        "<serv><locPrest><cLocPrestacao>4106902</cLocPrestacao></locPrest><cServ><cTribNac>170101</cTribNac>"
        "<cTribMun>007</cTribMun><xDescServ>Consultoria mensal</xDescServ><cNBS>114022000</cNBS></cServ></serv>"
        "<valores>%s<trib><tribMun>%s</tribMun><tribFed>%s</tribFed></trib></valores></infDPS></DPS></infNFSe></NFSe>"
        % (CHAVE_NFSE, inf_extra, PREST, valores, ibs, data, PREST, simples, CLIENTE, v_servico, trib_mun, trib_fed))


# ======================================================================================================


class SegurancaTests(unittest.TestCase):
    RECUSA = "XML com DOCTYPE/ENTITY não é aceito."

    def recusa(self, xml, mensagem):
        for funcao in (fx.assert_safe_xml, fx.parse_xml, nfe.parse_fiscal_xml):
            with self.assertRaises(ValueError) as pego:
                funcao(xml)
            self.assertEqual(str(pego.exception), mensagem, funcao.__name__)

    def test_billion_laughs_e_xxe_sao_recusados(self):
        self.recusa('<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
                    "<nfeProc><NFe>&b;</NFe></nfeProc>", self.RECUSA)
        self.recusa('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><NFe>&e;</NFe>',
                    self.RECUSA)

    def test_qualquer_caixa_e_em_qualquer_lugar(self):
        for xml in ("<!doctype html><NFe/>", "<NFe><!EnTiTy x 'y'></NFe>", "<NFe><!-- <!DOCTYPE --></NFe>",
                    "<NFe><![CDATA[<!ENTITY]]></NFe>"):
            self.recusa(xml, self.RECUSA)

    def test_letras_unicode_parecidas_nao_contam(self):
        # o /i do JavaScript não iguala "İ" a "I"; o do Python, sem re.ASCII, igualaria
        fx.assert_safe_xml("<a><!-- <!ENTİTY --></a>")

    def test_limite_de_tamanho(self):
        no_limite = "<a>" + "x" * (fx.MAX_XML_CHARS - 7) + "</a>"
        self.assertEqual(len(no_limite), 5 * 1024 * 1024)
        fx.assert_safe_xml(no_limite)
        self.recusa(no_limite + " ", "XML grande demais.")

    def test_limite_conta_como_o_javascript_em_utf16(self):
        fx.assert_safe_xml("\U0001F600" * (fx.MAX_XML_CHARS // 2))
        self.recusa("\U0001F600" * (fx.MAX_XML_CHARS // 2) + "a", "XML grande demais.")

    def test_tamanho_e_conferido_antes_do_doctype(self):
        self.recusa("<!DOCTYPE a>" + " " * fx.MAX_XML_CHARS, "XML grande demais.")

    def test_declaracao_com_d_maiusculo_nao_passa(self):
        with self.assertRaisesRegex(ValueError, "^Invalid Tag instead of DOCTYPE$"):
            fx.parse_xml("<a><!Dado></a>")


class LeitorTests(unittest.TestCase):
    def xml(self, texto):
        return fx.parse_xml(texto)

    def test_prefixo_de_namespace_sai_de_tags_e_atributos(self):
        self.assertEqual(
            self.xml('<n:a xmlns="u" xmlns:n="v" n:id="1" x:y:z="2"><n:b>t</n:b><x:y:w/></n:a>'),
            {"a": {"b": "t", "y:w": "", "@id": "1", "@x:y:z": "2"}})

    def test_valores_sao_texto_e_perdem_os_espacos_das_pontas(self):
        self.assertEqual(self.xml("<a><cst>000</cst><n> 1.50 </n><v>true</v></a>"),
                         {"a": {"cst": "000", "n": "1.50", "v": "true"}})
        # espaços do JavaScript: U+00A0 e U+FEFF saem; U+0085 fica
        self.assertEqual(self.xml("<a> ﻿\u0085 x \u0085\n\t</a>"), {"a": "\u0085 x \u0085"})

    def test_atributos(self):
        self.assertEqual(self.xml("""<a x=" 1 " y='2>3' solto z = "&lt;" x2="a\tb">t</a>"""),
                         {"a": {"#text": "t", "@x": "1", "@y": "2>3", "@z": "<", "@x2": "a\tb"}})
        self.assertEqual(self.xml('<a x="1" x="2"/>'), {"a": {"@x": "2"}})
        self.assertEqual(self.xml('<a /n:k="1" >t</a>'), {"a": {"#text": "t", "@/k": "1"}})
        self.assertEqual(self.xml('<a\nx="1"\t/>'), {"a": {"@x": "1"}})
        self.assertEqual(self.xml('<p:a x="1"/><p:b ></p:b><p:c/>'), {"a": {"@x": "1"}, "b": "", "c": ""})

    def test_entidades_do_xml_sao_decodificadas_uma_vez(self):
        self.assertEqual(self.xml("<a>&amp;&lt;&gt;&quot;&apos;</a>"), {"a": "&<>\"'"})
        self.assertEqual(self.xml("<a>&amp;lt; &&amp; &nbsp; &; &amp</a>"), {"a": "&lt; && &nbsp; &; &amp"})
        self.assertEqual(self.xml("<a>&#38;</a>"), {"a": "&#38;"})

    def test_referencias_numericas_ficam_literais_e_as_proibidas_somem(self):
        self.assertEqual(self.xml("<a>&#65;&#x41;&#9;&#x110000;&#abc;&#x;&#0x;&#-1;</a>"),
                         {"a": "&#65;&#x41;&#9;&#x110000;&#abc;&#x;&#-1;"})
        self.assertEqual(self.xml("<a>[&#0;&#1;&#x1F;&#xD800;&#xDFFF;&# 1;&#1z;&#x0x1;]</a>"), {"a": "[]"})
        self.assertEqual(self.xml("<a>&#1;</a>"), {"a": ""})
        self.assertEqual(self.xml('<?xml version="1.1"?><a>&#1;&#0;</a>')["a"], "&#1;")
        self.assertEqual(self.xml('<?xml version="1.0"?><a>&#1;</a>')["a"], "")

    def test_janela_de_32_caracteres_da_entidade(self):
        longa, demais = "&#" + "0" * 30 + "1;", "&#" + "0" * 31 + "1;"
        self.assertEqual(self.xml("<a>[%s]</a>" % longa), {"a": "[]"})
        self.assertEqual(self.xml("<a>[%s]</a>" % demais), {"a": "[%s]" % demais})

    def test_cdata_nao_apara_nem_decodifica(self):
        self.assertEqual(self.xml("<a><![CDATA[ <b>&amp; ]]></a>"), {"a": " <b>&amp; "})
        self.assertEqual(self.xml("<a> x <![CDATA[y]]> z </a>"), {"a": "xyz"})
        self.assertEqual(self.xml("<a><![CDATA[]]></a>"), {"a": ""})
        self.assertEqual(self.xml("<a><![x]]>fim</a>"), {"a": "]]>fifim"})   # limites trocados, como o substring do JS

    def test_repetidas_viram_lista_e_det_e_infq_sempre(self):
        self.assertEqual(self.xml("<a><b>1</b><b>2</b><b/><c/></a>"), {"a": {"b": ["1", "2", ""], "c": ""}})
        self.assertEqual(self.xml("<a><det/><infQ><q>1</q></infQ></a>"), {"a": {"det": [""], "infQ": [{"q": "1"}]}})
        self.assertEqual(self.xml("<det>1</det><det>2</det>"), {"det": ["1", "2"]})

    def test_comentario_nao_corta_o_texto_e_conteudo_misto(self):
        self.assertEqual(self.xml("<a>ab<!-- <x> -->cd</a>"), {"a": "abcd"})
        self.assertEqual(self.xml("<a> um <b/> dois </a>"), {"a": {"b": "", "#text": "umdois"}})
        self.assertEqual(self.xml("<a><?pi x='1'?></a>"), {"a": {"?pi": {"@x": "1"}}})
        self.assertEqual(self.xml("<a><?>t</a>"), {"a": {"": "", "#text": "t"}})

    def test_declaracao_bom_e_fim_de_linha(self):
        doc = self.xml('﻿<?xml version="1.0" encoding="UTF-8"?>\r\n<a>l1\r\nl2\rl3</a>\r\n')
        self.assertEqual(doc, {"?xml": {"@version": "1.0", "@encoding": "UTF-8"}, "a": "l1\nl2\nl3"})
        self.assertEqual(self.xml("﻿<a/>"), {"a": ""})

    def test_leitor_tolerante(self):
        self.assertEqual(self.xml("<a><b>1</c></a>"), {"a": {"b": "1"}})
        self.assertEqual(self.xml("<a><b>1</b><c>cortado"), {"a": {"b": "1", "c": ""}})
        self.assertEqual(self.xml("</x></a><a/>sobra"), {"a": ""})
        self.assertEqual(self.xml("solto</x><a/>"), {"a": "", "#text": "solto"})
        self.assertEqual(self.xml("antes<a/>depois"), {"a": ""})
        self.assertEqual(self.xml(""), {})
        self.assertEqual(self.xml("isto não é XML"), {})

    def test_erros_do_leitor_com_o_texto_da_biblioteca(self):
        for xml, mensagem in (
                ("<a><?pi </a>", "Pi Tag is not closed."),
                ("<a></a", "Closing Tag is not closed."),
                ("<a><!-- x</a>", "Comment is not closed."),
                ("<a><![CDATA[x</a>", "CDATA is not closed."),
                ("<a><#text></a>", "Invalid tag name: #text"),
                ("<a><n:#text></a>", "Invalid tag name: #text"),
                ('<a x=">', 'readTagExp returned undefined at position 0. Context: "<a x=">"'),
        ):
            with self.subTest(xml=xml), self.assertRaises(ValueError) as pego:
                self.xml(xml)
            self.assertEqual(str(pego.exception), mensagem)

    def test_posicao_e_trecho_do_erro_contam_em_utf16(self):
        antes = "\U0001F600" * 40
        with self.assertRaises(ValueError) as pego:
            self.xml(antes + "<b " + "y" * 60)
        self.assertEqual(str(pego.exception), 'readTagExp returned undefined at position 80. Context: "%s<b %s"'
                         % ("\U0001F600" * 25, "y" * 47))

    def test_nomes_perigosos(self):
        self.assertEqual(self.xml("<a><toString>1</toString><n:valueOf/></a>"),
                         {"a": {"__toString": "1", "__valueOf": ""}})
        for xml, nome in (("<constructor/>", "constructor"), ("<a></prototype>", "prototype"),
                          ("<n:__proto__>", "__proto__")):
            with self.subTest(xml=xml), self.assertRaises(ValueError) as pego:
                self.xml(xml)
            self.assertEqual(str(pego.exception), '[SECURITY] Invalid name: "%s" is a reserved JavaScript keyword that '
                                                  "could cause prototype pollution" % nome)

    def test_limite_de_aninhamento(self):
        doc = self.xml("<a>" * 101 + "<b/>")
        for _ in range(101):
            doc = doc["a"]
        self.assertEqual(doc, {"b": ""})
        with self.assertRaisesRegex(ValueError, "^Maximum nested tags exceeded$"):
            self.xml("<a>" * 102)

    def test_entrada_hostil_grande_termina_rapido(self):
        inicio = __import__("time").perf_counter()
        n = 200_000
        self.assertEqual(self.xml("<a>" + "x<!---->" * n + "</a>"), {"a": "x" * n})
        self.assertEqual(len(self.xml("<r>" + "<b/>" * n + "</r>")["r"]["b"]), n)
        self.assertEqual(self.xml("<a>" + "&" * n + "</a>"), {"a": "&" * n})
        for xml in ("<a " + "x" * 4_000_000, "<a " + '""' * 1_000_000, "<?a " + "?" * 4_000_000):
            with self.assertRaises(ValueError):
                self.xml(xml)
        self.assertLess(__import__("time").perf_counter() - inicio, 30)

    def test_acesso_e_conversao_como_no_javascript(self):
        self.assertEqual(fx.get({"a": "1"}, "a"), "1")
        for alvo in (None, "texto", ["a"]):
            self.assertIsNone(fx.get(alvo, "a"))
        self.assertEqual(fx.prop("texto", "a"), None)
        with self.assertRaisesRegex(ValueError, r"^Cannot read properties of undefined \(reading 'ide'\)$"):
            fx.prop(None, "ide")
        self.assertEqual(fx.js_text(["1", {"a": "2"}, ["3", ""]]), "1,[object Object],3,")
        self.assertEqual([fx.truthy(v) for v in (None, "", "0", {}, [""])], [False, False, True, True, True])

    def test_ordem_das_chaves_como_no_javascript(self):
        self.assertEqual(list(fx.keys({"b": 1, "10": 1, "a": 1, "2": 1, "01": 1})), ["2", "10", "b", "a", "01"])
        self.assertEqual(list(fx.keys(["x", "y"])), [0, 1])


class DetalhesDoLeitorTests(unittest.TestCase):
    def test_nomes_perigosos_ganham_prefixo(self):
        for nome in ("hasOwnProperty", "toString", "valueOf", "__defineGetter__", "__defineSetter__",
                     "__lookupGetter__", "__lookupSetter__"):
            self.assertEqual(fx.parse_xml("<a><%s>1</%s></a>" % (nome, nome)), {"a": {"__" + nome: "1"}}, nome)

    def test_referencias_numericas_proibidas_somem_e_as_outras_ficam(self):
        for some in ("&#0;", "&#1;", "&#31;", "&#xD800;", "&#xDFFF;", "&#X1F;"):
            self.assertEqual(fx.parse_xml("<a>x%sy</a>" % some), {"a": "xy"}, some)
        for fica in ("&#9;", "&#32;", "&#xE000;", "&#57344;", "&#233;"):
            self.assertEqual(fx.parse_xml("<a>x%sy</a>" % fica), {"a": "x%sy" % fica}, fica)

    def test_dois_pontos_no_comeco_do_nome(self):
        self.assertEqual(fx.parse_xml("<:a>1</:a>"), {"a": "1"})

    def test_ordem_das_chaves_e_o_ou_do_javascript(self):
        self.assertEqual(list(fx.keys({"b": 1, "9": 2})), ["9", "b"])
        self.assertEqual(list(fx.keys({"b": 1, "0": 2})), ["0", "b"])
        self.assertEqual(list(fx.keys({"x": 1, "999999999": 2, "10": 3})), ["10", "999999999", "x"])
        self.assertEqual(fx.first_truthy(None, ""), "")
        self.assertIsNone(fx.first_truthy("", None))
        self.assertEqual(fx.first_truthy("", "a", "b"), "a")


class ValoresDasNotasTests(unittest.TestCase):
    def test_nfse_vale_o_que_a_nfse_calculou(self):
        valores = ("<vBC>900.00</vBC><pAliqAplic>3.00</pAliqAplic><vISSQN>27.00</vISSQN><vTotalRet>40.00</vTotalRet>"
                   "<vLiq>910.50</vLiq>")
        s = nfe.parse_fiscal_xml(nfse(valores=valores))["nfse"]
        self.assertEqual((s["issBase"], s["issRate"], s["issValue"], s["retentionsTotal"], s["netValue"]),
                         (900.0, 3.0, 27.0, 40.0, 910.5))

    def test_nfse_endereco_nacional_na_frente_de_outro_e_sem_o_grupo_nacional(self):
        com_outro = nfse().replace("<end><endNac>", "<end><x><cMun>999</cMun><CEP>999</CEP></x><endNac>")
        toma = nfe.parse_fiscal_xml(com_outro)["recipient"]
        self.assertEqual((toma["cityCode"], toma["cep"]), ("4115200", "87000001"))
        solto = nfse().replace("<end><endNac><cMun>4115200</cMun><CEP>87000001</CEP></endNac>",
                               "<end><y><cMun>4106902</cMun><CEP>80000000</CEP></y>")
        toma = nfe.parse_fiscal_xml(solto)["recipient"]
        self.assertEqual((toma["cityCode"], toma["cep"]), ("4106902", "80000000"))

    def test_nfe_cabecalho_saida_e_ibs_total(self):
        item = ("<det nItem='1'><prod><CFOP>5102</CFOP></prod><imposto><IBSCBS><gIBSCBS><vIBS>0.50</vIBS>"
                "<gIBSUF><vIBSUF>0.10</vIBSUF></gIBSUF></gIBSCBS></IBSCBS></imposto></det>")
        xml = ("<NFe><infNFe Id='NFe1'><ide><mod>55</mod><serie>7</serie><nNF>3</nNF><natOp>Remessa</natOp>"
               "<dhEmi>2026-10-15T10:00:00-03:00</dhEmi><dSaiEnt>2026-10-16</dSaiEnt></ide><emit/>%s</infNFe></NFe>")
        p = nfe.parse_fiscal_xml(xml % item)
        self.assertEqual((p["series"], p["natOp"], p["items"][0]["vIbs"]), ("7", "Remessa", 0.5))
        self.assertEqual(p["exitAt"], nfe.parse_fiscal_xml(
            (xml % item).replace("dSaiEnt", "dhSaiEnt"))["exitAt"])
        self.assertIsNotNone(p["exitAt"])


class DatasTests(unittest.TestCase):
    def test_opt_date(self):
        self.assertEqual(fx.opt_date("2026-10-20T10:00:00-03:00"), 1_792_501_200_000)
        self.assertEqual(fx.opt_date(["2026-10-20"]), ms("2026-10-20"))
        for ruim in (None, "", "20/10/2026", "ontem", {"a": "1"}, ["2026-10-20", "2026-10-21"]):
            self.assertIsNone(fx.opt_date(ruim), ruim)

    def test_req_date(self):
        self.assertEqual(fx.req_date("1970-01-01", "Campo"), 0)
        for ruim in (None, "", "ontem"):
            with self.assertRaisesRegex(ValueError, "^Campo X ausente ou inválida no XML$"):
                fx.req_date(ruim, "Campo X")


class NfeTests(unittest.TestCase):
    def test_le_itens_ibs_cbs_e_mantem_zeros_a_esquerda(self):
        d = ler(nota())
        i = d["items"][0]
        self.assertEqual(i, {
            "n": 1, "code": "007", "description": "Cadeira & mesa", "ncm": "09401610", "cfop": "5102", "unit": "UN",
            "qty": 2.0, "unitValue": 50.0, "total": 100.0, "icmsTable": "CST", "cstIcms": "00", "vIcms": 12.0,
            "cstPis": "01", "vPis": 1.65, "cstCofins": "02", "vCofins": 7.6, "hasIbsCbs": True, "cstIbsCbs": "000",
            "cClassTrib": "000001", "pIbs": 0.1 + 0.05, "vIbs": 0.14, "pCbs": 0.9, "vCbs": 0.82})
        self.assertIs(type(i["n"]), int)
        self.assertEqual(d["emitter"]["crt"], "3")

    def test_documento_completo(self):
        xml = nota()
        d = ler(xml)
        d.pop("items")
        self.assertEqual(d, {
            "kind": "documento", "model": "55", "key": CHAVE, "number": "4236", "series": "001", "tpNF": "1",
            "issuedAt": ms("2026-10-20T13:00:00Z"), "exitAt": ms("2026-10-21T11:30:00Z"), "natOp": "VENDA",
            "emitter": {"cnpj": FORN, "name": "Fornecedor", "city": "Maringá", "cityCode": "4115200", "uf": "PR",
                        "crt": "3", "street": "Rua A", "number": "10", "complement": "Sala 2", "district": "Centro",
                        "cep": "87000000", "ie": "0012"},
            "recipient": {"cnpj": CLIENTE, "name": "Cliente", "city": "Curitiba", "cityCode": "4106902", "uf": "PR",
                          "street": "", "number": "", "complement": "", "district": "", "cep": "", "ie": "99"},
            "total": 109.0, "vProd": 100.0, "vFrete": 1.0, "vSeg": 2.0, "vDesc": 3.0, "vOutro": 5.0, "vIpi": 4.0,
            "modFrete": "9", "additionalInfo": "Pedido 123", "protocolAt": ms("2026-10-20T13:01:00Z"), "vBc": 100.0,
            "vIcms": 12.0, "vPis": 1.65, "vCofins": 7.6, "vIbs": 0.14, "vCbs": 0.82, "cStat": "100",
            "protocol": "141260000004236", "xml": xml})

    def test_nfce_sem_protocolo_com_cpf(self):
        ide = ("<ide><mod>65</mod><serie>1</serie><nNF>7</nNF><dEmi>2026-09-01</dEmi><dSaiEnt>ontem</dSaiEnt>"
               "<tpNF>0</tpNF></ide>")
        d = ler(inf_nfe(ide + "<emit><CPF>12345678909</CPF></emit><dest><CPF>98765432100</CPF></dest>"))
        self.assertEqual((d["model"], d["tpNF"], d["key"]), ("65", "0", CHAVE))
        self.assertEqual((d["issuedAt"], d["exitAt"], d["protocolAt"]), (ms("2026-09-01"), None, None))
        self.assertEqual((d["emitter"]["cnpj"], d["recipient"]["cnpj"]), ("12345678909", "98765432100"))
        self.assertEqual((d["emitter"]["crt"], d["cStat"], d["protocol"], d["modFrete"]), (None, None, None, None))
        self.assertEqual((d["items"], d["total"], d["vIbs"], d["additionalInfo"]), ([], 0.0, 0.0, ""))

    def test_sem_destinatario_e_chave_vinda_do_protocolo(self):
        xml = nota(dest="").replace('<infNFe Id="NFe%s" versao="4.00">' % CHAVE, "<infNFe>")
        d = ler(xml)
        self.assertEqual(d["key"], CHAVE)
        self.assertEqual(set(d["recipient"].values()), {""})
        self.assertNotIn("crt", d["recipient"])
        self.assertNotIn("nfse", d)

    def test_tpnf_so_e_zero_quando_o_texto_e_zero(self):
        for texto, esperado in (("<tpNF>0</tpNF>", "0"), ("<tpNF>2</tpNF>", "1"), ("", "1")):
            self.assertEqual(ler(nota(ide=IDE.replace("<tpNF>1</tpNF>", texto)))["tpNF"], esperado)

    def test_icms_do_simples_e_itens_sem_imposto(self):
        itens = (det(1, "<ICMSSN102><orig>0</orig><CSOSN>102</CSOSN><CST>99</CST></ICMSSN102>", "")
                 + det(2, "", "<IBSCBS/>")
                 + det(3, "<ICMS00/>", "<IBSCBS><CST/></IBSCBS>")
                 + det(4, '<ICMS40 a="1"><orig>0</orig></ICMS40>')
                 + det(5, "texto")
                 + "<det/>")
        a, b, c, d, e, f = ler(nota(itens))["items"]
        self.assertEqual((a["icmsTable"], a["cstIcms"], a["hasIbsCbs"], a["vIcms"]), ("CSOSN", "102", False, 0.0))
        self.assertEqual((b["icmsTable"], b["cstIcms"], b["hasIbsCbs"]), (None, None, False))
        self.assertEqual((c["icmsTable"], c["hasIbsCbs"], c["cstIbsCbs"]), (None, True, None))
        self.assertEqual((d["icmsTable"], d["cstIcms"]), ("CST", None))
        self.assertEqual((e["icmsTable"], e["cstIcms"]), (None, None))
        self.assertEqual((f["n"], f["code"], f["qty"], f["icmsTable"], f["cstPis"]), (0, "", 0.0, None, None))

    def test_primeiro_grupo_de_imposto_ignora_atributos(self):
        d = ler(nota(det(1, "").replace("<ICMS></ICMS>", '<ICMS x="1"><ICMS40><CST>40</CST></ICMS40><ICMS00/></ICMS>')))
        self.assertEqual(d["items"][0]["cstIcms"], "40")
        d = ler(nota(det(1, "").replace("<ICMS></ICMS>", '<ICMS x="1"/>')))
        self.assertIsNone(d["items"][0]["icmsTable"])
        # primeiro filho sem nome (XML quebrado): o original o trata como ausente
        d = ler(nota(det(1, "< x><CST>00</CST></><ICMS00><CST>00</CST></ICMS00>")))
        self.assertEqual((d["items"][0]["icmsTable"], d["items"][0]["cstIcms"]), (None, None))
        # grupo repetido: o "primeiro filho" é o primeiro elemento da lista
        d = ler(nota(det(1, "<CST>40</CST></ICMS><ICMS><CST>41</CST>")))
        self.assertEqual((d["items"][0]["icmsTable"], d["items"][0]["cstIcms"]), ("CST", "40"))

    def test_vibs_zerado_ou_ilegivel_soma_uf_e_municipio(self):
        for total in ("", "<vIBS>0.00</vIBS>", "<vIBS>x</vIBS>"):
            grupo = IBSCBS.replace("<vIBS>0.14</vIBS>", total)
            self.assertAlmostEqual(ler(nota(det(ibscbs=grupo)))["items"][0]["vIbs"], 0.14, places=12)

    def test_numero_ruim_vira_nan_e_zero_centavos_sem_excecao(self):
        d = ler(nota(det(qcom="2,5").replace('nItem="1"', 'nItem="um"'),
                     total=TOTAL.replace("<vNF>109.00</vNF>", "<vNF>R$ 1</vNF>").replace(
                         "<vSeg>2.00</vSeg>", "<vSeg>1</vSeg><vSeg>2</vSeg>").replace(
                         "<vProd>100.00</vProd>", "<vProd><x>1</x></vProd>")))
        for valor in (d["total"], d["vSeg"], d["vProd"], d["items"][0]["qty"], d["items"][0]["n"]):
            self.assertTrue(math.isnan(valor), valor)
        self.assertEqual(num.to_cents(d["total"]), 0)

    def test_numero_do_item_fracionario_nao_e_arredondado(self):
        self.assertEqual(ler(nota(det().replace('nItem="1"', 'nItem="1.5"')))["items"][0]["n"], 1.5)

    def test_data_de_emissao_obrigatoria(self):
        for ide in (IDE.replace("<dhEmi>2026-10-20T10:00:00-03:00</dhEmi>", ""),
                    IDE.replace("2026-10-20T10:00:00-03:00", "20/10/2026")):
            with self.assertRaisesRegex(ValueError, r"^Data de emissão \(dhEmi\) ausente ou inválida no XML$"):
                ler(nota(ide=ide))

    def test_estrutura_incompleta_da_o_erro_do_original(self):
        sem = "Cannot read properties of undefined (reading '%s')"
        for xml, mensagem in (
                ("<NFe><outro/></NFe>", sem % "ide"),
                ("<NFe/><NFe/>", sem % "ide"),
                (inf_nfe("<emit/>"), sem % "mod"),
                (inf_nfe(IDE.replace("dhEmi", "x")), "Data de emissão (dhEmi) ausente ou inválida no XML"),
                (inf_nfe(IDE), sem % "CNPJ"),
                ("<cteProc><x/></cteProc>", sem % "infCte"),
                ("<CTe><x/></CTe>", sem % "ide"),
                ("<CTe><infCte/></CTe>", sem % "nCT"),
                ("<CTe><infCte><ide/></infCte></CTe>", "Data de emissão (dhEmi) ausente ou inválida no XML"),
                ("<CTe><infCte><ide><dhEmi>2026-10-20</dhEmi></ide></infCte></CTe>", sem % "CNPJ"),
        ):
            with self.subTest(xml=xml), self.assertRaises(ValueError) as pego:
                ler(xml)
            self.assertEqual(str(pego.exception), mensagem)

    def test_arquivo_que_nao_e_documento_fiscal(self):
        for xml in ("", "olá", "<html/>", "<NFe/>", "<nfeProc><NFe/></nfeProc>", "<evento/>", "<NFSe/>"):
            with self.subTest(xml=xml), self.assertRaises(ValueError) as pego:
                ler(xml)
            self.assertEqual(str(pego.exception), "Arquivo não é NF-e, NFC-e, CT-e ou NFS-e nacional")

    def test_dv_da_chave_confere(self):
        self.assertEqual(nfe.access_key_dv("3526102694750800019555001000004236144820635"), 5)
        self.assertEqual(nfe.access_key_dv("0" * 43), 0)
        self.assertEqual(nfe.access_key_dv("0" * 42 + "6"), 0)   # resto 1
        self.assertEqual(nfe.access_key_dv("0" * 42 + "1"), 9)
        self.assertEqual(nfe.access_key_dv("0" * 34 + "1" + "0" * 8), 9)   # o peso volta a 2 depois do 9
        self.assertEqual(nfe.access_key_dv(" " * 42 + "1"), 9)   # Number(" ") = 0
        self.assertTrue(math.isnan(nfe.access_key_dv("A" + "0" * 42)))


class CancelamentoTests(unittest.TestCase):
    def evento(self, tipo="110111"):
        return ('<evento xmlns="http://www.portalfiscal.inf.br/nfe"><infEvento Id="ID1"><chNFe>%s</chNFe>'
                "<tpEvento>%s</tpEvento></infEvento></evento>" % (CHAVE, tipo))

    def test_cancelamento_de_nfe(self):
        for xml in (self.evento(), "<procEventoNFe>%s<retEvento/></procEventoNFe>" % self.evento()):
            self.assertEqual(ler(xml), {"kind": "cancelamento", "key": CHAVE})

    def test_evento_tem_prioridade_sobre_a_nota(self):
        self.assertEqual(ler(self.evento() + inf_nfe(IDE))["kind"], "cancelamento")

    def test_outro_evento_nao_e_suportado(self):
        for xml, tipo in ((self.evento("110110"), "110110"), ("<evento><x/></evento>", ""),
                          ("<evento/><evento><infEvento/></evento>", ""), ("<evento>texto</evento>", "")):
            with self.subTest(xml=xml), self.assertRaises(ValueError) as pego:
                ler(xml)
            self.assertEqual(str(pego.exception), "Evento %s não suportado" % tipo)

    def test_cancelamento_de_nfse(self):
        pedido = "<infPedReg><chNFSe>%s</chNFSe><%s><xDesc>Cancelamento</xDesc></%s></infPedReg>"
        for tag in ("e101101", "e105102"):
            ped = pedido % (CHAVE_NFSE, tag, tag)
            for xml in ("<evento><infEvento><pedRegEvento>%s</pedRegEvento></infEvento></evento>" % ped,
                        "<procEventoNFSe><evento>%s</evento></procEventoNFSe>" % ped):
                self.assertEqual(ler(xml), {"kind": "cancelamento", "key": CHAVE_NFSE})
        self.assertEqual(nfse_mod.nfse_cancel_key(fx.parse_xml(
            "<evento><infPedReg><chNFSe>1</chNFSe><e101101/></infPedReg></evento>")), "1")

    def test_pedido_de_outro_tipo_ou_sem_chave_nao_cancela(self):
        for corpo in ("<chNFSe>1</chNFSe><e101103/>", "<e101101/>", "<chNFSe><a/></chNFSe><e101101/>", ""):
            xml = "<evento><infPedReg>%s</infPedReg></evento>" % corpo
            self.assertIsNone(nfse_mod.nfse_cancel_key(fx.parse_xml(xml)), corpo)
            with self.assertRaisesRegex(ValueError, "^Evento  não suportado$"):
                ler(xml)
        self.assertIsNone(nfse_mod.nfse_cancel_key({}))


class CteTests(unittest.TestCase):
    def test_le_chave_numero_partes_frete_e_protocolo(self):
        xml = cte()
        d = ler(xml)
        self.assertEqual((d["kind"], d["model"], d["key"], d["number"], d["tpNF"]),
                         ("documento", "57", CHAVE_CTE, "123", "1"))
        self.assertEqual(d["emitter"], {
            "cnpj": CNPJ_TRANSP, "name": "Transportadora Alfa", "city": "Maringá", "cityCode": "4115200", "uf": "PR",
            "crt": None, "street": "Rua A", "number": "1", "complement": "", "district": "Centro", "cep": "87000000",
            "ie": "123"})
        self.assertEqual((d["recipient"]["cnpj"], d["recipient"]["name"], d["recipient"]["city"]),
                         (CNPJ_CLI, "Cliente Beta", "Curitiba"))
        self.assertEqual((d["total"], d["vProd"], d["vBc"], d["vIcms"]), (1500.0, 1500.0, 1500.0, 180.0))
        self.assertEqual((d["cStat"], d["protocol"], d["additionalInfo"]), ("100", "141260000000001",
                                                                           "Observação do frete"))
        self.assertEqual((d["issuedAt"], d["exitAt"], d["protocolAt"], d["modFrete"]),
                         (ms("2026-10-20T13:00:00Z"), None, ms("2026-10-20T13:01:00Z"), None))
        self.assertEqual([d[k] for k in ("vFrete", "vSeg", "vDesc", "vOutro", "vIpi", "vPis", "vCofins", "vIbs",
                                         "vCbs")], [0] * 9)
        self.assertEqual(d["xml"], xml)

    def test_vira_um_item_unico_frete(self):
        d = ler(cte())
        self.assertEqual(d["items"], [{
            "n": 1, "code": "FRETE", "description": "Prestação de serviço de transporte", "ncm": "", "cfop": "6353",
            "unit": "UN", "qty": 1.0, "unitValue": 1500.0, "total": 1500.0, "icmsTable": "CST", "cstIcms": "00",
            "vIcms": 180.0, "cstPis": None, "vPis": 0.0, "cstCofins": None, "vCofins": 0.0, "hasIbsCbs": False,
            "cstIbsCbs": None, "cClassTrib": None, "pIbs": 0.0, "vIbs": 0.0, "pCbs": 0.0, "vCbs": 0.0}])

    def test_le_o_grupo_ibscbs(self):
        d = ler(cte("<IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib></IBSCBS>"))
        i = d["items"][0]
        self.assertEqual((i["hasIbsCbs"], i["cstIbsCbs"], i["cClassTrib"]), (True, "000", "000001"))

    def test_aliquotas_e_valores_de_ibs_e_cbs_vao_para_o_documento(self):
        grupo = ("<IBSCBS><CST>000</CST><gIBSCBS><gIBSUF><pIBSUF>0.10</pIBSUF><vIBSUF>1.50</vIBSUF></gIBSUF><gIBSMun>"
                 "<pIBSMun>0.00</pIBSMun><vIBSMun>0.00</vIBSMun></gIBSMun><gCBS><pCBS>0.90</pCBS><vCBS>13.50</vCBS>"
                 "</gCBS></gIBSCBS></IBSCBS>")
        d = ler(cte(grupo))
        i = d["items"][0]
        self.assertEqual((i["pIbs"], i["vIbs"], i["pCbs"], i["vCbs"]), (0.1, 1.5, 0.9, 13.5))
        self.assertEqual((d["vIbs"], d["vCbs"]), (1.5, 13.5))

    def test_remetente_quando_nao_ha_destinatario(self):
        rem = ("<rem><CPF>12345678909</CPF><xNome>Remetente</xNome><IE>5</IE><enderReme><xLgr>Rua R</xLgr>"
               "<cMun>4106902</cMun><xMun>Curitiba</xMun><UF>PR</UF></enderReme></rem>")
        r = ler(cte(dest=rem))["recipient"]
        self.assertEqual((r["cnpj"], r["name"], r["ie"], r["street"], r["city"], r["cityCode"], r["uf"]),
                         ("12345678909", "Remetente", "5", "Rua R", "Curitiba", "4106902", "PR"))
        self.assertEqual(set(ler(cte(dest=""))["recipient"].values()), {""})

    def test_cte_sem_proc_e_csosn(self):
        xml = ("<CTe><infCte><ide><dhEmi>2026-10-20</dhEmi></ide><emit/><imp><ICMS><ICMSSN><CSOSN>900</CSOSN></ICMSSN>"
               "</ICMS></imp></infCte></CTe>")
        d = ler(xml)
        self.assertEqual((d["key"], d["total"], d["cStat"], d["natOp"]), ("", 0.0, None, ""))
        self.assertEqual((d["items"][0]["icmsTable"], d["items"][0]["cstIcms"]), ("CSOSN", "900"))
        sem = ler(xml.replace("<ICMSSN><CSOSN>900</CSOSN></ICMSSN>", ""))["items"][0]
        self.assertEqual((sem["icmsTable"], sem["cstIcms"], sem["vIcms"]), (None, None, 0.0))

    def test_chave_do_protocolo(self):
        xml = cte().replace('Id="CTe%s" ' % CHAVE_CTE, "").replace("<nProt>", "<chCTe>7</chCTe><nProt>")
        self.assertEqual(ler(xml)["key"], "7")

    def test_data_de_emissao_ausente_vira_erro_legivel(self):
        sem = cte().replace("<dhEmi>2026-10-20T10:00:00-03:00</dhEmi>", "<dEmi>2026-10-20</dEmi>")
        with self.assertRaisesRegex(ValueError, "Data de emissão"):
            ler(sem)


class NfseTests(unittest.TestCase):
    def test_le_prestador_tomador_servico_e_iss(self):
        d = ler(nfse())
        self.assertEqual((d["model"], d["emitter"]["cnpj"], d["recipient"]["cnpj"]), ("NFSE", PREST, CLIENTE))
        n = d["nfse"]
        self.assertEqual((n["serviceCode"], n["issValue"], n["issRetention"], n["retentionsTotal"], n["netValue"]),
                         ("170101", 50.0, "2", 65.0, 935.0))

    def test_documento_completo(self):
        xml = nfse()
        d = ler(xml)
        self.assertEqual(d.pop("nfse"), {
            "serviceCode": "170101", "serviceMunicipalCode": "007", "nbs": "114022000",
            "description": "Consultoria mensal", "competence": "2026-10-15", "issTributacao": "1",
            "issRetention": "2", "issBase": 1000.0, "issRate": 5.0, "issValue": 50.0, "serviceValue": 1000.0,
            "discounts": 0.0, "retentionsTotal": 65.0, "netValue": 935.0, "incidenceCityCode": "4115200",
            "incidenceCity": "Maringá", "serviceCityCode": "4106902", "simplesOption": "1", "providerIm": "12345",
            "retPis": 0, "retCofins": 0, "retIrrf": 15.0, "retCsll": 0.0, "retCp": 0.0, "hasIbsCbs": True})
        self.assertEqual(d.pop("items"), [{
            "n": 1, "code": "170101", "description": "Consultoria mensal", "ncm": "", "cfop": "", "unit": "UN",
            "qty": 1.0, "unitValue": 1000.0, "total": 1000.0, "icmsTable": None, "cstIcms": None, "vIcms": 0.0,
            "cstPis": None, "vPis": 0.0, "cstCofins": None, "vCofins": 0.0, "hasIbsCbs": True, "cstIbsCbs": "000",
            "cClassTrib": "000001", "pIbs": 0.0, "vIbs": 0.0, "pCbs": 0.0, "vCbs": 0.0}])
        self.assertEqual(d, {
            "kind": "documento", "model": "NFSE", "key": CHAVE_NFSE, "number": "501", "series": "1", "tpNF": "1",
            "issuedAt": ms("2026-10-15T13:00:00Z"), "exitAt": None, "natOp": "Consultoria",
            "emitter": {"cnpj": PREST, "name": "Consultoria Alfa", "city": "Maringá", "cityCode": "4115200",
                        "uf": "PR", "street": "Rua das Flores", "number": "100", "complement": "",
                        "district": "Centro", "cep": "87000000", "ie": "", "im": "12345", "crt": "3"},
            "recipient": {"cnpj": CLIENTE, "name": "Empresa Exemplo", "city": "", "cityCode": "4115200", "uf": "",
                          "street": "Av. Brasil", "number": "500", "complement": "", "district": "Zona 1",
                          "cep": "87000001", "ie": "", "im": ""},
            "total": 1000.0, "vProd": 1000.0, "vFrete": 0.0, "vSeg": 0.0, "vDesc": 0.0, "vOutro": 0.0, "vIpi": 0.0,
            "modFrete": None, "additionalInfo": "", "protocolAt": ms("2026-10-15T13:05:00Z"), "vBc": 1000.0,
            "vIcms": 0.0, "vPis": 0, "vCofins": 0, "vIbs": 0.0, "vCbs": 0.0, "cStat": "100",
            "protocol": "000000501", "xml": xml})

    def test_regime_do_prestador_vira_crt(self):
        for simples, crt in (("1", "3"), ("2", "1"), ("3", "1"), ("9", None), ("", None)):
            d = ler(nfse(simples=simples))
            self.assertEqual((d["emitter"]["crt"], d["nfse"]["simplesOption"]), (crt, simples))

    def test_valores_calculados_quando_a_nfse_nao_traz(self):
        d = ler(nfse(
            valores="",
            v_servico="<vServPrest><vServ>1000</vServ></vServPrest><vDescCondIncond><vDescIncond>100</vDescIncond>"
                      "<vDescCond>20</vDescCond></vDescCondIncond>",
            trib_mun="<tpRetISSQN>2</tpRetISSQN><pAliq>2.5</pAliq>",
            trib_fed="<piscofins><vPis>6.5</vPis><vCofins>30</vCofins><tpRetPisCofins>1</tpRetPisCofins></piscofins>"
                     "<vRetIRRF>15</vRetIRRF><vRetCSLL>10</vRetCSLL><vRetCP>1</vRetCP>"))
        n = d["nfse"]
        self.assertEqual((n["issBase"], n["issRate"], n["issValue"], n["discounts"]), (900.0, 2.5, 0.0, 120.0))
        self.assertEqual((n["retPis"], n["retCofins"], n["retIrrf"], n["retCsll"], n["retCp"]),
                         (6.5, 30.0, 15.0, 10.0, 1.0))
        self.assertEqual((n["retentionsTotal"], n["netValue"]), (62.5, 817.5))
        self.assertEqual((d["total"], d["vDesc"], d["vBc"], d["vPis"], d["vCofins"]), (1000.0, 120.0, 900.0, 6.5, 30.0))

    def test_iss_retido_entra_no_total_so_quando_retido_pelo_tomador(self):
        for retencao, total in (("2", 50.0), ("1", 0.0), ("3", 0.0)):
            n = ler(nfse(valores="<vISSQN>50</vISSQN>", trib_fed="",
                         trib_mun="<tpRetISSQN>%s</tpRetISSQN>" % retencao))["nfse"]
            self.assertEqual((n["retentionsTotal"], n["netValue"]), (total, 1000.0 - total))

    def test_pis_cofins_so_contam_quando_retidos(self):
        for fed in ("<vPis>6.5</vPis><vCofins>30</vCofins><tpRetPisCofins>2</tpRetPisCofins>",
                    "<vPis>6.5</vPis><vCofins>30</vCofins>",
                    "<vPis>x</vPis><vCofins>0</vCofins><tpRetPisCofins>1</tpRetPisCofins>"):
            n = ler(nfse(trib_fed=fed))["nfse"]
            self.assertEqual((n["retPis"], n["retCofins"]), (0, 0), fed)

    def test_totais_de_ibs_e_cbs(self):
        for grupo, vibs in (("<vIBSTot>1.10</vIBSTot><vIBS>9</vIBS><vCBS>9.90</vCBS>", 1.1),
                            ("<vIBS>2.20</vIBS><vCBS>9.90</vCBS>", 2.2)):
            d = ler(nfse(ibs="<IBSCBS><totCIBS>%s</totCIBS></IBSCBS>" % grupo))
            self.assertEqual((d["vIbs"], d["vCbs"], d["items"][0]["vIbs"], d["items"][0]["vCbs"]),
                             (vibs, 9.9, vibs, 9.9))

    def test_grupo_ibscbs_ausente_vazio_ou_na_dps(self):
        for ibs in ("", "<IBSCBS/>"):
            d = ler(nfse(ibs=ibs))
            self.assertEqual((d["nfse"]["hasIbsCbs"], d["items"][0]["hasIbsCbs"], d["items"][0]["cstIbsCbs"]),
                             (False, False, None))
        d = ler(nfse(ibs="").replace("<serie>1</serie>", "<serie>1</serie><IBSCBS><CST>200</CST></IBSCBS>"))
        self.assertEqual((d["nfse"]["hasIbsCbs"], d["items"][0]["cstIbsCbs"]), (True, "200"))

    def test_data_natureza_e_descricao_reservas(self):
        d = ler(nfse(data="", inf_extra="").replace("<xDescServ>Consultoria mensal</xDescServ>", ""))
        self.assertEqual((d["issuedAt"], d["natOp"], d["items"][0]["description"]),
                         (ms("2026-10-15T13:05:00Z"), "Prestação de serviço", ""))
        d = ler(nfse().replace("<xDescServ>Consultoria mensal</xDescServ>", ""))
        self.assertEqual(d["items"][0]["description"], "Consultoria")
        d = ler(nfse(inf_extra="").replace("<serie>1</serie>", "<serie>1</serie><xInfComp>obs</xInfComp>"))
        self.assertEqual(d["additionalInfo"], "obs")

    def test_sem_data_nenhuma(self):
        with self.assertRaisesRegex(ValueError, r"^Data de emissão \(dhEmi\) ausente ou inválida no XML$"):
            ler("<NFSe><infNFSe/></NFSe>")

    def test_nfse_quase_vazia(self):
        d = ler("<NFSe><infNFSe><dhProc>2026-10-15</dhProc></infNFSe></NFSe>")
        self.assertEqual((d["key"], d["number"], d["total"], d["emitter"]["cnpj"], d["recipient"]["city"]),
                         ("", "", 0.0, "", ""))
        self.assertEqual((d["nfse"]["competence"], d["nfse"]["netValue"], d["cStat"], d["protocol"]),
                         (None, 0.0, None, None))

    def test_grupos_no_lugar_de_texto_e_numeros_ruins(self):
        d = ler(nfse(valores="<vBC><x/></vBC><pAliqAplic>três</pAliqAplic><vISSQN>x</vISSQN>")
                .replace("<nNFSe>501</nNFSe>", "<nNFSe>1</nNFSe><nNFSe>2</nNFSe>"))
        self.assertEqual((d["number"], d["nfse"]["issBase"], d["nfse"]["issRate"]), ("", 1000.0, 5.0))
        self.assertTrue(math.isnan(d["nfse"]["issValue"]))

    def test_partes_documentos_e_endereco_alternativos(self):
        xml = ("<NFSe><infNFSe><xLocEmi>Sarandi</xLocEmi><dhProc>2026-10-15</dhProc><DPS><infDPS><prest><CPF>1</CPF>"
               "<enderNac><CEP>1</CEP><cMun>2</cMun></enderNac></prest><toma><NIF>XYZ</NIF><end><xMun>Cidade</xMun>"
               "<cMun>3</cMun><CEP>4</CEP><UF>SP</UF><xCpl>c</xCpl></end></toma></infDPS></DPS></infNFSe></NFSe>")
        d = ler(xml)
        self.assertEqual((d["emitter"]["cnpj"], d["emitter"]["city"], d["emitter"]["cityCode"], d["emitter"]["cep"]),
                         ("1", "Sarandi", "2", "1"))
        r = d["recipient"]
        self.assertEqual((r["cnpj"], r["city"], r["cityCode"], r["cep"], r["uf"], r["complement"]),
                         ("XYZ", "Cidade", "3", "4", "SP", "c"))

    def test_parse_nfse_usa_o_xml_recebido(self):
        d = nfse_mod.parse_nfse(fx.parse_xml(nfse()), "original")
        self.assertEqual(d["xml"], "original")

    def test_nfse_vem_antes_dos_outros_formatos(self):
        self.assertEqual(ler(nfse() + "<evento/><CTe/>")["model"], "NFSE")


if __name__ == "__main__":
    unittest.main()
