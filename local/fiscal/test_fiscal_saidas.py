"""Saídas do Fiscal: SPED x notas, exportação CSV/XLSX e a nota para impressão (B7).

Portados de sped.test.ts, pipeline.test.ts (CSV, XLSX e SPED) e security.test.ts (teto, CSV e HTML sem injeção).
"""
import base64
import io
import re
import sys
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from fiscal_apoio import AGORA, FiscalTest, cnpj, fiscal_db  # noqa: E402

import fiscal_acoes  # noqa: E402
import fiscal_export  # noqa: E402
import fiscal_num  # noqa: E402
import fiscal_pdf  # noqa: E402
import fiscal_sped  # noqa: E402

CNPJ_CLI = cnpj("556677880001")
FORMULA = '=HYPERLINK("http://mal.example","clique")'
ATAQUE = '<script>alert("x")</script>\'&'
ATAQUE_ESC = "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;&#39;&amp;"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def chave(n) -> str:
    return str(n).zfill(44)


def c100(key, oper="0", mod="55", sit="00", num="10", dt="05092026", total="100,00", icms="12,00") -> str:
    campos = ["C100", oper, "1", "F001", mod, sit, "1", num, key, dt, dt, total, "0", "0,00", "0,00", total, "9",
              "0,00", "0,00", "0,00", "100,00", icms] + ["0,00"] * 7
    return "|%s|" % "|".join(campos)


def h0000(doc=CNPJ_CLI, ini="01092026", fim="30092026") -> str:
    return "|0000|017|0|%s|%s|Empresa Exemplo Ltda|%s||PR|1234567|4115200||||A|1|" % (ini, fim, doc)


def sped(*linhas, cabecalho=None) -> bytes:
    return "\r\n".join([cabecalho or h0000(), *linhas, "|9999|4|"]).encode("utf-8")


def lite(n, **o) -> dict:
    return {"id": "d%d" % n, "key": chave(n), "number": str(n), "totalCents": 10000, "icmsCents": 1200,
            "direction": "entrada", "cancelled": False, **o}


def entrada_sped(n, **o) -> dict:
    return fiscal_sped.parse_sped("\n".join([h0000(), c100(chave(n), **o)]))["entries"][0]


# ---------- SPED: leitura e cruzamento ----------

class LeituraSpedTests(unittest.TestCase):
    def test_le_cabecalho_e_notas_com_valores_em_centavos(self):
        r = fiscal_sped.parse_sped("\r\n".join([h0000(), c100(chave(1), total="1234,56"),
                                                c100(chave(2), mod="65", oper="1"), "|9999|4|"]))
        h = r["header"]
        self.assertEqual((h["cnpj"], h["name"], h["uf"]), (CNPJ_CLI, "Empresa Exemplo Ltda", "PR"))
        self.assertEqual(fiscal_num.iso(h["start"]), "2026-09-01T03:00:00.000Z")
        self.assertEqual(fiscal_num.iso(h["end"]), "2026-09-30T03:00:00.000Z")
        self.assertEqual(len(r["entries"]), 2)
        self.assertEqual(r["entries"][0], {
            "line": 2, "operation": "entrada", "codSit": "00", "series": "1", "number": "10", "key": chave(1),
            "issuedAt": fiscal_num.day_start("2026-09-05"), "totalCents": 123456, "icmsCents": 1200})
        self.assertEqual((r["entries"][1]["operation"], r["entries"][1]["line"]), ("saida", 3))
        self.assertEqual(r["ignored"], 0)

    def test_ignora_outro_modelo_ou_chave_invalida_e_conta(self):
        r = fiscal_sped.parse_sped("\n".join([h0000(), c100(chave(1), mod="01"), c100("123"), c100(chave(3)),
                                              c100("1" * 45), "|C100|0|"]))
        self.assertEqual([e["key"] for e in r["entries"]], [chave(3)])
        self.assertEqual(r["ignored"], 4)

    def test_chave_com_separadores_vale_pelos_digitos(self):
        sujo = " ".join(chave(7)[i:i + 4] for i in range(0, 44, 4))
        self.assertEqual(fiscal_sped.parse_sped(h0000() + "\n" + c100(sujo))["entries"][0]["key"], chave(7))

    def test_sem_0000_ou_cabecalho_quebrado_da_erro_legivel(self):
        for texto in ("|C100|0|", "", "isto nao e sped", "﻿" + h0000(), " " + h0000(), "|0000"):
            with self.assertRaisesRegex(ValueError, "^O arquivo não parece um SPED Fiscal: falta o registro 0000.$"):
                fiscal_sped.parse_sped(texto)
        ruim = "SPED com cabecalho (registro 0000) invalido: confira as datas e o CNPJ."
        for texto in ("|0000|017|0|xx|yy|Nome|123||PR|", h0000("123"), h0000(ini="01132026"), h0000(fim=""),
                      h0000(ini="0109202"), h0000(ini="٠" * 8), h0000("١" * 14), "|0000|",
                      "|0000|017|0|01092026|30092026|"):
            with self.assertRaises(ValueError) as pego:
                fiscal_sped.parse_sped(texto + "\n" + c100(chave(1)))
            self.assertEqual(str(pego.exception), ruim, texto)

    def test_cnpj_com_pontuacao_e_so_o_primeiro_0000(self):
        pontuado = "%s.%s.%s/%s-%s" % (CNPJ_CLI[:2], CNPJ_CLI[2:5], CNPJ_CLI[5:8], CNPJ_CLI[8:12], CNPJ_CLI[12:])
        r = fiscal_sped.parse_sped(h0000(pontuado) + "\n|0000|017|0|x|y|Outro|1||SP|")
        self.assertEqual((r["header"]["cnpj"], r["header"]["name"]), (CNPJ_CLI, "Empresa Exemplo Ltda"))

    def test_linhas_estranhas_nao_viram_nota(self):
        r = fiscal_sped.parse_sped("\n".join([h0000(), "", "|C10|", "C100|x|", " " + c100(chave(1)), "|abcdef",
                                              "|C170|1|", h0000() + " " + c100(chave(2))]))
        self.assertEqual((r["entries"], r["ignored"]), ([], 0))

    def test_ultimo_campo_sem_barra_final_se_perde(self):
        linha = "|C100|0|1|F|55|00|1|9|%s|05092026|05092026|10,00" % chave(1)
        self.assertEqual(fiscal_sped.parse_sped(h0000() + "\n" + linha)["entries"][0]["totalCents"], 0)

    def test_data_ruim_na_nota_vira_none(self):
        self.assertIsNone(entrada_sped(1, dt="99999999")["issuedAt"])
        self.assertIsNone(entrada_sped(1, dt="")["issuedAt"])

    def test_centavos(self):
        for texto, esperado in (("10,05", 1005), ("", 0), ("abc", 0), (None, 0), ("1.234,56", 0), ("1,2,3", 0),
                                ("0,005", 1), ("-0,005", 0), ("1,005", 100), ("-10,125", -1012), (" 12,5 ", 1250),
                                ("1e400", 0), ("Infinity", 0), ("NaN", 0), (".5", 50), ("1_000", 0)):
            self.assertEqual(fiscal_sped.centavos(texto), esperado, repr(texto))

    def test_zero_negativo_aparece_como_no_original(self):
        for texto in ("-0", "-0,005", "-0,00"):
            d = fiscal_sped.cross_check([entrada_sped(1, total=texto)], {}, [])
            self.assertEqual(d[0]["sped"], "R$ -0,00 (linha 2)", texto)
        for texto in ("0", "0,004", ""):
            d = fiscal_sped.cross_check([entrada_sped(1, total=texto)], {}, [])
            self.assertEqual(d[0]["sped"], "R$ 0,00 (linha 2)", texto)
        igual = fiscal_sped.cross_check([entrada_sped(1, total="-0")], {chave(1): lite(1, totalCents=0)}, [])
        self.assertEqual(igual, [])

    def test_decodifica_utf8_valido_senao_latin1(self):
        self.assertEqual(fiscal_sped.decode_sped("Ação".encode("utf-8")), "Ação")
        self.assertEqual(fiscal_sped.decode_sped("Ação".encode("latin-1")), "Ação")
        self.assertEqual(fiscal_sped.decode_sped(b"\xef\xbb\xbfA"), "A")
        self.assertEqual(fiscal_sped.decode_sped(b"\xef\xbb\xbfA\xe7"), "\xef\xbb\xbfA\xe7")
        self.assertEqual(fiscal_sped.decode_sped(b"\xed\xa0\x80"), "\xed\xa0\x80")


class CruzamentoTests(unittest.TestCase):
    def cruzar(self, entradas, docs, periodo=None):
        return fiscal_sped.cross_check(entradas, {d["key"]: d for d in docs}, docs if periodo is None else periodo)

    def tipos(self, *a):
        return [d["kind"] for d in self.cruzar(*a)]

    def test_tudo_igual_nenhuma_divergencia(self):
        self.assertEqual(self.tipos([entrada_sped(1)], [lite(1)]), [])

    def test_valor_icms_e_operacao_diferentes(self):
        self.assertEqual(self.tipos([entrada_sped(1, total="99,00")], [lite(1)]), ["valor"])
        self.assertEqual(self.tipos([entrada_sped(1, icms="10,00")], [lite(1)]), ["icms"])
        self.assertEqual(self.tipos([entrada_sped(1, oper="1")], [lite(1)]), ["operacao"])
        self.assertEqual(self.tipos([entrada_sped(1, oper="1", total="1,00", icms="1,00")], [lite(1)]),
                         ["operacao", "valor", "icms"])
        self.assertEqual(self.tipos([entrada_sped(1, total="100,01")], [lite(1)]), ["valor"])

    def test_textos_lado_a_lado(self):
        d = self.cruzar([entrada_sped(1, total="1234,5", num="")], [lite(1, totalCents=100000099)])
        self.assertEqual(d, [{"kind": "valor", "key": chave(1), "number": "1", "documentId": "d1",
                              "sped": "R$ 1.234,50", "xml": "R$ 1.000.000,99"}])
        self.assertEqual(self.cruzar([entrada_sped(1)], [])[0], {
            "kind": "sem_xml", "key": chave(1), "number": "10", "documentId": None, "sped": "R$ 100,00 (linha 2)",
            "xml": "XML não importado"})
        self.assertEqual(self.cruzar([], [lite(2)])[0], {
            "kind": "fora_do_sped", "key": chave(2), "number": "2", "documentId": "d2",
            "sped": "não escriturada neste arquivo", "xml": "R$ 100,00"})
        op = self.cruzar([entrada_sped(1, oper="1")], [lite(1)])[0]
        self.assertEqual((op["number"], op["sped"], op["xml"]), ("10", "saida", "entrada"))
        icms = self.cruzar([entrada_sped(1, icms="0,01")], [lite(1)])[0]
        self.assertEqual((icms["sped"], icms["xml"]), ("R$ 0,01", "R$ 12,00"))

    def test_sem_xml_menos_cancelada_ou_inutilizada(self):
        self.assertEqual(self.tipos([entrada_sped(1)], []), ["sem_xml"])
        self.assertEqual(self.tipos([entrada_sped(1, sit="01")], []), ["sem_xml"])
        for sit in ("02", "03", "04", "05"):
            self.assertEqual(self.tipos([entrada_sped(1, sit=sit)], []), [], sit)

    def test_fora_do_sped_menos_cancelada(self):
        self.assertEqual(self.tipos([], [lite(1)]), ["fora_do_sped"])
        self.assertEqual(self.tipos([], [lite(1, cancelled=True)]), [])

    def test_situacao_diferente_e_um_achado_so(self):
        d = self.cruzar([entrada_sped(1, sit="02", total="0,00", icms="0,00")], [lite(1)])
        self.assertEqual([(x["kind"], x["sped"], x["xml"]) for x in d],
                         [("situacao", "sem efeito (situação 02)", "autorizada")])
        d = self.cruzar([entrada_sped(1, oper="1", total="0,00")], [lite(1, cancelled=True)])
        self.assertEqual([(x["kind"], x["sped"], x["xml"]) for x in d], [("situacao", "regular", "cancelada")])
        self.assertEqual(self.tipos([entrada_sped(1, sit="02", total="0,00")], [lite(1, cancelled=True)]), [])

    def test_nota_fora_do_periodo_achada_pela_chave(self):
        self.assertEqual(self.cruzar([entrada_sped(1)], [lite(1)], []), [])


# ---------- SPED: gravação e rotas ----------

class ProcessoSpedTests(FiscalTest):
    def setUp(self):
        super().setUp()
        self.cli = self.novo_cliente(cnpj=CNPJ_CLI)

    def envio(self, client_id=None) -> str:
        return fiscal_db.insert(self.db, "Upload", {"fileName": "sped.txt", "kind": "SPED", "clientId": client_id,
                                                    "total": 9})

    def nota(self, n, cliente=None, **cols) -> str:
        base = {"key": chave(n), "number": str(n), "total": 10000, "vIcms": 1200,
                "issuedAt": fiscal_num.day_start("2026-09-05")}
        return self.nova_nota(cliente or self.cli, **{**base, **cols})

    def processar(self, dados, client_id=None):
        up = self.envio(client_id)
        fiscal_sped.process_sped(self.db, up, "efd.txt", dados)
        arquivos = fiscal_db.rows(self.db, "SELECT * FROM SpedFile ORDER BY rowid")
        return arquivos[-1], fiscal_db.one(self.db, "SELECT * FROM Upload WHERE id=?", (up,))

    def divergencias(self, arquivo):
        return fiscal_db.rows(self.db, "SELECT * FROM SpedDivergence WHERE spedFileId=? ORDER BY rowid", (arquivo,))

    def test_grava_arquivo_divergencias_e_envio(self):
        self.nota(1)
        valor = self.nota(2)
        cancelada = self.nota(3, cancelled=True)
        fora = self.nota(4)
        f, up = self.processar(sped(c100(chave(1)), c100(chave(2), total="90,00", icms="1,00"), c100(chave(3)),
                                    c100(chave(9)), c100(chave(8), mod="01")), self.cli)
        self.assertEqual((f["clientId"], f["fileName"], f["cnpj"], f["entries"], f["ignored"], f["divergenceCount"]),
                         (self.cli, "efd.txt", CNPJ_CLI, 4, 1, 5))
        self.assertEqual((f["periodStart"], f["periodEnd"]),
                         (fiscal_num.day_start("2026-09-01"), fiscal_num.day_start("2026-09-30")))
        self.assertEqual([(d["kind"], d["documentId"]) for d in self.divergencias(f["id"])],
                         [("valor", valor), ("icms", valor), ("situacao", cancelada), ("sem_xml", None),
                          ("fora_do_sped", fora)])
        self.assertEqual((up["status"], up["clientId"], up["total"], up["processed"], up["okCount"], up["errorCount"]),
                         ("CONCLUIDO", self.cli, 4, 4, 0, 4))
        self.assertEqual(up["message"], "5 divergência(s) entre o SPED e as notas importadas.")

    def test_sped_que_confere(self):
        self.nota(1)
        self.nota(2)
        f, up = self.processar(sped(c100(chave(1)), c100(chave(2))))
        self.assertEqual((f["divergenceCount"], up["okCount"], up["errorCount"]), (0, 2, 0))
        self.assertEqual(up["message"], "O SPED confere com as notas importadas.")

    def test_acha_o_cliente_pela_raiz_de_um_estabelecimento(self):
        outra = cnpj("998877660001")
        fiscal_db.insert(self.db, "Establishment", {"clientId": self.cli, "label": "x", "cnpj": outra})
        f, up = self.processar(sped(cabecalho=h0000(cnpj("998877660002"))))
        self.assertEqual((f["clientId"], up["clientId"]), (self.cli, self.cli))

    def test_cpf_no_estabelecimento_nao_vira_raiz(self):
        fiscal_db.insert(self.db, "Establishment", {"clientId": self.cli, "label": "x", "cnpj": "99887766055"})
        with self.assertRaisesRegex(ValueError, "Nenhum cliente"):
            self.processar(sped(cabecalho=h0000(cnpj("998877660001"))))

    def test_periodo_vai_ate_o_fim_do_ultimo_dia(self):
        fim = fiscal_num.day_start("2026-10-01")
        ini = fiscal_num.day_start("2026-09-01")
        dentro = [self.nota(1, issuedAt=ini), self.nota(2, issuedAt=fim - 1)]
        self.nota(3, issuedAt=fim)
        self.nota(4, issuedAt=ini - 1)
        self.nota(5, model="57")
        self.nota(6, model="NFSE")
        f, _ = self.processar(sped())
        self.assertEqual([d["documentId"] for d in self.divergencias(f["id"])], dentro)

    def test_busca_pela_chave_fora_do_periodo_em_lotes_e_so_do_cliente(self):
        outro = self.novo_cliente(cnpj=cnpj("102030400001"))
        antigo = fiscal_num.day_start("2025-01-01")
        self.nota(1100, issuedAt=antigo, total=1)
        self.nota(7, cliente=outro, issuedAt=antigo)
        linhas = [c100(chave(n), sit="02") for n in range(100, 1100)] + [c100(chave(1100)), c100(chave(7))]
        f, up = self.processar(sped(*linhas, c100(chave(7))), self.cli)
        self.assertEqual([d["kind"] for d in self.divergencias(f["id"])], ["valor", "sem_xml", "sem_xml"])
        # duas linhas com a mesma chave contam como uma nota com problema
        self.assertEqual((up["errorCount"], up["okCount"]), (2, 1001))

    def test_todas_as_chaves_de_fora_do_periodo_sao_achadas_em_mais_de_um_lote(self):
        antigo = fiscal_num.day_start("2025-01-01")
        with fiscal_db.tx(self.db):
            for n in range(1, 603):
                self.nota(n, issuedAt=antigo)
        f, up = self.processar(sped(*[c100(chave(n)) for n in range(1, 603)]))
        self.assertEqual((f["divergenceCount"], up["okCount"]), (0, 602))

    def test_cada_tipo_filtra_e_as_paginas_andam(self):
        f, _ = self.processar(sped(*[c100(chave(n), num=str(n)) for n in range(1, 6)]))
        rota = "sped/" + f["id"]
        for kind in ("sem_xml", "fora_do_sped", "valor", "icms", "situacao", "operacao"):
            r = self.chamar("GET", rota, {"kind": kind, "page": "0"})
            self.assertEqual(r["total"], 5 if kind == "sem_xml" else 0, kind)
        paginas = [[x["number"] for x in self.chamar("GET", rota, {"page": str(p), "size": "2"})["rows"]]
                   for p in range(3)]
        self.assertEqual(paginas, [["1", "2"], ["3", "4"], ["5"]])
        self.assertEqual(self.erro(404, "GET", "sped", {"clientId": "x"}), "Cliente não encontrado.")

    def test_mais_notas_com_problema_que_linhas_nao_fica_negativo(self):
        self.nota(1)
        self.nota(2)
        _, up = self.processar(sped())
        self.assertEqual((up["okCount"], up["errorCount"], up["total"]), (0, 2, 0))

    def test_erros_de_cliente_nao_gravam_nada(self):
        with self.assertRaises(ValueError) as pego:
            self.processar(sped(cabecalho=h0000(cnpj("998877660001"))))
        self.assertEqual(str(pego.exception), "Nenhum cliente do escritório tem o CNPJ %s do SPED. Cadastre o cliente "
                         "ou escolha-o no envio." % cnpj("998877660001"))
        outro = self.novo_cliente(cnpj=cnpj("102030400001"), name="Outra SA")
        with self.assertRaises(ValueError) as pego:
            self.processar(sped(), outro)
        self.assertEqual(str(pego.exception), "O SPED é do CNPJ %s, que não é do cliente Outra SA. Escolha o cliente "
                         "certo." % CNPJ_CLI)
        with self.assertRaisesRegex(ValueError, "falta o registro 0000"):
            self.processar(b"lixo", self.cli)
        self.assertEqual(fiscal_db.rows(self.db, "SELECT id FROM SpedFile"), [])
        ups = fiscal_db.rows(self.db, "SELECT status, total FROM Upload")
        self.assertEqual([(u["status"], u["total"]) for u in ups], [("PROCESSANDO", 0)] * 3)

    def test_envio_ou_cliente_inexistente(self):
        with self.assertRaises(fiscal_db.ApiError) as pego:
            fiscal_sped.process_sped(self.db, "nao-existe", "a.txt", sped())
        self.assertEqual(pego.exception.status, 404)
        self.db.execute("PRAGMA foreign_keys=OFF")   # cliente apagado entre o envio e o processamento
        up = self.envio("sumiu")
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(fiscal_db.ApiError) as pego:
            fiscal_sped.process_sped(self.db, up, "a.txt", sped())
        self.assertEqual(pego.exception.status, 404)
        self.assertEqual(fiscal_db.rows(self.db, "SELECT id FROM SpedFile"), [])

    def test_falha_ao_atualizar_o_envio_desfaz_o_arquivo(self):
        self.db.execute("CREATE TRIGGER t BEFORE UPDATE OF status ON Upload BEGIN SELECT RAISE(ABORT, 'x'); END")
        with self.assertRaises(Exception):
            self.processar(sped(c100(chave(1))))
        self.assertEqual(fiscal_db.rows(self.db, "SELECT id FROM SpedFile"), [])

    def test_teto_de_divergencias_guardadas(self):
        with mock.patch.object(fiscal_sped, "MAX_STORED_DIVERGENCES", 2):
            f, up = self.processar(sped(*[c100(chave(n)) for n in range(1, 4)]))
            self.assertEqual((f["divergenceCount"], len(self.divergencias(f["id"])), up["errorCount"]), (3, 2, 3))
            r = self.chamar("GET", "sped/" + f["id"])
            self.assertEqual((r["truncated"], r["total"], r["file"]["divergenceCount"]), (True, 2, 3))
        with mock.patch.object(fiscal_sped, "MAX_STORED_DIVERGENCES", 3):
            self.assertFalse(self.chamar("GET", "sped/" + f["id"])["truncated"])
        self.assertEqual(fiscal_sped.MAX_STORED_DIVERGENCES, 10000)

    def test_lista_do_cliente_da_mais_nova_para_a_mais_antiga(self):
        for i in range(26):
            fiscal_db.insert(self.db, "SpedFile", {
                "clientId": self.cli, "fileName": "f%d" % i, "cnpj": CNPJ_CLI, "periodStart": 0, "periodEnd": 86400000,
                "entries": 3, "ignored": 1, "divergenceCount": 2, "createdAt": 1000 + i})
        lista = self.chamar("GET", "sped", {"clientId": self.cli})
        self.assertEqual([f["fileName"] for f in lista], ["f%d" % i for i in range(25, 1, -1)])
        self.assertEqual({k: v for k, v in lista[0].items() if k != "id"}, {
            "fileName": "f25", "cnpj": CNPJ_CLI, "periodStart": "1970-01-01T00:00:00.000Z",
            "periodEnd": "1970-01-02T00:00:00.000Z", "entries": 3, "ignored": 1, "divergenceCount": 2,
            "createdAt": "1970-01-01T00:00:01.025Z"})

    def test_lista_valida_o_cliente(self):
        for q in ({}, {"clientId": ""}, {"clientId": "x" * 101}, {"clientId": 5}):
            self.assertEqual(self.erro(400, "GET", "sped", q), "Dados inválidos.", q)
        self.assertEqual(self.erro(404, "GET", "sped", {"clientId": "x" * 100}), "Cliente não encontrado.")

    def test_detalhe_com_contagem_filtro_ordem_e_paginas(self):
        self.nota(1)
        self.nota(2)
        f, _ = self.processar(sped(c100(chave(1), total="1,00", num="9"), c100(chave(2), total="1,00", num="10"),
                                   c100(chave(5), num="3")))
        r = self.chamar("GET", "sped/" + f["id"])
        self.assertEqual(r["kinds"], {"valor": 2, "sem_xml": 1})
        self.assertEqual((r["total"], r["truncated"], r["file"]["id"]), (3, False, f["id"]))
        # número é texto: "10" vem antes de "9"
        self.assertEqual([(x["kind"], x["number"]) for x in r["rows"]],
                         [("sem_xml", "3"), ("valor", "10"), ("valor", "9")])
        self.assertEqual(set(r["rows"][0]), {"id", "kind", "key", "number", "documentId", "sped", "xml"})
        r = self.chamar("GET", "sped/" + f["id"], {"kind": "valor", "page": "1", "size": "1"})
        self.assertEqual((r["total"], [x["number"] for x in r["rows"]]), (2, ["9"]))
        self.assertEqual(r["kinds"], {"valor": 2, "sem_xml": 1})
        self.assertEqual(self.chamar("GET", "sped/" + f["id"], {"kind": "icms"})["rows"], [])

    def test_pagina_padrao_de_50(self):
        f, _ = self.processar(sped(*[c100(chave(n)) for n in range(1, 61)]))
        self.assertEqual(len(self.chamar("GET", "sped/" + f["id"])["rows"]), 50)
        self.assertEqual(len(self.chamar("GET", "sped/" + f["id"], {"size": "200"})["rows"]), 60)

    def test_detalhe_recusa_parametro_ruim_e_id_inexistente(self):
        f, _ = self.processar(sped())
        for q in ({"kind": "lixo"}, {"page": "-1"}, {"page": "100001"}, {"size": "0"}, {"size": "201"},
                  {"page": "1.5"}, {"size": "x"}, {"kind": ["valor"]}):
            self.erro(400, "GET", "sped/" + f["id"], q)
        self.assertEqual(self.erro(404, "GET", "sped/naoexiste"), "SPED não encontrado.")

    def test_rotas_pedem_a_permissao_auditoria(self):
        ctx = self.analista(["notas", "importar"])
        self.erro(403, "GET", "sped", {"clientId": self.cli}, ctx=ctx)
        self.erro(403, "GET", "sped/x", ctx=ctx)
        self.erro(403, "GET", "audit/export", {"clientId": self.cli}, ctx=ctx)


class SpedSobreviventesTests(unittest.TestCase):
    def test_linha_estranha_no_meio_nao_interrompe_a_leitura(self):
        r = fiscal_sped.parse_sped("\n".join([h0000(), "", "lixo", c100(chave(1), dt="07092026")]))
        [e] = r["entries"]
        self.assertEqual((e["key"], e["issuedAt"]), (chave(1), fiscal_num.day_start("2026-09-07")))

    def test_campo_que_falta_no_cabecalho_fica_vazio(self):
        h = fiscal_sped.parse_sped("|0000|017|0|01092026|30092026|Empresa|%s|" % CNPJ_CLI)["header"]
        self.assertEqual(h["uf"], "")

    def test_cancelada_dos_dois_lados_nao_interrompe_o_cruzamento(self):
        entradas = [entrada_sped(1, sit="02"), entrada_sped(2, total="1,00")]
        docs = {chave(1): lite(1, cancelled=True), chave(2): lite(2)}
        self.assertEqual([d["kind"] for d in fiscal_sped.cross_check(entradas, docs, [])], ["valor"])


# ---------- exportação ----------

def celulas(planilha: bytes, folha: int) -> dict:
    """{referência: texto ou número} de uma folha, lida pelo XML (str = texto, int = número)."""
    z = zipfile.ZipFile(io.BytesIO(planilha))
    textos = ["".join(si.itertext()) for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))]
    raiz = ElementTree.fromstring(z.read("xl/worksheets/sheet%d.xml" % folha))
    out = {}
    for c in raiz.iterfind(".//m:c", NS):
        v = c.find("m:v", NS).text
        out[c.get("r")] = textos[int(v)] if c.get("t") == "s" else int(v)
    return out


class FormatoExportacaoTests(unittest.TestCase):
    def test_neutraliza_formula_sem_estragar_numero_negativo(self):
        for s in ("=1+1", "+55", "@SUM(A1)", "-cmd", "\tx", "\rx", "-12,50x", "-", "-1,", "-5\n", "+7,5", "-١"):
            self.assertEqual(fiscal_export.neutralize_formula(s), "'" + s, repr(s))
        for s in ("-12,50", "-1.234,5", "-3", "abc", " =x", "", "'ja", "a=1", "\nx"):
            self.assertEqual(fiscal_export.neutralize_formula(s), s, repr(s))

    def test_csv_bom_ponto_e_virgula_aspas_e_crlf(self):
        csv = fiscal_export.to_csv([[FORMULA, 'a"b;c\nd', None, 3, "-1,00"]])
        cabecalho = ";".join('"%s"' % c for c in fiscal_export.EXPORT_HEADER)
        self.assertEqual(csv, "﻿" + cabecalho + "\r\n" + '"\'=HYPERLINK(""http://mal.example"",""clique"")";'
                         '"a""b;c\nd";"";"3";"-1,00"')
        self.assertEqual(fiscal_export.to_csv([]), "﻿" + cabecalho)

    def test_cabecalho_na_ordem_do_original(self):
        self.assertEqual(fiscal_export.EXPORT_HEADER, [
            "Nota", "Série", "Emissão", "Emitente", "CNPJ emitente", "Item", "CFOP", "Regra", "Severidade",
            "Está no XML", "Deveria ser", "Como corrigir", "Base legal", "Chave", "Direção", "O que fazer"])
        self.assertEqual(fiscal_export.EXPORT_MAX_ROWS, 50000)

    def test_xlsx_partes_validas_e_estrutura(self):
        linhas = [["1", "", "", "", "", 2, "", "Regra B"] + [""] * 8,
                  ["2", "", "", "", "", "", "", "Regra A"] + [""] * 8,
                  ["3", "", "", "", "", "", "", "Regra A"] + [""] * 8]
        dados = fiscal_export.to_xlsx({"name": "Cli <&> \"x\"", "cnpj": "123"}, linhas)
        z = zipfile.ZipFile(io.BytesIO(dados))
        self.assertIsNone(z.testzip())
        partes = {"[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels",
                  "xl/styles.xml", "xl/sharedStrings.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"}
        self.assertEqual(set(z.namelist()), partes)
        for nome in partes:
            ElementTree.fromstring(z.read(nome))
        tipos = z.read("[Content_Types].xml").decode()
        for nome in partes - {"[Content_Types].xml"}:
            if not nome.endswith(".rels"):
                self.assertIn('PartName="/%s"' % nome, tipos)
        livro = ElementTree.fromstring(z.read("xl/workbook.xml"))
        self.assertEqual([s.get("name") for s in livro.iterfind(".//m:sheet", NS)], ["Resumo", "Achados"])
        resumo = celulas(dados, 1)
        self.assertEqual(resumo, {
            "A1": "Piu Core Fiscal — Relatório de auditoria", "A2": 'Cli <&> "x"', "B2": "123", "A4": "Regra",
            "B4": "Achados", "A5": "Regra A", "B5": 2, "A6": "Regra B", "B6": 1})
        achados = celulas(dados, 2)
        self.assertEqual([achados[c + "1"] for c in "ABCDEFGHIJKLMNOP"], fiscal_export.EXPORT_HEADER)
        self.assertEqual((achados["A2"], achados["F2"], achados["B2"], achados["A4"]), ("1", 2, "", "3"))
        self.assertEqual(self.larguras(z, 1), [("1", "1", "50"), ("2", "2", "14")])
        self.assertEqual(self.larguras(z, 2), [("1", "16", "18")])
        self.assertEqual(self.estilos(z, 1), {"A1": "1", "A4": "3", "B4": "3"})
        self.assertEqual(set(self.estilos(z, 2).values()), {"3"})
        self.assertEqual(sorted(self.estilos(z, 2)), sorted(c + "1" for c in "ABCDEFGHIJKLMNOP"))
        sst = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
        total = sum(1 for n in (1, 2) for c in ElementTree.fromstring(
            z.read("xl/worksheets/sheet%d.xml" % n)).iterfind(".//m:c", NS) if c.get("t") == "s")
        self.assertEqual((sst.get("count"), sst.get("uniqueCount")), (str(total), str(len(sst))))

    @staticmethod
    def larguras(z, folha):
        raiz = ElementTree.fromstring(z.read("xl/worksheets/sheet%d.xml" % folha))
        return [(c.get("min"), c.get("max"), c.get("width")) for c in raiz.iterfind(".//m:col", NS)]

    @staticmethod
    def estilos(z, folha):
        raiz = ElementTree.fromstring(z.read("xl/worksheets/sheet%d.xml" % folha))
        return {c.get("r"): c.get("s") for c in raiz.iterfind(".//m:c", NS) if c.get("s")}

    def test_xlsx_avisa_corte_dentro_da_planilha(self):
        dados = fiscal_export.to_xlsx({"name": "C", "cnpj": "1"}, [], truncated_at=50000)
        r = celulas(dados, 1)
        self.assertEqual(r["A3"], "ATENÇÃO: relatório incompleto. Só as 50.000 linhas mais recentes foram exportadas; "
                         "filtre por período ou direção para ver o restante.")
        self.assertEqual((r["A5"], r["B5"]), ("Regra", "Achados"))
        z = zipfile.ZipFile(io.BytesIO(dados))
        self.assertEqual(self.estilos(z, 1), {"A1": "1", "A3": "2", "A5": "3", "B5": "3"})
        estilos = z.read("xl/styles.xml").decode()
        self.assertIn('<color rgb="FFC0392B"/>', estilos)
        self.assertIn('<sz val="14"/>', estilos)

    def test_xlsx_texto_hostil_fica_texto_e_nao_quebra_o_xml(self):
        hostil = [FORMULA, " bordas ", "l1\r\nl2", "ctl\x00\x01\x0b\x1f\x7f\ud800￾￿.", "x" * 40000,
                  "\U0001F600" * 20000, "a\tb", "]]></t>", None]
        dados = fiscal_export.to_xlsx({"name": "=1+1", "cnpj": "1"}, [hostil + [""] * 7])
        z = zipfile.ZipFile(io.BytesIO(dados))
        self.assertNotIn(b"<f>", z.read("xl/worksheets/sheet2.xml"))
        a = celulas(dados, 2)
        self.assertEqual(a["A2"], FORMULA)
        self.assertEqual(a["B2"], " bordas ")
        self.assertEqual(a["C2"], "l1\nl2")   # o leitor de XML normaliza o CRLF, como na planilha do original
        self.assertEqual(a["D2"], "ctl.")
        self.assertEqual(len(a["E2"]), 32767)   # limite de uma célula do Excel
        self.assertEqual(a["F2"], "\U0001F600" * 16383)
        self.assertEqual((a["G2"], a["H2"]), ("a\tb", "]]></t>"))
        self.assertNotIn("I2", a)
        sst = z.read("xl/sharedStrings.xml").decode()
        self.assertIn('<t xml:space="preserve"> bordas </t>', sst)


class PacoteXlsxTests(unittest.TestCase):
    """As partes que o Excel usa para abrir o arquivo: tipos, ligações e identificadores."""

    def test_tipos_e_ligacoes(self):
        dados = fiscal_export.to_xlsx({"name": "C", "cnpj": "1"}, [["l1\nl2", None, "depois"] + [""] * 13])
        z = zipfile.ZipFile(io.BytesIO(dados))
        for nome in z.namelist():
            self.assertNotIn(b"XX", z.read(nome), nome)
            self.assertTrue(z.read(nome).startswith(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'), nome)
        base = "application/vnd.openxmlformats-officedocument.spreadsheetml."
        tipos = ElementTree.fromstring(z.read("[Content_Types].xml"))
        self.assertTrue(tipos.tag.endswith("}Types"))
        self.assertEqual({e.get("PartName") or e.get("Extension"): e.get("ContentType") for e in tipos}, {
            "rels": "application/vnd.openxmlformats-package.relationships+xml", "xml": "application/xml",
            "/xl/workbook.xml": base + "sheet.main+xml", "/xl/styles.xml": base + "styles+xml",
            "/xl/sharedStrings.xml": base + "sharedStrings+xml",
            "/xl/worksheets/sheet1.xml": base + "worksheet+xml",
            "/xl/worksheets/sheet2.xml": base + "worksheet+xml"})
        oficial = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        pacote = "{http://schemas.openxmlformats.org/package/2006/relationships}"

        def ligacoes(nome):
            raiz = ElementTree.fromstring(z.read(nome))
            self.assertEqual(raiz.tag, pacote + "Relationships")
            return [(e.get("Id"), e.get("Type").replace(oficial + "/", ""), e.get("Target")) for e in raiz]

        self.assertEqual(ligacoes("_rels/.rels"), [("rId1", "officeDocument", "xl/workbook.xml")])
        self.assertEqual(ligacoes("xl/_rels/workbook.xml.rels"), [
            ("rId1", "worksheet", "worksheets/sheet1.xml"), ("rId2", "worksheet", "worksheets/sheet2.xml"),
            ("rId3", "styles", "styles.xml"), ("rId4", "sharedStrings", "sharedStrings.xml")])
        livro = ElementTree.fromstring(z.read("xl/workbook.xml"))
        self.assertEqual([(s.get("sheetId"), s.get("{%s}id" % oficial)) for s in livro.iterfind(".//m:sheet", NS)],
                         [("1", "rId1"), ("2", "rId2")])
        estilos = ElementTree.fromstring(z.read("xl/styles.xml"))
        for grupo, quantos in (("fonts", 4), ("fills", 2), ("borders", 1), ("cellStyleXfs", 1), ("cellXfs", 4)):
            self.assertEqual(len(estilos.find("m:" + grupo, NS)), quantos, grupo)
        textos = z.read("xl/sharedStrings.xml").decode()
        self.assertIn('<t xml:space="preserve">l1\nl2</t>', textos)
        self.assertIn("<t>depois</t>", textos)
        a = celulas(dados, 2)
        self.assertEqual((a["A2"], a["C2"], "B2" in a), ("l1\nl2", "depois", False))


class RotaExportacaoTests(FiscalTest):
    def setUp(self):
        super().setUp()
        self.cli = self.novo_cliente(cnpj=CNPJ_CLI, name="Empresa Exemplo")
        self.velha = self.nova_nota(
            self.cli, key=chave(1), number="11", series="2", emitterName=FORMULA,
            issuedAt=fiscal_num.day_start("2026-09-01"), xml="<segredo/>",
            items=[{"cfop": "5102", "vIbs": 150}],
            findings=[{"itemN": 1, "ruleCode": "regra-x", "observed": "=obs", "expected": "-3,5"},
                      {"ruleCode": "chave-dv", "severity": "ok"}])
        self.nova = self.nova_nota(
            self.cli, key=chave(2), number="22", direction="saida", issuedAt=fiscal_num.day_start("2026-10-02"),
            findings=[{"ruleCode": "chave-dv", "severity": "atencao"}, {"ruleCode": "regra-x", "severity": "erro"}])
        outro = self.novo_cliente(cnpj=cnpj("102030400001"))
        self.nova_nota(outro, findings=[{}])

    def exportar(self, **q):
        return self.chamar("GET", "audit/export", {"clientId": self.cli, **q})

    def csv(self, **q):
        r = self.exportar(format="csv", **q)
        texto = base64.b64decode(r["file"]["b64"]).decode("utf-8")
        return r, texto.split("\r\n")

    def test_lista_sem_xml_com_item_e_dinheiro_em_reais(self):
        achados, cortado = fiscal_export.list_for_export(
            self.db, ["f.severity != 'ok'", "d.clientId = ?"], [self.cli])
        self.assertFalse(cortado)
        self.assertEqual([a["document"]["number"] for a in achados], ["22", "22", "11"])
        self.assertEqual([a["severity"] for a in achados[:2]], ["atencao", "erro"])
        self.assertNotIn("xml", achados[0]["document"])
        self.assertIsNone(achados[0]["item"])
        self.assertEqual((achados[2]["item"]["n"], achados[2]["item"]["vIbs"]), (1, 1.5))
        self.assertEqual(achados[2]["document"]["total"], 0.0)
        self.assertIsInstance(achados[2]["document"]["total"], float)

    def test_teto_corta_e_avisa_so_quando_passa(self):
        cond = (self.db, ["f.severity != 'ok'", "d.clientId = ?"], [self.cli])
        todos, cortado = fiscal_export.list_for_export(*cond, 100)
        self.assertEqual((len(todos), cortado), (3, False))
        um, cortado = fiscal_export.list_for_export(*cond, 1)
        self.assertEqual((len(um), cortado, um[0]["id"]), (1, True, todos[0]["id"]))
        exato, cortado = fiscal_export.list_for_export(*cond, 3)
        self.assertEqual((len(exato), cortado), (3, False))

    def test_sem_condicao_lista_tudo_e_o_formato_xlsx_pode_ser_pedido(self):
        achados, _ = fiscal_export.list_for_export(self.db, [], [])
        self.assertEqual(len(achados), 5)
        self.assertEqual(self.exportar(format="xlsx")["file"]["name"], "auditoria-%s.xlsx" % CNPJ_CLI)
        self.db.execute("UPDATE Client SET cnpj = '55.667.788/0001-00' WHERE id = ?", (self.cli,))
        self.assertEqual(self.exportar()["file"]["name"], "auditoria-55667788000100.xlsx")

    def test_mais_de_um_lote_de_notas_e_itens(self):
        with fiscal_db.tx(self.db):
            for i in range(520):
                self.nova_nota(self.cli, items=[{}], findings=[{"itemN": 1}])
        achados, _ = fiscal_export.list_for_export(self.db, ["d.clientId = ?"], [self.cli])
        self.assertEqual(len(achados), 524)
        self.assertEqual(sum(1 for a in achados if a["item"]), 521)

    def test_linhas_na_ordem_do_cabecalho(self):
        achados, _ = fiscal_export.list_for_export(self.db, ["d.id = ?", "f.severity != 'ok'"], [self.velha])
        regra = {"title": "Título", "how": "troque {cfop} no item {item}", "legalBasis": "Lei 1",
                 "action": "cancelar_reemitir"}
        self.assertEqual(fiscal_export.export_rows(achados, {"regra-x": regra}), [[
            "11", "2", "01/09/2026", FORMULA, achados[0]["document"]["emitterCnpj"], 1, "5102", "Título", "erro",
            "=obs", "-3,5", "troque 5102 no item 1", "Lei 1", chave(1), "Entrada", "Pedir correção ao fornecedor"]])
        achados, _ = fiscal_export.list_for_export(self.db, ["d.id = ?"], [self.nova])
        saida = fiscal_export.export_rows(achados, {"regra-x": regra})
        self.assertEqual(saida[0][5:9] + saida[0][11:13], ["", "", "chave-dv", "atencao", "", ""])
        self.assertEqual([(x[14], x[15]) for x in saida],
                         [("Saída", "Conferir"), ("Saída", "Cancelar e reemitir")])

    def test_csv_neutraliza_a_formula_vinda_do_xml(self):
        r, linhas = self.csv()
        self.assertEqual(r["file"]["name"], "auditoria-%s.csv" % CNPJ_CLI)
        self.assertEqual(r["file"]["mime"], "text/csv; charset=utf-8")
        self.assertIsNone(r["truncatedAt"])
        self.assertTrue(linhas[0].startswith('﻿"Nota";"Série"'))
        self.assertEqual(len(linhas), 4)
        self.assertIn('"\'=HYPERLINK(""http://mal.example"",""clique"")"', linhas[3])
        self.assertIn('"\'=obs";"-3,5"', linhas[3])

    def test_xlsx_e_o_padrao_com_a_mesma_contagem_do_csv(self):
        r = self.exportar()
        self.assertEqual(r["file"]["name"], "auditoria-%s.xlsx" % CNPJ_CLI)
        self.assertEqual(r["file"]["mime"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIsNone(r["truncatedAt"])
        dados = base64.b64decode(r["file"]["b64"])
        a = celulas(dados, 2)
        self.assertEqual(sum(1 for k in a if k.startswith("A")), len(self.csv()[1]))
        self.assertEqual(a["D4"], FORMULA)
        resumo = celulas(dados, 1)
        self.assertEqual((resumo["A2"], resumo["B2"]), ("Empresa Exemplo", CNPJ_CLI))
        self.assertNotIn("A3", resumo)

    def test_corte_aparece_na_resposta_e_na_planilha(self):
        with mock.patch.object(fiscal_export, "EXPORT_MAX_ROWS", 2):
            r, linhas = self.csv()
            self.assertEqual((r["truncatedAt"], len(linhas)), (2, 3))
            r = self.exportar()
            self.assertEqual(r["truncatedAt"], 2)
            self.assertIn("Só as 2 linhas", celulas(base64.b64decode(r["file"]["b64"]), 1)["A3"])

    def test_filtra_periodo_e_direcao(self):
        for q, notas in (({"from": "2026-10-01"}, ["22", "22"]), ({"to": "2026-09-30"}, ["11"]),
                         ({"direction": "saida"}, ["22", "22"]), ({"direction": "entrada"}, ["11"]),
                         ({"direction": "all", "from": "", "to": ""}, ["22", "22", "11"]),
                         ({"from": "2027-01-01"}, [])):
            self.assertEqual([x.split(";")[0].strip('"') for x in self.csv(**q)[1][1:]], notas, q)

    def test_parametros_ruins(self):
        for q in ({"format": "pdf"}, {"from": "ontem"}, {"direction": "x"}, {"format": ["csv"]}):
            self.assertEqual(self.erro(400, "GET", "audit/export", {"clientId": self.cli, **q}), "Dados inválidos.")
        self.assertEqual(self.erro(400, "GET", "audit/export", {"clientId": self.cli, "from": "2026-02-99"}),
                         "Data inválida. Use AAAA-MM-DD.")
        self.assertEqual(self.erro(400, "GET", "audit/export"), "Escolha um cliente.")
        self.assertEqual(self.erro(404, "GET", "audit/export", {"clientId": "x", "from": "2026-02-99"}),
                         "Cliente não encontrado.")
        self.erro(400, "GET", "audit/export", {"clientId": "x", "format": "pdf"})

    def test_so_a_permissao_auditoria_basta(self):
        r = self.chamar("GET", "audit/export", {"clientId": self.cli}, ctx=self.analista(["auditoria"]))
        self.assertTrue(r["file"]["b64"])


# ---------- nota para impressão ----------

def nota_carregada(checks=(), items=(), **cols) -> dict:
    doc = {c: "" for c in (
        "id", "model", "key", "number", "series", "direction", "natOp", "emitterCnpj", "emitterName", "emitterCity",
        "emitterUf", "emitterStreet", "emitterNumber", "emitterComplement", "emitterDistrict", "emitterCep",
        "emitterIe", "recipientCnpj", "recipientName", "recipientCity", "recipientUf", "recipientStreet",
        "recipientNumber", "recipientComplement", "recipientDistrict", "recipientCep", "recipientIe",
        "additionalInfo", "xml")}
    doc.update({m: 0.0 for m in fiscal_num.DOC_MONEY})
    doc.update({"model": "55", "number": "123", "series": "1", "key": "1234567890" * 4 + "1234",
                "issuedAt": AGORA, "exitAt": None, "protocolAt": None, "protocol": None, "modFrete": None,
                "nfse": None, "cancelled": False, "findings": []})
    doc.update(cols)
    doc["items"] = list(items)
    return {"doc": doc, "checks": list(checks)}


def item(**cols) -> dict:
    return {"n": 1, "code": "C1", "description": "Peça", "ncm": "12345678", "cfop": "5102", "unit": "UN", "qty": 2.0,
            "unitValue": 1.23456, "total": 2.47, "cstIcms": None, "cstIbsCbs": None, "cClassTrib": None, "vIbs": 0.0,
            "vCbs": 1234.5, **cols}


def check(severity="erro", **cols) -> dict:
    return {"id": "f", "ruleCode": "regra-x", "field": "cfop", "title": "Título", "severity": severity,
            "kind": "tecnica", "itemNumber": None, "observed": "a", "expected": "b", "what": None, "why": None,
            "how": None, "fixTag": None, "legalBasis": None, **cols}


class HtmlNotaTests(unittest.TestCase):
    def html(self, *a, **k):
        return fiscal_pdf.render_note_html(nota_carregada(*a, **k), now_ms=AGORA + 7 * 60000 + 9000)

    def test_documento_fechado_com_csp_marca_e_fontes_do_cutflow(self):
        h = self.html()
        self.assertTrue(h.startswith('<!doctype html>\n<html lang="pt-BR">'))
        self.assertTrue(h.endswith("</body>\n</html>"))
        self.assertIn("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'none'; "
                      "style-src 'unsafe-inline'; font-src 'self'; img-src data:; base-uri 'none'; "
                      "form-action 'none'\">", h)
        self.assertIn("<title>NF-e 123 - Piu Core Fiscal</title>", h)
        self.assertIn('<div class="brand">Cut<em>Flow</em> Fiscal</div>', h)
        self.assertIn("Documento auxiliar gerado pelo Piu Core Fiscal, não substitui o DANFE oficial.", h)
        self.assertIn("<h2>Diagnóstico Piu Core Fiscal</h2>", h)
        self.assertIn("<span>Gerado pelo Piu Core Fiscal em 20/10/2026 às 10:07</span>", h)
        self.assertNotIn("Nay", h)
        for fonte in ("/local/fiscal/fiscal-inter.woff2", "/local/fiscal/fiscal-bricolage.woff2"):
            self.assertIn("url(%s)" % fonte, h)
            self.assertTrue((Path(__file__).parent / fonte.rsplit("/", 1)[1]).is_file())
        self.assertNotIn("<script", h)
        self.assertNotIn("http://", h.replace("http://www.w3.org/2000/svg", ""))
        self.assertNotIn("<link", h)

    def test_hora_atual_quando_nao_informada(self):
        with mock.patch.object(fiscal_db, "now_ms", return_value=0):
            self.assertIn("em 31/12/1969 às 21:00", fiscal_pdf.render_note_html(nota_carregada()))
        self.assertIn("em 31/12/1969 às 21:00", fiscal_pdf.render_note_html(nota_carregada(), now_ms=0))

    def test_rotulo_do_modelo_e_tipo(self):
        for modelo, rotulo, tp in (("55", "NF-e", "—"), ("65", "NFC-e", "—"), ("57", "CT-e", "1")):
            h = self.html(model=modelo)
            self.assertIn("<title>%s 123 - Piu Core Fiscal</title>" % rotulo, h)
            self.assertIn("<small>%s</small>\n      <div class=\"tp\"><em>%s</em>" % (rotulo, tp), h)
        self.assertIn("<em>0</em>", self.html(model="57", xml="<ide><tpNF>0</tpNF></ide>"))
        self.assertIn("<em>—</em>", self.html(xml="<tpNF>١</tpNF>"))

    def test_dados_formatados(self):
        h = self.html(items=[item(), item(n=2, cfop="5102"), item(n=3, cfop="6102", cstIcms="00"),
                             item(n=4, cfop="")],
                      emitterCnpj="12345678000190", recipientCnpj="12345678901", emitterCep="87000123",
                      recipientCep="8700", emitterStreet="Rua A", emitterNumber="10", emitterDistrict="Centro",
                      emitterCity="Maringá", emitterUf="PR", emitterIe="99", recipientStreet="Rua B",
                      recipientComplement="Sala 2", total=1234.5, vBc=0.005, protocolAt=AGORA, protocol="141",
                      exitAt=None, modFrete="9", natOp="Venda")
        for trecho in (
                "CNPJ 12.345.678/0001-90", "<span>123.456.789-01</span>", "<div>Rua A, 10 - Centro</div>",
                "<div>Maringá/PR · CEP 87000-123</div>", '<div class="mono">IE 99</div>', "<span>8700</span>",
                "<span>Rua B - Sala 2</span>", "5102, 6102</span>", ">1234 5678 9012 3456 ", "R$ 1.234,50",
                '<td class="r mono">2,00</td>', '<td class="r mono">1,2346</td>', '<td class="r mono">2,47</td>',
                '<td class="r mono">1.234,50</td>', '<td class="c mono">—</td>', '<td class="c mono">00</td>',
                "<span>20/10/2026 10:00:00</span>", "9 - Sem frete", "<span>0,01</span>",
                "Data de saída / entrada</small><span>&nbsp;</span>", "Sem informações complementares."):
            self.assertIn(trecho, h)
        self.assertIn("<span>7</span>", self.html(modFrete="7"))
        self.assertIn('<div class="addinfo">obs</div>', self.html(additionalInfo="obs"))
        self.assertNotIn("IE ", self.html())

    def test_resumo_por_situacao(self):
        casos = (
            ((), False, "0 de 0 verificações ok", "Nota pronta para escriturar.", "summary ok"),
            ((check(), check("ok")), False, "1 de 2 verificações ok", "Corrija os erros antes de escriturar.",
             "summary erro"),
            ((check("atencao"),), False, "0 de 1 verificações ok",
             "Sem erros. Vale revisar os pontos de atenção.", "summary atencao"),
            ((check("a_verificar"),), False, "0 de 1", "Sem erros. Vale revisar", "summary atencao"),
            ((check(),), True, "<b>Cancelada</b>", "Nota cancelada na SEFAZ, fora da apuração.", "summary muted"),
        )
        for checks, cancelada, titulo, dica, classe in casos:
            h = self.html(checks, cancelled=cancelada)
            for trecho in (titulo, dica, 'class="%s"' % classe):
                self.assertIn(trecho, h)
        self.assertIn('<span class="cancel">Cancelada</span>', self.html(cancelled=True))
        self.assertNotIn('class="cancel"', self.html())
        h = self.html((check(), check(), check("atencao"), check("a_verificar"), check("ok", title="Certa")))
        self.assertIn('<span class="tag erro">2 erros</span>', h)
        self.assertIn('<span class="tag atencao">2 atenção</span>', h)
        self.assertIn('<span class="tag ok">1 ok</span>', h)
        self.assertIn('<ul class="oks"><li>Certa</li></ul>', h)
        self.assertEqual(h.count('<div class="finding '), 4)
        self.assertIn('<span class="tag erro">1 erro</span>', self.html((check(),)))
        self.assertNotIn("Verificações conformes", self.html((check(),)))
        self.assertNotIn('class="tag erro"', self.html())

    def test_cartao_do_achado(self):
        h = self.html((check("a_verificar", itemNumber=3, what="W", why="Y", how="H", fixTag="F", legalBasis="L"),))
        for trecho in ('<div class="finding atencao">', '<span class="tag atencao">A verificar</span>',
                       '<span class="muted"> · item 3</span>', '<span class="code">regra-x</span>',
                       "<li><b>O que aconteceu:</b> W</li>", "<li><b>Por que importa:</b> Y</li>",
                       "<li><b>Como corrigir:</b> H</li>", '<div class="fix">Corrigir: <span>F</span></div>',
                       '<p class="base">Base: L. Vigência pela data de emissão.</p>'):
            self.assertIn(trecho, h)
        h = self.html((check("erro"),))
        for trecho in ("O que aconteceu", 'class="fix"', 'class="base"', " · item"):
            self.assertNotIn(trecho, h)
        self.assertIn('<span class="tag erro">Erro</span>', h)

    def test_texto_hostil_sai_escapado_em_todo_lugar(self):
        textos = {k: ATAQUE for k, v in nota_carregada()["doc"].items() if v == "" and k not in ("model", "xml")}
        textos.update(number=ATAQUE, series=ATAQUE, key=ATAQUE, protocol=ATAQUE, modFrete=ATAQUE, xml=ATAQUE)
        itens = [item(**{k: ATAQUE for k in ("code", "description", "ncm", "cfop", "unit", "cstIcms", "cstIbsCbs",
                                             "cClassTrib")})]
        achados = [check(s, **{k: ATAQUE for k in ("ruleCode", "title", "observed", "expected", "what", "why", "how",
                                                   "fixTag", "legalBasis")}) for s in ("erro", "ok", ATAQUE)]
        nfse = {k: ATAQUE for k in fiscal_pdf_campos_texto()}
        nfse.update({k: ATAQUE for k in ("serviceValue", "issRate", "netValue", "retPis")})
        for modelo in ("55", "NFSE"):
            h = self.html(achados, itens, model=modelo, nfse=fiscal_num.json_dumps(nfse), **{
                k: v for k, v in textos.items() if k != "model"})
            self.assertNotIn("<script", h)
            self.assertNotIn('alert("x")', h)
            self.assertIn(ATAQUE_ESC, h)
            self.assertEqual(h.count("<style>"), 1)

    def test_nfse(self):
        s = {"providerIm": "77", "simplesOption": "3", "competence": "2026-09-30", "serviceCode": "010101",
             "description": "Corte", "incidenceCity": "Maringá", "incidenceCityCode": "41", "serviceValue": 1000,
             "discounts": 0, "issBase": 1000, "issRate": 2.5, "issValue": 25, "issTributacao": "1",
             "issRetention": "2", "retIrrf": 1, "retCsll": 2, "retPis": 1.5, "retCofins": 2.25, "retCp": 3,
             "retentionsTotal": 34.75, "netValue": 965.25}
        h = self.html(model="NFSE", nfse=fiscal_num.json_dumps(s), emitterStreet="Rua A", emitterNumber="1",
                      emitterDistrict="Zona 1", emitterCity="Maringá", emitterUf="PR", recipientName="Tomadora")
        for trecho in (
                "<title>NFS-e 123 - Piu Core Fiscal</title>", "não substitui o DANFSe oficial.",
                "<small>Prestador do serviço</small>", "<div>Rua A, 1 - Zona 1 - Maringá/PR</div>", " · IM 77",
                "<div>Simples (ME/EPP)</div>", '<span class="mono">30/09/2026</span>', "Tomador do serviço",
                "<span>Tomadora</span>", "<span>010101</span>", "<span>Corte</span>", "<span>Maringá</span>",
                "<span>1.000,00</span>", "<span>2,5%</span>", "<span>25,00</span>", "<span>Tributável</span>",
                "<span>Retido pelo tomador</span>", "<span>3,75</span>", "<span>34,75</span>", "R$ 965,25"):
            self.assertIn(trecho, h)
        self.assertNotIn("Cálculo do imposto", h)

    def test_nfse_com_dados_faltando_nao_derruba(self):
        for guardado in (None, "", "lixo", "[1]", "null", "{}", '{"serviceValue":null,"competence":5}'):
            h = self.html(model="NFSE", nfse=guardado, natOp="Serviço X")
            for trecho in ("<span>Serviço X</span>", "Valor do serviço</small><span>&nbsp;</span>",
                           "Alíquota</small><span>0%</span>", "PIS + COFINS retidos</small><span>0,00</span>",
                           '<span class="mono">20/10/2026</span>', "<div></div>"):
                self.assertIn(trecho, h, guardado)
        h = self.html(model="NFSE", nfse='{"incidenceCityCode":"4115200","retCofins":2}')
        self.assertIn("<span>4115200</span>", h)
        self.assertIn("PIS + COFINS retidos</small><span>2,00</span>", h)


def fiscal_pdf_campos_texto():
    return ("serviceCode", "description", "competence", "providerIm", "simplesOption", "issTributacao",
            "issRetention", "incidenceCity", "incidenceCityCode")


def caixas(h: str) -> list:
    """[(classe, rótulo, valor)] dos quadros do documento, na ordem."""
    return re.findall(r'<div class="f ([^"]*)"><small>([^<]*)</small><span>(.*?)</span></div>', h)


class QuadrosDaNotaTests(unittest.TestCase):
    """Cada quadro do documento mostra o campo certo, com o rótulo certo e dinheiro em 2 casas."""

    def html(self, **cols):
        h = fiscal_pdf.render_note_html(nota_carregada(cols.pop("checks", ()), cols.pop("itens", ()), **cols),
                                        now_ms=AGORA)
        self.assertNotIn("XX", h)
        return h

    def test_danfe_completa(self):
        dinheiro = {c: n + 0.001 for n, c in enumerate(
            ("vBc", "vIcms", "vPis", "vCofins", "vIbs", "vCbs", "vIpi", "vProd", "vFrete", "vSeg", "vDesc", "vOutro"), 1)}
        h = self.html(
            itens=[item(total=21.001, vIbs=22.001, vCbs=23.001), item(n=2, cfop="6102")],
            emitterName="Emitente SA", emitterStreet="Rua A", emitterNumber="10", emitterComplement="Sala 1",
            emitterDistrict="Centro", emitterCity="Maringá", emitterUf="PR", emitterCep="87000123", emitterIe="111",
            emitterCnpj="12345678000190", recipientName="Destino Ltda", recipientCnpj="98765432000110",
            recipientStreet="Rua B", recipientNumber="20", recipientComplement="Fundos", recipientDistrict="Zona 2",
            recipientCep="87111000", recipientCity="Sarandi", recipientUf="PR", recipientIe="222", natOp="Venda",
            protocol="141", protocolAt=AGORA, exitAt=AGORA + 3600000, modFrete="0", total=1234.5, **dinheiro)
        self.assertEqual(caixas(h), [
            ("", "Natureza da operação", "Venda"), ("mono", "CFOP", "5102, 6102"),
            ("mono", "Protocolo de autorização", "141"), ("mono", "Data do protocolo", "20/10/2026 10:00:00"),
            ("span3", "Nome / razão social", "Destino Ltda"), ("mono", "CNPJ / CPF", "98.765.432/0001-10"),
            ("span2", "Endereço", "Rua B, 20 - Fundos"), ("", "Bairro", "Zona 2"), ("mono", "CEP", "87111-000"),
            ("span2", "Município", "Sarandi"), ("", "UF", "PR"), ("mono", "Inscrição estadual", "222"),
            ("mono", "Data de emissão", "20/10/2026 10:00:00"),
            ("mono", "Data de saída / entrada", "20/10/2026 11:00:00"),
            ("", "Modalidade do frete", "0 - Por conta do emitente"),
            ("", "Base de cálculo ICMS", "1,00"), ("", "Valor do ICMS", "2,00"), ("", "Valor do PIS", "3,00"),
            ("", "Valor da COFINS", "4,00"), ("", "Valor do IBS", "5,00"), ("", "Valor da CBS", "6,00"),
            ("", "Valor do IPI", "7,00"), ("", "Valor dos produtos", "8,00"), ("", "Frete", "9,00"),
            ("", "Seguro", "10,00"), ("", "Desconto", "11,00"), ("", "Outras despesas", "12,00"),
            ("big span2", "Valor total da nota", fiscal_num.fmt_brl(1234.5))])
        for trecho in ("<b>Emitente SA</b>", "<div>Rua A, 10 - Sala 1 - Centro</div>",
                       "<div>Maringá/PR · CEP 87000-123</div>", '<div class="mono">CNPJ 12.345.678/0001-90</div>',
                       '<div class="mono">IE 111</div>', '<div class="bt">Destinatário / remetente</div>',
                       '<td class="r mono">21,00</td>', '<td class="r mono">22,00</td>',
                       '<td class="r mono">23,00</td>', "</tr>\n    <tr>"):
            self.assertIn(trecho, h)

    def test_frete_por_codigo(self):
        esperado = {"1": "1 - Por conta do destinatário", "2": "2 - Por conta de terceiros",
                    "3": "3 - Próprio, do remetente", "4": "4 - Próprio, do destinatário", "9": "9 - Sem frete"}
        for codigo, texto in esperado.items():
            self.assertIn(("", "Modalidade do frete", texto), caixas(self.html(modFrete=codigo)))

    def test_vazia_nao_inventa_texto(self):
        h = self.html(checks=[check(severity="erro", what=None)])
        self.assertIn("<div></div>\n      <div></div>", h)
        self.assertIn(("", "Modalidade do frete", "&nbsp;"), caixas(h))
        self.assertEqual(fiscal_pdf.esc(None), "")

    def test_nfse_completa(self):
        s = {"providerIm": "77", "simplesOption": "1", "competence": "2026-09-30", "serviceCode": "010101",
             "description": "Corte", "incidenceCity": "Maringá", "serviceValue": 1.001, "discounts": 2.001,
             "issBase": 3.001, "issRate": 2.5, "issValue": 4.001, "issTributacao": "1", "issRetention": "1",
             "retIrrf": 5.001, "retCsll": 6.001, "retPis": 7.001, "retCofins": 8.0, "retCp": 9.001,
             "retentionsTotal": 10.001, "netValue": 11.001}
        h = self.html(model="NFSE", nfse=fiscal_num.json_dumps(s), recipientName="Tomadora")
        quadros = caixas(h)
        self.assertEqual(quadros[0], ("span3", "Nome / razão social", "Tomadora"))
        self.assertIn('<div class="bt">Tomador do serviço</div>', h)
        self.assertIn("<div>Não optante</div>", h)
        self.assertEqual(quadros[8:], [
            ("mono", "Código nacional", "010101"), ("", "Descrição", "Corte"),
            ("", "Local de incidência do ISS", "Maringá"), ("mono", "Data de emissão", "20/10/2026 10:00:00"),
            ("", "Valor do serviço", "1,00"), ("", "Descontos", "2,00"), ("", "Base de cálculo", "3,00"),
            ("", "Alíquota", "2,5%"), ("", "ISS", "4,00"), ("", "Tributação", "Tributável"),
            ("", "Retenção do ISS", "Não retido"), ("", "IRRF", "5,00"), ("", "CSLL", "6,00"),
            ("", "PIS + COFINS retidos", "15,00"), ("", "INSS (CP)", "9,00"), ("", "Total retido", "10,00"),
            ("big span2", "Valor líquido", fiscal_num.fmt_brl(11.001))])

    def test_nfse_opcoes(self):
        for campo, rotulo, tabela in (
                ("issTributacao", "Tributação", {"2": "Imunidade", "3": "Exportação", "4": "Não incidência"}),
                ("issRetention", "Retenção do ISS", {"2": "Retido pelo tomador", "3": "Retido pelo intermediário"})):
            for codigo, texto in {**tabela, "7": "&nbsp;"}.items():
                h = self.html(model="NFSE", nfse=fiscal_num.json_dumps({campo: codigo}))
                self.assertIn(("", rotulo, texto), caixas(h))
        for codigo, texto in (("2", "MEI"), ("3", "Simples (ME/EPP)"), ("7", "")):
            h = self.html(model="NFSE", nfse=fiscal_num.json_dumps({"simplesOption": codigo}))
            self.assertIn("<div>%s</div>" % texto, h)
        self.assertIn(("big span2", "Valor líquido", "&nbsp;"), caixas(self.html(model="NFSE", nfse="{}")))

    def test_rotulo_de_cada_gravidade(self):
        h = self.html(checks=[check("erro"), check("atencao"), check("a_verificar")])
        self.assertEqual(re.findall(r'<div class="finding (\w+)">\s*<div class="fh">\s*<span class="tag \w+">([^<]*)<', h),
                         [("erro", "Erro"), ("atencao", "Atenção"), ("atencao", "A verificar")])


class RotaHtmlTests(FiscalTest):
    def carregar(self, db, note_id):
        """O formato "Nota carregada" do contrato, para testar a rota sem depender de fiscal_notas."""
        d = fiscal_db.one(db, "SELECT * FROM Document WHERE id=?", (note_id,))
        if d is None:
            return None
        d = fiscal_num.from_db(d, fiscal_num.DOC_MONEY)
        d["items"] = [fiscal_num.from_db(i, fiscal_num.ITEM_MONEY) for i in fiscal_db.rows(
            db, "SELECT * FROM DocumentItem WHERE documentId=? ORDER BY n", (note_id,))]
        d["findings"] = fiscal_db.rows(db, "SELECT * FROM Finding WHERE documentId=? ORDER BY rowid", (note_id,))
        itens = {i["id"]: i for i in d["items"]}
        regras = {r["code"]: r for r in fiscal_db.rows(db, "SELECT * FROM Rule")}
        return {"doc": d, "checks": [fiscal_acoes.present_finding(f, regras.get(f["ruleCode"]),
                                                                   itens.get(f["itemId"]), d) for f in d["findings"]]}

    def test_devolve_o_html_ou_404(self):
        nota = self.nova_nota(self.novo_cliente(), emitterName=ATAQUE, items=[{"description": ATAQUE}],
                              findings=[{"itemN": 1, "observed": ATAQUE}])
        falso = types.ModuleType("fiscal_notas")
        falso.load_note = self.carregar
        with mock.patch.dict(sys.modules, {"fiscal_notas": falso}):
            r = self.chamar("GET", "notes/%s/pdf.html" % nota, ctx=self.analista(["notas"]))
            self.assertEqual(list(r), ["html"])
            self.assertIn(ATAQUE_ESC, r["html"])
            self.assertNotIn("<script", r["html"])
            self.assertEqual(self.erro(404, "GET", "notes/nao-existe/pdf.html"), "Nota não encontrada.")
            self.erro(403, "GET", "notes/%s/pdf.html" % nota, ctx=self.analista(["auditoria"], "bia"))

    @unittest.skipUnless((Path(__file__).parent / "fiscal_notas.py").is_file(), "fiscal_notas (B6) ainda não escrito")
    def test_com_a_leitura_de_notas_de_verdade(self):
        nota = self.nova_nota(self.novo_cliente(), number="77", items=[{"description": "Chapa MDF", "total": 12345}],
                              findings=[{"itemN": 1, "observed": "visto"}])
        h = self.chamar("GET", "notes/%s/pdf.html" % nota)["html"]
        for trecho in ("NF-e 77 - Piu Core Fiscal", "Chapa MDF", '<td class="r mono">123,45</td>', "visto"):
            self.assertIn(trecho, h)
        self.assertEqual(self.erro(404, "GET", "notes/x/pdf.html"), "Nota não encontrada.")


if __name__ == "__main__":
    unittest.main()
