"""Leituras do Fiscal: lista e detalhe das notas, painel, resumo de NFS-e, créditos e diagnóstico por regras.

Porte de credits.test.ts e, de pipeline.test.ts, das leituras sobre as notas (painel, ordenação e páginas, resumo de
NFS-e, janela do gráfico). O banco é semeado direto: a importação tem o teste dela.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from fiscal_apoio import FiscalTest, cnpj, fiscal_db

import fiscal_acoes
import fiscal_diag
import fiscal_notas
import fiscal_num

INVALIDO = "Dados inválidos."
ESCOLHA = "Escolha um cliente."
SEM_CLIENTE = "Cliente não encontrado."
SEM_NOTA = "Nota não encontrada."
DATA_RUIM = "Data inválida. Use AAAA-MM-DD."

CONTRATO = json.loads((Path(__file__).resolve().parent / "contrato.json").read_text(encoding="utf-8"))
DTOS = CONTRATO["dtos"]

DIA = fiscal_num.DIA_MS
ACO = (cnpj("111111110001"), "Aço Brasil")
ESPUMA = (cnpj("222222220001"), "Espumas Nordeste")
REMESSA = "cfop-cclasstrib-remessa"


def quando(texto: str) -> int:
    return fiscal_num.parse_date(texto)


def achado(regra=REMESSA, severity="erro", **cols) -> dict:
    return {"ruleCode": regra, "severity": severity, "field": "cclass_trib", "kind": "tributaria",
            "observed": "000001", "expected": "410999", **cols}


class Leituras(FiscalTest):
    def setUp(self):
        super().setUp()
        self.cliente = self.novo_cliente(name="Móveis Exemplo")
        self.outro = self.novo_cliente(name="Outro", cnpj=cnpj("999999990001"))

    def nota(self, items=(), findings=(), client=None, **cols) -> str:
        if "emissor" in cols:
            cols["emitterCnpj"], cols["emitterName"] = cols.pop("emissor")
        if "em" in cols:
            cols["issuedAt"] = quando(cols.pop("em"))
        return self.nova_nota(client or self.cliente, items, findings, **cols)

    def q(self, **extra) -> dict:
        return {"clientId": self.cliente, **extra}


# ---------- lista de notas ----------

class ListaTests(Leituras):
    def lista(self, **q):
        return self.chamar("GET", "notes", q=self.q(**q))

    def ids(self, **q):
        return [r["id"] for r in self.lista(**q)["rows"]]

    def test_linha_tem_os_campos_do_contrato_e_a_outra_parte_pela_direcao(self):
        ent = self.nota(number="10", series="2", model="55", key="1" * 44, em="2026-10-20T10:00:00-03:00",
                        emissor=ACO, recipientName="Dest", recipientCnpj="123", total=123456, status="erro",
                        verdict="credito_em_risco",
                        items=[{"n": 2, "cfop": "5102"}, {"n": 1, "cfop": "6912"}])
        sai = self.nota(direction="saida", em="2026-10-19T10:00:00-03:00", recipientName="Cliente Bom",
                        recipientCnpj="456")
        r = self.lista()
        self.assertEqual(r["total"], 2)
        self.assertEqual(set(r), {"total", "rows"})
        self.assertEqual(r["rows"][0], {
            "id": ent, "number": "10", "series": "2", "model": "55", "key": "1" * 44, "direction": "entrada",
            "issuedAt": "2026-10-20T13:00:00.000Z", "counterpart": ACO[1], "counterpartCnpj": ACO[0],
            "cfop": "6912", "total": 1234.56, "status": "erro", "verdict": "credito_em_risco", "findings": [],
            "service": None})
        self.assertEqual(set(r["rows"][0]), set(DTOS["NoteRowDTO"]))
        s = r["rows"][1]
        self.assertEqual((s["id"], s["counterpart"], s["counterpartCnpj"], s["cfop"]),
                         (sai, "Cliente Bom", "456", ""))

    def test_achados_um_por_regra_na_ordem_da_gravidade_sem_os_ok(self):
        # peculiaridade do original: a regra com duas gravidades fica na posição da mais grave com a menos grave
        self.nota(findings=[
            achado("regra-que-sumiu", "a_verificar"), achado("chave-dv", "ok"),
            achado("destino-cadastro", "atencao"), achado(REMESSA, "a_verificar"), achado(REMESSA, "erro"),
            achado("situacao-sefaz", "atencao")])
        achados = self.lista()["rows"][0]["findings"]
        self.assertEqual([(a["rule"], a["severity"]) for a in achados], [
            (REMESSA, "a_verificar"), ("destino-cadastro", "atencao"), ("situacao-sefaz", "atencao"),
            ("regra-que-sumiu", "a_verificar")])
        self.assertEqual(achados[0]["title"], "cClassTrib errado em remessa")
        self.assertEqual(achados[3]["title"], "regra-que-sumiu")

    def test_resumo_de_servico_so_na_nfse(self):
        dados = {"serviceCode": "170101", "description": "Consultoria", "issRate": 5, "issValue": 50.0,
                 "issRetention": "3", "competence": None, "serviceValue": 1000}
        self.nota(model="NFSE", nfse=json.dumps(dados))
        self.assertEqual(self.lista()["rows"][0]["service"], {
            "code": "170101", "description": "Consultoria", "issRate": 5, "issValue": 50.0, "retained": True,
            "competence": None})

    def test_so_as_notas_do_cliente_e_cliente_sem_notas(self):
        self.nota(client=self.outro)
        self.assertEqual(self.lista(), {"total": 0, "rows": []})

    def test_ordem_padrao_e_desempate_pelo_id_crescente(self):
        a = self.nota(em="2026-10-01T10:00:00-03:00")
        b = self.nota(em="2026-10-03T10:00:00-03:00")
        c = self.nota(em="2026-10-03T10:00:00-03:00")
        d = self.nota(em="2026-10-02T10:00:00-03:00")
        self.assertEqual(self.ids(), [b, c, d, a])
        self.assertEqual(self.ids(order="asc"), [a, d, b, c])
        self.assertEqual(self.ids(sort="issuedAt", order="desc"), [b, c, d, a])

    def test_ordena_por_valor_situacao_e_emitente(self):
        a = self.nota(total=500, status="ok", emitterName="beta")
        b = self.nota(total=90000, status="atencao", emitterName="Zeta")
        c = self.nota(total=500, status="erro", emitterName="Alfa")
        self.assertEqual(self.ids(sort="total", order="asc"), [a, c, b])
        self.assertEqual(self.ids(sort="total", order="desc"), [b, a, c])
        self.assertEqual(self.ids(sort="status", order="asc"), [b, c, a])
        self.assertEqual(self.ids(sort="status"), [a, c, b])
        # comparação binária do SQLite: maiúsculas antes das minúsculas
        self.assertEqual(self.ids(sort="emitterName", order="asc"), [c, b, a])

    def test_paginas_percorrem_tudo_sem_repetir_nem_pular(self):
        feitas = [self.nota(number=str(i)) for i in range(15)]
        self.assertEqual(len(self.ids()), 12)   # tamanho padrão
        self.assertEqual(self.ids(), feitas[:12])
        self.assertEqual(self.ids(page="1"), feitas[12:])
        self.assertEqual(self.lista(page="1")["total"], 15)
        self.assertEqual(self.ids(page="2"), [])
        self.assertEqual(self.ids(page=""), feitas[:12])   # Number("") = 0
        self.assertEqual(self.ids(size="100"), feitas)
        self.assertEqual([self.ids(size="1", page=str(p))[0] for p in range(15)], feitas)
        self.assertEqual(self.lista(page="100000", size="100"), {"total": 15, "rows": []})

    def test_filtros_de_situacao_veredito_modelo_e_direcao(self):
        ok = self.nota(status="ok", verdict="pode_creditar", model="55")
        erro = self.nota(status="erro", verdict="credito_em_risco", model="65")
        atencao = self.nota(status="atencao", verdict="pode_creditar", model="57")
        cancel = self.nota(status="cancelada", verdict="cancelada", model="NFSE", direction="saida")
        pend = self.nota(status="pendente", verdict="", direction="saida")
        todas = {ok, erro, atencao, cancel, pend}
        self.assertEqual(set(self.ids(status="all")), todas)
        self.assertEqual(set(self.ids(status="problemas")), {erro, atencao})
        for situacao, nota in (("ok", ok), ("erro", erro), ("atencao", atencao), ("cancelada", cancel),
                               ("pendente", pend)):
            self.assertEqual(self.ids(status=situacao), [nota], situacao)
        self.assertEqual(set(self.ids(verdict="pode_creditar")), {ok, atencao})
        self.assertEqual(self.ids(verdict="cancelada"), [cancel])
        self.assertEqual(self.ids(verdict="correta"), [])
        for modelo, esperadas in (("55", {ok, pend}), ("65", {erro}), ("57", {atencao}), ("NFSE", {cancel})):
            self.assertEqual(set(self.ids(model=modelo)), esperadas, modelo)
        self.assertEqual(set(self.ids(direction="entrada")), {ok, erro, atencao})
        self.assertEqual(set(self.ids(direction="saida")), {cancel, pend})
        self.assertEqual(set(self.ids(direction="all")), todas)
        self.assertEqual(self.ids(direction="saida", status="pendente"), [pend])

    def test_cada_veredito_do_contrato_filtra(self):
        vereditos = ("pode_creditar", "credito_em_risco", "nao_creditar", "correta", "corrigir", "cancelar_reemitir",
                     "cancelada")
        notas = {v: self.nota(verdict=v) for v in vereditos}
        for veredito, nota in notas.items():
            self.assertEqual(self.ids(verdict=veredito), [nota], veredito)

    def test_filtro_de_parceiro_e_de_cfop(self):
        a = self.nota(emissor=ACO, recipientCnpj="1", items=[{"cfop": "1102"}, {"cfop": "2102"}])
        b = self.nota(emissor=ESPUMA, recipientCnpj=ACO[0], items=[{"cfop": "2102"}])
        c = self.nota(emissor=ESPUMA, items=[{"cfop": "5102"}], model="57")
        self.assertEqual(self.ids(supplier=ACO[0]), [a, b])
        self.assertEqual(self.ids(supplier=ESPUMA[0]), [b, c])
        self.assertEqual(self.ids(supplier=ACO[0][:8]), [])   # CNPJ inteiro, não trecho
        self.assertEqual(self.ids(supplier=""), [a, b, c])
        self.assertEqual(self.ids(cfop="2102"), [a, b])
        self.assertEqual(self.ids(cfop="1102"), [a])
        self.assertEqual(self.ids(model="57", cfop="1102"), [])
        self.assertEqual(self.ids(supplier=ESPUMA[0], cfop="2102"), [b])
        self.assertEqual(self.lista(cfop="2102")["total"], 2)   # a nota com dois itens conta uma vez

    def test_periodo_nos_limites_de_brasilia(self):
        antes = self.nota(em="2026-09-30T23:59:59.999-03:00")
        inicio = self.nota(em="2026-10-01T00:00:00-03:00")
        fim = self.nota(em="2026-10-31T23:59:59-03:00")
        # peculiaridade do original: o "até" para em 23:59:59.000
        resto = self.nota(em="2026-10-31T23:59:59.001-03:00")
        self.assertEqual(self.ids(**{"from": "2026-10-01", "to": "2026-10-31"}), [fim, inicio])
        self.assertEqual(self.ids(**{"from": "2026-10-01"}), [resto, fim, inicio])
        self.assertEqual(self.ids(to="2026-09-30"), [])
        self.assertEqual(self.ids(to="2026-10-01"), [inicio, antes])
        self.assertEqual(len(self.ids(**{"from": "", "to": ""})), 4)

    def test_busca_por_numero_nomes_chave_e_cfop(self):
        a = self.nota(number="12345", emitterName="Aço Brasil", key="3" * 44, items=[{"cfop": "5949"}])
        b = self.nota(number="9", emitterName="Outra", recipientName="Loja Central", key="4" * 20 + "7777" + "4" * 20,
                      items=[{"cfop": "1102"}, {"cfop": "6912"}])
        for texto, esperadas in (("234", [a]), ("BRASIL", [a]), ("central", [b]), ("7777", [b]), ("6912", [b]),
                                 ("5949", [a]), ("  brasil  ", [a]), ("694", []), ("nada", []),
                                 ("AÇO", []), ("Aço", [a])):   # LIKE só ignora a caixa em ASCII
            self.assertEqual(self.ids(q=texto), esperadas, texto)
        self.assertEqual(self.ids(q="   "), [a, b])
        self.assertEqual(self.ids(q=""), [a, b])
        self.assertEqual(self.ids(q="234", direction="saida"), [])

    def test_curingas_valem_como_no_original(self):
        # o "contains" do Prisma no SQLite não escapa nada: "%" e "_" são curingas; a barra é texto
        nomes = ("100% Madeira", "100 Madeira", "Linha_A", "LinhaXA", "Casa\\Lar", "CasaLar")
        todas = [self.nota(emitterName=nome, key=str(i) * 44) for i, nome in enumerate(nomes)]
        pct, sem, sub, xis, barra, _ = todas
        self.assertEqual(self.ids(q="0% M"), [pct, sem])
        self.assertEqual(self.ids(q="%"), todas)
        self.assertEqual(self.ids(q="_"), todas)
        self.assertEqual(self.ids(q="Linha_A"), [sub, xis])
        self.assertEqual(self.ids(q="a\\L"), [barra])
        self.assertEqual(self.ids(q="\\"), [barra])
        self.assertEqual(self.ids(q="' OR 1=1 --"), [])

    def test_parametros_invalidos(self):
        casos = {
            "status": ("x", "", 1), "verdict": ("x", "", None), "model": ("56", "", "nfse"),
            "cfop": ("21", "21a2", "51020", "", "٥١٠٢", "5102\n", 5102),
            "page": ("-1", "100001", "1.5", "a", 1), "size": ("0", "101", "", "2.5"),
            "q": ("x" * 201, 1, ["a"], "\ud800"), "supplier": ("1" * 21, 1, "\ud800"),
            "sort": ("number", "", "id"), "order": ("sideways", "", "ASC"),
            "direction": ("x",), "from": ("ontem", 1), "to": ("2026-1-1",),
        }
        for nome, valores in casos.items():
            for v in valores:
                with self.subTest(nome=nome, v=v):
                    self.assertEqual(self.erro(400, "GET", "notes", q=self.q(**{nome: v})), INVALIDO)
        self.lista(q="x" * 200, supplier="1" * 20, size="100", page="100000")   # os limites passam
        # o limite conta caracteres, como o zod 4 do original (não unidades UTF-16)
        self.lista(q="\U0001f600" * 200, supplier="\U0001f600" * 20)
        self.assertEqual(self.erro(400, "GET", "notes", q=self.q(q="\U0001f600" * 201)), INVALIDO)

    def test_cliente_obrigatorio_e_ordem_das_conferencias(self):
        self.assertEqual(self.erro(400, "GET", "notes"), INVALIDO)   # na lista o clientId é obrigatório no esquema
        self.assertEqual(self.erro(400, "GET", "notes", q={"clientId": ""}), ESCOLHA)
        self.assertEqual(self.erro(400, "GET", "notes", q={"clientId": "x" * 101}), INVALIDO)
        self.assertEqual(self.erro(404, "GET", "notes", q={"clientId": "x" * 100}), SEM_CLIENTE)
        # parâmetro ruim antes do cliente; data impossível só depois dele
        self.assertEqual(self.erro(400, "GET", "notes", q={"clientId": "nao", "size": "0"}), INVALIDO)
        self.assertEqual(self.erro(404, "GET", "notes", q={"clientId": "nao", "from": "2026-13-01"}), SEM_CLIENTE)
        for campo in ("from", "to"):
            self.assertEqual(self.erro(400, "GET", "notes", q=self.q(**{campo: "2026-13-01"})), DATA_RUIM)


# ---------- detalhe ----------

class DetalheTests(Leituras):
    def completa(self, **cols) -> str:
        base = dict(
            number="77", series="3", em="2026-10-20T23:30:00-03:00", emissor=ACO, emitterCity="Maringá",
            emitterUf="PR", emitterCrt="3", recipientName="Móveis Exemplo", recipientCnpj="11222333000181",
            recipientCity="Sarandi", recipientUf="PR", natOp="VENDA", protocol="141", status="erro",
            verdict="credito_em_risco", total=10050, vBc=10000, vIcms=1200, vPis=65, vCofins=300, vIbs=10, vCbs=90,
            key="5" * 44, xml='<NFe><det nItem="2"><prod><CFOP>6912</CFOP></prod></det></NFe>',
            items=[
                {"n": 2, "code": "B", "description": "Segundo", "ncm": "9401", "cfop": "6912", "qty": 1.5,
                 "unitValue": 2.345, "total": 352, "cstIcms": "00", "vIcms": 42, "cstIbsCbs": "410",
                 "cClassTrib": "000001", "vIbs": 1, "vCbs": 9, "hasIbsCbs": 1},
                {"n": 1, "code": "A", "description": "Primeiro", "cfop": "5102"}],
            findings=[
                achado("chave-dv", "ok", itemN=2, field="chave_acesso", observed="4", expected="4"),
                achado("chave-dv", "ok", itemN=1, field="chave_acesso", observed="5", expected="5"),
                achado("destino-cadastro", "atencao", field="destino", observed="Sarandi", expected="Maringá"),
                achado(REMESSA, "erro", itemN=2), achado(REMESSA, "erro", itemN=1),
                achado("regra-que-sumiu", "a_verificar"),
                achado("situacao-sefaz", "ok")])
        base.update(cols)
        return self.nota(**base)

    def test_detalhe_completo(self):
        nid = self.completa()
        d = self.chamar("GET", "notes/" + nid)
        self.assertEqual(set(d), (set(DTOS["NoteRowDTO"]) | set(DTOS["NoteDetailDTO"])) - {"(NoteRowDTO)"})
        self.assertEqual(
            {k: d[k] for k in ("id", "number", "series", "model", "key", "direction", "issuedAt", "counterpart",
                               "counterpartCnpj", "cfop", "total", "status", "verdict", "natureOfOperation",
                               "protocol", "service", "nfse")},
            {"id": nid, "number": "77", "series": "3", "model": "55", "key": "5" * 44, "direction": "entrada",
             "issuedAt": "2026-10-21T02:30:00.000Z", "counterpart": ACO[1], "counterpartCnpj": ACO[0],
             "cfop": "5102", "total": 100.5, "status": "erro", "verdict": "credito_em_risco",
             "natureOfOperation": "VENDA", "protocol": "141", "service": None, "nfse": None})
        self.assertEqual(d["emitter"], {"name": ACO[1], "cnpj": ACO[0], "city": "Maringá", "uf": "PR", "crt": "3"})
        self.assertEqual(d["recipient"], {"name": "Móveis Exemplo", "cnpj": "11222333000181", "city": "Sarandi",
                                          "uf": "PR"})
        self.assertEqual(d["taxes"], {"vBc": 100.0, "vIcms": 12.0, "vPis": 0.65, "vCofins": 3.0, "vIbs": 0.1,
                                      "vCbs": 0.9})
        self.assertEqual([i["n"] for i in d["items"]], [1, 2])
        self.assertEqual(d["items"][1], {
            "n": 2, "code": "B", "description": "Segundo", "ncm": "9401", "cfop": "6912", "qty": 1.5,
            "unitValue": 2.345, "total": 3.52, "cstIcms": "00", "vIcms": 0.42, "cstIbsCbs": "410",
            "cClassTrib": "000001", "vIbs": 0.01, "vCbs": 0.09})
        self.assertIsNone(d["items"][0]["cstIcms"])

    def test_verificacoes_ordenadas_com_ok_repetido_uma_vez(self):
        d = self.chamar("GET", "notes/" + self.completa())
        self.assertEqual([(c["severity"], c["ruleCode"], c["itemNumber"]) for c in d["checks"]], [
            ("erro", REMESSA, 1), ("erro", REMESSA, 2), ("atencao", "destino-cadastro", None),
            ("a_verificar", "regra-que-sumiu", None), ("ok", "situacao-sefaz", None), ("ok", "chave-dv", 1)])
        self.assertEqual(set(d["checks"][0]), set(DTOS["FindingDTO"]))
        # "findings" são as verificações sem os ok, sem juntar por regra
        self.assertEqual(d["findings"], [
            {"rule": REMESSA, "title": "cClassTrib errado em remessa", "severity": "erro"},
            {"rule": REMESSA, "title": "cClassTrib errado em remessa", "severity": "erro"},
            {"rule": "destino-cadastro", "title": d["checks"][2]["title"], "severity": "atencao"},
            {"rule": "regra-que-sumiu", "title": "regra-que-sumiu", "severity": "a_verificar"}])
        self.assertIn('<!-- det nItem="2" -->', d["checks"][1]["xmlSnippet"])

    def test_ok_repetido_nao_esconde_o_que_vem_depois(self):
        d = self.chamar("GET", "notes/" + self.nota(items=[{}, {}, {}], findings=[
            achado("chave-dv", "ok", itemN=1), achado("chave-dv", "ok", itemN=2),
            achado("destino-cadastro", "ok", itemN=3)]))
        self.assertEqual([(c["ruleCode"], c["itemNumber"]) for c in d["checks"]],
                         [("chave-dv", 1), ("destino-cadastro", 3)])

    def test_entrada_com_erro_traz_mensagem_e_explicacao_da_carta_de_correcao(self):
        d = self.chamar("GET", "notes/" + self.completa())
        self.assertIn("Recebemos a NF-e nº 77, série 3, emitida em 20/10/2026.", d["supplierMessage"])
        self.assertIn("Chave de acesso: " + "5" * 44, d["supplierMessage"])
        self.assertIn(fiscal_acoes.CCE_EXPLICACAO, d["supplierMessage"])
        self.assertEqual(d["cceNote"], fiscal_acoes.CCE_EXPLICACAO)

    def test_saida_sem_mensagem_e_erro_so_de_conferir_sem_explicacao(self):
        d = self.chamar("GET", "notes/" + self.completa(direction="saida"))
        self.assertIsNone(d["supplierMessage"])
        self.assertEqual(d["counterpart"], "Móveis Exemplo")
        self.assertEqual(d["cceNote"], fiscal_acoes.CCE_EXPLICACAO)
        d = self.chamar("GET", "notes/" + self.nota(findings=[
            achado("chave-dv", "erro"), achado(REMESSA, "atencao")]))
        self.assertIsNone(d["cceNote"])
        self.assertNotIn(fiscal_acoes.CCE_EXPLICACAO, d["supplierMessage"])
        limpa = self.chamar("GET", "notes/" + self.nota())
        self.assertEqual((limpa["checks"], limpa["findings"], limpa["items"], limpa["cfop"], limpa["supplierMessage"],
                          limpa["cceNote"], limpa["protocol"]), ([], [], [], "", None, None, None))

    def test_nfse_traz_os_dados_guardados_e_o_resumo(self):
        dados = {"serviceCode": "170101", "description": "Consultoria", "issRate": 2.5, "issValue": 25,
                 "issRetention": "1", "competence": "2026-10-01"}
        d = self.chamar("GET", "notes/" + self.nota(model="NFSE", nfse=json.dumps(dados)))
        self.assertEqual(d["nfse"], dados)
        self.assertEqual(d["service"]["retained"], False)
        self.assertEqual(d["service"]["competence"], "2026-10-01")
        ruim = self.chamar("GET", "notes/" + self.nota(model="NFSE", nfse="{quebrado"))
        self.assertEqual((ruim["nfse"], ruim["service"]), (None, None))

    def test_nota_inexistente(self):
        self.assertEqual(self.erro(404, "GET", "notes/nao-existe"), SEM_NOTA)
        self.assertIn("max param length", self.erro(414, "GET", "notes/" + "x" * 101))

    def test_load_note_para_o_pdf(self):
        nid = self.completa(cancelled=1)
        c = fiscal_notas.load_note(self.db, nid)
        self.assertEqual(set(c), {"doc", "checks"})
        d = c["doc"]
        self.assertEqual((d["id"], d["total"], d["vBc"], d["vProd"]), (nid, 100.5, 100.0, 0.0))
        self.assertIs(d["cancelled"], True)
        self.assertIn("<NFe>", d["xml"])
        self.assertEqual([(i["n"], i["total"], i["hasIbsCbs"]) for i in d["items"]],
                         [(1, 0.0, False), (2, 3.52, True)])
        self.assertIs(d["items"][1]["hasIbsCbs"], True)
        self.assertEqual([f["ruleCode"] for f in d["findings"]][:3], ["chave-dv", "chave-dv", "destino-cadastro"])
        self.assertEqual(len(d["findings"]), 7)
        self.assertEqual(len(c["checks"]), 6)
        self.assertIsNone(fiscal_notas.load_note(self.db, "nao"))


# ---------- painel ----------

class PainelTests(Leituras):
    def painel(self, **q):
        return self.chamar("GET", "dashboard", q=self.q(**q))

    def test_totais_barras_erros_e_ultima_auditoria(self):
        a = self.nota(number="1", status="erro", total=1000, em="2026-10-10T10:00:00-03:00", emissor=ACO,
                      auditedAt=quando("2026-10-22T10:00:00-03:00"),
                      findings=[achado("destino-cadastro", "atencao"), achado(REMESSA, "erro"),
                                achado("chave-dv", "erro")])
        b = self.nota(number="2", status="atencao", total=10000, em="2026-10-12T10:00:00-03:00", direction="saida",
                      recipientName="Comprador", auditedAt=quando("2026-10-21T10:00:00-03:00"),
                      findings=[achado("regra-que-sumiu", "atencao"), achado(REMESSA, "a_verificar")])
        c = self.nota(number="3", status="ok", total=2000, em="2026-10-11T10:00:00-03:00",
                      findings=[achado(REMESSA, "a_verificar"), achado("chave-dv", "ok")])
        self.nota(status="cancelada", total=50, em="2026-10-09T10:00:00-03:00", findings=[achado(REMESSA)])
        self.nota(status="pendente", total=50, em="2026-10-08T10:00:00-03:00")
        self.nota(client=self.outro, status="erro", total=999999, findings=[achado(REMESSA)])
        d = self.painel()
        self.assertEqual(set(d), set(DTOS["DashboardDTO"]))
        self.assertEqual(d["client"], {"id": self.cliente, "name": "Móveis Exemplo"})
        self.assertEqual(d["totals"], {"audited": 5, "ok": 1, "erro": 1, "atencao": 1, "cancelada": 1})
        self.assertEqual([x["number"] for x in d["barcode"]], ["1", "1", "1", "3", "2"])
        self.assertEqual(d["barcode"][2], {
            "id": a, "number": "1", "status": "erro", "issuedAt": "2026-10-10T13:00:00.000Z", "total": 10.0,
            "counterpart": ACO[1], "topFinding": "cClassTrib errado em remessa", "weight": 1})
        self.assertEqual((d["barcode"][3]["id"], d["barcode"][3]["topFinding"], d["barcode"][3]["weight"]),
                         (c, None, 2))
        self.assertEqual((d["barcode"][4]["id"], d["barcode"][4]["topFinding"], d["barcode"][4]["counterpart"],
                          d["barcode"][4]["weight"]), (b, None, "Comprador", 3))
        # a nota cancelada não conta nos erros
        self.assertEqual([(e["code"], e["items"]) for e in d["topErrors"]], [("chave-dv", 1), (REMESSA, 1)])
        self.assertEqual(d["lastAuditAt"], "2026-10-22T13:00:00.000Z")

    def test_quatro_erros_mais_frequentes_empate_pelo_codigo_decrescente(self):
        for regra, vezes in (("zeta", 5), ("alfa", 2), ("beta", 2), ("chave-dv", 3), ("gama", 1)):
            self.nota(status="erro", findings=[achado(regra) for _ in range(vezes)]
                      + [achado(regra, "atencao") for _ in range(9)])
        self.assertEqual(self.painel()["topErrors"], [
            {"code": "zeta", "title": "zeta", "items": 5},
            {"code": "chave-dv", "title": "Chave de acesso válida", "items": 3},
            {"code": "beta", "title": "beta", "items": 2}, {"code": "alfa", "title": "alfa", "items": 2}])

    def test_janela_de_quinze_dias_a_partir_da_nota_mais_recente(self):
        recente = quando("2026-10-20T10:00:00-03:00")
        fora = self.nota(issuedAt=recente - 15 * DIA - 1, total=99_999_900, status="ok",
                         auditedAt=recente + DIA)
        borda = self.nota(issuedAt=recente - 15 * DIA, total=100)
        gemea = self.nota(issuedAt=recente, total=100)
        ultima = self.nota(issuedAt=recente, total=100)
        d = self.painel()
        self.assertEqual([x["id"] for x in d["barcode"]], [borda, gemea, ultima])
        self.assertNotIn(fora, [x["id"] for x in d["barcode"]])
        # a nota de fora segue nos totais, no maior valor (peso das barras) e na última auditoria
        self.assertEqual(d["totals"]["audited"], 4)
        self.assertEqual([x["weight"] for x in d["barcode"]], [1, 1, 1])
        self.assertEqual(d["lastAuditAt"], fiscal_num.iso(recente + DIA))

    def test_pesos_nos_limites(self):
        for total in (100000, 50001, 50000, 15001, 15000, 0):
            self.nota(total=total, number=str(total))
        self.assertEqual({x["number"]: x["weight"] for x in self.painel()["barcode"]},
                         {"100000": 3, "50001": 3, "50000": 2, "15001": 2, "15000": 1, "0": 1})

    def test_maior_valor_nunca_conta_menos_de_um_real(self):
        for total in (60, 51, 50, 16, 15):
            self.nota(total=total, number=str(total))
        self.assertEqual({x["number"]: x["weight"] for x in self.painel()["barcode"]},
                         {"60": 3, "51": 3, "50": 2, "16": 2, "15": 1})

    def test_vereditos_das_duas_direcoes_mesmo_com_filtro(self):
        for direcao, veredito, vezes in (("entrada", "pode_creditar", 3), ("entrada", "credito_em_risco", 1),
                                         ("saida", "corrigir", 2), ("saida", "cancelada", 1),
                                         ("saida", "pode_creditar", 1), ("entrada", "", 1)):
            for _ in range(vezes):
                self.nota(direction=direcao, verdict=veredito, status="ok")
        esperado = {"entradas": {"pode_creditar": 3, "credito_em_risco": 1, "nao_creditar": 0},
                    "saidas": {"correta": 0, "corrigir": 2, "cancelar_reemitir": 0, "cancelada": 1}}
        for direcao, auditadas in (("all", 9), ("entrada", 5), ("saida", 4)):
            d = self.painel(direction=direcao)
            self.assertEqual(d["verdicts"], esperado)
            self.assertEqual(d["totals"]["audited"], auditadas)

    def test_direcao_filtra_totais_barras_erros_e_janela(self):
        self.nota(direction="entrada", status="erro", total=100, em="2026-01-01T10:00:00-03:00",
                  findings=[achado("chave-dv")], auditedAt=quando("2026-01-02T10:00:00-03:00"))
        self.nota(direction="saida", status="ok", total=900000, em="2026-10-01T10:00:00-03:00",
                  findings=[achado(REMESSA)], auditedAt=quando("2026-10-02T10:00:00-03:00"))
        d = self.painel(direction="entrada")
        self.assertEqual(d["totals"], {"audited": 1, "ok": 0, "erro": 1, "atencao": 0, "cancelada": 0})
        self.assertEqual([x["weight"] for x in d["barcode"]], [3])
        self.assertEqual([e["code"] for e in d["topErrors"]], ["chave-dv"])
        self.assertEqual(d["lastAuditAt"], "2026-01-02T13:00:00.000Z")

    def test_periodo_e_aceito_e_ignorado(self):
        self.nota()
        for q in ({"from": "2030-01-01", "to": "2030-01-02"}, {"from": "2026-13-01"}):
            self.assertEqual(self.painel(**q)["totals"]["audited"], 1)

    def test_carteira_vazia(self):
        d = self.painel()
        self.assertEqual(d["totals"], {"audited": 0, "ok": 0, "erro": 0, "atencao": 0, "cancelada": 0})
        self.assertEqual((d["barcode"], d["topErrors"], d["lastAuditAt"]), ([], [], None))
        self.assertEqual(d["verdicts"], {
            "entradas": {"pode_creditar": 0, "credito_em_risco": 0, "nao_creditar": 0},
            "saidas": {"correta": 0, "corrigir": 0, "cancelar_reemitir": 0, "cancelada": 0}})


# ---------- resumo de NFS-e ----------

def servico(**campos) -> str:
    base = {"serviceValue": 0, "issValue": 0, "issRetention": "1", "retPis": 0, "retCofins": 0, "retIrrf": 0,
            "retCsll": 0, "retCp": 0}
    return json.dumps({**base, **campos})


class NfseTests(Leituras):
    def resumo(self, **q):
        return self.chamar("GET", "nfse/summary", q=self.q(**q))

    def test_soma_servicos_iss_e_retencoes(self):
        self.nota(model="NFSE", direction="saida", status="erro",
                  nfse=servico(serviceValue=1000, issValue=50, issRetention="2", retPis=1, retCofins=2, retIrrf=3,
                               retCsll=4, retCp=5))
        self.nota(model="NFSE", nfse=servico(serviceValue=200.5, issValue=4.01, issRetention="3", retCp=0.5))
        self.nota(model="NFSE", nfse=servico(serviceValue=100, issValue=2))
        self.nota(model="NFSE", status="cancelada", nfse=servico(serviceValue=9999, issValue=999))
        self.nota(model="55", status="erro", nfse=servico(serviceValue=7777))
        self.nota(model="NFSE", client=self.outro, nfse=servico(serviceValue=5555))
        s = self.resumo()
        self.assertEqual(set(s), set(DTOS["NfseSummaryDTO"]))
        self.assertEqual((s["notes"], s["withError"], s["prestadas"], s["tomadas"]), (3, 1, 1, 2))
        self.assertAlmostEqual(s["serviceValue"], 1300.5)
        self.assertAlmostEqual(s["issValue"], 56.01)
        self.assertAlmostEqual(s["issRetained"], 54.01)
        self.assertAlmostEqual(s["federalRetained"], 15.5)

    def test_sem_dados_conta_a_nota_e_nulo_vale_zero(self):
        self.nota(model="NFSE", status="erro", nfse=None)
        self.nota(model="NFSE", nfse="{quebrado")
        self.nota(model="NFSE", nfse="[1]")
        self.nota(model="NFSE", nfse=servico(serviceValue=None, issValue=10, retPis=None))
        s = self.resumo()
        self.assertEqual((s["notes"], s["withError"], s["serviceValue"], s["issValue"], s["federalRetained"]),
                         (4, 1, 0, 10, 0))

    def test_campo_que_falta_vira_nulo_como_no_javascript(self):
        self.nota(model="NFSE", nfse=json.dumps({"serviceValue": 10}))
        s = self.resumo()
        self.assertEqual((s["serviceValue"], s["issValue"], s["federalRetained"], s["issRetained"]), (10, None, None, 0))

    def test_periodo_direcao_e_erros(self):
        self.nota(model="NFSE", em="2026-09-30T23:00:00-03:00", nfse=servico(serviceValue=1))
        self.nota(model="NFSE", em="2026-10-01T00:00:00-03:00", direction="saida", nfse=servico(serviceValue=2))
        self.assertEqual(self.resumo(**{"from": "2026-10-01"})["serviceValue"], 2)
        self.assertEqual(self.resumo(to="2026-09-30")["serviceValue"], 1)
        self.assertEqual(self.resumo(direction="entrada")["serviceValue"], 1)
        self.assertEqual(self.resumo(direction="all")["notes"], 2)
        self.assertEqual(self.erro(400, "GET", "nfse/summary", q=self.q(to="2026-13-01")), DATA_RUIM)
        self.assertEqual(self.resumo(**{"from": "2030-01-01"}), {
            "notes": 0, "withError": 0, "serviceValue": 0, "issValue": 0, "issRetained": 0, "federalRetained": 0,
            "prestadas": 0, "tomadas": 0})


class EscopoTests(Leituras):
    def test_escopo_das_leituras(self):
        for rota in ("dashboard", "nfse/summary"):
            with self.subTest(rota):
                self.assertEqual(self.erro(400, "GET", rota), ESCOLHA)
                self.assertEqual(self.erro(400, "GET", rota, q={"clientId": ""}), ESCOLHA)
                self.assertEqual(self.erro(400, "GET", rota, q={"clientId": 5}), INVALIDO)
                self.assertEqual(self.erro(400, "GET", rota, q=self.q(direction="x")), INVALIDO)
                self.assertEqual(self.erro(404, "GET", rota, q={"clientId": "nao"}), SEM_CLIENTE)
        self.assertEqual(self.erro(400, "GET", "credits"), ESCOLHA)
        self.assertEqual(self.erro(404, "GET", "credits", q={"clientId": "nao"}), SEM_CLIENTE)


# ---------- créditos ----------

class CreditosTests(Leituras):
    def creditos(self, **q):
        return self.chamar("GET", "credits", q=self.q(**q))

    def credito(self, veredito, emissor, em, ibs, cbs, **cols):
        return self.nota(verdict=veredito, emissor=emissor, em=em, vIbs=round(ibs * 100), vCbs=round(cbs * 100), **cols)

    def cenario(self):
        self.credito("pode_creditar", ACO, "2026-10-05T12:00:00-03:00", 10, 40)
        self.credito("pode_creditar", ACO, "2026-10-20T12:00:00-03:00", 5, 20)
        self.credito("credito_em_risco", ESPUMA, "2026-09-15T12:00:00-03:00", 7, 33, status="erro")
        self.credito("nao_creditar", ESPUMA, "2026-10-02T12:00:00-03:00", 1, 2, status="cancelada", model="57")
        self.credito("", ACO, "2026-10-03T12:00:00-03:00", 99, 99, status="pendente")
        self.credito("correta", ACO, "2026-10-04T12:00:00-03:00", 500, 500, direction="saida")
        self.credito("pode_creditar", ACO, "2026-10-04T12:00:00-03:00", 700, 700, client=self.outro)

    def test_totais_por_veredito_e_notas_sem_auditoria(self):
        self.cenario()
        c = self.creditos()
        self.assertEqual(set(c), set(DTOS["CreditsDTO"]))
        self.assertEqual((c["totals"], c["notAudited"], c["group"]),
                         ({"pode": 75, "risco": 40, "nao": 3}, 1, "forn"))

    def test_por_fornecedor_do_maior_para_o_menor(self):
        self.cenario()
        self.assertEqual(self.creditos(group="forn")["rows"], [
            {"key": ACO[0], "label": ACO[1], "notes": 2, "ibs": 15, "cbs": 60, "pode": 2, "risco": 0, "nao": 0},
            {"key": ESPUMA[0], "label": ESPUMA[1], "notes": 2, "ibs": 8, "cbs": 35, "pode": 0, "risco": 1, "nao": 1}])
        self.assertEqual(set(self.creditos()["rows"][0]), set(DTOS["CreditRowDTO"]))

    def test_fornecedor_com_dois_nomes_empate_e_so_sem_auditoria(self):
        b, a = (cnpj("555555550001"), "Zeta Ltda"), (cnpj("444444440001"), "Quatro")
        self.credito("pode_creditar", b, "2026-10-01T12:00:00-03:00", 1, 1)
        self.credito("nao_creditar", (b[0], "Beta Antiga"), "2026-10-02T12:00:00-03:00", 0, 0)
        self.credito("pode_creditar", a, "2026-10-03T12:00:00-03:00", 2, 0)
        self.credito("", ACO, "2026-10-03T12:00:00-03:00", 9, 9)
        linhas = self.creditos()["rows"]
        self.assertEqual([(r["key"], r["label"], r["notes"]) for r in linhas],
                         [(a[0], "Quatro", 1), (b[0], "Beta Antiga", 2)])

    def test_mesmo_veredito_em_dois_nomes_do_fornecedor_soma(self):
        for nome, vezes in (("Antigo", 2), ("Novo", 1)):
            for _ in range(vezes):
                self.credito("credito_em_risco", (ACO[0], nome), "2026-10-05T12:00:00-03:00", 1, 1)
        linha = self.creditos()["rows"][0]
        self.assertEqual((linha["label"], linha["notes"], linha["risco"], linha["ibs"]), ("Antigo", 3, 3, 3))

    def test_centavos_arredondados_depois_da_soma(self):
        for ibs, cbs in ((0.1, 0.7), (0.2, 0.1), (0.07, 0.01)):
            self.credito("pode_creditar", ACO, "2026-10-05T12:00:00-03:00", ibs, cbs)
        c = self.creditos()
        self.assertEqual(c["totals"]["pode"], 1.18)
        self.assertEqual((c["rows"][0]["ibs"], c["rows"][0]["cbs"]), (0.37, 0.81))
        mes = self.creditos(group="mes")["rows"][0]
        self.assertEqual((mes["ibs"], mes["cbs"]), (0.37, 0.81))

    def test_por_mes_do_mais_recente_para_o_mais_antigo(self):
        self.cenario()
        c = self.creditos(group="mes")
        self.assertEqual((c["group"], c["totals"]["pode"]), ("mes", 75))
        self.assertEqual(c["rows"], [
            {"key": "2026-10", "label": "out/2026", "notes": 3, "ibs": 16, "cbs": 62, "pode": 2, "risco": 0, "nao": 1},
            {"key": "2026-09", "label": "set/2026", "notes": 1, "ibs": 7, "cbs": 33, "pode": 0, "risco": 1, "nao": 0}])

    def test_meses_de_brasilia_virada_de_ano_e_mes_vazio_fora(self):
        self.credito("pode_creditar", ACO, "2025-11-30T23:59:59.999-03:00", 1, 0)
        self.credito("pode_creditar", ACO, "2025-12-01T00:00:00-03:00", 2, 0)
        self.credito("pode_creditar", ACO, "2026-02-28T23:59:59.999-03:00", 4, 0)
        self.credito("", ACO, "2026-03-10T12:00:00-03:00", 8, 0)
        self.credito("pode_creditar", ACO, "2026-04-01T02:59:59.999Z", 16, 0)   # ainda março em Brasília
        linhas = self.creditos(group="mes")["rows"]
        self.assertEqual([(r["key"], r["label"], r["ibs"]) for r in linhas], [
            ("2026-03", "mar/2026", 16), ("2026-02", "fev/2026", 4), ("2025-12", "dez/2025", 2),
            ("2025-11", "nov/2025", 1)])

    def test_no_maximo_os_24_meses_mais_recentes(self):
        meses = [(2024 + i // 12, i % 12 + 1) for i in range(30)]
        for ano, mes in meses:
            self.credito("pode_creditar", ACO, "%d-%02d-15T12:00:00-03:00" % (ano, mes), 1, 0)
        c = self.creditos(group="mes")
        self.assertEqual([r["key"] for r in c["rows"]], ["%d-%02d" % m for m in reversed(meses[6:])])
        self.assertEqual(c["rows"][0]["label"], "jun/2026")
        self.assertEqual(c["totals"]["pode"], 30)   # os totais não têm esse limite

    def test_os_nomes_dos_doze_meses(self):
        for mes in range(1, 13):
            self.credito("pode_creditar", ACO, "2026-%02d-15T12:00:00-03:00" % mes, 1, 0)
        self.assertEqual([r["label"][:3] for r in reversed(self.creditos(group="mes")["rows"])],
                         "jan fev mar abr mai jun jul ago set out nov dez".split())

    def test_ultimo_mes_do_ano_9999_nao_derruba(self):
        self.credito("pode_creditar", ACO, "9999-12-15T12:00:00-03:00", 1, 0)
        self.assertEqual([r["key"] for r in self.creditos(group="mes")["rows"]], ["9999-12"])

    def test_veredito_que_nao_e_de_entrada_soma_sem_repartir(self):
        self.credito("correta", ACO, "2026-10-05T12:00:00-03:00", 1, 2)
        linha = {"key": ACO[0], "label": ACO[1], "notes": 1, "ibs": 1, "cbs": 2, "pode": 0, "risco": 0, "nao": 0}
        c = self.creditos()
        self.assertEqual((c["rows"], c["totals"]), ([linha], {"pode": 0, "risco": 0, "nao": 0}))

    def test_periodo_limita_e_direcao_e_ignorada(self):
        self.cenario()
        so = self.creditos(**{"from": "2026-10-01", "to": "2026-10-31"})
        self.assertEqual(so["totals"], {"pode": 75, "risco": 0, "nao": 3})
        mes = self.creditos(group="mes", to="2026-09-30")
        self.assertEqual([r["key"] for r in mes["rows"]], ["2026-09"])
        # "direction" não faz parte do esquema desta rota: qualquer valor é ignorado
        for direcao in ("saida", "lixo"):
            self.assertEqual(self.creditos(direction=direcao)["totals"]["pode"], 75)

    def test_cliente_sem_notas_e_parametros_invalidos(self):
        for grupo in ("forn", "mes"):
            self.assertEqual(self.creditos(group=grupo), {
                "totals": {"pode": 0, "risco": 0, "nao": 0}, "notAudited": 0, "group": grupo, "rows": []})
        for q in ({"group": "ano"}, {"group": ""}, {"from": "ontem"}, {"clientId": "x" * 101}):
            self.assertEqual(self.erro(400, "GET", "credits", q=self.q(**q)), INVALIDO)
        self.assertEqual(self.erro(400, "GET", "credits", q=self.q(**{"from": "2026-00-01"})), DATA_RUIM)
        self.assertEqual(self.erro(400, "GET", "credits", q={"group": "mes"}), ESCOLHA)

    def test_exige_a_permissao_creditos(self):
        self.erro(403, "GET", "credits", q=self.q(), ctx=self.analista(["inicio", "notas"]))


# ---------- diagnóstico por regras ----------

HIBRIDO = ("Depende de quanto do seu faturamento vai para empresas do regime regular e de quanto você compra com "
           "crédito. Abra o Simulador do Simples: em 7 etapas ele compara o imposto mensal e o crédito que seus "
           "clientes ganham no Híbrido (LC 214/2025, art. 41).")


class DiagnosticoTests(Leituras):
    def perguntar(self, pergunta, **corpo):
        r = self.chamar("POST", "ia/ask", b={"clientId": self.cliente, "question": pergunta, **corpo})
        self.assertEqual(set(r), {"answer", "mode"})
        self.assertEqual(r["mode"], "regras")
        return r["answer"]

    def cenario(self):
        for nome, vezes in (("Carlos", 1), ("Bia", 3), ("Ana", 1), ("Duda", 2)):
            for _ in range(vezes):
                self.nota(status="erro", emitterName=nome, findings=[achado(REMESSA), achado(REMESSA)])
        self.nota(status="atencao", findings=[achado(REMESSA, "atencao"), achado("chave-dv"),
                                              achado("destino-cadastro", "atencao")])
        self.nota(status="erro", direction="saida", emitterName="Eu mesmo", findings=[achado("zzz-sem-regra")] * 3)
        self.nota(status="cancelada", findings=[achado("chave-dv")] * 50)
        self.nota(status="ok", findings=[achado("chave-dv", "a_verificar")] * 50)
        self.nota(client=self.outro, status="erro", emitterName="De fora", findings=[achado("chave-dv")] * 50)

    def test_resumo_com_os_dois_erros_mais_frequentes(self):
        self.cenario()
        self.assertEqual(self.perguntar("Como estou?"), (
            "Analisei as 11 notas da Móveis Exemplo: 8 com erro, 1 com atenção e 1 canceladas. Os erros mais "
            "frequentes são “cClassTrib errado em remessa” (14 itens) e “undefined” (3 itens). Quer que eu detalhe "
            "alguma delas?"))

    def test_resumo_com_um_erro_so_e_sem_erro(self):
        self.assertEqual(self.perguntar("resumo"), (
            "Analisei as 0 notas da Móveis Exemplo: 0 com erro, 0 com atenção e 0 canceladas. Nenhum erro "
            "encontrado."))
        self.nota(status="erro", findings=[achado("chave-dv")])
        self.assertEqual(self.perguntar("resumo"), (
            "Analisei as 1 notas da Móveis Exemplo: 1 com erro, 0 com atenção e 0 canceladas. Os erros mais "
            "frequentes são “Chave de acesso válida” (1 itens). Quer que eu detalhe alguma delas?"))

    def test_erros_empatados_saem_pelo_codigo_crescente(self):
        # no diagnóstico (agrupado por regra e gravidade) o empate sai crescente; no painel, decrescente
        self.nota(status="erro", findings=[achado(r) for r in ("chave-dv", "destino-cadastro", REMESSA)])
        titulos = dict(self.db.execute("SELECT code, title FROM Rule").fetchall())
        self.assertIn("“%s” (1 itens) e “%s” (1 itens)" % (titulos[REMESSA], titulos["chave-dv"]),
                      self.perguntar("resumo"))

    def test_remessa_conta_os_itens_e_explica_a_regra(self):
        self.cenario()
        regra = fiscal_db.one(self.db, "SELECT * FROM Rule WHERE code = ?", (REMESSA,))
        for pergunta in ("O que é cClassTrib?", "Nota de REMESSA", "como corrigir meu fornecedor"):
            self.assertEqual(self.perguntar(pergunta), (
                "14 itens têm cClassTrib errado em remessa. %s Como corrigir: no ERP, associe o CFOP de remessa ao "
                "CST 410 e cClassTrib 410999. Base: %s." % (regra["description"], regra["legalBasis"])), pergunta)

    def test_troca_so_a_primeira_marca_e_conta_a_gravidade_com_mais_itens(self):
        self.db.execute("UPDATE Rule SET how = '{cfop} {cfop} {cst} {cst} {esperado} {esperado}', active = 0"
                        " WHERE code = ?", (REMESSA,))
        self.nota(findings=[achado(REMESSA, "atencao")] * 3 + [achado(REMESSA, "erro")])
        r = self.perguntar("remessa")
        self.assertTrue(r.startswith("3 itens têm"), r)   # a regra desligada ainda responde
        self.assertIn("Como corrigir: de remessa {cfop} 410 {cst} 410999 {esperado} Base:", r)

    def test_remessa_sem_nenhum_achado(self):
        self.assertTrue(self.perguntar("remessa").startswith("0 itens têm cClassTrib errado em remessa. "))

    def test_regra_de_remessa_apagada(self):
        self.db.execute("DELETE FROM Rule WHERE code = ?", (REMESSA,))
        self.assertEqual(self.perguntar("remessa"),
                         "A regra de cClassTrib em remessa está desativada neste escritório.")

    def test_regime_hibrido(self):
        for pergunta in ("Vale a pena o híbrido?", "HÍBRIDO", "hibrido", "sou do Simples", "vale?"):
            self.assertEqual(self.perguntar(pergunta), HIBRIDO, pergunta)

    def test_piores_fornecedores_tres_empate_pelo_nome_decrescente(self):
        self.assertEqual(self.perguntar("fornecedor"), "Nenhum fornecedor com notas com erro nesta carteira.")
        self.cenario()
        self.assertEqual(self.perguntar("Qual FORNECEDOR erra mais?"), (
            "Os fornecedores com mais notas com erro são Bia (3), Duda (2), Carlos (1). Na Auditoria, a visão por "
            "fornecedor mostra a distribuição completa."))

    def test_corpo_e_cliente_invalidos(self):
        bom = {"clientId": self.cliente, "question": "oi"}
        for corpo in (None, [], "x", {}, {"question": "oi"}, {"clientId": self.cliente},
                      {**bom, "clientId": 1}, {**bom, "clientId": None}, {**bom, "question": ""},
                      {**bom, "question": 1}, {**bom, "question": "x" * 501},
                      {**bom, "question": "\U0001f600" * 501}):
            with self.subTest(corpo=str(corpo)[:60]):
                self.assertEqual(self.erro(400, "POST", "ia/ask", b=corpo), INVALIDO)
        self.perguntar("x" * 500)
        self.perguntar("\U0001f600" * 500)   # o limite conta caracteres, como o zod 4
        self.perguntar("\ud800")
        self.perguntar(" ", extra=1)
        self.assertEqual(self.erro(400, "POST", "ia/ask", b={**bom, "clientId": ""}), ESCOLHA)
        self.assertEqual(self.erro(400, "POST", "ia/ask", b={**bom, "clientId": "x" * 101}), "Cliente inválido.")
        self.assertEqual(self.erro(404, "POST", "ia/ask", b={**bom, "clientId": "nao"}), SEM_CLIENTE)

    def test_funcao_publica(self):
        c = fiscal_db.one(self.db, "SELECT * FROM Client WHERE id = ?", (self.cliente,))
        self.assertEqual(fiscal_diag.answer_question(self.db, c, "híbrido"), {"answer": HIBRIDO, "mode": "regras"})

    def test_perguntar_nao_muda_a_revisao_e_exige_a_permissao(self):
        antes = fiscal_db.read_rev()
        self.perguntar("oi")
        self.assertEqual(fiscal_db.read_rev(), antes)
        self.erro(403, "POST", "ia/ask", b={"clientId": self.cliente, "question": "oi"},
                  ctx=self.analista(["inicio"]))


if __name__ == "__main__":
    unittest.main()
