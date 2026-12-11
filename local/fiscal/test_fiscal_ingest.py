"""Importação, fila, ZIP e auditoria do módulo Fiscal. Porte de ingest.test.ts, pipeline.test.ts (envio, auditoria em
segundo plano, achados por regra), hardening.test.ts 6.1, security.test.ts (ids, duas auditorias, ZIP), clients.test.ts
(detecção do cliente) e units.test.ts (direção), mais limites, concorrência, recuperação e restauração de backup.
Notas sintéticas; nada de rede; o SPED é de mentira (fiscal_sped tem os testes dele)."""
import base64
import importlib.util
import io
import itertools
import re
import struct
import sys
import threading
import time
import types
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from fiscal_apoio import FiscalTest, api, cnpj, fiscal_db  # noqa: E402

import backup  # noqa: E402
import store  # noqa: E402

import fiscal_audit  # noqa: E402
import fiscal_ingest  # noqa: E402
import fiscal_jobs  # noqa: E402
import fiscal_nfe  # noqa: E402
import fiscal_sped  # noqa: E402
import fiscal_wipe  # noqa: E402
import fiscal_zip  # noqa: E402
from fiscal_db import ApiError  # noqa: E402

EMPRESA = cnpj("556677880001")
FILIAL = cnpj("556677880002")
FORN = cnpj("112233440001")
FORN2 = cnpj("998877660001")
OUTRA = cnpj("123123120001")
PREST = cnpj("778899110001")
MGA = {"city": "Maringá", "cityCode": "4115200", "uf": "PR"}

ITEM_OK = {"cfop": "5102", "icms": ("CST", "00"), "ibscbs": ("000", "000001", True)}
# remessa com cClassTrib errado: dispara cfop-cclasstrib-remessa (erro)
ITEM_RUIM = {"cfop": "5949", "icms": ("CST", "41"), "ibscbs": ("410", "000001", False)}

_numero = itertools.count(500)


def montar_nfe(emit=FORN, dest=EMPRESA, items=(ITEM_OK,), crt="3", cstat="100", nome="Fornecedor", numero=None,
               data="2026-10-20T10:00:00-03:00", tp_nf="1"):
    """(chave, xml) de uma NF-e 4.00 sintética, como prisma/demo/nfe-builder.ts."""
    numero = next(_numero) if numero is None else numero
    k43 = "41" + "2610" + emit.zfill(14) + "55" + "001" + str(numero).zfill(9) + "1" + str(numero * 7919 % 10 ** 8).zfill(8)
    chave = k43 + str(fiscal_nfe.access_key_dv(k43))
    dets = []
    for i, it in enumerate(items, 1):
        cst, cclass, valores = it["ibscbs"]
        g = ("<gIBSCBS><vBC>100.00</vBC><gIBSUF><pIBSUF>0.1000</pIBSUF><vIBSUF>0.10</vIBSUF></gIBSUF><vIBS>0.10</vIBS>"
             "<gCBS><pCBS>0.9000</pCBS><vCBS>0.90</vCBS></gCBS></gIBSCBS>") if valores else ""
        dets.append(
            '<det nItem="%s"><prod><cProd>1</cProd><xProd>Item</xProd><NCM>94016100</NCM><CFOP>%s</CFOP><uCom>UN</uCom>'
            "<qCom>%s</qCom><vUnCom>100.00</vUnCom><vProd>100.00</vProd></prod><imposto><ICMS><ICMS00><%s>%s</%s>"
            "<vICMS>12.00</vICMS></ICMS00></ICMS><PIS><PISAliq><CST>01</CST><vPIS>1.65</vPIS></PISAliq></PIS><COFINS>"
            "<COFINSAliq><CST>01</CST><vCOFINS>7.60</vCOFINS></COFINSAliq></COFINS><IBSCBS><CST>%s</CST>"
            "<cClassTrib>%s</cClassTrib>%s</IBSCBS></imposto></det>"
            % (it.get("n", i), it["cfop"], it.get("qty", "1.0000"), it["icms"][0], it["icms"][1], it["icms"][0], cst,
               cclass, g))
    parte = "<cMun>4115200</cMun><xMun>Maringá</xMun><UF>PR</UF>"
    xml = ('<?xml version="1.0" encoding="UTF-8"?><nfeProc versao="4.00" xmlns="http://www.portalfiscal.inf.br/nfe">'
           '<NFe><infNFe Id="NFe%s" versao="4.00"><ide><cUF>41</cUF><natOp>VENDA</natOp><mod>55</mod><serie>1</serie>'
           "<nNF>%d</nNF><dhEmi>%s</dhEmi><tpNF>%s</tpNF></ide><emit><CNPJ>%s</CNPJ><xNome>%s</xNome><enderEmit>%s"
           "</enderEmit><CRT>%s</CRT></emit><dest><CNPJ>%s</CNPJ><xNome>Empresa %s</xNome><enderDest>%s</enderDest>"
           "</dest>%s<total><ICMSTot><vProd>100.00</vProd><vNF>100.00</vNF></ICMSTot></total></infNFe></NFe>"
           '<protNFe versao="4.00"><infProt><chNFe>%s</chNFe><nProt>1%014d</nProt><cStat>%s</cStat></infProt>'
           "</protNFe></nfeProc>"
           % (chave, numero, data, tp_nf, emit, nome, parte, crt, dest, dest[:4], parte, "".join(dets), chave, numero,
              cstat))
    return chave, xml


def nota(*a, **k) -> str:
    return montar_nfe(*a, **k)[1]


def forjar(xml: str) -> str:
    """Mesma chave e mesmo protocolo, com o valor trocado: a nota forjada."""
    return xml.replace("<vNF>100.00</vNF>", "<vNF>99999.00</vNF>")


def sem_protocolo(xml: str) -> str:
    return re.sub(r"<protNFe[\s\S]*</protNFe>", "", xml)


def cancelamento(chave: str) -> str:
    return ("<procEventoNFe><evento><infEvento><chNFe>%s</chNFe><tpEvento>110111</tpEvento></infEvento></evento>"
            "</procEventoNFe>" % chave)


def nfse(numero=501) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><NFSe xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.00">'
            '<infNFSe Id="NFS%050d"><nNFSe>%d</nNFSe><cLocIncid>4115200</cLocIncid><cStat>100</cStat>'
            "<dhProc>2026-10-15T10:05:00-03:00</dhProc><emit><CNPJ>%s</CNPJ><IM>12345</IM><xNome>Consultoria Alfa</xNome>"
            "</emit><valores><vBC>1000.00</vBC><pAliqAplic>5.00</pAliqAplic><vISSQN>50.00</vISSQN></valores>"
            '<DPS versao="1.00"><infDPS Id="DPS1"><dhEmi>2026-10-15T10:00:00-03:00</dhEmi><serie>1</serie>'
            "<prest><CNPJ>%s</CNPJ><regTrib><opSimpNac>1</opSimpNac></regTrib></prest><toma><CNPJ>%s</CNPJ>"
            "<xNome>Empresa Exemplo</xNome></toma><serv><cServ><cTribNac>170101</cTribNac><xDescServ>Consultoria"
            "</xDescServ></cServ></serv><valores><vServPrest><vServ>1000.00</vServ></vServPrest><trib><tribMun>"
            "<tribISSQN>1</tribISSQN><pAliq>5.00</pAliq></tribMun></trib></valores></infDPS></DPS></infNFSe></NFSe>"
            % (numero, numero, PREST, PREST, EMPRESA))


def fazer_zip(arquivos, metodo=zipfile.ZIP_DEFLATED) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", metodo) as z:
        for nome, dados in arquivos:
            z.writestr(nome, dados)
    return saida.getvalue()


def zip_cru(entradas, declarado=None) -> bytes:
    """ZIP escrito à mão (como helpers/zip.ts), para mentir nos cabeçalhos. entradas: dicts com name, data e,
    opcionais, size (tamanho declarado), csize, comp (bytes compactados), method, flags, offset."""
    locais, centrais, pos = [], [], 0
    for e in entradas:
        metodo = e.get("method", 8)
        if "comp" in e:
            comp = e["comp"]
        elif metodo == 8:
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            comp = c.compress(e["data"]) + c.flush()
        else:
            comp = e["data"]
        nome = e["name"].encode()
        tamanho = e.get("size", len(e["data"]))
        csize = e.get("csize", len(comp))
        crc = zlib.crc32(e["data"])
        flags = e.get("flags", 0)
        local = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, flags, metodo, 0, 0, crc, csize, tamanho, len(nome), 0)
        centrais.append(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, flags, metodo, 0, 0, crc, csize, tamanho,
                                    len(nome), 0, 0, 0, 0, 0, e.get("offset", pos)) + nome)
        locais.append(local + nome + comp)
        pos += len(locais[-1])
    indice = b"".join(centrais)
    total = len(entradas) if declarado is None else declarado
    fim = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, total, total, len(indice), pos, 0)
    return b"".join(locais) + indice + fim


def arquivo(nome: str, dados) -> dict:
    dados = dados.encode("utf-8") if isinstance(dados, str) else dados
    return {"name": nome, "b64": base64.b64encode(dados).decode("ascii")}


class Base(FiscalTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(self._esperar)   # nenhuma tarefa sobrevive aos dados do teste (roda antes da limpeza)

    def _esperar(self):
        self.assertTrue(fiscal_jobs.wait_idle(30), "tarefa em segundo plano não terminou")

    # ---------- atalhos ----------

    def empresa(self, **cols) -> str:
        return self.novo_cliente(**{"name": "Empresa", "cnpj": EMPRESA, **MGA, **cols})

    def processar(self, files, client_id=None, user_id=None, nome="lote.zip"):
        """Como o processUpload dos testes originais: direto, na conexão do teste."""
        up = fiscal_db.insert(self.db, "Upload", {"clientId": client_id, "userId": user_id, "fileName": nome,
                                                  "kind": "ZIP"})
        files = [x if isinstance(x, dict) else {"name": "n%d.xml" % i, "xml": x} for i, x in enumerate(files)]
        with mock.patch.object(fiscal_db.LOG, "warning"):
            fiscal_ingest.process_upload(self.db, up, files)
        return self.um("SELECT * FROM Upload WHERE id = ?", up)

    def um(self, sql, *args):
        return fiscal_db.one(self.db, sql, args)

    def todos(self, sql, *args):
        return fiscal_db.rows(self.db, sql, args)

    def conta(self, tabela, onde="1", *args) -> int:
        return self.db.execute("SELECT COUNT(*) FROM %s WHERE %s" % (tabela, onde), args).fetchone()[0]

    def guardada(self, chave):
        return self.um("SELECT * FROM Document WHERE key = ?", chave)

    def historico(self, chave):
        return self.todos("SELECT * FROM DocumentEvent WHERE key = ? ORDER BY createdAt, id", chave)

    def enviar(self, arquivos, client_id=None, ctx=None) -> list:
        """Pela rota, esperando a fila: devolve os UploadDTO finais."""
        b = {"files": arquivos}
        if client_id is not None:
            b["clientId"] = client_id
        criados = self.chamar("POST", "uploads", b=b, ctx=ctx)
        self._esperar()
        return [self.chamar("GET", "uploads/" + u["id"], ctx=ctx) for u in criados]


# ---------------------------------------------------------------------------------------------------------------- ZIP

class ZipTests(unittest.TestCase):
    def recusa(self, dados, trecho="ZIP inválido ou corrompido."):
        with self.assertRaises(ApiError) as pego:
            fiscal_zip.xmls_from_zip(dados)
        self.assertEqual(pego.exception.status, 400)
        self.assertIn(trecho, str(pego.exception))
        return str(pego.exception)

    def test_limites_do_original(self):
        mb = 1024 * 1024
        self.assertEqual((fiscal_zip.MAX_XML_BYTES, fiscal_zip.MAX_ZIP_ENTRIES, fiscal_zip.MAX_ZIP_XMLS,
                          fiscal_zip.MAX_ZIP_TOTAL_BYTES, fiscal_zip.MAX_ZIP_RATIO),
                         (5 * mb, 5000, 3000, 150 * mb, 200))
        self.assertEqual((fiscal_ingest.MAX_UPLOAD_FILES, fiscal_ingest.MAX_UPLOAD_FILE_BYTES,
                          fiscal_ingest.MAX_UPLOAD_TOTAL_BYTES, fiscal_ingest.MAX_XML_BYTES,
                          fiscal_jobs.MAX_QUEUED_BYTES), (20, 50 * mb, 50 * mb, 5 * mb, 200 * mb))

    def test_zip_comum_so_os_xml_na_ordem(self):
        for metodo in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            dados = fazer_zip([("n1.xml", "<NFe>á</NFe>"), ("leia.txt", "x"), ("pasta/", ""),
                               ("pasta/N2.XML", b"\xff<a/>")], metodo)
            self.assertEqual(fiscal_zip.xmls_from_zip(dados),
                             [{"name": "n1.xml", "xml": "<NFe>á</NFe>"}, {"name": "pasta/N2.XML", "xml": "�<a/>"}])

    def test_vazio_e_xml_vazio(self):
        self.assertEqual(fiscal_zip.xmls_from_zip(fazer_zip([])), [])
        self.assertEqual(fiscal_zip.xmls_from_zip(fazer_zip([("v.xml", "")])), [{"name": "v.xml", "xml": ""}])

    def test_barra_invertida_vira_barra(self):
        saida = fiscal_zip.xmls_from_zip(zip_cru([{"name": "a\\b.xml", "data": b"<a/>"}]))
        self.assertEqual(saida[0]["name"], "a/b.xml")

    def test_nome_com_caminho_perigoso_recusa_o_zip(self):
        for nome in ("../a.xml", "a/../../b.txt", "/etc/a.xml", "C:/a.xml", "..\\a.xml"):
            self.recusa(zip_cru([{"name": nome, "data": b"<a/>"}]))

    def test_nao_e_zip_ou_esta_cortado(self):
        bom = fazer_zip([("a.xml", "<a/>" * 100)])
        indice_podre = bom.replace(b"PK\x01\x02", b"PK\x09\x09")
        for dados in (b"", b"isto nao e um zip", b"PK\x05\x06", bom[:len(bom) // 2], bom[10:], indice_podre):
            self.recusa(dados)

    def test_bytes_antes_do_zip_ou_depois_do_comentario_recusam_como_no_original(self):
        bom = fazer_zip([("a.xml", "<a/>")])
        for dados in (b"LIXO" * 10 + bom, bom + b"\0" * 50, bom + b"x"):
            self.recusa(dados)
        # comentário declarado vale; prefixo já contado nas posições (arquivo autoextraível) também; ZIP vazio não
        # tem índice para conferir
        comentado = io.BytesIO(bom)
        with zipfile.ZipFile(comentado, "a") as z:
            z.comment = b"nota do escritorio"
        autoextraivel = io.BytesIO(b"MZ programa " * 10)
        with zipfile.ZipFile(autoextraivel, "a") as z:
            z.writestr("a.xml", "<a/>")
        for dados in (comentado.getvalue(), autoextraivel.getvalue()):
            self.assertEqual(fiscal_zip.xmls_from_zip(dados), [{"name": "a.xml", "xml": "<a/>"}])
        self.assertEqual(fiscal_zip.xmls_from_zip(b"LIXO" + fazer_zip([])), [])

    def test_bomba_pela_taxa_de_compressao(self):
        bomba = fazer_zip([("bomba.xml", b"A" * (4 * 1024 * 1024))])
        self.assertLess(len(bomba), 64 * 1024)
        self.assertEqual(self.recusa(bomba, "zip bomb"), "bomba.xml tem compressão suspeita (possível zip bomb).")

    def test_taxa_de_verdade_com_o_tamanho_compactado_mentido(self):
        dados = b"A" * 400_000
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        comp = c.compress(dados) + c.flush() + b"\0" * 4000   # enchimento para o cabeçalho parecer honesto
        self.recusa(zip_cru([{"name": "m.xml", "data": dados, "comp": comp}]), "zip bomb")

    def test_taxa_no_limite_passa(self):
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        dados = b"A" * 20_000
        usado = len(c.compress(dados) + c.flush())
        taxa = -(-len(dados) // usado)
        pacote = zip_cru([{"name": "j.xml", "data": dados}])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_RATIO", taxa):
            self.assertEqual(len(fiscal_zip.xmls_from_zip(pacote)), 1)
        with mock.patch.object(fiscal_zip, "MAX_ZIP_RATIO", taxa - 1):
            self.recusa(pacote, "zip bomb")

    def test_cabecalho_que_mente_o_tamanho_para_menos(self):
        self.recusa(zip_cru([{"name": "a.xml", "data": b" " * 200_000, "size": 10}]))

    def test_cabecalho_que_mente_o_tamanho_para_menos_com_crc_do_comeco(self):
        # o zipfile cortaria no tamanho declarado e aceitaria; aqui os bytes de verdade contam
        pacote = bytearray(zip_cru([{"name": "a.xml", "data": b"<a/>" * 5000, "size": 4}]))
        crc = struct.pack("<I", zlib.crc32(b"<a/>"))
        pacote[14:18] = crc
        pacote[bytes(pacote).index(b"PK\x01\x02") + 16:][:4] = crc
        self.recusa(bytes(pacote))

    def test_cabecalho_que_mente_o_tamanho_para_mais(self):
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "size": 100}]))
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "method": 0, "size": 100}]))

    def test_fluxo_cortado_e_lixo(self):
        dados = bytes(range(256))
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        inteiro = c.compress(dados) + c.flush()
        for comp in (inteiro[:-8], b"\xff\xff\xff\xff", b""):
            self.recusa(zip_cru([{"name": "a.xml", "data": dados, "comp": comp}]))

    def test_cifragem_forte_recusa_o_zip_mesmo_fora_dos_xml(self):
        for nome in ("a.xml", "leia.txt", "pasta/"):
            pacote = zip_cru([{"name": nome, "data": b"<a/>", "flags": 0x40}])
            with self.assertRaises(fiscal_db.ApiError) as pego:
                fiscal_zip.xmls_from_zip(pacote)
            self.assertEqual((pego.exception.status, str(pego.exception)),
                             (400, "strong encryption is not supported"), nome)
        misto = zip_cru([{"name": "a.txt", "data": b"x", "flags": 1}, {"name": "b.xml", "data": b"<a/>"}])
        self.assertEqual(len(fiscal_zip.xmls_from_zip(misto)), 1)   # cifra comum fora dos XMLs não atrapalha

    def test_cifrado_metodo_estranho_e_posicao_errada(self):
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "flags": 1}]))
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "method": 12, "comp": b"x"}]))
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "offset": 5}]))
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "offset": 10_000}]))
        self.recusa(zip_cru([{"name": "a.xml", "data": b"<a/>", "csize": 10_000, "size": 4}]))

    def test_xml_acima_do_limite(self):
        pacote = fazer_zip([("grande.xml", b"x" * 101)], zipfile.ZIP_STORED)
        with mock.patch.object(fiscal_zip, "MAX_XML_BYTES", 100):
            self.assertEqual(self.recusa(pacote, "grande demais"), "grande.xml é grande demais para um XML fiscal.")
        with mock.patch.object(fiscal_zip, "MAX_XML_BYTES", 101):
            self.assertEqual(len(fiscal_zip.xmls_from_zip(pacote)), 1)

    def test_total_descompactado_soma_os_arquivos(self):
        pacote = fazer_zip([("a.xml", b"x" * 60), ("b.xml", b"y" * 60)])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_TOTAL_BYTES", 120):
            self.assertEqual(len(fiscal_zip.xmls_from_zip(pacote)), 2)
        with mock.patch.object(fiscal_zip, "MAX_ZIP_TOTAL_BYTES", 119):
            self.assertEqual(self.recusa(pacote, "passa do limite"), "O conteúdo do ZIP passa do limite de tamanho.")

    def test_o_total_para_no_meio_da_descompactacao(self):
        pacote = fazer_zip([("a.xml", bytes(range(256)) * 1000)])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_TOTAL_BYTES", 1000):
            self.recusa(pacote, "passa do limite")

    def test_numero_de_xmls(self):
        pacote = fazer_zip([("a.xml", "1"), ("t.txt", "t"), ("b.xml", "2")])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_XMLS", 2):
            self.assertEqual(len(fiscal_zip.xmls_from_zip(pacote)), 2)
        with mock.patch.object(fiscal_zip, "MAX_ZIP_XMLS", 1):
            self.assertEqual(self.recusa(pacote, "XMLs"), "O ZIP tem mais de 1 XMLs. Divida em partes menores.")

    def test_numero_de_entradas_declarado_e_de_verdade(self):
        pacote = fazer_zip([("a.txt", "1"), ("b.txt", "2"), ("c.txt", "3")])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_ENTRIES", 3):
            self.assertEqual(fiscal_zip.xmls_from_zip(pacote), [])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_ENTRIES", 2):
            self.assertEqual(self.recusa(pacote, "limite"),
                             "O ZIP tem 3 arquivos; o limite é 2. Divida em partes menores.")
        mentido = zip_cru([{"name": "%d.txt" % i, "data": b"x"} for i in range(3)], declarado=1)
        with mock.patch.object(fiscal_zip, "MAX_ZIP_ENTRIES", 2):
            self.recusa(mentido, "O ZIP tem 3 arquivos")

    def test_indice_gigante_nem_e_lido(self):
        pacote = zip_cru([{"name": "%d.txt" % i, "data": b"x"} for i in range(3)], declarado=1)
        with mock.patch.object(fiscal_zip, "MAX_INDEX_BYTES", 100), \
                mock.patch.object(zipfile, "ZipFile", side_effect=AssertionError("não devia montar a lista")):
            self.recusa(pacote)

    def test_entradas_repetidas_apontando_para_o_mesmo_dado_param_no_total(self):
        pacote = zip_cru([{"name": "%d.xml" % i, "data": b"<a/>" * 100, "offset": 0} for i in range(5)])
        with mock.patch.object(fiscal_zip, "MAX_ZIP_TOTAL_BYTES", 1000):
            self.recusa(pacote, "passa do limite")


# ------------------------------------------------------------------------------------------- decisão e direção

class DirecaoTests(unittest.TestCase):
    RAIZ = {"11222333"}

    def direcao(self, emit, tp="1", raizes=None):
        return fiscal_ingest.direction_of({"emitter": {"cnpj": emit}, "tpNF": tp}, raizes or self.RAIZ)

    def test_emitida_pelo_cliente_e_saida(self):
        self.assertEqual(self.direcao("11222333000181"), "saida")
        self.assertEqual(self.direcao("11222333000262"), "saida")

    def test_outra_empresa_e_emissao_propria_de_entrada(self):
        self.assertEqual(self.direcao("99888777000155"), "entrada")
        self.assertEqual(self.direcao("11222333000181", "0"), "entrada")

    def test_estabelecimento_de_outra_raiz(self):
        raizes = fiscal_ingest.roots_of(
            {"cnpj": "11222333000181", "establishments": [{"cnpj": "44555666000100"}, {"cnpj": "123"}]})
        self.assertEqual(sorted(raizes), ["11222333", "44555666"])
        self.assertEqual(self.direcao("44555666000100", raizes=raizes), "saida")
        self.assertEqual(fiscal_ingest.roots_of({"cnpj": "11222333000181"}), {"11222333"})

    def test_cpf_nunca_e_o_cliente(self):
        self.assertEqual(self.direcao("11222333000"), "entrada")


class DecisaoTests(unittest.TestCase):
    def setUp(self):
        self.xml = nota()
        self.nova = fiscal_nfe.parse_fiscal_xml(self.xml)

    def decidir(self, guardado, protocolo, chegando=None):
        return fiscal_ingest.decide({"xml": guardado, "protocol": protocolo},
                                    fiscal_nfe.parse_fiscal_xml(chegando or self.xml))

    def test_as_cinco_decisoes(self):
        p = self.nova["protocol"]
        self.assertEqual(fiscal_ingest.decide(None, self.nova), "nova")
        self.assertEqual(self.decidir(self.xml, p), "mesma")
        self.assertEqual(self.decidir(self.xml, p, self.xml.replace("><", ">\n  <")), "mesma")
        self.assertEqual(self.decidir(self.xml, p, forjar(self.xml)), "recusa")
        self.assertEqual(self.decidir(self.xml, p, sem_protocolo(self.xml)), "mantem")
        self.assertEqual(self.decidir(self.xml, p, re.sub(r"<nProt>\d+", "<nProt>999", self.xml)), "recusa")
        sem = sem_protocolo(self.xml)
        self.assertEqual(self.decidir(sem, None, sem), "mesma")
        self.assertEqual(self.decidir(sem, None, forjar(sem)), "substitui")
        self.assertEqual(self.decidir(sem, None), "mesma")   # ganhou o protocolo, mesmo conteúdo

    def test_guardado_ilegivel_ou_de_outro_tipo_nao_e_a_mesma_nota(self):
        self.assertFalse(fiscal_ingest.same_content("lixo", self.nova))
        self.assertFalse(fiscal_ingest.same_content(cancelamento("1"), self.nova))

    def test_valor_ilegivel_nos_dois_conta_como_igual(self):
        ruim = self.xml.replace("<vNF>100.00</vNF>", "<vNF>abc</vNF>")
        self.assertTrue(fiscal_ingest.same_content(ruim.replace("><", "> <"), fiscal_nfe.parse_fiscal_xml(ruim)))

    def test_motivo_da_falha(self):
        self.assertEqual(fiscal_ingest.failure_reason(ValueError("linha um\n\n  a última  \n")), "a última")
        self.assertEqual(fiscal_ingest.failure_reason(ValueError()), "erro desconhecido")
        self.assertEqual(len(fiscal_ingest.failure_reason(ValueError("x" * 500))), 140)
        erro = ValueError("quebrou")
        erro.code = "P2002"
        self.assertEqual(fiscal_ingest.failure_reason(erro), "P2002: quebrou")


# ------------------------------------------------------------------------------------------- lote (ingest.test.ts)

class LoteTests(Base):
    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()

    def test_diz_qual_arquivo_falhou_e_importa_os_demais(self):
        sem_data = re.sub(r"<dhEmi>[^<]*</dhEmi>", "<dhEmi>ontem</dhEmi>", nota())
        u = self.processar([{"name": "boa.xml", "xml": nota()}, {"name": "sem-data.xml", "xml": sem_data},
                            {"name": "lixo.xml", "xml": "isto nao e um xml fiscal"}], self.cliente)
        self.assertEqual(u["okCount"] + u["errorCount"], 1)
        self.assertTrue(u["message"].startswith("2 arquivo(s) não importado(s) ("))
        self.assertIn("sem-data.xml — Data de emissão (dhEmi) ausente ou inválida no XML; lixo.xml — ", u["message"])
        self.assertEqual((u["status"], u["total"], u["processed"]), ("CONCLUIDO", 3, 3))

    def test_no_maximo_3_arquivos_na_mensagem(self):
        u = self.processar([{"name": "ruim%d.xml" % i, "xml": "x"} for i in range(6)], self.cliente)
        self.assertIn("6 arquivo(s) não importado(s)", u["message"])
        self.assertIn("ruim2.xml", u["message"])
        self.assertNotIn("ruim3.xml", u["message"])

    def test_numero_ilegivel_falha_so_aquele_arquivo(self):
        ruins = [nota(items=[{**ITEM_OK, "qty": "abc"}]), nota(items=[{**ITEM_OK, "n": "x"}]),
                 nota(items=[{**ITEM_OK, "n": "1.5"}])]
        u = self.processar([*ruins, nota()], self.cliente)
        self.assertEqual(u["okCount"] + u["errorCount"], 1)
        self.assertIn("3 arquivo(s) não importado(s)", u["message"])
        self.assertIn("NOT NULL constraint failed: DocumentItem.qty", u["message"])
        self.assertIn("Número de item inválido no XML: 1.5", u["message"])
        self.assertEqual(self.conta("Document"), 1, "a nota recusada pelo banco não fica pela metade")

    def test_regras_e_cliente_lidos_uma_vez_por_lote(self):
        from fiscal_rules import active_rules
        with mock.patch("fiscal_rules.active_rules", wraps=active_rules) as regras, \
                mock.patch.object(fiscal_ingest, "_com_filiais", wraps=fiscal_ingest._com_filiais) as clientes:
            self.processar([nota() for _ in range(8)], self.cliente)
        self.assertEqual((regras.call_count, clientes.call_count), (1, 1))
        self.assertEqual(self.conta("Document"), 8)

    def contar_leituras(self, n, client_id):
        files = [nota() for _ in range(n)]
        with mock.patch("fiscal_nfe.parse_fiscal_xml", wraps=fiscal_nfe.parse_fiscal_xml) as leituras, \
                mock.patch("fiscal_audit.audit_stored_document") as releituras:
            u = self.processar(files, client_id)
        self.assertEqual(u["okCount"] + u["errorCount"], n)
        self.assertEqual(releituras.call_count, 0)
        return leituras.call_count

    def test_com_cliente_escolhido_uma_leitura_por_arquivo(self):
        self.assertEqual(self.contar_leituras(6, self.cliente), 6)

    def test_com_deteccao_automatica_duas_leituras(self):
        self.assertEqual(self.contar_leituras(4, None), 8)

    def test_notas_auditadas_com_achado_ligado_ao_item(self):
        chave, ruim = montar_nfe(items=[ITEM_OK, ITEM_RUIM])
        u = self.processar([ruim], self.cliente)
        self.assertEqual(u["errorCount"], 1)
        doc = self.guardada(chave)
        self.assertEqual((doc["status"], doc["verdict"], doc["direction"]), ("erro", "credito_em_risco", "entrada"))
        self.assertIsNotNone(doc["auditedAt"])
        achado = self.um("SELECT * FROM Finding WHERE documentId = ? AND ruleCode = 'cfop-cclasstrib-remessa'",
                         doc["id"])
        self.assertEqual(achado["severity"], "erro")
        item2 = self.um("SELECT id FROM DocumentItem WHERE documentId = ? AND n = 2", doc["id"])["id"]
        self.assertEqual(achado["itemId"], item2)

    def test_colunas_gravadas(self):
        chave, xml = montar_nfe()
        u = self.processar([xml], self.cliente)
        d = self.guardada(chave)
        self.assertEqual((d["clientId"], d["uploadId"], d["total"], d["emitterCnpj"], d["recipientCityCode"],
                          d["emitterCrt"], d["cStat"], d["cancelled"], d["nfse"], d["xml"]),
                         (self.cliente, u["id"], 10000, FORN, "4115200", "3", "100", 0, None, xml))
        item = self.um("SELECT * FROM DocumentItem WHERE documentId = ?", d["id"])
        self.assertEqual((item["total"], item["vIcms"], item["qty"], item["hasIbsCbs"], item["cClassTrib"]),
                         (10000, 1200, 1.0, 1, "000001"))

    def test_nfse_guarda_o_detalhe(self):
        self.processar([nfse()], self.cliente)
        d = self.um("SELECT * FROM Document")
        self.assertEqual((d["model"], d["direction"]), ("NFSE", "entrada"))
        self.assertEqual(fiscal_db.safe_json(d["nfse"], {})["serviceCode"], "170101")

    def test_reimportar_atualiza_sem_duplicar_e_reaudita(self):
        chave, xml = montar_nfe()
        self.processar([xml], self.cliente)
        antes = self.guardada(chave)
        self.db.execute("UPDATE Document SET status = 'pendente', auditedAt = NULL")
        u = self.processar([xml], self.cliente)
        depois = self.guardada(chave)
        self.assertEqual((self.conta("Document"), depois["id"], depois["uploadId"]), (1, antes["id"], u["id"]))
        self.assertNotEqual(depois["status"], "pendente")
        self.assertEqual(self.conta("DocumentItem"), 1)

    def test_progresso_gravado_a_cada_5_e_no_fim(self):
        vistos = []
        original = fiscal_db.update

        def espiar(db, tabela, row_id, valores):
            if tabela == "Upload" and "processed" in valores:
                vistos.append((valores["processed"], valores.get("status")))
            return original(db, tabela, row_id, valores)

        with mock.patch.object(fiscal_db, "update", espiar):
            self.processar([nota() for _ in range(7)] + ["x"] * 5, self.cliente)
        self.assertEqual(vistos, [(5, None), (10, None), (12, None), (12, "CONCLUIDO")])

    def test_envio_inexistente_ou_vazio(self):
        with self.assertRaises(ApiError):
            fiscal_ingest.process_upload(self.db, "nao-existe", [])
        u = self.processar([], self.cliente)
        self.assertEqual((u["status"], u["total"], u["processed"], u["message"]), ("CONCLUIDO", 0, 0, None))

    def test_ingest_xml_sozinho(self):
        chave, xml = montar_nfe()
        r = fiscal_ingest.ingest_xml(self.db, self.cliente, xml)
        self.assertEqual(r["outcome"], "novo")
        self.assertIn(r["status"], ("ok", "atencao", "erro"))
        self.assertNotIn("change", r)
        self.assertEqual(fiscal_ingest.ingest_xml(self.db, self.cliente, xml)["outcome"], "atualizado")
        self.assertEqual(fiscal_ingest.ingest_xml(self.db, self.cliente, cancelamento("0" * 44)),
                         {"outcome": "ignorado"})
        r = fiscal_ingest.ingest_xml(self.db, self.cliente, cancelamento(chave))
        self.assertEqual(r, {"outcome": "cancelamento", "status": "cancelada",
                             "change": {"type": "cancelada", "key": chave, "number": self.guardada(chave)["number"]}})
        with self.assertRaises(ApiError):
            fiscal_ingest.ingest_xml(self.db, "nao-existe", xml)

    def test_cancelamento_de_nota_com_xml_guardado_que_nao_e_documento(self):
        self.nova_nota(self.cliente, key="9" * 44, xml=cancelamento("1"))
        r = fiscal_ingest.ingest_xml(self.db, self.cliente, cancelamento("9" * 44))
        self.assertEqual((r["outcome"], r["status"]), ("cancelamento", None))

    def test_cstat_de_cancelada_ja_entra_cancelada(self):
        chave, xml = montar_nfe(cstat="101")
        self.processar([xml], self.cliente)
        self.assertEqual((self.guardada(chave)["cancelled"], self.guardada(chave)["status"]), (1, "cancelada"))

    def test_importacoes_da_mesma_chave_ao_mesmo_tempo(self):
        chave, xml = montar_nfe()
        fiscal_db.open_db().close()
        resultados, erros = [], []
        largada = threading.Barrier(4)

        def importar():
            db = fiscal_db.open_db()
            try:
                largada.wait(10)
                resultados.append(fiscal_ingest.ingest_xml(db, self.cliente, xml)["outcome"])
            except Exception as exc:   # noqa: BLE001
                erros.append(exc)
            finally:
                db.close()

        threads = [threading.Thread(target=importar) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(erros, [])
        self.assertEqual(sorted(resultados), ["atualizado"] * 3 + ["novo"])
        self.assertEqual((self.conta("Document", "key = ?", chave), self.conta("DocumentItem")), (1, 1))


# ------------------------------------------------------------------------------- nota autorizada (hardening 6.1)

class NotaAutorizadaTests(Base):
    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()
        self.usuario("nayara", admin=True, nome="Nayara")
        self.ctx = self.ctx_de("nayara")
        self.uid = self.chamar("GET", "me", ctx=self.ctx)["id"]

    def mandar(self, xml, nome="a.xml"):
        return self.processar([{"name": nome, "xml": xml}], self.cliente, self.uid)

    def test_mesmo_xml_com_outra_formatacao_nao_registra_mudanca(self):
        chave, xml = montar_nfe()
        self.mandar(xml)
        u = self.mandar(xml.replace("><", ">\n  <"))
        self.assertIsNone(u["message"])
        self.assertEqual(self.historico(chave), [])
        self.assertEqual(self.conta("Notification"), 0)

    def test_outro_conteudo_com_a_mesma_chave_e_recusado_registrado_e_avisado(self):
        chave, xml = montar_nfe(numero=4321)
        self.mandar(xml)
        antes = self.guardada(chave)
        u = self.mandar(forjar(xml), "forjada.xml")
        depois = self.guardada(chave)
        self.assertEqual((depois["total"], depois["xml"], depois["uploadId"]),
                         (antes["total"], antes["xml"], antes["uploadId"]))
        self.assertEqual(u["message"],
                         "1 nota(s) recusada(s): já há nota autorizada com a mesma chave e conteúdo diferente "
                         "(ex.: forjada.xml). Para trocar, apague a nota guardada e importe de novo")
        self.assertEqual((u["okCount"], u["errorCount"]), (0, 0))
        [ev] = self.historico(chave)
        self.assertEqual((ev["type"], ev["userId"], ev["userName"], ev["uploadId"], ev["clientId"], ev["number"]),
                         ("recusada", self.uid, "Nayara", u["id"], self.cliente, "4321"))
        aviso = self.um("SELECT * FROM Notification")
        self.assertEqual((aviso["type"], aviso["severity"], aviso["title"], aviso["message"], aviso["userId"]),
                         ("NOTAS_ALTERADAS", "WARN", "Nota recusada na importação",
                          "Nayara enviou lote.zip: 1 recusada(s) (nº 4321).", None))

    def test_mesmo_conteudo_com_outro_protocolo_e_recusado(self):
        chave, xml = montar_nfe()
        self.mandar(xml)
        self.mandar(re.sub(r"<nProt>\d+</nProt>", "<nProt>999999999999999</nProt>", xml))
        self.assertNotEqual(self.guardada(chave)["protocol"], "999999999999999")
        self.assertEqual([e["type"] for e in self.historico(chave)], ["recusada"])

    def test_sem_protocolo_nao_rebaixa_a_autorizada(self):
        chave, xml = montar_nfe()
        self.mandar(xml)
        u = self.mandar(sem_protocolo(xml))
        self.assertTrue(self.guardada(chave)["protocol"])
        self.assertEqual(u["message"],
                         "1 nota(s) mantida(s): a guardada tem o protocolo da SEFAZ e o arquivo não")
        self.assertEqual((u["okCount"], u["errorCount"], self.historico(chave)), (0, 0, []))

    def test_sem_protocolo_pode_ser_substituida_e_fica_registrado(self):
        chave, xml = montar_nfe(numero=77)
        self.mandar(sem_protocolo(xml))
        self.mandar(forjar(sem_protocolo(xml)))
        self.assertEqual(self.guardada(chave)["total"], 9_999_900)
        self.assertEqual([(e["type"], e["userName"]) for e in self.historico(chave)], [("substituida", "Nayara")])
        aviso = self.um("SELECT * FROM Notification")
        self.assertEqual((aviso["title"], aviso["severity"], aviso["message"]),
                         ("Notas alteradas por importação", "INFO", "Nayara enviou lote.zip: 1 substituída(s) (nº 77)."))

    def test_cancelamento_registrado_uma_vez_e_a_nota_nao_volta(self):
        chave, xml = montar_nfe()
        self.mandar(xml)
        self.mandar(cancelamento(chave))
        self.mandar(cancelamento(chave))
        self.mandar(xml)
        d = self.guardada(chave)
        self.assertEqual((d["cancelled"], d["status"]), (1, "cancelada"))
        self.assertEqual([(e["type"], e["userName"]) for e in self.historico(chave)], [("cancelada", "Nayara")])

    def test_reimportar_com_cstat_de_cancelada_registra_o_cancelamento(self):
        chave, xml = montar_nfe()
        self.mandar(sem_protocolo(xml))
        self.mandar(xml.replace("<cStat>100</cStat>", "<cStat>151</cStat>"))
        self.assertEqual([e["type"] for e in self.historico(chave)], ["cancelada"])

    def test_um_aviso_por_envio_com_os_5_primeiros_numeros(self):
        pares = [montar_nfe(numero=n) for n in range(1, 8)]
        self.processar([sem_protocolo(x) for _, x in pares], self.cliente)
        arquivos = [forjar(sem_protocolo(x)) for _, x in pares[:6]] + [cancelamento(pares[6][0])]
        self.processar(arquivos, self.cliente)
        [aviso] = self.todos("SELECT * FROM Notification")
        self.assertEqual(aviso["message"],
                         "Importação enviou lote.zip: 6 substituída(s) (nº 1, 2, 3, 4, 5…); 1 cancelada(s) (nº 7).")

    def test_apagar_e_importar_de_novo_troca_e_o_historico_fica(self):
        chave, xml = montar_nfe()
        self.mandar(xml)
        self.mandar(forjar(xml))
        self.db.execute("DELETE FROM Document WHERE key = ?", (chave,))
        self.mandar(forjar(xml))
        self.assertEqual(self.guardada(chave)["total"], 9_999_900)
        self.assertEqual(len(self.historico(chave)), 1)

    def test_o_envio_pela_rota_guarda_quem_enviou(self):
        chave, xml = montar_nfe()
        self.enviar([arquivo("rota.xml", xml)], self.cliente, self.ctx)
        self.enviar([arquivo("forjada.xml", forjar(xml))], self.cliente, self.ctx)
        self.assertEqual({u["userId"] for u in self.todos("SELECT userId FROM Upload")}, {self.uid})
        self.assertEqual([e["userName"] for e in self.historico(chave)], ["Nayara"])


# ------------------------------------------------------------------------------- detecção do cliente (clients.test.ts)

class DeteccaoTests(Base):
    def criados(self, u):
        return fiscal_db.safe_json(u["createdClients"], None)

    def test_lote_de_entradas_cria_so_a_empresa_que_se_repete(self):
        u = self.processar([nota(FORN, EMPRESA), nota(FORN2, EMPRESA), nota(FORN, EMPRESA)])
        [c] = self.todos("SELECT * FROM Client")
        self.assertEqual((c["cnpj"], c["name"], c["regime"], c["city"], c["cityCode"], c["uf"]),
                         (EMPRESA, "Empresa 5566", "A_DEFINIR", "Maringá", "4115200", "PR"))
        self.assertEqual(self.criados(u), ["Empresa 5566"])
        self.assertEqual(self.conta("Document", "clientId = ? AND direction = 'entrada'", c["id"]), 3)
        self.assertEqual(u["clientId"], c["id"])
        [e] = self.todos("SELECT * FROM Establishment")
        self.assertEqual((e["cnpj"], e["label"], e["isMatriz"]), (EMPRESA, "Matriz", 1))

    def test_saida_filial_pulada_e_cliente_escolhido(self):
        self.processar([nota(FORN, EMPRESA), nota(FORN2, EMPRESA)])
        u = self.processar([nota(EMPRESA, OUTRA, crt="1")])
        self.assertEqual((self.criados(u), self.conta("Document", "direction = 'saida'")), ([], 1))

        self.processar([nota(FORN2, FILIAL), nota(FORN2, FILIAL)])
        c = self.um("SELECT id FROM Client WHERE cnpj = ?", EMPRESA)["id"]
        self.assertEqual(sorted(e["cnpj"] for e in self.todos("SELECT cnpj FROM Establishment WHERE clientId = ?", c)),
                         sorted([EMPRESA, FILIAL]))
        self.assertEqual(self.um("SELECT label FROM Establishment WHERE cnpj = ?", FILIAL)["label"], "Filial Maringá")
        self.assertEqual(self.conta("Client"), 1)

        u = self.processar([nota(FORN, FORN2)])
        self.assertEqual((u["skipped"], u["clientId"], self.conta("Client")), (1, None, 1))
        self.assertEqual(u["message"],
                         "1 nota(s) sem cliente identificado: cadastre o cliente ou escolha-o antes de importar")

        u = self.processar([{"name": "alheia%d.xml" % i, "xml": nota(FORN, OUTRA)} for i in range(4)]
                           + [{"name": "minha.xml", "xml": nota(FORN, EMPRESA)}], c)
        self.assertEqual((u["skipped"], u["okCount"] + u["errorCount"], u["processed"]), (4, 1, 5))
        self.assertEqual(u["message"],
                         "4 nota(s) não são de Empresa 5566 (ex.: alheia0.xml, alheia1.xml, alheia2.xml)")

    def test_empresa_emitente_do_simples_com_cliente_novo(self):
        self.processar([nota(EMPRESA, FORN, crt="1"), nota(EMPRESA, FORN2, crt="1")])
        c = self.um("SELECT * FROM Client")
        self.assertEqual((c["cnpj"], c["regime"]), (EMPRESA, "SIMPLES_NACIONAL"))

    def test_destinatario_cpf_e_emitente_cpf(self):
        cpf = "12345678901"
        u = self.processar([nota(EMPRESA, cpf), nota(EMPRESA, cpf)])
        self.assertEqual(self.um("SELECT cnpj FROM Client")["cnpj"], EMPRESA)
        self.assertEqual(u["skipped"], 0)
        self.db.execute("DELETE FROM Client")
        u = self.processar([nota(cpf, EMPRESA), nota(cpf, EMPRESA)])
        self.assertEqual((u["skipped"], self.conta("Client")), (2, 0))

    def test_cliente_principal_e_o_mais_usado_e_o_primeiro_no_empate(self):
        a, b = self.empresa(), self.novo_cliente(name="B", cnpj=OUTRA)
        u = self.processar([nota(FORN, EMPRESA), nota(FORN, OUTRA), nota(FORN, OUTRA)])
        self.assertEqual(u["clientId"], b)
        u = self.processar([nota(FORN, EMPRESA), nota(FORN, OUTRA)])
        self.assertEqual(u["clientId"], a)

    def test_raiz_de_estabelecimento_de_outra_raiz_leva_a_nota_ao_cliente(self):
        c = self.empresa()
        fiscal_db.insert(self.db, "Establishment", {"clientId": c, "cnpj": OUTRA, "label": "Outra"})
        self.processar([nota(OUTRA, FORN)])
        d = self.um("SELECT clientId, direction FROM Document")
        self.assertEqual((d["clientId"], d["direction"]), (c, "saida"))
        u = self.processar([nota(FORN, OUTRA)], c)
        self.assertEqual(u["skipped"], 0)

    def test_cancelamento_sem_cliente_vai_para_o_dono_da_nota(self):
        c = self.empresa()
        chave, xml = montar_nfe()
        self.processar([xml])
        u = self.processar([cancelamento(chave), cancelamento("8" * 44)])
        self.assertEqual((u["skipped"], u["okCount"], u["clientId"]), (1, 1, c))
        self.assertEqual(self.guardada(chave)["status"], "cancelada")

    def test_nome_vazio_usa_o_cnpj(self):
        self.processar([nota(EMPRESA, FORN, nome=""), nota(EMPRESA, FORN2, nome="")])
        self.assertEqual(self.um("SELECT name FROM Client")["name"], EMPRESA)


# ------------------------------------------------------------------------------------------- rota de envio

class EnvioTests(Base):
    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()

    def test_xml_avulso_entra_e_o_progresso_fecha(self):
        antes = fiscal_db.read_rev()
        [u] = self.enviar([arquivo("boa.xml", nota())], self.cliente)
        self.assertEqual((u["status"], u["total"], u["processed"], u["okCount"] + u["errorCount"], u["kind"],
                          u["clientName"], u["createdClients"], u["message"]),
                         ("CONCLUIDO", 1, 1, 1, "XML", "Empresa", [], None))
        self.assertGreater(fiscal_db.read_rev(), antes + 1, "a tarefa sobe a revisão ao terminar, além da rota")

    def test_resposta_sao_as_linhas_criadas(self):
        with mock.patch.object(fiscal_jobs, "enqueue") as fila:
            [u] = self.chamar("POST", "uploads", b={"clientId": self.cliente, "files": [arquivo("A.XML", "x")]})
        self.assertEqual(fila.call_args.args[1], 1)
        self.assertEqual(set(u), {"id", "officeId", "userId", "clientId", "fileName", "skipped", "createdClients",
                                  "kind", "status", "total", "processed", "okCount", "errorCount", "message",
                                  "createdAt"})
        self.assertEqual((u["officeId"], u["userId"], u["clientId"], u["createdClients"], u["status"], u["message"]),
                         ("cutflow", "maquina", self.cliente, "[]", "PROCESSANDO", None))
        self.assertTrue(u["createdAt"].endswith("Z"))

    def test_zip_com_varias_notas(self):
        pacote = fazer_zip([("ruim.xml", nota(items=[ITEM_RUIM])), ("servico.xml", nfse()), ("leia-me.txt", "x")])
        [u] = self.enviar([arquivo("lote.ZIP", pacote)], self.cliente)
        self.assertEqual((u["status"], u["total"], u["kind"]), ("CONCLUIDO", 2, "ZIP"))
        self.assertGreaterEqual(u["errorCount"], 1)
        self.assertEqual(self.conta("Document"), 2)

    def test_xml_acima_do_limite_vira_erro_com_motivo(self):
        with mock.patch.object(fiscal_db.LOG, "warning"):
            [u] = self.enviar([arquivo("enorme.xml", b"x" * (5 * 1024 * 1024 + 1))], self.cliente)
        self.assertEqual((u["status"], u["message"]), ("ERRO", "Arquivo grande demais para um XML fiscal."))

    def test_xml_no_limite_e_processado(self):
        with mock.patch.object(fiscal_db.LOG, "warning"):
            [u] = self.enviar([arquivo("quase.xml", b"x" * (5 * 1024 * 1024))], self.cliente)
        self.assertEqual(u["status"], "CONCLUIDO")

    def test_zip_recusado_vira_erro_com_a_mensagem_e_nada_entra(self):
        bomba = fazer_zip([("ok.xml", nota()), ("bomba.xml", b"A" * (4 * 1024 * 1024))])
        with mock.patch.object(fiscal_db.LOG, "warning"):
            [a, b] = self.enviar([arquivo("bomba.zip", bomba), arquivo("torto.zip", b"nada")], self.cliente)
        self.assertEqual((a["status"], a["message"]),
                         ("ERRO", "bomba.xml tem compressão suspeita (possível zip bomb)."))
        self.assertEqual((b["status"], b["message"]), ("ERRO", "ZIP inválido ou corrompido."))
        self.assertEqual(self.conta("Document"), 0)

    def test_xml_com_utf8_ruim_e_bom(self):
        latin1 = b"\xef\xbb\xbf" + nota(nome="X").encode().replace(b">X<", b">Jos\xe9<")
        [u] = self.enviar([arquivo("bom.xml", latin1)], self.cliente)
        self.assertEqual(u["status"], "CONCLUIDO")
        self.assertEqual(self.um("SELECT emitterName FROM Document")["emitterName"], "Jos�")

    def falso_sped(self, fn):
        modulo = types.ModuleType("fiscal_sped")
        def importar(aberta, upload_id, nome, lido):
            with aberta() as db:
                fn(db, upload_id, nome, lido)

        modulo.import_sped = importar
        modulo.read_sped = lambda dados: {"lido": dados}
        return mock.patch.dict(sys.modules, {"fiscal_sped": modulo})

    def test_txt_vai_para_o_sped_com_os_bytes(self):
        visto = []

        def processar(db, upload_id, nome, lido):
            visto.append((nome, lido))
            fiscal_db.update(db, "Upload", upload_id, {"status": "CONCLUIDO", "message": "confere"})

        with self.falso_sped(processar):
            [u] = self.enviar([arquivo("efd.TXT", b"|0000|\xe9|")], self.cliente)
        self.assertEqual((u["kind"], u["status"], u["message"]), ("SPED", "CONCLUIDO", "confere"))
        self.assertEqual(visto, [("efd.TXT", {"lido": b"|0000|\xe9|"})])

    def test_sped_quebrado_vira_erro_com_a_mensagem_cortada_em_300(self):
        def quebrar(*_):
            raise ValueError("SPED sem o registro 0000. " + "y" * 400)

        with self.falso_sped(quebrar), mock.patch.object(fiscal_db.LOG, "warning"):
            [u] = self.enviar([arquivo("sped.txt", "|0000|")], self.cliente)
        self.assertEqual((u["status"], len(u["message"])), ("ERRO", 300))
        self.assertTrue(u["message"].startswith("SPED sem o registro 0000."))

    def test_txt_com_o_fiscal_sped_de_verdade(self):
        efd = "|0000|017|0|01102026|31102026|Empresa|%s||PR|123|4115200||||A|1|\n" % EMPRESA
        with mock.patch.object(fiscal_db.LOG, "warning"):
            [bom, ruim] = self.enviar([arquivo("efd.txt", efd), arquivo("torto.txt", "|0000|")])
        self.assertEqual((bom["status"], bom["clientName"], bom["message"]),
                         ("CONCLUIDO", "Empresa", "O SPED confere com as notas importadas."))
        self.assertEqual(ruim["status"], "ERRO")
        self.assertIn("SPED", ruim["message"])
        self.assertEqual(self.conta("SpedFile"), 1)

    def test_erro_sem_texto(self):
        def quebrar(*_):
            raise MemoryError()

        with self.falso_sped(quebrar), mock.patch.object(fiscal_db.LOG, "warning"):
            [u] = self.enviar([arquivo("sped.txt", "|0000|")], self.cliente)
        self.assertEqual(u["message"], "Falha ao processar.")

    def test_falha_ate_para_gravar_o_erro_nao_derruba_a_fila(self):
        def quebrar(db, *_):
            raise ValueError("x")

        with self.falso_sped(quebrar), mock.patch.object(fiscal_db.LOG, "warning"), \
                mock.patch.object(fiscal_db, "update", side_effect=OSError("disco")), \
                self.assertLogs("nest.server", "ERROR"):
            self.chamar("POST", "uploads", b={"files": [arquivo("s.txt", "x")]})
            self._esperar()
        self.assertEqual(self.um("SELECT status FROM Upload")["status"], "PROCESSANDO")
        self.assertEqual(fiscal_jobs.queued_bytes(), 0)

    def test_sem_arquivo_e_400(self):
        for b in ({"files": []}, {}, None, {"clientId": self.cliente}):
            self.assertEqual(self.erro(400, "POST", "uploads", b=b), "Escolha ao menos um arquivo.")

    def test_corpo_fora_do_formato(self):
        ruins = ("texto", [], {"files": "x"}, {"files": None}, {"files": [1]}, {"files": [{"name": "a.xml"}]},
                 {"files": [{"name": 1, "b64": ""}]}, {"files": [{"name": "a.xml", "b64": "!!!!"}]},
                 {"files": [{"name": "a.xml", "b64": "abc"}]}, {"files": [{"name": "a.xml", "b64": "ção="}]},
                 {"files": [arquivo("a.xml", "x")], "clientId": 3})
        for b in ruins:
            self.assertEqual(self.erro(400, "POST", "uploads", b=b), "Dados inválidos.", repr(b))
        self.assertEqual(self.conta("Upload"), 0)

    def test_21_arquivos(self):
        vinte = [arquivo("%d.xml" % i, "x") for i in range(20)]
        with mock.patch.object(fiscal_jobs, "enqueue"):
            self.assertEqual(len(self.chamar("POST", "uploads", b={"files": vinte})), 20)
        self.assertEqual(self.erro(413, "POST", "uploads", b={"files": vinte + vinte[:1]}), "reach files limit")

    def test_tamanho_por_arquivo_e_do_envio(self):
        with mock.patch.object(fiscal_ingest, "MAX_UPLOAD_FILE_BYTES", 10), \
                mock.patch.object(fiscal_ingest, "MAX_UPLOAD_TOTAL_BYTES", 15), \
                mock.patch.object(fiscal_jobs, "enqueue"):
            for n in (8, 9, 10):
                self.chamar("POST", "uploads", b={"files": [arquivo("a.xml", b"x" * n)]})
            for n in (11, 12, 13, 400):
                self.assertEqual(self.erro(413, "POST", "uploads", b={"files": [arquivo("a.xml", b"x" * n)]}),
                                 "request file too large", n)
            self.chamar("POST", "uploads", b={"files": [arquivo("a.xml", b"x" * 10), arquivo("b.xml", b"x" * 5)]})
            self.assertEqual(
                self.erro(413, "POST", "uploads",
                          b={"files": [arquivo("a.xml", b"x" * 10), arquivo("b.xml", b"x" * 6)]}),
                "O envio passa de 0 MB. Envie em partes.")

    def test_mensagem_do_envio_acima_de_50_mb(self):
        self.assertEqual(fiscal_ingest.ENVIO_GRANDE % (fiscal_ingest.MAX_UPLOAD_TOTAL_BYTES // 1048576),
                         "O envio passa de 50 MB. Envie em partes.")

    def test_ordem_das_recusas(self):
        ana = self.analista(["importar"])
        muitos = [arquivo("%d.xml" % i, "x") for i in range(21)]
        self.erro(413, "POST", "uploads", b={"clientId": "nao-existe", "files": muitos}, ctx=ana)
        self.assertEqual(self.erro(404, "POST", "uploads", b={"clientId": "nao-existe", "files": []}, ctx=ana),
                         "Cliente não encontrado.")
        for escolha in (None, "", "auto"):
            self.assertEqual(self.erro(403, "POST", "uploads", b={"clientId": escolha, "files": []}, ctx=ana),
                             "Escolha o cliente antes de importar. Seu perfil não cria clientes.")
        self.assertEqual(self.erro(400, "POST", "uploads", b={"clientId": self.cliente, "files": []}, ctx=ana),
                         "Escolha ao menos um arquivo.")

    def test_analista_importa_no_cliente_escolhido_e_o_gestor_detecta(self):
        ana = self.analista(["importar"])
        [u] = self.enviar([arquivo("a.xml", nota())], self.cliente, ana)
        self.assertEqual(u["status"], "CONCLUIDO")
        bia = self.analista(["importar", "clientes.gerenciar"], "bia")
        [u] = self.enviar([arquivo("a.xml", nota())], "auto", bia)
        self.assertEqual((u["status"], u["clientName"]), ("CONCLUIDO", "Empresa"))

    def test_nome_do_arquivo_so_para_exibir(self):
        nomes = ["C:\\temp\\..\\nota\x00\x1f\x7f.xml", "../../x/", "a" * 300 + ".zip", "me\ud800io.xml"]
        with mock.patch.object(fiscal_jobs, "enqueue"):
            criados = self.chamar("POST", "uploads", b={"files": [{"name": n, "b64": ""} for n in nomes]})
        self.assertEqual([(u["fileName"], u["kind"]) for u in criados],
                         [("nota.xml", "XML"), ("arquivo", "XML"), ("a" * 200, "XML"), ("me?io.xml", "XML")])

    def test_fila_cheia_e_503_e_nao_cria_nada(self):
        with mock.patch.object(fiscal_jobs, "MAX_QUEUED_BYTES", 10), mock.patch.object(fiscal_jobs, "enqueue"):
            self.chamar("POST", "uploads", b={"files": [arquivo("a.xml", b"x" * 10)]})
            self.assertEqual(self.erro(503, "POST", "uploads", b={"files": [arquivo("a.xml", b"x" * 11)]}),
                             "Há muitas importações na fila. Tente de novo em alguns minutos.")
            with mock.patch.object(fiscal_jobs, "queued_bytes", return_value=8):
                self.erro(503, "POST", "uploads", b={"files": [arquivo("a.xml", b"x" * 3)]})
                self.chamar("POST", "uploads", b={"files": [arquivo("a.xml", b"x" * 2)]})
        self.assertEqual(self.conta("Upload"), 2)

    def test_lista_os_30_mais_recentes_e_o_detalhe(self):
        for i in range(32):
            fiscal_db.insert(self.db, "Upload", {"fileName": "%02d.xml" % i, "kind": "XML", "createdAt": 1000 + i // 2,
                                                 "createdClients": "lixo" if i == 31 else '["A"]'})
        lista = self.chamar("GET", "uploads")
        self.assertEqual([u["fileName"] for u in lista[:3]], ["31.xml", "30.xml", "29.xml"])
        self.assertEqual((len(lista), lista[0]["createdClients"], lista[1]["createdClients"], lista[0]["clientName"]),
                         (30, [], ["A"], None))
        um = self.chamar("GET", "uploads/" + lista[0]["id"])
        self.assertEqual(um, lista[0])
        self.assertEqual(set(um), {"id", "fileName", "kind", "status", "total", "processed", "okCount", "errorCount",
                                   "skipped", "message", "createdAt", "clientName", "createdClients"})

    def test_id_alheio_404_e_perfil_sem_acesso_403(self):
        self.assertEqual(self.erro(404, "GET", "uploads/nao-existe"), "Registro não encontrado.")
        self.assertEqual(self.erro(404, "GET", "audit/runs/nao-existe"), "Registro não encontrado.")
        leitor = self.analista(["notas"])
        self.erro(403, "GET", "uploads/x", ctx=leitor)
        self.erro(403, "GET", "audit/runs/x", ctx=leitor)
        self.erro(403, "POST", "uploads", b={}, ctx=leitor)

    def test_leituras_durante_a_importacao_nao_travam(self):
        pacote = fazer_zip([("%d.xml" % i, nota()) for i in range(40)])
        criados = []

        def mandar():
            criados.extend(self.chamar("POST", "uploads", b={"clientId": self.cliente,
                                                             "files": [arquivo("l.zip", pacote)]}))

        threads = [threading.Thread(target=mandar) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        fim = time.monotonic() + 30
        while time.monotonic() < fim:
            lista = self.chamar("GET", "uploads")
            self.chamar("POST", "notifications/read")
            if len(lista) == 3 and all(u["status"] != "PROCESSANDO" for u in lista):
                break
        self._esperar()
        self.assertEqual([(u["status"], u["processed"], u["message"]) for u in self.chamar("GET", "uploads")],
                         [("CONCLUIDO", 40, None)] * 3)
        self.assertEqual(self.conta("Document"), 40, "as três remessas têm as mesmas 40 notas")


# ------------------------------------------------------------------------------------------- auditoria

class AuditoriaTests(Base):
    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()

    def importar(self):
        self.processar([nota(), nota(FORN2, items=[ITEM_RUIM], nome="Ruim"), nfse()], self.cliente)

    def rodar(self, **b):
        run = self.chamar("POST", "audit/run", b={"clientId": self.cliente, **b})
        self._esperar()
        return run, self.chamar("GET", "audit/runs/" + run["id"])

    def test_roda_todas_informa_o_progresso_e_conclui(self):
        self.importar()
        self.db.execute("UPDATE Document SET status = 'pendente', auditedAt = NULL")
        self.db.execute("DELETE FROM Finding")
        antes = fiscal_db.read_rev()
        run, fim = self.rodar()
        self.assertEqual((run["status"], run["total"], run["processed"], run["finishedAt"], run["clientId"]),
                         ("RODANDO", 3, 0, None, self.cliente))
        self.assertEqual((fim["status"], fim["processed"], fim["total"]), ("CONCLUIDA", 3, 3))
        self.assertIsNotNone(fim["finishedAt"])
        self.assertEqual(self.conta("Document", "status = 'pendente' OR auditedAt IS NULL"), 0)
        self.assertGreater(self.conta("Finding"), 0)
        self.assertGreater(fiscal_db.read_rev(), antes + 1)

    def test_periodo_sem_notas_fecha_vazia_e_periodo_filtra(self):
        self.importar()
        run, fim = self.rodar(**{"from": "2030-01-01", "to": "2030-01-31"})
        self.assertEqual((run["total"], fim["status"], fim["processed"]), (0, "CONCLUIDA", 0))
        self.assertEqual(self.rodar(**{"from": "2026-10-20", "to": "2026-10-20"})[0]["total"], 2)
        self.assertEqual(self.rodar(to="2026-10-15")[0]["total"], 1)
        self.assertEqual(self.rodar(**{"from": "", "to": ""})[0]["total"], 3)

    def test_progresso_a_cada_10(self):
        for _ in range(23):
            self.nova_nota(self.cliente, xml=nota())
        vistos = []
        original = fiscal_db.update

        def espiar(db, tabela, row_id, valores):
            if tabela == "AuditRun":
                vistos.append((valores.get("processed"), valores.get("status")))
            return original(db, tabela, row_id, valores)

        with mock.patch.object(fiscal_db, "update", espiar):
            self.rodar()
        self.assertEqual(vistos, [(10, None), (20, None), (23, None), (23, "CONCLUIDA")])

    def test_reauditar_mantem_a_direcao_guardada(self):
        chave, xml = montar_nfe(items=[ITEM_RUIM])
        self.processar([xml], self.cliente)
        self.db.execute("UPDATE Document SET direction = 'saida'")
        self.rodar()
        d = self.guardada(chave)
        self.assertEqual(d["direction"], "saida")
        self.assertIn(d["verdict"], ("corrigir", "cancelar_reemitir"))

    def test_erro_no_meio_marca_a_rodada_sem_data_de_fim(self):
        self.nova_nota(self.cliente, xml="lixo")
        with self.assertLogs("nest.server", "ERROR"):
            _, fim = self.rodar()
        self.assertEqual((fim["status"], fim["processed"], fim["finishedAt"]), ("ERRO", 0, None))

    def test_falha_ate_para_marcar_o_erro(self):
        self.nova_nota(self.cliente, xml="lixo")
        with mock.patch.object(fiscal_db, "update", side_effect=OSError("disco")), \
                self.assertLogs("nest.server", "ERROR") as registro:
            self.rodar()
        self.assertEqual(len(registro.records), 2)
        self.assertEqual(self.um("SELECT status FROM AuditRun")["status"], "RODANDO")

    def test_nao_roda_duas_no_mesmo_cliente(self):
        fiscal_db.insert(self.db, "AuditRun", {"clientId": self.cliente})
        self.assertEqual(self.erro(409, "POST", "audit/run", b={"clientId": self.cliente}),
                         "Já existe uma auditoria rodando para este cliente. Aguarde terminar.")
        outro = self.novo_cliente(cnpj=OUTRA)
        self.chamar("POST", "audit/run", b={"clientId": outro})

    def test_disparadas_no_mesmo_instante_so_uma_entra(self):
        fiscal_db.open_db().close()
        entraram, recusadas = [], []
        largada = threading.Barrier(6)

        def disparar():
            db = fiscal_db.open_db()
            try:
                largada.wait(10)
                entraram.append(fiscal_audit.run_client_audit(db, self.cliente))
            except ApiError as exc:
                recusadas.append(exc.status)
            finally:
                db.close()

        with mock.patch.object(fiscal_jobs, "start"):   # a rodada fica RODANDO até o fim do teste
            threads = [threading.Thread(target=disparar) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
        self.assertEqual((len(entraram), recusadas, self.conta("AuditRun")), (1, [409] * 5, 1))

    def test_pedido_invalido(self):
        for b in (None, {}, [], {"clientId": 1}, {"clientId": self.cliente, "from": None},
                  {"clientId": self.cliente, "to": 3}):
            self.assertEqual(self.erro(400, "POST", "audit/run", b=b), "Dados inválidos.", repr(b))
        self.assertEqual(self.erro(400, "POST", "audit/run", b={"clientId": ""}), "Escolha um cliente.")
        self.assertEqual(self.erro(400, "POST", "audit/run", b={"clientId": "x" * 101}), "Cliente inválido.")
        self.erro(404, "POST", "audit/run", b={"clientId": "nao-existe"})
        self.assertEqual(self.erro(400, "POST", "audit/run", b={"clientId": self.cliente, "from": "ontem"}),
                         "Data inválida. Use AAAA-MM-DD.")
        self.assertEqual(self.conta("AuditRun"), 0)

    def test_permissao_de_rodar(self):
        so_ver = self.analista(["auditoria"])
        self.erro(403, "POST", "audit/run", b={"clientId": self.cliente}, ctx=so_ver)

    def test_auditar_uma_nota_gravada(self):
        doc = self.nova_nota(self.cliente, xml=nota(items=[ITEM_RUIM]), items=[{"cfop": "5949"}])
        self.assertEqual(fiscal_audit.audit_stored_document(self.db, doc), "erro")
        item = self.um("SELECT id FROM DocumentItem WHERE documentId = ?", doc)["id"]
        achado = self.um("SELECT * FROM Finding WHERE ruleCode = 'cfop-cclasstrib-remessa'")
        self.assertEqual(achado["itemId"], item)
        self.assertIsNone(self.um("SELECT itemId FROM Finding WHERE ruleCode = 'chave-dv'")["itemId"])
        n = self.conta("Finding")
        fiscal_audit.audit_stored_document(self.db, doc)
        self.assertEqual(self.conta("Finding"), n, "reauditar troca os achados, não acumula")
        self.assertIsNone(fiscal_audit.audit_stored_document(
            self.db, self.nova_nota(self.cliente, xml=cancelamento("1"))))
        with self.assertRaises(ApiError):
            fiscal_audit.audit_stored_document(self.db, "nao-existe")
        with self.assertRaises(ApiError):
            fiscal_audit.client_context(self.db, "nao-existe")
        self.assertEqual(fiscal_audit.client_context(self.db, self.cliente),
                         {"cnpjRoot": EMPRESA[:8], "cityCode": "4115200", "city": "Maringá"})

    def test_achados_por_regra_somam_itens_e_contam_notas(self):
        chave, xml = montar_nfe(FORN2, items=[ITEM_RUIM, ITEM_RUIM])
        self.processar([xml, nota()], self.cliente)
        d = self.guardada(chave)
        regras = self.chamar("GET", "audit/rules", q={"clientId": self.cliente, "direction": "all"})
        g = next(r for r in regras if r["code"] == "cfop-cclasstrib-remessa")
        self.assertEqual((g["items"], g["notes"], g["severity"], g["sampleNotes"]),
                         (2, 1, "erro", [{"id": d["id"], "number": d["number"]}]))
        self.assertEqual(g["fixTag"], self.um("SELECT fixTag FROM Rule WHERE code = ?", g["code"])["fixTag"]
                         .replace("{esperado}", "410999"))
        self.assertEqual(set(g), {"code", "title", "severity", "description", "fixTag", "items", "notes",
                                  "sampleNotes"})

    def achado(self, doc, code, sev):
        fiscal_db.insert(self.db, "Finding", {"documentId": doc, "ruleCode": code, "field": "f", "kind": "tecnica",
                                              "severity": sev, "observed": "1", "expected": "2"})

    def test_grupos_gravidade_ordem_amostras_e_filtros(self):
        docs = [self.nova_nota(self.cliente, number=str(i), status="erro") for i in range(10)]
        cancelada = self.nova_nota(self.cliente, status="cancelada")
        fora = self.nova_nota(self.cliente, status="erro", issuedAt=0, direction="saida")
        for d in docs:
            self.achado(d, "chave-dv", "atencao")
        self.achado(docs[9], "chave-dv", "erro")
        self.achado(docs[0], "situacao-sefaz", "erro")
        self.achado(docs[0], "destino-cadastro", "a_verificar")
        self.achado(docs[0], "destino-cadastro", "ok")
        self.achado(docs[1], "regra-que-nao-existe", "erro")
        self.achado(cancelada, "situacao-sefaz", "erro")
        self.achado(fora, "situacao-sefaz", "erro")
        self.db.execute("UPDATE Rule SET fixTag = '<a>{esperado}</a>{esperado}' WHERE code = 'chave-dv'")
        grupos = self.chamar("GET", "audit/rules", q={"clientId": self.cliente, "from": "2026-01-01"})
        self.assertEqual([(g["code"], g["severity"], g["items"], g["notes"]) for g in grupos],
                         [("chave-dv", "erro", 11, 10), ("situacao-sefaz", "erro", 1, 1),
                          ("destino-cadastro", "a_verificar", 1, 1)])
        self.assertEqual(len(grupos[0]["sampleNotes"]), 8)
        self.assertEqual(grupos[0]["fixTag"], "<a>…</a>{esperado}")
        saidas = self.chamar("GET", "audit/rules", q={"clientId": self.cliente, "direction": "saida"})
        self.assertEqual([(g["code"], g["items"]) for g in saidas], [("situacao-sefaz", 1)])

    def test_fornecedores_e_clientes(self):
        a, b, c = FORN, FORN2, OUTRA
        for status in ("erro", "atencao", "ok"):
            self.nova_nota(self.cliente, emitterCnpj=a, emitterName="A", status=status)
        for _ in range(2):
            self.nova_nota(self.cliente, emitterCnpj=b, emitterName="B", status="erro")
        self.nova_nota(self.cliente, emitterCnpj=b, emitterName="B", status="cancelada")
        self.nova_nota(self.cliente, direction="saida", recipientCnpj=c, recipientName="C", status="atencao")
        self.nova_nota(self.cliente, direction="saida", recipientCnpj=a, recipientName="Outro nome", status="ok")
        q = {"clientId": self.cliente}
        entradas = [{"cnpj": b, "name": "B", "notes": 2, "withError": 2, "withAttention": 0},
                    {"cnpj": a, "name": "A", "notes": 3, "withError": 1, "withAttention": 1}]
        self.assertEqual(self.chamar("GET", "audit/suppliers", q=q), entradas)
        self.assertEqual(self.chamar("GET", "audit/suppliers", q={**q, "direction": "entrada"}), entradas)
        self.assertLess(a, c)
        self.assertEqual(self.chamar("GET", "audit/suppliers", q={**q, "direction": "saida"}),
                         [{"cnpj": a, "name": "Outro nome", "notes": 1, "withError": 0, "withAttention": 0},
                          {"cnpj": c, "name": "C", "notes": 1, "withError": 0, "withAttention": 1}])
        todos = self.chamar("GET", "audit/suppliers", q={**q, "direction": "all"})
        self.assertEqual([(g["name"], g["notes"]) for g in todos], [("B", 2), ("A", 4), ("C", 1)])
        self.assertEqual(self.chamar("GET", "audit/suppliers", q={**q, "to": "2000-01-01"}), [])

    def test_consultas_validam_cliente_e_datas(self):
        for rota in ("audit/rules", "audit/suppliers"):
            self.assertEqual(self.erro(400, "GET", rota), "Escolha um cliente.")
            self.erro(404, "GET", rota, q={"clientId": "nao-existe"})
            self.erro(400, "GET", rota, q={"clientId": ["a", "b"]})
            self.erro(400, "GET", rota, q={"clientId": self.cliente, "from": "2026-13-99"})


# ------------------------------------------------------------------------------- fila, recuperação e restauração

class FilaTests(Base):
    def test_uma_tarefa_por_vez_na_ordem_e_os_bytes_saem_no_fim(self):
        porta, comecou = threading.Event(), threading.Event()
        ordem, juntas, ativas = [], [], []

        def tarefa(i):
            def rodar():
                ativas.append(i)
                juntas.append(len(ativas))
                comecou.set()
                porta.wait(10)
                ordem.append(i)
                ativas.remove(i)
            return rodar

        for i in range(4):
            fiscal_jobs.enqueue(tarefa(i), 10)
        self.assertTrue(comecou.wait(10))
        self.assertEqual(fiscal_jobs.queued_bytes(), 40)
        self.assertFalse(fiscal_jobs.wait_idle(0.05))
        porta.set()
        self._esperar()
        self.assertEqual((ordem, max(juntas), fiscal_jobs.queued_bytes()), ([0, 1, 2, 3], 1, 0))
        self.assertIsNone(fiscal_jobs._operario)

    def test_tarefa_que_estoura_nao_para_a_fila(self):
        feito = []

        def estourar():
            raise KeyboardInterrupt()

        with self.assertLogs("nest.server", "ERROR"):
            fiscal_jobs.enqueue(estourar, 5)
            fiscal_jobs.enqueue(lambda: feito.append(1), 5)
            fiscal_jobs.start(estourar)
            self._esperar()
        self.assertEqual((feito, fiscal_jobs.queued_bytes()), ([1], 0))

    def test_tarefa_solta_roda_em_paralelo_com_a_fila_e_e_daemon(self):
        porta = threading.Event()
        daemons = []
        fiscal_jobs.enqueue(lambda: (daemons.append(threading.current_thread().daemon), porta.wait(10)), 0)
        fiscal_jobs.start(lambda: (daemons.append(threading.current_thread().daemon), porta.set()))
        self._esperar()
        self.assertEqual(daemons, [True, True])

    def test_estado_sobrevive_a_recarga_da_api(self):
        porta = threading.Event()
        fiscal_jobs.enqueue(lambda: porta.wait(10), 7)
        spec = importlib.util.spec_from_file_location("fiscal_api_recarregada", Path(api.__file__))
        nova = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(nova)
        self.assertIs(sys.modules["fiscal_jobs"], fiscal_jobs)
        self.assertEqual(fiscal_jobs.queued_bytes(), 7)
        porta.set()
        self._esperar()

    def test_revisao_no_maximo_uma_vez_por_segundo(self):
        with mock.patch.object(fiscal_db, "bump_rev") as sobe, mock.patch.object(fiscal_jobs, "_avisado", 0.0), \
                mock.patch.object(fiscal_jobs.time, "monotonic", side_effect=[100.0, 100.5, 100.6, 101.0]):
            fiscal_jobs.bump()
            fiscal_jobs.bump()
            fiscal_jobs.bump(force=True)
            fiscal_jobs.bump()
        self.assertEqual(sobe.call_count, 2)

    def test_revisao_sobe_com_o_store_lock(self):
        """A restauração troca os arquivos de data/ (a revisão entre eles) segurando o store.LOCK."""
        subiu = threading.Event()

        def subir():
            fiscal_jobs.bump(force=True)
            subiu.set()

        with mock.patch.object(fiscal_db, "bump_rev", wraps=fiscal_db.bump_rev) as sobe:
            with store.LOCK:
                outra = threading.Thread(target=subir)
                outra.start()
                self.assertFalse(subiu.wait(0.2))
                sobe.assert_not_called()
            self.assertTrue(subiu.wait(10))
            outra.join(10)
        sobe.assert_called_once()

    def test_um_segundo_exato_ja_sobe_de_novo(self):
        with mock.patch.object(fiscal_db, "bump_rev") as sobe, mock.patch.object(fiscal_jobs, "_avisado", 0.0), \
                mock.patch.object(fiscal_jobs.time, "monotonic", side_effect=[100.0, 101.0]):
            fiscal_jobs.bump()
            fiscal_jobs.bump()
        self.assertEqual(sobe.call_count, 2)

    def test_geracao(self):
        self.assertIsNone(fiscal_jobs.generation())
        fiscal_db.open_db().close()
        g = fiscal_jobs.generation()
        self.assertEqual(g, fiscal_jobs.generation())


class ContagemDoEnvioTests(Base):
    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()

    def test_a_auditoria_da_importacao_usa_a_raiz_do_cliente(self):
        chave, xml = montar_nfe()
        self.processar([xml], self.cliente)
        doc = self.guardada(chave)
        self.assertEqual(self.conta("Finding", "documentId = ? AND ruleCode = 'destino-cadastro'", doc["id"]), 1)

    def test_conta_cada_nota_com_erro_mantida_e_recusada(self):
        autorizadas = [montar_nfe(items=(ITEM_RUIM,))[1] for _ in range(2)]
        u = self.processar(autorizadas, self.cliente)
        self.assertEqual((u["okCount"], u["errorCount"], u["message"]), (0, 2, None))
        arquivos = [{"name": "s%d.xml" % i, "xml": sem_protocolo(x)} for i, x in enumerate(autorizadas)]
        arquivos += [{"name": "f%d.xml" % i, "xml": forjar(autorizadas[i % 2])} for i in range(4)]
        u = self.processar(arquivos, self.cliente)
        self.assertEqual(u["message"],
                         "4 nota(s) recusada(s): já há nota autorizada com a mesma chave e conteúdo diferente "
                         "(ex.: f0.xml, f1.xml, f2.xml). Para trocar, apague a nota guardada e importe de novo. "
                         "2 nota(s) mantida(s): a guardada tem o protocolo da SEFAZ e o arquivo não")
        self.assertEqual(fiscal_ingest.ingest_xml(self.db, self.cliente, forjar(autorizadas[0]))["outcome"],
                         "recusado")

    def test_rodada_avisa_as_outras_abas_a_cada_dez_notas(self):
        for i in range(21):
            self.nova_nota(self.cliente, xml=nota())
        with mock.patch.object(fiscal_jobs, "bump") as avisa:
            self.chamar("POST", "audit/run", b={"clientId": self.cliente})
            self._esperar()
        self.assertEqual(avisa.call_args_list, [mock.call(), mock.call(), mock.call(force=True)])


class RecuperacaoTests(Base):
    def semear(self):
        c = self.empresa()
        for status in ("PENDENTE", "PROCESSANDO", "CONCLUIDO", "ERRO"):
            fiscal_db.insert(self.db, "Upload", {"fileName": status, "kind": "XML", "status": status})
        for status in ("RODANDO", "CONCLUIDA"):
            fiscal_db.insert(self.db, "AuditRun", {"clientId": c, "status": status})

    def conferir(self, db):
        envios = {r["fileName"]: (r["status"], r["message"]) for r in fiscal_db.rows(db, "SELECT * FROM Upload")}
        interrompido = ("ERRO", "Interrompido: a API reiniciou durante a importação. Envie de novo.")
        self.assertEqual(envios, {"PENDENTE": interrompido, "PROCESSANDO": interrompido,
                                  "CONCLUIDO": ("CONCLUIDO", None), "ERRO": ("ERRO", None)})
        rodadas = fiscal_db.rows(db, "SELECT status, finishedAt FROM AuditRun ORDER BY rowid")
        self.assertEqual([r["status"] for r in rodadas], ["ERRO", "CONCLUIDA"])
        self.assertIsNotNone(rodadas[0]["finishedAt"])
        self.assertIsNone(rodadas[1]["finishedAt"])

    def test_na_primeira_abertura_depois_de_reiniciar(self):
        self.semear()
        antes = fiscal_db.read_rev()
        fiscal_db.forget()
        db = fiscal_db.open_db()
        self.addCleanup(db.close)
        self.conferir(db)
        self.assertEqual(fiscal_db.read_rev(), antes + 1)
        fiscal_jobs.recover(db)
        self.assertEqual(fiscal_db.read_rev(), antes + 1, "sem nada para recuperar, a revisão não muda")

    def test_so_a_primeira_abertura_recupera(self):
        fiscal_db.insert(self.db, "Upload", {"fileName": "a", "kind": "XML"})
        fiscal_db.open_db().close()
        self.assertEqual(self.um("SELECT status FROM Upload")["status"], "PROCESSANDO")


class TravaTests(Base):
    """Ler XML e SPED é lento: fica fora do store.LOCK, que o Piu Core inteiro usa para gravar."""

    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()
        self.leituras = []   # (o que foi lido, com a trava)

    def espiar(self, alvo, funcao):
        original = getattr(alvo, funcao)

        def ler(dado):
            if threading.current_thread().name.startswith("fiscal-"):
                self.leituras.append((funcao, store.LOCK._is_owned()))
            return original(dado)

        p = mock.patch.object(alvo, funcao, ler)
        p.start()
        self.addCleanup(p.stop)

    def lidas(self, funcao) -> list:
        presas = [x for x in self.leituras if x[0] == funcao]
        self.leituras.clear()
        return [x[1] for x in presas]

    def test_importar_reimportar_e_cancelar_leem_fora_da_trava(self):
        self.espiar(fiscal_nfe, "parse_fiscal_xml")
        xml = sem_protocolo(nota(numero=7))
        self.enviar([arquivo("a.xml", xml)], self.cliente)
        self.assertEqual(self.lidas("parse_fiscal_xml"), [False])
        mudada = xml.replace("<xNome>Fornecedor</xNome>", "<xNome>Trocado</xNome>")
        self.assertNotEqual(mudada, xml)
        [u] = self.enviar([arquivo("b.xml", mudada)], self.cliente)
        self.assertEqual(self.lidas("parse_fiscal_xml"), [False, False])   # a nova e a guardada
        self.assertEqual((u["status"], self.um("SELECT emitterName FROM Document")["emitterName"]),
                         ("CONCLUIDO", "Trocado"))
        chave = self.um("SELECT key FROM Document")["key"]
        self.enviar([arquivo("c.xml", cancelamento(chave))], self.cliente)
        self.assertEqual(self.lidas("parse_fiscal_xml"), [False, False])   # o evento e a nota guardada
        self.assertEqual(self.um("SELECT cancelled FROM Document")["cancelled"], 1)

    def test_nota_guardada_ilegivel_continua_sendo_substituida(self):
        xml = sem_protocolo(nota(numero=7))
        self.enviar([arquivo("a.xml", xml)], self.cliente)
        self.db.execute("UPDATE Document SET xml = '<lixo/>', protocol = NULL")
        [u] = self.enviar([arquivo("b.xml", xml)], self.cliente)
        self.assertEqual((u["status"], u["okCount"] + u["errorCount"]), ("CONCLUIDO", 1))
        self.assertEqual(self.um("SELECT xml FROM Document")["xml"], xml)

    def test_rodada_de_auditoria_le_fora_da_trava(self):
        self.enviar([arquivo("%d.xml" % i, nota(numero=i)) for i in (1, 2, 3)], self.cliente)
        self.db.execute("DELETE FROM Finding")
        self.espiar(fiscal_nfe, "parse_fiscal_xml")
        r = self.chamar("POST", "audit/run", b={"clientId": self.cliente})
        self._esperar()
        self.assertEqual(self.lidas("parse_fiscal_xml"), [False] * 3)
        r = self.chamar("GET", "audit/runs/" + r["id"])
        self.assertEqual((r["status"], r["processed"]), ("CONCLUIDA", 3))
        self.assertEqual(self.conta("Document", "auditedAt IS NOT NULL AND status <> 'pendente'"), 3)

    def test_nota_trocada_durante_a_leitura_da_rodada_e_auditada_pela_nova(self):
        self.enviar([arquivo("a.xml", nota(numero=1))], self.cliente)
        antiga = self.um("SELECT xml FROM Document")["xml"]
        nova = antiga.replace("<natOp>", "<natOp>NOVA ")
        original = fiscal_nfe.parse_fiscal_xml
        chegou, soltar, lidos = threading.Event(), threading.Event(), []

        def ler(xml):
            if threading.current_thread().name == "fiscal-tarefa":
                lidos.append(xml)
                if len(lidos) == 1:
                    chegou.set()
                    soltar.wait(20)
            return original(xml)

        with mock.patch.object(fiscal_nfe, "parse_fiscal_xml", ler):
            self.chamar("POST", "audit/run", b={"clientId": self.cliente})
            self.assertTrue(chegou.wait(20))
            with store.LOCK:
                self.db.execute("UPDATE Document SET xml = ?", (nova,))
            soltar.set()
            self._esperar()
        self.assertEqual(lidos, [antiga, nova])

    def test_sped_le_fora_da_trava(self):
        self.espiar(fiscal_sped, "parse_sped")
        efd = "|0000|017|0|01102026|31102026|Empresa|%s||PR|123|4115200||||A|1|\n" % EMPRESA
        [u] = self.enviar([arquivo("efd.txt", efd)], self.cliente)
        self.assertEqual((u["status"], self.conta("SpedFile")), ("CONCLUIDO", 1))
        self.assertEqual(self.lidas("parse_sped"), [False])

    def test_sped_cruza_fora_da_trava(self):
        original = fiscal_sped.cross_check
        presas = []

        def cruzar(*a):
            presas.append(store.LOCK._is_owned())
            return original(*a)

        efd = "|0000|017|0|01102026|31102026|Empresa|%s||PR|123|4115200||||A|1|\n" % EMPRESA
        with mock.patch.object(fiscal_sped, "cross_check", cruzar):
            [u] = self.enviar([arquivo("efd.txt", efd)], self.cliente)
        self.assertEqual((presas, u["status"], self.conta("SpedFile")), ([False], "CONCLUIDO", 1))

    def test_sped_nao_grava_se_o_cliente_ou_o_envio_somem_no_cruzamento(self):
        efd = "|0000|017|0|01102026|31102026|Empresa|%s||PR|123|4115200||||A|1|\n" % EMPRESA
        casos = (("data/documents", None),   # sem cliente escolhido: o envio fica, com o erro de "apagar tudo"
                 ("clients/" + self.cliente, "Registro não encontrado."))
        for path, mensagem in casos:
            with self.subTest(path):
                original = fiscal_sped.cross_check
                chegou, soltar = threading.Event(), threading.Event()

                def cruzar(*a):
                    chegou.set()
                    soltar.wait(20)
                    return original(*a)

                with mock.patch.object(fiscal_sped, "cross_check", cruzar), \
                        mock.patch.object(fiscal_db.LOG, "warning"):
                    self.chamar("POST", "uploads", b={"files": [arquivo("efd.txt", efd)]})
                    self.assertTrue(chegou.wait(20))
                    self.chamar("DELETE", path, b={"confirm": "APAGAR"})
                    soltar.set()
                    self._esperar()
                [u] = self.todos("SELECT * FROM Upload")
                self.assertEqual(self.conta("SpedFile"), 0)
                self.assertEqual((u["status"], u["message"]), ("ERRO", mensagem or fiscal_wipe.APAGADO))
                self.db.execute("DELETE FROM Upload")

    def test_sped_de_envio_apagado_durante_a_leitura_nao_grava(self):
        original = fiscal_sped.parse_sped
        chegou, soltar = threading.Event(), threading.Event()

        def ler(texto):
            chegou.set()
            soltar.wait(20)
            return original(texto)

        efd = "|0000|017|0|01102026|31102026|Empresa|%s||PR|123|4115200||||A|1|\n" % EMPRESA
        with mock.patch.object(fiscal_sped, "parse_sped", ler):
            self.chamar("POST", "uploads", b={"clientId": self.cliente, "files": [arquivo("efd.txt", efd)]})
            self.assertTrue(chegou.wait(20))
            self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR"})
            soltar.set()
            self._esperar()
        self.assertEqual((self.conta("SpedFile"), self.conta("Upload")), (0, 0))


class BancoTrocadoTests(Base):
    """A restauração de backup troca o fiscal.db: a tarefa antiga não pode gravar no banco novo."""

    def setUp(self):
        super().setUp()
        self.cliente = self.empresa()

    def fechar(self):
        self.db.close()
        self._db = None

    def pausar_na_leitura(self, qual):
        """Para a fila na leitura de número `qual` (fora de qualquer conexão); devolve (chegou, soltar)."""
        chegou, soltar = threading.Event(), threading.Event()
        original = fiscal_nfe.parse_fiscal_xml
        vez = itertools.count(1)

        def ler(xml):
            if threading.current_thread().name == "fiscal-fila" and next(vez) == qual:
                chegou.set()
                soltar.wait(20)
            return original(xml)

        p = mock.patch("fiscal_nfe.parse_fiscal_xml", ler)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(soltar.set)
        return chegou, soltar

    def mandar_tres(self):
        pacote = fazer_zip([("%d.xml" % i, nota()) for i in range(3)])
        self.chamar("POST", "uploads", b={"clientId": self.cliente, "files": [arquivo("l.zip", pacote)]})

    def test_restauracao_de_backup_no_meio_da_importacao(self):
        destino = self.data / "destino"
        copia = backup.criar(destino, "senha-do-backup-1")   # banco só com o cliente
        chegou, soltar = self.pausar_na_leitura(2)
        self.fechar()
        self.mandar_tres()
        self.assertTrue(chegou.wait(20))
        backup.restaurar(copia, "senha-do-backup-1")   # a fila não segura o arquivo
        soltar.set()
        self._esperar()
        self.assertEqual((self.conta("Document"), self.conta("Upload"), self.conta("Client")), (0, 0, 1))
        self.assertEqual(fiscal_jobs.queued_bytes(), 0)

    def test_banco_novo_com_o_mesmo_envio_tambem_nao_recebe(self):
        chegou, soltar = self.pausar_na_leitura(2)
        self.mandar_tres()
        self.assertTrue(chegou.wait(20))
        with store.LOCK:   # cópia com o envio ainda PROCESSANDO, trocada como a restauração faz
            novo = fiscal_db.connect(self.data / "novo.db")
            self.db.backup(novo)
            novo.close()
            self.fechar()
            for sufixo in ("", "-wal", "-shm"):
                velho = self.data / ("fiscal.db" + sufixo)
                if velho.exists():
                    velho.replace(self.data / ("velho.db" + sufixo))
            (self.data / "novo.db").replace(self.data / "fiscal.db")
        antes = self.conta("Document")   # esta abertura recupera: o envio vira ERRO
        soltar.set()
        self._esperar()
        self.assertEqual((self.conta("Document"), antes), (1, 1))
        self.assertIn("Interrompido", self.um("SELECT message FROM Upload")["message"])

    def test_envio_recuperado_no_mesmo_banco_para_a_tarefa(self):
        chegou, soltar = self.pausar_na_leitura(2)
        self.mandar_tres()
        self.assertTrue(chegou.wait(20))
        fiscal_jobs.recover(self.db)
        soltar.set()
        self._esperar()
        u = self.um("SELECT * FROM Upload")
        self.assertEqual((u["status"], self.conta("Document")), ("ERRO", 1))
        self.assertIn("Interrompido", u["message"])

    def test_apagar_tudo_encerra_o_envio_automatico_e_o_que_esperava(self):
        chegou, soltar = self.pausar_na_leitura(5)   # 3 leituras para achar o cliente; para antes da 2a nota
        for nome in ("um.zip", "dois.zip"):
            pacote = fazer_zip([("%d.xml" % i, nota()) for i in range(3)])
            self.chamar("POST", "uploads", b={"files": [arquivo(nome, pacote)]})
        self.assertTrue(chegou.wait(20))
        self.assertEqual(self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR"})["documents"], 1)
        soltar.set()
        self._esperar()
        self.assertEqual(self.conta("Document"), 0)
        self.assertEqual({(u["status"], u["message"]) for u in self.todos("SELECT * FROM Upload")},
                         {("ERRO", fiscal_wipe.APAGADO)})

    def test_envio_apagado_no_meio_para_a_tarefa(self):
        chegou, soltar = self.pausar_na_leitura(2)
        self.mandar_tres()
        self.assertTrue(chegou.wait(20))
        self.db.execute("DELETE FROM Document")
        self.db.execute("DELETE FROM Upload")
        soltar.set()
        self._esperar()
        self.assertEqual((self.conta("Document"), self.conta("Upload")), (0, 0))

    def test_tarefa_na_fila_de_um_banco_que_saiu(self):
        porta = threading.Event()
        self.addCleanup(porta.set)
        fiscal_jobs.enqueue(lambda: porta.wait(20), 0)
        self.chamar("POST", "uploads", b={"clientId": self.cliente, "files": [arquivo("a.xml", nota()),
                                                                             arquivo("s.txt", "x")]})
        self.fechar()
        (self.data / "fiscal.db").replace(self.data / "velho.db")
        porta.set()
        self._esperar()
        self.assertFalse((self.data / "fiscal.db").exists(), "a tarefa antiga nem cria um banco novo")

    def test_erro_depois_do_banco_trocado_nao_grava(self):
        porta = threading.Event()
        self.addCleanup(porta.set)
        fiscal_jobs.enqueue(lambda: porta.wait(20), 0)
        with mock.patch.object(fiscal_db.LOG, "warning"):
            self.chamar("POST", "uploads", b={"files": [arquivo("torto.zip", "nada")]})
            self.fechar()
            (self.data / "fiscal.db").replace(self.data / "velho.db")
            porta.set()
            self._esperar()
        self.assertFalse((self.data / "fiscal.db").exists())

    def test_auditoria_para_quando_o_banco_troca_ou_a_rodada_some(self):
        for _ in range(3):
            self.nova_nota(self.cliente, xml=nota())
        for acao in ("trocar", "apagar"):
            with self.subTest(acao):
                tarefas = []
                with mock.patch.object(fiscal_jobs, "start", tarefas.append):
                    fiscal_audit.run_client_audit(self.db, self.cliente)
                if acao == "trocar":
                    self.fechar()
                    (self.data / "fiscal.db").replace(self.data / "velho.db")
                    tarefas[0]()
                    self.assertFalse((self.data / "fiscal.db").exists())
                    (self.data / "velho.db").replace(self.data / "fiscal.db")
                    self.db.execute("DELETE FROM AuditRun")
                else:
                    self.db.execute("DELETE FROM AuditRun")
                    tarefas[0]()
                self.assertEqual(self.conta("Finding"), 0)

    def test_auditoria_com_erro_depois_de_a_rodada_sumir(self):
        self.nova_nota(self.cliente, xml=nota())
        tarefas = []
        with mock.patch.object(fiscal_jobs, "start", tarefas.append):
            fiscal_audit.run_client_audit(self.db, self.cliente)

        with mock.patch.object(fiscal_audit, "audit_stored_document",
                               side_effect=lambda db, *_: (db.execute("DELETE FROM AuditRun"), 1 / 0)), \
                self.assertLogs("nest.server", "ERROR"):
            tarefas[0]()
        self.assertEqual(self.conta("AuditRun"), 0)


if __name__ == "__main__":
    unittest.main()
