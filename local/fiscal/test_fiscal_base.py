"""Fundação do módulo Fiscal: números como no JavaScript, banco SQLite, permissões, tabela de rotas e a api.py.

Os valores esperados de arredondamento, formatação e datas saíram do Node (o mesmo motor do app original).
"""
import http.client
import importlib
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))

from fiscal_apoio import FiscalTest, api, cnpj, fiscal_db, fiscal_perm, server, usuarios

import store

import fiscal_num as num

GANCHOS_REAIS = fiscal_db.HOOKS
NBSP = "\u00a0"
GENERICA = "Algo deu errado no servidor. Tente de novo."
SEM_ACESSO = "Seu perfil não tem acesso a esta área."
SO_ADMIN = "Só administradores do escritório podem fazer isso."
TODAS = ["inicio", "importar", "clientes", "notas", "auditoria", "nfse", "simulador", "creditos", "ia", "ajuda",
         "gestao", "auditoria.rodar", "clientes.enriquecer", "notas.reprocessar", "dados.apagar", "clientes.gerenciar"]


class Base(FiscalTest):
    """Sem os ganchos de outros módulos do Fiscal: a fundação é testada sozinha."""

    def setUp(self):
        p = mock.patch.object(fiscal_db, "HOOKS", ())
        p.start()
        self.addCleanup(p.stop)
        super().setUp()


# ---------------------------------------------------------------------------------------------------------------- num

class ArredondamentoTests(unittest.TestCase):
    def test_math_round_empate_vai_para_mais_infinito(self):
        for v, esperado in ((2.5, 3), (-2.5, -2), (-1.5, -1), (0.49999999999999994, 0), (-0.4, 0), (-0.6, -1),
                            (100.49999999999999, 100), (267.5, 268), (123456.5, 123457), (0, 0), (7, 7),
                            (4503599627370497.0, 4503599627370497)):
            self.assertEqual(num.js_round(v), esperado, v)
            self.assertIsInstance(num.js_round(v), int)
        self.assertTrue(math.isnan(num.js_round(float("nan"))))
        self.assertEqual(num.js_round(float("inf")), float("inf"))
        self.assertEqual(num.js_round(float("-inf")), float("-inf"))

    def test_centavos_nos_empates_binarios(self):
        for v, esperado in ((1234.56, 123456), (0.1 + 0.2, 30), (1.005, 100), (2.675, 268), (1.015, 101),
                            (-1.005, -100), (-0.015, -1), (0.285, 28), (35.855, 3585), (8.575, 857), (10, 1000),
                            (0, 0)):
            self.assertEqual(num.to_cents(v), esperado, v)
            self.assertIsInstance(num.to_cents(v), int)

    def test_centavos_de_entrada_ruim_e_zero(self):
        for v in (float("nan"), float("inf"), float("-inf"), None, "12", True, [], num.to_number("abc"), 1e308):
            self.assertEqual(num.to_cents(v), 0, repr(v))

    def test_ida_e_volta_e_soma_sem_erro(self):
        for v in (0, 0.01, 99.99, 1234567.89, 4236.1, -3.2):
            self.assertEqual(num.from_cents(num.to_cents(v)), v)
        self.assertEqual(num.from_cents(sum(num.to_cents(0.1) for _ in range(10))), 1)
        self.assertEqual(num.from_cents(None), 0)

    def test_to_db_e_from_db_so_nos_campos_de_dinheiro(self):
        entrada = {"total": 10.5, "vIcms": 1.2, "qty": 3, "number": "1", "vIpi": None, "vBc": float("nan")}
        out = num.to_db(entrada, num.DOC_MONEY)
        self.assertEqual(out, {"total": 1050, "vIcms": 120, "qty": 3, "number": "1", "vIpi": None, "vBc": 0})
        self.assertEqual(entrada["total"], 10.5)   # não altera o original
        volta = num.from_db({"total": 12345, "qty": 2, "vIcms": None, "issuedAt": 5000}, num.DOC_MONEY)
        self.assertEqual(volta, {"total": 123.45, "qty": 2, "vIcms": None, "issuedAt": 5000})
        self.assertEqual(num.from_db({"total": 100, "vIbs": 5}, num.ITEM_MONEY), {"total": 1.0, "vIbs": 0.05})
        self.assertEqual(num.DOC_MONEY, ("vProd", "vFrete", "vSeg", "vDesc", "vOutro", "vIpi", "total", "vBc",
                                         "vIcms", "vPis", "vCofins", "vIbs", "vCbs"))
        self.assertEqual(num.ITEM_MONEY, ("total", "vIcms", "vPis", "vCofins", "vIbs", "vCbs"))

    def test_to_fixed_arredonda_o_valor_binario(self):
        for v, d, esperado in ((1.005, 2, "1.00"), (2.675, 2, "2.67"), (1.255, 2, "1.25"), (0.125, 2, "0.13"),
                               (-0.125, 2, "-0.13"), (2.5, 0, "3"), (1.5, 0, "2"), (-2.5, 0, "-3"),
                               (-0.001, 2, "-0.00"), (0, 2, "0.00"), (-0.0, 2, "0.00"), (1234.5678, 2, "1234.57"),
                               (1e21, 2, "1e+21"), (0.000001234, 4, "0.0000"), (8.345, 2, "8.35"),
                               (7, 3, "7.000")):
            self.assertEqual(num.to_fixed(v, d), esperado, (v, d))
        self.assertEqual(num.to_fixed(2.5), "3")
        self.assertEqual(num.to_fixed(float("nan"), 2), "NaN")
        self.assertEqual(num.to_fixed(float("-inf"), 2), "-Infinity")
        self.assertEqual(num.to_fixed(float("inf")), "Infinity")
        self.assertEqual(num.to_fixed(-1e21, 2), "-1e+21")


class NumeroDeTextoTests(unittest.TestCase):
    def test_como_o_number_do_javascript(self):
        for texto, esperado in (("", 0), ("   ", 0), (" 12 ", 12), ("0x1A", 26), ("0b11", 3), ("0o7", 7),
                                ("Infinity", float("inf")), ("-Infinity", float("-inf")), ("+Infinity", float("inf")),
                                ("+5", 5), (".5", 0.5), ("5.", 5), ("1e3", 1000), ("\n7\t", 7), ("+.5", 0.5),
                                ("-.5e-2", -0.005), ("\u00a07", 7), ("\ufeff8", 8), ("007", 7), ("1E+2", 100),
                                (12, 12), (1.5, 1.5), (None, 0), (True, 1)):
            self.assertEqual(num.to_number(texto), esperado, repr(texto))
            self.assertIsInstance(num.to_number(texto), float)
        for ruim in ("12abc", "1_000", "1,5", "-0x10", "abc", "--1", "1e", ".", "infinity", "inf", "nan", "NaN",
                     "\u0661\u0662", "1 2", "0x", "0xG", "\x1c7", "7\x85", "X7", "7X", {}, [], b"1"):
            self.assertTrue(math.isnan(num.to_number(ruim)), repr(ruim))

    def test_numero_grande_demais_vira_infinito(self):
        for texto in ("0x" + "f" * 300, "9" * 400, "1e999"):
            self.assertEqual(num.to_number(texto), float("inf"), texto[:8])
        self.assertEqual(num.to_cents(num.to_number("0x" + "f" * 300)), 0)

    def test_json_como_o_stringify(self):
        texto = num.json_dumps({"a": float("nan"), "b": [float("inf"), 1.5, {"c": float("-inf")}], "d": "ção",
                                "e": None, "f": True, "g": (1, 2)})
        self.assertEqual(texto, '{"a":null,"b":[null,1.5,{"c":null}],"d":"ção","e":null,"f":true,"g":[1,2]}')


class FormatoTests(unittest.TestCase):
    def test_pt_br_duas_casas(self):
        for v, esperado in ((1.005, "1,01"), (2.675, "2,68"), (1.255, "1,26"), (1000, "1.000,00"),
                            (999999.995, "1.000.000,00"), (-1234.5, "-1.234,50"), (-0.001, "-0,00"),
                            (-0.0, "-0,00"), (0, "0,00"), (1234567.891, "1.234.567,89"), (0.005, "0,01"),
                            (0.015, "0,02"), (1e21, "1.000.000.000.000.000.000.000,00"),
                            (float("nan"), "NaN"), (float("inf"), "∞"), (float("-inf"), "-∞")):
            self.assertEqual(num.fmt_number(v, 2, 2), esperado, v)

    def test_pt_br_casas_variaveis(self):
        for v, esperado in ((1, "1,00"), (1.23456, "1,2346"), (1.00005, "1,0001"), (12345.1, "12.345,10"),
                            (0.00001, "0,00")):
            self.assertEqual(num.fmt_number(v, 2, 4), esperado, v)
        for v, esperado in ((50000, "50.000"), (1234.5678, "1.234,568"), (7, "7"), (1000000, "1.000.000")):
            self.assertEqual(num.fmt_number(v), esperado, v)
        self.assertEqual(num.fmt_number(-0.004, 0, 2), "-0")
        self.assertEqual(num.fmt_number(123456789012345.678, 0, 2), "123.456.789.012.345,67")
        self.assertEqual(num.fmt_number(1e30, 0, 0), "1" + ".000" * 10)

    def test_moeda_com_espaco_nao_separavel(self):
        for v, esperado in ((0, "R$%s0,00"), (1234.56, "R$%s1.234,56"), (-1, "-R$%s1,00"), (-0.001, "-R$%s0,00"),
                            (1000000.005, "R$%s1.000.000,01"), (0.5, "R$%s0,50"), (float("nan"), "R$%sNaN")):
            self.assertEqual(num.fmt_brl(v), esperado % NBSP, v)

    def test_percentual(self):
        for v, esperado in ((2, "2%"), (2.5, "2,5%"), (2.005, "2,01%"), (5.125, "5,13%"), (0, "0%"), (100, "100%"),
                            (1234.5, "1.234,5%"), (-2.345, "-2,35%")):
            self.assertEqual(num.fmt_pct(v), esperado, v)
        self.assertEqual(num.fmt_pct(1.23456, 4), "1,2346%")


class DataTests(unittest.TestCase):
    def test_leitura_como_o_new_date_com_fuso_fixo(self):
        for texto, ms in (
                ("2026-10-20T10:00:00-03:00", 1792501200000), ("2026-10-20", 1792454400000),
                ("2026-10-20T10:00:00", 1792501200000), ("2026-10-20 10:00:00", 1792501200000),
                ("2026-10-20T10:00:00Z", 1792490400000), ("2026-10-20T10:00:00+0200", 1792483200000),
                ("2026-10-20T10:00:00.5-03:00", 1792501200500), ("2026-10-20T10:00:00.123456-03:00", 1792501200123),
                ("2026-10-20T10:00-03:00", 1792501200000), ("2026-02-30", 1772409600000),
                ("2026-02-30T00:00:00-03:00", 1772420400000), ("2026-04-31T23:59:59-03:00", 1777690799000),
                ("2026-10-20T24:00:00-03:00", 1792551600000), ("2026-10", 1790812800000), ("2026", 1767225600000),
                ("2026-10T10:00", 1790859600000), ("2026T10:00", 1767272400000), ("2026-10T10:00Z", 1790848800000),
                ("2026-10-20t10:00:00z", 1792490400000), ("2025-12-31T23:30:00-03:00", 1767234600000),
                ("2026-10-20T10:00:00+05:30", 1792470600000), ("2026-10-20T10:00:00-05:30", 1792510200000),
                ("2026-10-20T10:00:00+23:59", 1792404060000), ("0001-01-01", -62135596800000)):
            self.assertEqual(num.parse_date(texto), ms, texto)

    def test_datas_ilegiveis_sao_none(self):
        for ruim in ("2026-02-32T00:00:00-03:00", "2026-13-01T00:00:00-03:00", "2026-00-10T00:00:00-03:00",
                     "2026-04-00T00:00:00-03:00", "2026-10-20T24:00:01-03:00", "2026-10-20T24:01:00-03:00",
                     "2026-10-20T25:00:00-03:00", "2026-10-20T10:60:00-03:00", "2026-10-20T10:00:60-03:00",
                     "2026-10-20T10-03:00", " 2026-10-20T10:00:00-03:00", "2026-10-20T10:00:00-03:00 ", "20261020",
                     "ontem", "", "2026-10-20T10:00:00-3:00", "2026-10-20T10:00:00-03", "2026-10-20T10:00:00,5-03:00",
                     "2026-10-20T10:00:00+24:00", "2026-10-20T10:00:00+03:60", "2026-10-20T24:00:00.001-03:00",
                     "2026-10-20T10:00:00-03:00\n", "0000-01-01", "\u0662026-10-20", None, 20261020):
            self.assertIsNone(num.parse_date(ruim), repr(ruim))

    def test_saida_iso_e_brasileira(self):
        self.assertEqual(num.iso(1792501200123), "2026-10-20T13:00:00.123Z")
        self.assertEqual(num.iso(0), "1970-01-01T00:00:00.000Z")
        self.assertEqual(num.iso(-1), "1969-12-31T23:59:59.999Z")
        self.assertIsNone(num.iso(None))
        for texto, dia, hora in (("2026-10-20T02:00:00Z", "19/10/2026", "23:00:00"),
                                 ("2026-01-01T02:59:59.999Z", "31/12/2025", "23:59:59"),
                                 ("2026-01-01T03:00:00Z", "01/01/2026", "00:00:00")):
            ms = num.parse_date(texto)
            self.assertEqual((num.date_br(ms), num.time_br(ms)), (dia, hora), texto)
        self.assertEqual((num.date_br(None), num.time_br(None)), ("", ""))
        self.assertEqual(num.day_start("2026-08-03"), num.parse_date("2026-08-03T03:00:00Z"))


# ----------------------------------------------------------------------------------------------------------------- db

TABELAS = {"Profile", "UserBinding", "DocumentEvent", "Client", "Establishment", "Upload", "Document", "DocumentItem",
           "Rule", "Finding", "AuditRun", "Notification", "NotificationRead", "SpedFile", "SpedDivergence"}


class BancoTests(Base):
    def tabelas(self):
        return {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def conta(self, tabela):
        return self.db.execute('SELECT COUNT(*) FROM "%s"' % tabela).fetchone()[0]

    def test_arquivo_modo_e_tabelas(self):
        self.assertEqual(self.tabelas(), TABELAS)   # sem Office, RefreshToken, LoginAttempt nem User
        self.assertTrue((self.data / "fiscal.db").is_file())
        self.assertEqual(self.db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], len(fiscal_db.MIGRATIONS))
        self.assertIsInstance(self.db.execute("SELECT 1 AS um").fetchone(), sqlite3.Row)

    def test_indices_do_original(self):
        achados = set()
        for t in TABELAS:
            for ix in self.db.execute('PRAGMA index_list("%s")' % t).fetchall():
                cols = tuple(r["name"] for r in self.db.execute('PRAGMA index_info("%s")' % ix["name"]))
                if ix["origin"] != "pk":
                    achados.add((t, cols, bool(ix["unique"])))
        self.assertEqual(achados, {
            ("UserBinding", ("profileId",), False), ("Establishment", ("clientId",), False),
            ("Upload", ("clientId",), False), ("Document", ("uploadId",), False), ("Finding", ("itemId",), False),
            ("DocumentEvent", ("createdAt",), False), ("DocumentEvent", ("clientId", "key"), False),
            ("Client", ("cnpj",), True), ("Upload", ("createdAt",), False),
            ("Document", ("clientId", "key"), True), ("Document", ("clientId", "issuedAt"), False),
            ("Document", ("clientId", "direction", "verdict"), False), ("Document", ("clientId", "status"), False),
            ("Document", ("key",), False), ("DocumentItem", ("documentId",), False), ("Rule", ("code",), True),
            ("Finding", ("documentId", "severity"), False), ("Finding", ("ruleCode", "severity"), False),
            ("AuditRun", ("clientId", "status"), False), ("Notification", ("createdAt",), False),
            ("SpedFile", ("clientId", "createdAt"), False), ("SpedDivergence", ("spedFileId", "kind"), False)})

    def test_toda_chave_estrangeira_tem_indice(self):
        """Sem índice, cada linha apagada no pai varre a tabela filha inteira (com o store.LOCK preso)."""
        sem = []
        for t in sorted(TABELAS):
            primeiras = {self.db.execute('PRAGMA index_info("%s")' % ix["name"]).fetchone()["name"]
                         for ix in self.db.execute('PRAGMA index_list("%s")' % t).fetchall()}
            sem += [(t, fk["from"]) for fk in self.db.execute('PRAGMA foreign_key_list("%s")' % t).fetchall()
                    if fk["from"] not in primeiras]
        self.assertEqual(sem, [])

    def test_apagado_e_sobrescrito_no_arquivo(self):
        self.assertEqual(self.db.execute("PRAGMA secure_delete").fetchone()[0], 1)

    def test_padroes_das_colunas(self):
        cid = self.novo_cliente()
        c = fiscal_db.one(self.db, "SELECT * FROM Client WHERE id=?", (cid,))
        self.assertEqual((c["regime"], c["tradeName"]), ("LUCRO_REAL", None))
        self.assertLess(abs(c["createdAt"] - fiscal_db.now_ms()), 60_000)
        doc = fiscal_db.one(self.db, "SELECT * FROM Document WHERE id=?", (self.nova_nota(cid, items=[{}]),))
        self.assertEqual((doc["status"], doc["verdict"], doc["cancelled"], doc["total"], doc["natOp"], doc["auditedAt"]),
                         ("pendente", "", 0, 0, "", None))
        item = fiscal_db.one(self.db, "SELECT * FROM DocumentItem")
        self.assertEqual((item["qty"], item["hasIbsCbs"], item["cfop"], item["vIbs"]), (0, 0, "", 0))
        up = fiscal_db.insert(self.db, "Upload", {"fileName": "a.xml", "kind": "XML"})
        u = fiscal_db.one(self.db, "SELECT * FROM Upload WHERE id=?", (up,))
        self.assertEqual((u["status"], u["createdClients"], u["total"], u["skipped"]), ("PROCESSANDO", "[]", 0, 0))
        est = fiscal_db.insert(self.db, "Establishment", {"clientId": cid, "label": "Matriz", "cnpj": "1"})
        self.assertEqual(fiscal_db.one(self.db, "SELECT isMatriz FROM Establishment WHERE id=?", (est,))["isMatriz"], 0)
        run = fiscal_db.insert(self.db, "AuditRun", {"clientId": cid})
        self.assertEqual(fiscal_db.one(self.db, "SELECT status FROM AuditRun WHERE id=?", (run,))["status"], "RODANDO")
        fiscal_db.insert(self.db, "Rule", {"code": "r", "field": "f", "title": "t", "mode": "m", "description": "d",
                                           "what": "w", "why": "y", "how": "h", "legalBasis": "l"})
        r = fiscal_db.one(self.db, "SELECT * FROM Rule")
        self.assertEqual((r["kind"], r["state"], r["severity"], r["definition"], r["action"], r["active"], r["version"]),
                         ("tributaria", "interpretada", "erro", "{}", "conferir", 1, 1))
        n = fiscal_db.insert(self.db, "Notification", {"type": "T", "title": "t", "message": "m"})
        self.assertEqual(fiscal_db.one(self.db, "SELECT severity FROM Notification WHERE id=?", (n,))["severity"], "INFO")
        p = fiscal_db.insert(self.db, "Profile", {"name": "p"})
        self.assertEqual(fiscal_db.one(self.db, "SELECT permissions FROM Profile WHERE id=?", (p,))["permissions"], "[]")
        b = fiscal_db.insert(self.db, "UserBinding", {"login": "x"})
        v = fiscal_db.one(self.db, "SELECT * FROM UserBinding WHERE id=?", (b,))
        self.assertEqual((v["role"], v["active"], v["criado"]), ("ANALISTA", 1, ""))

    def test_unicos(self):
        cid = self.novo_cliente()
        self.nova_nota(cid, key="K")
        fiscal_db.insert(self.db, "UserBinding", {"login": "a", "criado": "c"})
        fiscal_db.insert(self.db, "UserBinding", {"login": "a", "criado": "c"})   # recriado no mesmo minuto
        n = fiscal_db.insert(self.db, "Notification", {"type": "T", "title": "t", "message": "m"})
        fiscal_db.insert(self.db, "NotificationRead", {"notificationId": n, "userId": "u"})
        regra = {"code": "r", "field": "f", "title": "t", "mode": "m", "description": "d", "what": "w", "why": "y",
                 "how": "h", "legalBasis": "l"}
        fiscal_db.insert(self.db, "Rule", regra)
        for tabela, row in (("Client", {"name": "Outro", "cnpj": cnpj("112223330001")}),
                            ("Rule", regra),
                            ("NotificationRead", {"notificationId": n, "userId": "u"})):
            with self.assertRaises(sqlite3.IntegrityError, msg=tabela):
                fiscal_db.insert(self.db, tabela, row)
        with self.assertRaises(sqlite3.IntegrityError):
            self.nova_nota(cid, key="K")
        outro = self.novo_cliente(cnpj=cnpj("998887770001"))
        self.nova_nota(outro, key="K")   # a mesma chave em outro cliente pode

    def test_obrigatorios_chaves_estrangeiras_e_booleanos(self):
        with self.assertRaises(sqlite3.IntegrityError):
            fiscal_db.insert(self.db, "Client", {"cnpj": "1"})
        with self.assertRaises(sqlite3.IntegrityError):
            self.nova_nota("nao-existe")
        with self.assertRaises(sqlite3.IntegrityError):
            fiscal_db.insert(self.db, "Establishment", {"label": "Matriz", "cnpj": "1"})   # sem cliente
        cid = self.novo_cliente()
        with self.assertRaises(sqlite3.IntegrityError):
            self.nova_nota(cid, cancelled=2)
        with self.assertRaises(sqlite3.IntegrityError):
            self.nova_nota(cid, items=[{"qty": float("nan")}])   # NaN viraria NULL: o arquivo falha, como no original
        with self.assertRaises(sqlite3.IntegrityError):
            self.nova_nota(cid, xml=None)

    def semear(self):
        cid = self.novo_cliente()
        fiscal_db.insert(self.db, "Establishment", {"clientId": cid, "label": "Matriz", "cnpj": "1"})
        up = fiscal_db.insert(self.db, "Upload", {"clientId": cid, "fileName": "a.xml", "kind": "XML"})
        doc = self.nova_nota(cid, uploadId=up, items=[{}], findings=[{"itemN": 1}, {}])
        fiscal_db.insert(self.db, "AuditRun", {"clientId": cid})
        sped = fiscal_db.insert(self.db, "SpedFile", {"clientId": cid, "fileName": "s.txt", "cnpj": "1",
                                                      "periodStart": 0, "periodEnd": 1, "entries": 0})
        fiscal_db.insert(self.db, "SpedDivergence", {"spedFileId": sped, "kind": "valor", "key": "k", "number": "1",
                                                     "sped": "a", "xml": "b"})
        fiscal_db.insert(self.db, "DocumentEvent", {"clientId": cid, "key": "k", "number": "1", "type": "recusada"})
        return cid, up, doc

    def test_apagar_cliente_leva_tudo_e_o_historico_fica(self):
        cid, _, _ = self.semear()
        self.db.execute("DELETE FROM Client WHERE id=?", (cid,))
        for t in ("Establishment", "Upload", "Document", "DocumentItem", "Finding", "AuditRun", "SpedFile",
                  "SpedDivergence"):
            self.assertEqual(self.conta(t), 0, t)
        self.assertEqual(self.conta("DocumentEvent"), 1)

    def test_cascatas_parciais(self):
        _, up, doc = self.semear()
        self.db.execute("DELETE FROM Upload WHERE id=?", (up,))
        self.assertIsNone(fiscal_db.one(self.db, "SELECT uploadId FROM Document WHERE id=?", (doc,))["uploadId"])
        self.db.execute("DELETE FROM DocumentItem")
        self.assertEqual(self.conta("Finding"), 1)   # o achado da nota inteira fica
        self.db.execute("DELETE FROM Document")
        self.assertEqual(self.conta("Finding"), 0)
        p = fiscal_db.insert(self.db, "Profile", {"name": "p"})
        b = fiscal_db.insert(self.db, "UserBinding", {"login": "x", "profileId": p})
        self.db.execute("DELETE FROM Profile")
        self.assertIsNone(fiscal_db.one(self.db, "SELECT profileId FROM UserBinding WHERE id=?", (b,))["profileId"])
        n = fiscal_db.insert(self.db, "Notification", {"type": "T", "title": "t", "message": "m"})
        fiscal_db.insert(self.db, "NotificationRead", {"notificationId": n, "userId": "u"})
        self.db.execute("DELETE FROM Notification")
        self.assertEqual(self.conta("NotificationRead"), 0)

    def test_tx_grava_tudo_ou_nada(self):
        with fiscal_db.tx(self.db):
            self.novo_cliente()
        self.assertEqual(self.conta("Client"), 1)
        self.assertFalse(self.db.in_transaction)
        with self.assertRaises(RuntimeError):
            with fiscal_db.tx(self.db):
                self.novo_cliente(cnpj="2")
                raise RuntimeError("meio do caminho")
        self.assertEqual(self.conta("Client"), 1)
        self.assertFalse(self.db.in_transaction)

    def test_tx_aninhada(self):
        with fiscal_db.tx(self.db):
            self.novo_cliente(cnpj="1")
            with self.assertRaises(RuntimeError):
                with fiscal_db.tx(self.db):
                    self.novo_cliente(cnpj="2")
                    raise RuntimeError("só a de dentro")
            with fiscal_db.tx(self.db):
                self.novo_cliente(cnpj="3")
        self.assertEqual({r["cnpj"] for r in fiscal_db.rows(self.db, "SELECT cnpj FROM Client")}, {"1", "3"})

    def test_threads_gravam_sem_perder_nada(self):
        self.db.execute("SELECT 1")
        erros = []

        def gravar(t):
            try:
                db = fiscal_db.open_db()
                try:
                    for i in range(15):
                        with fiscal_db.tx(db):
                            # lê e grava na mesma transação: sem o BEGIN IMMEDIATE, daria "database is locked"
                            db.execute("SELECT COUNT(*) FROM Client").fetchone()
                            fiscal_db.insert(db, "Client", {"name": "n", "cnpj": "%d-%d" % (t, i)})
                finally:
                    db.close()
            except Exception as exc:   # pragma: no cover - só aparece se a trava falhar
                erros.append(exc)

        ts = [threading.Thread(target=gravar, args=(t,)) for t in range(6)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        self.assertEqual(erros, [])
        self.assertEqual(self.conta("Client"), 90)

    def test_id_comeca_pelo_instante_em_base_36(self):
        # a ordem tem de valer também entre execuções do programa: o começo do id é o relógio (ms * 1000)
        with mock.patch.object(fiscal_db, "_ultimo", [0]),                 mock.patch.object(fiscal_db.time, "time", lambda: 1792501200.0):
            self.assertEqual(fiscal_db.new_id()[:13], "c00hndzolgxs0")

    def test_ids_unicos_e_em_ordem_de_criacao(self):
        ids = [fiscal_db.new_id() for _ in range(3000)]
        self.assertEqual(len(set(ids)), 3000)
        self.assertEqual(ids, sorted(ids))
        self.assertTrue(all(re.fullmatch(r"c[0-9a-z]{24}", i) for i in ids))
        with mock.patch.object(fiscal_db.time, "time", lambda: 1000.0):   # relógio atrasado: a ordem se mantém
            depois = fiscal_db.new_id()
        self.assertGreater(depois, ids[-1])

    def test_insert_e_update(self):
        cid = fiscal_db.insert(self.db, "Client", {"id": "fixo", "name": "n", "cnpj": "1"})
        self.assertEqual(cid, "fixo")
        self.assertEqual(fiscal_db.update(self.db, "Client", cid, {"name": "novo", "tradeName": None}), 1)
        self.assertEqual(fiscal_db.one(self.db, "SELECT name FROM Client")["name"], "novo")
        self.assertEqual(fiscal_db.update(self.db, "Client", "outro", {"name": "x"}), 0)
        self.assertEqual(fiscal_db.update(self.db, "Client", cid, {}), 0)
        self.assertIsNone(fiscal_db.one(self.db, "SELECT * FROM Client WHERE id='outro'"))
        self.assertEqual(fiscal_db.rows(self.db, "SELECT id FROM Client"), [{"id": "fixo"}])
        n = fiscal_db.insert(self.db, "Notification", {"type": "T", "title": "t", "message": "m"})
        self.assertIsNone(fiscal_db.insert(self.db, "NotificationRead", {"notificationId": n, "userId": "u"}))

    def test_nome_de_coluna_nunca_vira_sql(self):
        for ruim in ('name") VALUES (1) --', "a b", "", "name;"):
            with self.assertRaises(ValueError):
                fiscal_db.insert(self.db, "Client", {ruim: "x"})
            with self.assertRaises(ValueError):
                fiscal_db.update(self.db, "Client", "i", {ruim: "x"})
        with self.assertRaises(ValueError):
            fiscal_db.insert(self.db, 'Client" --', {"name": "x"})
        with self.assertRaises(ValueError):
            fiscal_db.update(self.db, 'Client" --', "i", {"name": "x"})


class SubidaTests(Base):
    def falso(self, nome, funcao, chamadas, erro=None):
        mod = types.ModuleType(nome)

        def f(db):
            db.execute("SELECT COUNT(*) FROM Client").fetchone()
            fiscal_db.open_db().close()   # o gancho pode abrir outra conexão sem rodar de novo
            chamadas.append(nome)
            if erro:
                raise erro.pop()
        setattr(mod, funcao, f)
        sys.modules[nome] = mod
        self.addCleanup(sys.modules.pop, nome, None)

    def test_ganchos_uma_vez_por_banco(self):
        chamadas = []
        self.falso("fiscal_falso_a", "recover", chamadas)
        self.falso("fiscal_falso_b", "sync", chamadas)
        with mock.patch.object(fiscal_db, "HOOKS", (("fiscal_falso_a", "recover"), ("fiscal_nao_existe", "x"),
                                                    ("fiscal_falso_b", "sync"))):
            fiscal_db.open_db().close()
            fiscal_db.open_db().close()
            self.assertEqual(chamadas, ["fiscal_falso_a", "fiscal_falso_b"])
            os.environ["NEST_DATA"] = tempfile.mkdtemp(dir=self.data)   # outro banco: roda de novo
            fiscal_db.open_db().close()
            self.assertEqual(len(chamadas), 4)
            os.environ["NEST_DATA"] = str(self.data)   # o primeiro continua preparado
            fiscal_db.open_db().close()
            self.assertEqual(len(chamadas), 4)

    def test_banco_trocado_no_mesmo_lugar_e_preparado_de_novo(self):
        chamadas = []
        self.falso("fiscal_falso_a", "recover", chamadas)
        with mock.patch.object(fiscal_db, "HOOKS", (("fiscal_falso_a", "recover"),)):
            fiscal_db.open_db().close()
            outro = self.data / "outro.db"
            sqlite3.connect(outro).close()
            os.replace(self.data / "fiscal.db", self.data / "antigo.db")   # restauração de backup: nada o prende
            os.replace(outro, self.data / "fiscal.db")
            db = fiscal_db.open_db()
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(fiscal_db.MIGRATIONS))
            finally:
                db.close()
        self.assertEqual(len(chamadas), 2)

    def test_gancho_que_falha_e_repetido(self):
        chamadas = []
        self.falso("fiscal_falso_a", "recover", chamadas, erro=[RuntimeError("disco")])
        with mock.patch.object(fiscal_db, "HOOKS", (("fiscal_falso_a", "recover"),)):
            with self.assertRaises(RuntimeError):
                fiscal_db.open_db()
            fiscal_db.open_db().close()
            fiscal_db.open_db().close()
        self.assertEqual(len(chamadas), 2)

    def test_erro_de_import_dentro_do_modulo_nao_e_engolido(self):
        pasta = Path(tempfile.mkdtemp(dir=self.data))
        (pasta / "fiscal_falso_quebrado.py").write_text("import modulo_que_nao_existe_aqui\n", encoding="utf-8")
        sys.path.insert(0, str(pasta))
        self.addCleanup(sys.path.remove, str(pasta))
        importlib.invalidate_caches()
        with mock.patch.object(fiscal_db, "HOOKS", (("fiscal_falso_quebrado", "sync"),)):
            with self.assertRaises(ModuleNotFoundError):
                fiscal_db.open_db()

    def test_nada_fica_aberto_depois_do_pedido(self):
        self.chamar("GET", "me")
        self.assertEqual(sorted(p.name for p in self.data.glob("fiscal.db*")), ["fiscal.db"])
        os.replace(self.data / "fiscal.db", self.data / "movido.db")   # no Windows falharia com o arquivo preso

    def test_ganchos_declarados(self):
        self.assertEqual(GANCHOS_REAIS, (("fiscal_jobs", "recover"), ("fiscal_rules", "sync")))

    def test_versao_mais_nova_e_recusada_sem_mexer(self):
        fiscal_db.open_db().close()
        fiscal_db.forget()
        db = sqlite3.connect(self.data / "fiscal.db")
        db.execute("PRAGMA user_version=99")
        db.close()
        with self.assertRaises(fiscal_db.ApiError) as pego:
            fiscal_db.open_db()
        self.assertEqual((pego.exception.status, str(pego.exception)),
                         (500, "O banco do módulo Fiscal é de uma versão mais nova do Piu Core. Atualize o programa."))

    def test_arquivo_que_nao_e_banco(self):
        (self.data / "fiscal.db").write_bytes(b"isto nao e um banco " * 200)
        with self.assertLogs("nest.server", "ERROR"), self.assertRaises(fiscal_db.ApiError) as pego:
            fiscal_db.open_db()
        self.assertEqual((pego.exception.status, str(pego.exception)),
                         (500, "Não foi possível ler ou copiar o banco fiscal.db. Nada foi alterado."))
        self.assertTrue((self.data / "fiscal.db").read_bytes().startswith(b"isto nao e um banco"))
        os.remove(self.data / "fiscal.db")   # a conexão foi fechada
        fiscal_db.open_db().close()

    def test_migracao_nova_copia_antes_e_aplica(self):
        db = fiscal_db.open_db()
        fiscal_db.insert(db, "Client", {"name": "n", "cnpj": "1"})
        db.close()
        fiscal_db.forget()
        fiscal_db.open_db().close()
        self.assertEqual(list(self.data.glob("fiscal*.bak")), [])   # banco novo, ou já na versão, não gera cópia
        v = len(fiscal_db.MIGRATIONS)
        with mock.patch.object(fiscal_db, "MIGRATIONS", (*fiscal_db.MIGRATIONS, "CREATE TABLE Nova (id TEXT);")):
            fiscal_db.forget()
            db = fiscal_db.open_db()
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], v + 1)
                db.execute("SELECT * FROM Nova")
            finally:
                db.close()
        copia = sqlite3.connect(self.data / ("fiscal.v%d.bak" % v))
        try:
            self.assertEqual(copia.execute("SELECT COUNT(*) FROM Client").fetchone()[0], 1)
            self.assertEqual(copia.execute("PRAGMA user_version").fetchone()[0], v)
        finally:
            copia.close()

    def test_migracao_que_falha_nao_deixa_meio_banco(self):
        fiscal_db.open_db().close()
        v = len(fiscal_db.MIGRATIONS)
        ruim = "CREATE TABLE Meia (id TEXT); CREATE TABLE Client (id TEXT);"
        with mock.patch.object(fiscal_db, "MIGRATIONS", (*fiscal_db.MIGRATIONS, ruim)):
            fiscal_db.forget()
            with self.assertLogs("nest.server", "ERROR"), self.assertRaises(fiscal_db.ApiError):
                fiscal_db.open_db()
        db = sqlite3.connect(self.data / "fiscal.db")
        try:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], v)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='Meia'").fetchone())
        finally:
            db.close()
        os.replace(self.data / "fiscal.db", self.data / "movido.db")   # nada ficou aberto

    def test_rev(self):
        self.assertEqual(fiscal_db.read_rev(), 0)
        fiscal_db.bump_rev()
        fiscal_db.bump_rev()
        self.assertEqual(fiscal_db.read_rev(), 2)
        self.assertEqual(json.loads((self.data / "fiscal_rev.json").read_text(encoding="utf-8")), {"rev": 2})
        for ruim in ("{", "[1]", '{"rev": "x"}', '{"rev": true}'):
            (self.data / "fiscal_rev.json").write_text(ruim, encoding="utf-8")
            (self.data / "fiscal_rev.json.bak").unlink(missing_ok=True)
            self.assertEqual(fiscal_db.read_rev(), 0, ruim)
        with mock.patch.object(fiscal_db.store, "atomic_write", side_effect=OSError("cheio")), \
                self.assertLogs("nest.server", "ERROR"):
            fiscal_db.bump_rev()   # não derruba a operação que já deu certo


class FiltrosTests(Base):
    def invalido(self, f, *a):
        with self.assertRaises(fiscal_db.ApiError) as pego:
            f(*a)
        self.assertEqual(pego.exception.status, 400)
        return str(pego.exception)

    def test_escopo(self):
        q = {"clientId": "c", "from": "2026-01-01", "to": "", "direction": "all", "sobra": "x"}
        self.assertEqual(fiscal_db.scope_query(q), {"clientId": "c", "from": "2026-01-01", "to": "", "direction": "all"})
        self.assertEqual(fiscal_db.scope_query({}), {})
        for direcao in ("entrada", "saida", "all"):
            self.assertEqual(fiscal_db.scope_query({"direction": direcao}), {"direction": direcao})
        self.assertEqual(fiscal_db.scope_query({"clientId": "x" * 100}), {"clientId": "x" * 100})
        for ruim in ({"clientId": "x" * 101}, {"clientId": ["a", "b"]}, {"clientId": None}, {"from": "ontem"},
                     {"to": "1' OR 1=1"}, {"from": "2026-1-1"}, {"from": "2026-01-01\n"}, {"from": 5},
                     {"direction": "lateral"}, {"direction": ""}):
            self.assertEqual(self.invalido(fiscal_db.scope_query, ruim), "Dados inválidos.", ruim)

    def test_erros_prontos(self):
        for erro, esperado in ((fiscal_db.invalid(), (400, "Dados inválidos.")),
                               (fiscal_db.not_found(), (404, "Registro não encontrado."))):
            self.assertEqual((erro.status, str(erro)), esperado)

    def test_periodo(self):
        self.assertEqual(fiscal_db.period({}), (None, None))
        self.assertEqual(fiscal_db.period({"from": "", "to": None}), (None, None))
        de, ate = fiscal_db.period({"from": "2026-10-20", "to": "2026-10-20"})
        self.assertEqual((num.iso(de), num.iso(ate)), ("2026-10-20T03:00:00.000Z", "2026-10-21T02:59:59.000Z"))
        self.assertEqual(num.iso(fiscal_db.period({"from": "2026-02-30"})[0]), "2026-03-02T03:00:00.000Z")
        for ruim in ({"from": "2026-13-99x"}, {"to": "2026-13-01"}, {"from": "ontem"}, {"from": 20261020},
                     {"to": "2026-02-32"}):
            self.assertEqual(self.invalido(fiscal_db.period, ruim), "Data inválida. Use AAAA-MM-DD.", ruim)

    def test_condicoes_sql(self):
        self.assertEqual(fiscal_db.scope_sql({}), ([], []))
        self.assertEqual(fiscal_db.scope_sql({"direction": "all"}), ([], []))
        de, ate = fiscal_db.period({"from": "2026-10-01", "to": "2026-10-31"})
        sql, args = fiscal_db.scope_sql({"from": "2026-10-01", "to": "2026-10-31", "direction": "saida"}, "d.")
        self.assertEqual(sql, ["d.issuedAt >= ?", "d.issuedAt <= ?", "d.direction = ?"])
        self.assertEqual(args, [de, ate, "saida"])
        self.assertEqual(fiscal_db.scope_sql({"direction": "entrada"}), (["direction = ?"], ["entrada"]))
        with self.assertRaises(ValueError):
            fiscal_db.scope_sql({}, "d; DROP")

    def test_inteiro_e_opcao_da_consulta(self):
        self.assertEqual(fiscal_db.int_query({}, "page", 0, 0, 100), 0)
        self.assertEqual(fiscal_db.int_query({"page": "7"}, "page", 0, 0, 100), 7)
        self.assertEqual(fiscal_db.int_query({"page": ""}, "page", 5, 0, 100), 0)   # Number("") = 0, como no zod
        self.assertEqual(fiscal_db.int_query({"page": " 100 "}, "page", 0, 0, 100), 100)
        self.assertIsInstance(fiscal_db.int_query({"page": "1e1"}, "page", 0, 0, 100), int)
        for ruim in ("-1", "101", "1.5", "abc", "Infinity", None, ["1"]):
            self.invalido(fiscal_db.int_query, {"page": ruim}, "page", 0, 0, 100)
        self.invalido(fiscal_db.int_query, {"size": ""}, "size", 12, 1, 100)
        self.assertEqual(fiscal_db.enum_query({}, "f", ("a", "b")), None)
        self.assertEqual(fiscal_db.enum_query({}, "f", ("a", "b"), "a"), "a")
        self.assertEqual(fiscal_db.enum_query({"f": "b"}, "f", ("a", "b"), "a"), "b")
        for ruim in ("c", "", None, ["a"]):
            self.invalido(fiscal_db.enum_query, {"f": ruim}, "f", ("a", "b"), "a")

    def test_apresentacao_compartilhada(self):
        self.assertEqual(fiscal_db.SEV_ORDER, {"erro": 0, "atencao": 1, "a_verificar": 2, "ok": 3})
        d = {"direction": "entrada", "emitterName": "E", "emitterCnpj": "1", "recipientName": "D", "recipientCnpj": "2"}
        self.assertEqual(fiscal_db.counterpart(d), {"name": "E", "cnpj": "1"})
        self.assertEqual(fiscal_db.counterpart({**d, "direction": "saida"}), {"name": "D", "cnpj": "2"})
        for args, esperado in ((("entrada", "cancelar_reemitir", "erro"), "Pedir correção ao fornecedor"),
                               (("saida", "cancelar_reemitir", "erro"), "Cancelar e reemitir"),
                               (("saida", "conferir", "erro"), "Conferir"),
                               (("entrada", "cancelar_reemitir", "atencao"), "Conferir")):
            self.assertEqual(fiscal_db.action_label(*args), esperado, args)
        n = {"serviceCode": "010101", "description": "d", "issRate": 2, "issValue": 3, "issRetention": "2",
             "competence": "2026-10-01"}
        self.assertEqual(fiscal_db.service_summary(json.dumps(n)),
                         {"code": "010101", "description": "d", "issRate": 2, "issValue": 3, "retained": True,
                          "competence": "2026-10-01"})
        self.assertTrue(fiscal_db.service_summary(json.dumps({**n, "issRetention": "3"}))["retained"])
        self.assertFalse(fiscal_db.service_summary(json.dumps({**n, "issRetention": "1"}))["retained"])
        for ruim in (None, "", "{", "[1]", "3", "null", "{}"):
            self.assertIsNone(fiscal_db.service_summary(ruim), repr(ruim))
        self.assertEqual(fiscal_db.safe_json('{"a":1}', None), {"a": 1})
        for ruim in (None, "", "isto nao e json{", 5, {"a": 1}):
            self.assertEqual(fiscal_db.safe_json(ruim, "padrao"), "padrao")


# --------------------------------------------------------------------------------------------------------------- perm

class PermissaoTests(Base):
    def eu(self, ctx):
        return fiscal_perm.load_me(self.db, ctx)

    def negado(self, ctx):
        with self.assertRaises(fiscal_db.ApiError) as pego:
            self.eu(ctx)
        self.assertEqual((pego.exception.status, str(pego.exception)), (403, SEM_ACESSO))

    def test_chaves_do_original(self):
        self.assertEqual(list(fiscal_perm.ALL_PERMISSIONS), TODAS)
        self.assertEqual(list(fiscal_perm.SCREENS) + list(fiscal_perm.ACTIONS), TODAS)

    def test_computador_principal(self):
        me, vinculado = self.eu(self.ctx_maquina())
        self.assertTrue(vinculado)
        self.assertEqual(me, {"id": "maquina", "name": "Computador principal", "email": "", "role": "OWNER",
                              "officeId": "cutflow", "officeName": "Piu Core", "permissions": TODAS,
                              "mustChangePassword": False})

    def test_administrador_do_cutflow_tem_tudo_e_nao_rebaixa(self):
        self.usuario("chefe", admin=True, nome="A Chefe")
        uid = self.vincular("chefe", role="ANALISTA", permissions=["inicio"])   # vínculo antigo não tira nada
        me, vinculado = self.eu(self.ctx_de("chefe"))
        self.assertTrue(vinculado)
        self.assertEqual((me["id"], me["name"], me["email"], me["role"], me["permissions"]),
                         (uid, "A Chefe", "chefe", "OWNER", TODAS))

    def test_papel_admin_e_owner_do_fiscal(self):
        for papel in ("ADMIN", "OWNER"):
            login = papel.lower() + "x"
            self.usuario(login)
            self.vincular(login, role=papel)
            me, vinculado = self.eu(self.ctx_de(login))
            self.assertEqual((vinculado, me["role"], me["permissions"]), (True, papel, TODAS))

    def test_analista_tem_o_que_o_perfil_diz(self):
        ctx = self.analista(["inicio", "notas", 7, None])
        me, vinculado = self.eu(ctx)
        self.assertEqual((vinculado, me["role"], me["permissions"]), (True, "ANALISTA", ["inicio", "notas"]))
        self.db.execute("UPDATE Profile SET permissions=?", (json.dumps(["ia"]),))
        self.assertEqual(self.eu(ctx)[0]["permissions"], ["ia"])   # vale na hora

    def test_perfil_corrompido_entra_sem_permissao(self):
        ctx = self.analista(["inicio"])
        for ruim in ("isto nao e json{", '{"inicio": true}', '"inicio"'):
            self.db.execute("UPDATE Profile SET permissions=?", (ruim,))
            me, vinculado = self.eu(ctx)
            self.assertEqual((vinculado, me["permissions"]), (True, []), ruim)

    def test_sem_vinculo_nao_tem_nada(self):
        self.usuario("novo", nome="Pessoa Nova")
        ctx = self.ctx_de("novo")
        me, vinculado = self.eu(ctx)
        self.assertFalse(vinculado)
        self.assertEqual((me["name"], me["email"], me["role"], me["permissions"]), ("Pessoa Nova", "novo", "ANALISTA", []))
        self.vincular("novo")   # analista sem perfil
        self.assertFalse(self.eu(ctx)[1])
        self.vincular("novo", permissions=["inicio"], active=False)
        me, vinculado = self.eu(ctx)
        self.assertEqual((vinculado, me["permissions"]), (False, []))
        self.vincular("novo", role="ADMIN", active=False)
        self.assertEqual(self.eu(ctx)[0]["permissions"], [])

    def test_login_recriado_nao_herda(self):
        self.usuario("bia")
        antigo = self.vincular("bia", role="ADMIN")
        usuarios.excluir("bia")
        with mock.patch.object(usuarios.time, "strftime", lambda fmt: "2031-01-02 03:04"):
            self.usuario("bia")
        me, vinculado = self.eu(self.ctx_de("bia"))
        self.assertNotEqual(me["id"], antigo)
        self.assertEqual((vinculado, me["permissions"], me["role"]), (False, [], "ANALISTA"))

    def test_login_recriado_no_mesmo_minuto_nao_herda_e_pode_ser_vinculado(self):
        with mock.patch.object(usuarios.time, "strftime", lambda fmt: "2031-01-02 03:04"):
            self.usuario("bia")
            antigo = self.vincular("bia", role="ADMIN")
            usuarios.excluir("bia")
            self.usuario("bia")
        me, vinculado = self.eu(self.ctx_de("bia"))
        self.assertNotEqual(me["id"], antigo)
        self.assertEqual((vinculado, me["permissions"], me["role"]), (False, [], "ANALISTA"))
        [bia] = fiscal_perm.cutflow_users(self.db)
        self.assertEqual((bia["id"], bia["binding"]), (me["id"], None))
        self.assertEqual(self.chamar("PATCH", "admin/users/" + me["id"], b={"role": "ADMIN"})["role"], "ADMIN")
        self.assertEqual(self.eu(self.ctx_de("bia"))[0]["role"], "ADMIN")

    def test_vinculo_continua_depois_de_trocar_a_senha_e_entrar(self):
        for sem_id in (False, True):   # cadastro novo e cadastro antigo, sem o id aleatório
            login = "velho" if sem_id else "novo"
            self.usuario(login)
            if sem_id:
                lista = [dict(u) for u in usuarios._ler()]
                for u in lista:
                    if u["login"] == login:
                        del u["id"]
                usuarios._gravar(lista)
            uid = self.vincular(login, role="ADMIN")
            if sem_id:
                self.assertEqual(uid, fiscal_perm.user_id(login, usuarios.obter(login)["criado"]))
            usuarios.editar(login, {"senha": "outra-senha-9", "nome": "Outro Nome"}, usuarios.modulos_conhecidos())
            self.assertTrue(usuarios.entrar(login, "outra-senha-9"))
            me, vinculado = self.eu(self.ctx_de(login))
            self.assertEqual((me["id"], vinculado, me["role"]), (uid, True, "ADMIN"), login)
            self.assertEqual(fiscal_perm.user_name(uid), "Outro Nome")
            self.assertEqual([u["id"] for u in fiscal_perm.cutflow_users(self.db) if u["login"] == login], [uid])

    def test_marca_do_usuario(self):
        base = {"login": "ana", "criado": "2026-01-01 10:00"}
        antigo = fiscal_perm.user_id("ana", "2026-01-01 10:00")
        self.assertEqual(fiscal_perm.id_of(base), antigo)
        for ruim in (None, "", 5, ["x"]):   # id ilegível no arquivo: vale a data, no cadastro e na lista
            self.assertEqual(fiscal_perm.id_of({**base, "id": ruim}), antigo, ruim)
        self.assertEqual(fiscal_perm.id_of({**base, "id": "abc"}), fiscal_perm.user_id("ana", "abc"))
        self.assertEqual(fiscal_perm.id_of({"login": "ana"}), fiscal_perm.user_id("ana", None))

    def test_sessao_de_usuario_que_sumiu_ou_desativado(self):
        self.usuario("caio", admin=True)
        ctx = self.ctx_de("caio")
        usuarios.editar("caio", {"ativo": False}, usuarios.modulos_conhecidos())
        self.assertEqual(self.eu(ctx)[0]["permissions"], [])
        usuarios.excluir("caio")
        me, vinculado = self.eu(ctx)
        self.assertEqual((vinculado, me["permissions"], me["id"]), (False, [], ""))
        self.assertEqual((me["name"], me["email"], me["role"]), ("caio", "caio", "ANALISTA"))
        self.assertEqual(self.eu({**ctx, "nome": "Caio Souza"})[0]["name"], "Caio Souza")
        self.assertEqual(self.eu({**ctx, "nome": None})[0]["name"], "caio")
        me = self.eu({"papel": "completo", "usuario": 5})[0]
        self.assertEqual((me["name"], me["email"]), ("", ""))
        # um ctx sem "usuario" (servidor antigo) nunca ganha acesso, nem dizendo que é administrador
        for ctx in ({"papel": "completo"}, {"papel": "completo", "admin": True}, {"papel": "completo", "usuario": 5}):
            me, vinculado = self.eu(ctx)
            self.assertEqual((vinculado, me["permissions"]), (False, []), ctx)

    def test_cadastro_sem_o_campo_ativo_vale_como_ativo(self):
        self.usuario("edu", admin=True)
        arquivo = self.data / "usuarios.json"
        doc = json.loads(arquivo.read_text(encoding="utf-8"))
        del doc["usuarios"][0]["ativo"]
        arquivo.write_text(json.dumps(doc), encoding="utf-8")
        usuarios._CACHE.clear()
        self.assertEqual(self.eu(self.ctx_de("edu"))[0]["permissions"], TODAS)

    def test_admin_so_vale_o_booleano_do_servidor(self):
        self.usuario("davi")
        for falso in ("sim", 1, None):
            self.assertEqual(self.eu({"papel": "completo", "usuario": "davi", "admin": falso})[0]["permissions"], [])

    def test_operador_e_papel_desconhecido_sao_recusados(self):
        self.usuario("tablet", chao=True)
        self.negado(self.ctx_de("tablet"))
        self.negado({"papel": "operador", "usuario": "tablet", "admin": True})
        for papel in (None, "", "root", "Maquina"):
            self.negado({"papel": papel, "admin": True})
        self.negado({})

    def test_require(self):
        me = {"permissions": ["gestao", "auditoria"], "role": "ANALISTA"}
        fiscal_perm.require(me, ())
        fiscal_perm.require(me, ("auditoria",))
        for perms, admin, msg in ((("auditoria", "auditoria.rodar"), False, SEM_ACESSO), (("notas",), True, SEM_ACESSO),
                                  (("gestao",), True, SO_ADMIN)):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                fiscal_perm.require(me, perms, admin)
            self.assertEqual((pego.exception.status, str(pego.exception)), (403, msg))
        for papel in ("ADMIN", "OWNER"):
            fiscal_perm.require({**me, "role": papel}, ("gestao",), True)

    def test_cliente_do_pedido(self):
        cid = self.novo_cliente(name="Alfa")
        self.assertEqual(fiscal_perm.own_client(self.db, cid)["name"], "Alfa")
        for valor, status, msg in (
                (["a", "b"], 400, "Cliente inválido."), (5, 400, "Cliente inválido."), ({}, 400, "Cliente inválido."),
                ("x" * 101, 400, "Cliente inválido."), (None, 400, "Escolha um cliente."),
                ("", 400, "Escolha um cliente."), ("nao-existe", 404, "Cliente não encontrado."),
                ("x" * 100, 404, "Cliente não encontrado.")):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                fiscal_perm.own_client(self.db, valor)
            self.assertEqual((pego.exception.status, str(pego.exception)), (status, msg), valor)

    def test_usuarios_do_cutflow_e_nomes(self):
        self.usuario("ana", nome="Ana Lima")
        self.usuario("bruno", admin=True)
        uid = self.vincular("ana", permissions=["inicio"])
        self.db.execute("INSERT INTO UserBinding (id, login, criado, role) VALUES ('velho','sumiu','x','ADMIN')")
        antes = (self.data / "usuarios.json").read_bytes()
        lista = fiscal_perm.cutflow_users(self.db)
        self.assertEqual([u["login"] for u in lista], ["ana", "bruno"])   # vínculo órfão não aparece
        ana, bruno = lista
        self.assertEqual((ana["id"], ana["nome"], ana["admin"], ana["chao"], ana["ativo"]),
                         (uid, "Ana Lima", False, False, True))
        self.assertEqual(ana["binding"]["role"], "ANALISTA")
        self.assertEqual((bruno["admin"], bruno["binding"]), (True, None))
        self.assertTrue(ana["criado"])
        self.assertNotIn("hash", ana)
        self.assertEqual((self.data / "usuarios.json").read_bytes(), antes)   # só leitura
        self.assertEqual(fiscal_perm.user_name(uid), "Ana Lima")
        self.assertEqual(fiscal_perm.user_name("maquina"), "Computador principal")
        self.assertEqual((fiscal_perm.user_name("velho"), fiscal_perm.user_name(None)), ("", ""))

    def test_id_do_usuario_estavel(self):
        a = fiscal_perm.user_id("ana", "2026-01-01 10:00")
        self.assertEqual(a, fiscal_perm.user_id("ana", "2026-01-01 10:00"))
        self.assertRegex(a, r"^u[0-9a-f]{24}$")
        self.assertEqual(len({a, fiscal_perm.user_id("ana", "2026-01-01 10:01"), fiscal_perm.user_id("anb", "2026-01-01 10:00"),
                              fiscal_perm.user_id("ana", None)}), 4)
        self.assertEqual(fiscal_perm.user_id("ana", None), fiscal_perm.user_id("ana", ""))
        # os ids ficam gravados no banco: a fórmula não pode mudar
        self.assertEqual(a, "u98f90ed5a213084b1748e12e")
        self.assertEqual(fiscal_perm.user_id("ana", None), "u748f13e00c0081f81d348eac")


# ---------------------------------------------------------------------------------------------------------------- api

def _r(method, path, perms, handler, admin=False, rate=None):
    return (method, path, tuple(perms), handler, admin, rate)


# cada rota do original (apps/api/src/routes), menos auth/* (login, refresh, logout, logout-all, change-password)
ROTAS = [
    _r("GET", "health", [], "api:health"),
    _r("GET", "me", [], "api:me"),
    _r("GET", "notifications", [], "fiscal_avisos:list_notifications"),
    _r("POST", "notifications/read", [], "fiscal_avisos:mark_read"),
    _r("POST", "ia/ask", ["ia"], "fiscal_diag:ask", rate=(30, 60)),
    _r("GET", "credits", ["creditos"], "fiscal_painel:credits"),
    _r("GET", "clients", [], "fiscal_clientes:list_clients"),
    _r("GET", "dashboard", ["inicio"], "fiscal_painel:dashboard"),
    _r("GET", "notes", ["notas"], "fiscal_notas:list_notes"),
    _r("GET", "nfse/summary", ["nfse"], "fiscal_painel:nfse_summary"),
    _r("GET", "notes/:id", ["notas"], "fiscal_notas:get_note"),
    _r("GET", "notes/:id/pdf.html", ["notas"], "fiscal_pdf:note_html"),
    _r("DELETE", "notes/:id", ["dados.apagar"], "fiscal_wipe:delete_note"),
    _r("GET", "audit/rules", ["auditoria"], "fiscal_audit:rule_groups"),
    _r("GET", "audit/suppliers", ["auditoria"], "fiscal_audit:supplier_groups"),
    _r("POST", "audit/run", ["auditoria", "auditoria.rodar"], "fiscal_audit:run_audit"),
    _r("GET", "audit/runs/:id", ["auditoria"], "fiscal_audit:get_run"),
    _r("GET", "audit/export", ["auditoria"], "fiscal_export:export_report"),
    _r("POST", "uploads", ["importar"], "fiscal_ingest:create_uploads", rate=(30, 60)),
    _r("GET", "uploads", ["importar"], "fiscal_ingest:list_uploads"),
    _r("GET", "uploads/:id", ["importar"], "fiscal_ingest:get_upload"),
    _r("GET", "sped", ["auditoria"], "fiscal_sped:list_sped"),
    _r("GET", "sped/:id", ["auditoria"], "fiscal_sped:get_sped"),
    _r("GET", "cnpj/:cnpj", ["clientes.gerenciar"], "fiscal_cnpj:lookup_route", rate=(20, 60)),
    _r("POST", "clients", ["clientes.gerenciar"], "fiscal_clientes:create_client"),
    _r("PATCH", "clients/:id", ["clientes.gerenciar"], "fiscal_clientes:update_client"),
    _r("DELETE", "clients/:id", ["dados.apagar"], "fiscal_clientes:delete_client"),
    _r("DELETE", "clients/:id/documents", ["dados.apagar"], "fiscal_wipe:wipe_client"),
    _r("DELETE", "data/documents", ["dados.apagar"], "fiscal_wipe:wipe_all"),
    _r("GET", "admin/summary", ["dados.apagar"], "fiscal_wipe:summary"),
    _r("GET", "admin/users", ["gestao"], "fiscal_team:list_users"),
    _r("POST", "admin/users", ["gestao"], "fiscal_team:create_user", admin=True),
    _r("PATCH", "admin/users/:id", ["gestao"], "fiscal_team:update_user", admin=True),
    _r("GET", "admin/profiles", ["gestao"], "fiscal_team:list_profiles"),
    _r("POST", "admin/profiles", ["gestao"], "fiscal_team:create_profile", admin=True),
    _r("PUT", "admin/profiles/:id", ["gestao"], "fiscal_team:update_profile", admin=True),
    _r("DELETE", "admin/profiles/:id", ["gestao"], "fiscal_team:delete_profile", admin=True),
]


def concreto(path):
    return path.replace(":id", "abc123").replace(":cnpj", "11222333000181")


class ApiBase(Base):
    """Troca a resolução das funções por um eco: aqui se testa a api.py, não os módulos de cada área."""

    def setUp(self):
        super().setUp()
        self.pedidos = []

        def resolve(spec):
            def eco(req):
                self.pedidos.append((spec, req))
                return {"spec": spec, "params": req.params}
            return eco

        p = mock.patch.object(api, "_resolve", resolve)
        p.start()
        self.addCleanup(p.stop)

    def status(self, method, path, ctx, b=None, q=None):
        try:
            api.handle("POST", path, {"m": method, "q": q or {}, "b": b}, ctx)
        except fiscal_db.ApiError as exc:
            return exc.status, str(exc)
        return 200, ""


class TabelaDeRotasTests(unittest.TestCase):
    def test_cada_rota_do_original_com_permissao_e_limite(self):
        tem = sorted((r.method, r.path, tuple(r.perms), r.handler, r.admin, r.rate) for r in api.ROUTES)
        self.assertEqual(tem, sorted(ROTAS))
        self.assertEqual(api.GLOBAL_RATE, (600, 60))

    def test_quem_grava_muda_a_rev_e_so_o_envio_aceita_corpo_grande(self):
        for r in api.ROUTES:
            self.assertEqual(r.writes, r.method != "GET" and r.handler != "fiscal_diag:ask", r.path)
            self.assertEqual(r.upload, (r.method, r.path) == ("POST", "uploads"), r.path)
            self.assertEqual(r.open, r.handler == "api:me", r.path)
            self.assertEqual(r.network, r.handler == "fiscal_cnpj:lookup_route", r.path)

    def test_contrato_do_modulo(self):
        self.assertEqual(api.PAGE, ("fiscal-fontes.css", "fiscal.js"))
        self.assertEqual(api.REV_FILE, "fiscal_rev.json")
        self.assertIs(api.ApiError, fiscal_db.ApiError)
        for f in api.STATIC:
            self.assertTrue(server.LOCAL_FILE_RE.match(f), f)
            self.assertTrue((HERE / f).is_file(), f)

    def test_static_so_o_que_a_tela_pode_baixar(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("fiscal.js", "fiscal.css", "fiscal-fontes.css", "fiscal-chunk_2.js", "inter-latin.woff2",
                      "fiscal.woff2", "api.py", "fiscal_db.py", "test_fiscal_base.py", "outro.js", "estilo.css",
                      "contrato.json", "CONTRATO.md", "fiscal.map", "fiscal.min.js", "a b.woff2", "x" * 61 + ".woff2",
                      "fiscal.ttf", "fiscal.js.bak", "xfiscal.js"):
                Path(d, n).write_text("x", encoding="utf-8")
            os.mkdir(os.path.join(d, "fiscal-pasta.js"))
            self.assertEqual(api._static_files(Path(d)), ("fiscal-chunk_2.js", "fiscal-fontes.css", "fiscal.css",
                                                          "fiscal.js", "fiscal.woff2", "inter-latin.woff2"))
        self.assertEqual(api._static_files(Path(d)), ())   # pasta que não existe: nada


class MatrizTests(ApiBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(fiscal_db, "bump_rev")   # a rev em disco tem teste próprio (RevTests)
        self.bump = p.start()
        self.addCleanup(p.stop)

    def personas(self):
        self.usuario("chefe", admin=True)
        self.usuario("fadmin")
        self.vincular("fadmin", role="ADMIN")
        self.usuario("semnada")
        self.usuario("tablet", chao=True)
        self.analista([], login="vazio")
        return {"maquina": self.ctx_maquina(), "chefe": self.ctx_de("chefe"), "fadmin": self.ctx_de("fadmin")}

    def test_matriz_completa(self):
        todos = self.personas()
        self.usuario("exato")
        for method, path, perms, handler, admin, _ in ROTAS:
            rota = "%s %s" % (method, path)
            api.reset_rate_limits()
            for quem, ctx in todos.items():
                self.assertEqual(self.status(method, concreto(path), ctx)[0], 200, (rota, quem))
            eu = handler == "api:me"
            self.assertEqual(self.status(method, concreto(path), self.ctx_de("semnada")),
                             (200, "") if eu else (403, SEM_ACESSO), (rota, "sem vínculo"))
            self.assertEqual(self.status(method, concreto(path), self.ctx_de("tablet")), (403, SEM_ACESSO), (rota, "chão"))
            self.assertEqual(self.status(method, concreto(path), self.ctx_de("vazio")),
                             (403, SEM_ACESSO) if perms else (200, ""), (rota, "perfil vazio"))
            # analista com exatamente o que a rota pede
            self.vincular("exato", permissions=list(perms))
            self.assertEqual(self.status(method, concreto(path), self.ctx_de("exato")),
                             (403, SO_ADMIN) if admin else (200, ""), (rota, "exato"))
            # analista com tudo menos uma das permissões da rota
            for falta in perms:
                self.vincular("exato", permissions=[p for p in TODAS if p != falta])
                self.assertEqual(self.status(method, concreto(path), self.ctx_de("exato")), (403, SEM_ACESSO),
                                 (rota, "sem " + falta))

    def test_rev_por_get(self):
        todos = self.personas()
        for quem, ctx in todos.items():
            self.assertEqual(api.handle("GET", "", {}, ctx), {"rev": 0}, quem)
        for login in ("semnada", "tablet"):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                api.handle("GET", "", {}, self.ctx_de(login))
            self.assertEqual(pego.exception.status, 403)

    def test_recusado_nao_chega_no_modulo_nem_muda_a_rev(self):
        self.usuario("semnada")
        self.assertEqual(self.status("DELETE", "data/documents", self.ctx_de("semnada"))[0], 403)
        self.assertEqual(self.pedidos, [])
        self.bump.assert_not_called()


class RoteamentoTests(ApiBase):
    def test_pedido_chega_inteiro(self):
        out = api.handle("POST", "notes/abc%20d/pdf.html", {"m": "GET", "q": {"x": "1"}, "b": {"k": 2}}, self.ctx_maquina())
        self.assertEqual(out, {"data": {"spec": "fiscal_pdf:note_html", "params": {"id": "abc d"}}})
        spec, req = self.pedidos[0]
        self.assertEqual((req.q, req.b, req.me["id"], req.params), ({"x": "1"}, {"k": 2}, "maquina", {"id": "abc d"}))
        self.assertIsInstance(req.db, sqlite3.Connection)
        with self.assertRaises(sqlite3.ProgrammingError):
            req.db.execute("SELECT 1")   # fechada ao fim do pedido

    def test_q_e_b_ausentes(self):
        api.handle("POST", "clients", {"m": "GET"}, self.ctx_maquina())
        api.handle("POST", "clients", {"m": "GET", "q": None}, self.ctx_maquina())
        self.assertEqual([(r.q, r.b) for _, r in self.pedidos], [({}, None), ({}, None)])

    def test_rota_estatica_e_com_parametro(self):
        for method, path, spec, params in (
                ("GET", "notes/pdf.html", "fiscal_notas:get_note", {"id": "pdf.html"}),
                ("GET", "clients", "fiscal_clientes:list_clients", {}),
                ("DELETE", "clients/c1", "fiscal_clientes:delete_client", {"id": "c1"}),
                ("DELETE", "clients/c1/documents", "fiscal_wipe:wipe_client", {"id": "c1"}),
                ("GET", "cnpj/11.222", "fiscal_cnpj:lookup_route", {"cnpj": "11.222"})):
            self.assertEqual(self.chamar(method, path), {"spec": spec, "params": params}, path)

    def test_caminho_ou_metodo_desconhecido(self):
        for method, path in (("GET", "nada"), ("PUT", "me"), ("GET", "notes/"), ("GET", "notes/a/b"),
                             ("GET", "/me"), ("GET", "me/"), ("GET", "api/me"), ("POST", "auth/login"),
                             ("POST", "auth/logout"), ("POST", "auth/change-password"), ("GET", ""),
                             ("DELETE", "clients"), ("GET", "uploads/a/b")):
            self.assertEqual(self.status(method, path, self.ctx_maquina()), (404, "Não encontrado."), (method, path))
        for metodo_http, rest in (("POST", ""), ("GET", "me"), ("PUT", "me"), ("DELETE", "")):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                api.handle(metodo_http, rest, {"m": "GET"}, self.ctx_maquina())
            self.assertEqual(pego.exception.status, 404, (metodo_http, rest))
        self.assertEqual(self.pedidos, [])

    def test_envelope_invalido(self):
        for corpo in ({}, {"m": "get"}, {"m": "TRACE"}, {"m": 1}, {"m": ["GET"]}, {"m": "GET", "q": []},
                      {"m": "GET", "q": "a=1"}, [], None, "x"):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                api.handle("POST", "me", corpo, self.ctx_maquina())
            self.assertEqual((pego.exception.status, str(pego.exception)), (400, "Dados inválidos."), corpo)

    def test_id_gigante_no_caminho(self):
        self.assertEqual(self.status("GET", "notes/" + "x" * 100, self.ctx_maquina())[0], 200)
        longo = "x" * 101   # a resposta do roteador do original (Fastify), antes do limite e do vínculo
        esperado = (414, "'/api/notes/%s' is exceeding the max param length" % longo)
        self.assertEqual(self.status("GET", "notes/" + longo, self.ctx_maquina()), esperado)
        self.usuario("semvinculo")
        self.assertEqual(self.status("GET", "notes/" + longo, self.ctx_de("semvinculo")), esperado)
        self.assertEqual(self.status("GET", "notes/" + "x" * 100, self.ctx_maquina())[0], 200)
        self.assertEqual(self.pedidos[-1][1].params, {"id": "x" * 100})

    def test_corpo_acima_de_1_mb_so_no_envio(self):
        grande = {"t": "x" * (1024 * 1024)}
        justo = {"t": "x" * (1024 * 1024 - len('{"t":""}'))}
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b=grande),
                         (413, "Request body is too large"))
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b=justo)[0], 200)
        self.assertEqual(self.status("POST", "uploads", self.ctx_maquina(), b=grande)[0], 200)
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b={"t": "ç" * 600_000})[0], 413)   # bytes
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b={"t": "ç" * 500_000})[0], 200)
        dois = {"a": "x" * (1024 * 1024 - len('{"a":"","b":""}')), "b": ""}   # como a tela manda: sem espaços
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b=dois)[0], 200)
        self.assertEqual(self.status("POST", "clients", self.ctx_maquina(), b="\ud800")[0], 200)


class ErrosTests(Base):
    def rodar(self, funcao, method="POST", path="clients"):
        with mock.patch.object(api, "_resolve", lambda spec: funcao):
            return self.chamar(method, path)

    def test_erro_do_modulo_passa_com_status_e_mensagem(self):
        def f(req):
            raise fiscal_db.ApiError(409, "Já existe.")
        with self.assertRaises(fiscal_db.ApiError) as pego:
            self.rodar(f)
        self.assertEqual((pego.exception.status, str(pego.exception)), (409, "Já existe."))
        self.assertEqual(fiscal_db.read_rev(), 0)

    def test_inesperado_vira_500_generico_e_vai_para_o_registro(self):
        for exc in (RuntimeError("segredo C:\\dados"), KeyError("x"), ValueError("y"), sqlite3.IntegrityError("u")):
            def f(req, exc=exc):
                raise exc
            with self.assertLogs("nest.server", "ERROR") as reg, self.assertRaises(fiscal_db.ApiError) as pego:
                self.rodar(f)
            self.assertEqual((pego.exception.status, str(pego.exception)), (500, GENERICA))
            self.assertIn(type(exc).__name__, "\n".join(reg.output))
            self.assertIsNone(pego.exception.__cause__)
        self.assertEqual(fiscal_db.read_rev(), 0)

    def test_falha_no_meio_nao_deixa_transacao_aberta(self):
        def f(req):
            with fiscal_db.tx(req.db):
                fiscal_db.insert(req.db, "Client", {"name": "n", "cnpj": "1"})
                raise RuntimeError("x")
        with self.assertLogs("nest.server", "ERROR"), self.assertRaises(fiscal_db.ApiError):
            self.rodar(f)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM Client").fetchone()[0], 0)

    def test_resposta_sem_numero_nao_finito(self):
        out = self.rodar(lambda req: {"a": float("nan"), "b": [float("inf"), 2.5]})
        self.assertEqual(out, {"a": None, "b": [None, 2.5]})

    def test_modulo_ou_funcao_que_falta_e_501(self):
        for spec in ("fiscal_nao_existe:x", "fiscal_num:funcao_que_nao_existe"):
            rotas = tuple(r._replace(handler=spec) if r.path == "dashboard" else r for r in api.ROUTES)
            with mock.patch.object(api, "ROUTES", rotas):
                self.assertEqual(self.erro(501, "GET", "dashboard"), "Função ainda não disponível.")

    def test_resolve(self):
        self.assertIs(api._resolve("api:me"), api.me)
        self.assertIs(api._resolve("fiscal_num:js_round"), num.js_round)
        pasta = Path(tempfile.mkdtemp(dir=self.data))
        (pasta / "fiscal_falso_dep.py").write_text("import modulo_que_nao_existe_aqui\n", encoding="utf-8")
        sys.path.insert(0, str(pasta))
        self.addCleanup(sys.path.remove, str(pasta))
        importlib.invalidate_caches()
        with self.assertRaises(ModuleNotFoundError):   # dependência quebrada não é "ainda não existe"
            api._resolve("fiscal_falso_dep:x")

    def test_eu_e_saude(self):
        self.assertEqual(self.chamar("GET", "health"), {"ok": True})
        self.assertEqual(self.chamar("GET", "me")["permissions"], TODAS)
        self.usuario("semnada")
        me = self.chamar("GET", "me", ctx=self.ctx_de("semnada"))
        self.assertEqual((me["email"], me["permissions"], me["mustChangePassword"]), ("semnada", [], False))
        self.assertEqual(sorted(me), sorted(["id", "name", "email", "role", "officeId", "officeName", "permissions",
                                             "mustChangePassword"]))


class RevTests(ApiBase):
    def test_so_a_gravacao_que_deu_certo_muda_a_rev(self):
        self.chamar("GET", "clients")
        self.chamar("POST", "ia/ask")
        self.assertEqual(fiscal_db.read_rev(), 0)
        self.chamar("POST", "clients")
        self.chamar("DELETE", "notes/a")
        self.assertEqual(api.handle("GET", "", {}, self.ctx_maquina()), {"rev": 2})


def trava_livre() -> bool:
    """Outra thread consegue o store.LOCK agora? (é o que a restauração de backup faria)"""
    pegou = []

    def tentar():
        if store.LOCK.acquire(blocking=False):
            store.LOCK.release()
            pegou.append(True)

    t = threading.Thread(target=tentar)
    t.start()
    t.join()
    return bool(pegou)


class TravaDaRestauracaoTests(Base):
    """A restauração de backup troca o fiscal.db com store.LOCK: nenhum pedido abre, lê ou grava no meio dela."""

    def test_funcao_de_rota_e_revisao_rodam_com_a_trava(self):
        vistos = []

        def resolve(_spec):
            return lambda req: vistos.append((req.db is not None, trava_livre()))

        bump = fiscal_db.bump_rev
        with mock.patch.object(api, "_resolve", resolve),                 mock.patch.object(fiscal_db, "bump_rev", lambda: (vistos.append(("rev", trava_livre())), bump())):
            self.chamar("GET", "clients")
            self.chamar("POST", "clients")
        self.assertEqual(vistos, [(True, False), (True, False), ("rev", False)])
        self.assertTrue(trava_livre())

    def test_consulta_de_fora_nao_prende_a_trava_nem_recebe_o_banco(self):
        vistos = []

        def resolve(_spec):
            return lambda req: vistos.append((req.db, trava_livre(), req.params))

        with mock.patch.object(api, "_resolve", resolve):
            self.chamar("GET", "cnpj/123")
        self.assertEqual(vistos, [(None, True, {"cnpj": "123"})])

    def test_pedido_espera_a_restauracao_e_so_entao_abre_o_banco(self):
        ctx = self.ctx_maquina()
        corpo = {"m": "GET", "q": {}, "b": None}
        for pedido in (("GET", "", {}), ("POST", "clients", corpo)):
            abriu, fim = threading.Event(), threading.Event()
            real = fiscal_db.open_db

            def abrir():
                abriu.set()
                return real()

            def pedir():
                api.handle(*pedido, ctx)
                fim.set()

            with mock.patch.object(fiscal_db, "open_db", abrir):
                with store.LOCK:   # a restauração em andamento
                    t = threading.Thread(target=pedir)
                    t.start()
                    self.assertFalse(abriu.wait(0.3), pedido[:2])
                    self.assertFalse(fiscal_db.db_path().exists())
                self.assertTrue(fim.wait(30), pedido[:2])
                t.join()
            fiscal_db.forget()
            for f in self.data.glob("fiscal.db*"):
                f.unlink()

    def test_sem_permissao_solta_a_trava(self):
        self.usuario("semnada")
        self.erro(403, "GET", "clients", ctx=self.ctx_de("semnada"))
        self.erro(403, "GET", "cnpj/123", ctx=self.ctx_de("semnada"))
        self.assertTrue(trava_livre())


class LimiteTests(ApiBase):
    def setUp(self):
        super().setUp()
        self.agora = [1000.0]
        p = mock.patch.object(api, "_clock", lambda: self.agora[0])
        p.start()
        self.addCleanup(p.stop)

    def esgota(self, method, path, n, ctx=None):
        ctx = ctx or self.ctx_maquina()
        for i in range(n):
            self.assertEqual(self.status(method, path, ctx)[0], 200, i)
        return self.status(method, path, ctx)

    def test_limites_por_rota(self):
        for method, path, n in (("POST", "uploads", 30), ("POST", "ia/ask", 30), ("GET", "cnpj/1", 20)):
            self.assertEqual(self.esgota(method, path, n), (429, "Rate limit exceeded, retry in 1 minute"), path)
        self.assertEqual(self.status("GET", "uploads", self.ctx_maquina())[0], 200)   # outra rota, outra conta

    def test_janela_e_texto_da_espera(self):
        self.esgota("GET", "cnpj/1", 20)
        self.agora[0] = 1000.5
        self.assertEqual(self.status("GET", "cnpj/1", self.ctx_maquina()),
                         (429, "Rate limit exceeded, retry in 1 minute"))
        self.agora[0] = 1015.0
        self.assertEqual(self.status("GET", "cnpj/2", self.ctx_maquina())[1], "Rate limit exceeded, retry in 45 seconds")
        self.agora[0] = 1059.2
        self.assertEqual(self.status("GET", "cnpj/1", self.ctx_maquina())[1], "Rate limit exceeded, retry in 1 second")
        self.agora[0] = 1060.0   # janela nova
        self.assertEqual(self.status("GET", "cnpj/1", self.ctx_maquina())[0], 200)

    def test_limite_geral_divide_as_rotas_sem_limite_proprio(self):
        p = mock.patch.object(api, "GLOBAL_RATE", (8, 60))   # o valor real (600) é conferido na tabela de rotas
        p.start()
        self.addCleanup(p.stop)
        ctx = self.ctx_maquina()
        for i in range(8):
            self.assertEqual(self.status("GET", "health" if i % 2 else "clients", ctx)[0], 200, i)
        self.assertEqual(self.status("GET", "me", ctx)[0], 429)
        self.assertEqual(self.status("GET", "cnpj/1", ctx)[0], 200)   # quem tem limite próprio conta à parte

    def test_por_usuario_e_antes_da_permissao(self):
        self.usuario("semnada")
        self.usuario("outro")
        a, b = self.ctx_de("semnada"), self.ctx_de("outro")
        for _ in range(20):
            self.assertEqual(self.status("GET", "cnpj/1", a)[0], 403)
        self.assertEqual(self.status("GET", "cnpj/1", a)[0], 429)
        self.assertEqual(self.status("GET", "cnpj/1", b)[0], 403)
        self.assertEqual(self.status("GET", "cnpj/1", self.ctx_maquina())[0], 200)

    def test_contadores_velhos_saem_da_memoria(self):
        for i in range(1100):
            api._rate_check(("*", "u%d" % i), (600, 60))
        self.agora[0] = 2000.0
        api._rate_check(("*", "novo"), (600, 60))
        self.assertEqual(len(api._HITS), 1)


class ServidorTests(Base):
    """Pelo server.py de verdade: o computador principal entra direto; o aparelho do chão é barrado."""

    def setUp(self):
        super().setUp()
        env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_MODULES")}
        os.environ.update(NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        os.environ.pop("NEST_MODULES", None)
        net = server.NET_ON
        server.NET_ON = True
        server.SESSIONS.clear()
        server.FAILS.clear()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def limpar():
            srv.shutdown()
            srv.server_close()
            server.NET_ON = net
            server.SESSIONS.clear()
            for k, v in env.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

        self.addCleanup(limpar)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            raw = None if body is None else json.dumps(body).encode()
            c.request(method, path, raw, {"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def remoto(self, login, **kw):
        usuarios.criar({"login": login, "senha": "senha-de-teste-1", "modulos": ["fiscal"], **kw},
                       usuarios.modulos_conhecidos(("fiscal",)))
        token, st = server.login_usuario("203.0.113.9", login, "senha-de-teste-1")
        self.assertEqual(st, "ok")
        return {"Cookie": "%s=%s" % (server.COOKIE, token), "Cf-Connecting-Ip": "203.0.113.9",
                "Host": "abc.trycloudflare.com"}

    def test_computador_principal(self):
        st, raw = self.req("GET", "/api/local/fiscal")
        self.assertEqual((st, json.loads(raw)), (200, {"rev": 0}))
        st, raw = self.req("POST", "/api/local/fiscal/me", {"m": "GET"})
        self.assertEqual((st, json.loads(raw)["data"]["name"]), (200, "Computador principal"))
        st, raw = self.req("POST", "/api/local/fiscal/nada", {"m": "GET"})
        self.assertEqual((st, raw.decode()), (404, "Não encontrado."))
        st, raw = self.req("GET", "/api/modules")
        mod = next(m for m in json.loads(raw)["local"] if m["name"] == "fiscal")
        self.assertTrue(set(mod["page"]) <= {"/local/fiscal/fiscal-fontes.css", "/local/fiscal/fiscal.js"})
        for segredo in ("api.py", "fiscal_db.py", "contrato.json", "CONTRATO.md", "test_fiscal_base.py"):
            self.assertEqual(self.req("GET", "/local/fiscal/" + segredo)[0], 404, segredo)

    def test_remoto_sem_vinculo_e_chao(self):
        h = self.remoto("visita")
        st, raw = self.req("POST", "/api/local/fiscal/me", {"m": "GET"}, h)
        self.assertEqual((st, json.loads(raw)["data"]["permissions"]), (200, []))
        st, raw = self.req("POST", "/api/local/fiscal/notifications", {"m": "GET"}, h)
        self.assertEqual((st, raw.decode()), (403, SEM_ACESSO))
        st, _ = self.req("POST", "/api/local/fiscal/me", {"m": "GET"}, self.remoto("tablet", chao=True))
        self.assertEqual(st, 403)
        st, _ = self.req("GET", "/api/local/fiscal", None, {"Cf-Connecting-Ip": "203.0.113.9",
                                                            "Host": "abc.trycloudflare.com"})
        self.assertEqual(st, 401)


# ----------------------------------------------------------------------------------------------------------- contrato

class ContratoTests(Base):
    def contrato(self):
        return json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))

    def test_rotas_iguais_as_da_api(self):
        doc = self.contrato()
        tem = [(r["method"], r["path"], r["perms"], r["handler"], r["admin"], r["rate"]) for r in doc["routes"]]
        self.assertEqual(tem, [(r.method, r.path, list(r.perms), r.handler, r.admin,
                                list(r.rate) if r.rate else None) for r in api.ROUTES])
        for r in doc["routes"]:
            for lado in ("request", "response"):
                self.assertIn(lado, r, r["path"])
            nome = r["response"].replace("[]", "")
            self.assertTrue(nome in doc["dtos"] or nome.startswith("{"), "%s: %s" % (r["path"], nome))
        self.assertEqual(doc["permissions"], TODAS)

    def test_tabelas_iguais_as_do_banco(self):
        doc = self.contrato()
        tem = {t: [r["name"] for r in self.db.execute('PRAGMA table_info("%s")' % t)] for t in TABELAS}
        self.assertEqual(doc["tables"], tem)

    def test_documento_cita_cada_rota_funcao_e_teste_original(self):
        texto = (HERE / "CONTRATO.md").read_text(encoding="utf-8")
        for r in api.ROUTES:
            self.assertIn("`%s`" % r.handler, texto, r.handler)
        for original in ("admin", "clients", "credits", "engine", "hardening", "ingest", "migrations", "money", "nfse",
                         "pipeline", "security", "sped", "team", "units"):
            self.assertIn("`%s.test.ts`" % original, texto, original)


if __name__ == "__main__":
    unittest.main()
