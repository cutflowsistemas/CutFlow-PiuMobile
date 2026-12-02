"""Cadastros do Fiscal: clientes, consulta de CNPJ, usuários e perfis (Gestão), avisos e apagar dados.

Porte de clients.test.ts ("cadastro de clientes"), admin.test.ts, team.test.ts, hardening.test.ts (6.3) e
pipeline.test.ts ("avisos lidos por usuário"). "Outro escritório" do original vira id inexistente. A consulta de CNPJ
nunca sai para a rede.
"""
import io
import json
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from fiscal_apoio import FiscalTest, cnpj, fiscal_db, fiscal_perm, usuarios

import fiscal_avisos
import fiscal_cnpj
import fiscal_jobs
import fiscal_wipe

INVALIDO = "Dados inválidos."
SEM_ACESSO = "Seu perfil não tem acesso a esta área."
SO_ADMIN = "Só administradores do escritório podem fazer isso."
DIGITE = "Digite APAGAR para confirmar."
SEM_CLIENTE = "Cliente não encontrado."
NO_CUTFLOW = "Nome, usuário e senha são alterados no módulo Usuários do Piu Core."
DONO = "Só o dono do escritório altera a própria conta."
PROPRIA = "Você não pode desativar nem mudar o papel da própria conta."
DONO_FIXO = "A conta do dono do escritório não pode ser desativada nem mudar de papel."
ESCOLHA_PERFIL = "Escolha o perfil do analista."
SEM_PERFIL = "Perfil não encontrado."
SEM_USUARIO = "Usuário não encontrado."
NOME_REPETIDO = "Já existe um perfil com este nome."
CNPJ_RUIM = "CNPJ inválido. Confira os números."
CNPJ_SUMIDO = "CNPJ não encontrado na Receita. Preencha os dados à mão."
CNPJ_FORA = "A consulta de CNPJ está fora do ar. Preencha os dados à mão."

EMPRESA = cnpj("556677880001")
FILIAL = cnpj("556677880002")
NOVA = cnpj("445566770001")


class Base(FiscalTest):
    """Sem os ganchos dos outros módulos do Fiscal, e com a rede fechada."""

    def setUp(self):
        for alvo in (mock.patch.object(fiscal_db, "HOOKS", ()),
                     mock.patch("urllib.request.urlopen", side_effect=AssertionError("teste não usa a rede"))):
            alvo.start()
            self.addCleanup(alvo.stop)
        super().setUp()

    def conta(self, tabela, onde="1", *args) -> int:
        return self.db.execute("SELECT COUNT(*) FROM %s WHERE %s" % (tabela, onde), args).fetchone()[0]

    def linha(self, tabela, row_id) -> dict:
        return fiscal_db.one(self.db, "SELECT * FROM %s WHERE id = ?" % tabela, (row_id,))

    def avisos(self) -> list:
        return fiscal_db.rows(self.db, "SELECT type, title, message, severity, userId, link FROM Notification ORDER BY rowid")


# --------------------------------------------------------------------------------------------------------------- CNPJ

class CnpjTests(unittest.TestCase):
    def test_so_digitos(self):
        self.assertEqual(fiscal_cnpj.only_digits("11.222.333/0001-81"), "11222333000181")
        self.assertEqual(fiscal_cnpj.only_digits(" a1\n2b "), "12")
        self.assertEqual(fiscal_cnpj.only_digits("١٢3"), "3")   # \d do JavaScript é só 0-9
        self.assertEqual(fiscal_cnpj.only_digits(""), "")

    def test_validos(self):
        for v in ("11222333000181", "11.222.333/0001-81", EMPRESA, FILIAL, "00000000000191"):
            self.assertTrue(fiscal_cnpj.cnpj_valido(v), v)

    def test_invalidos(self):
        casos = ["", "1122233300018", "112223330001810", "11222333000182", "11222333000191", "abc"]
        casos += [d * 14 for d in "0123456789"]
        for v in casos:
            self.assertFalse(fiscal_cnpj.cnpj_valido(v), v)

    def test_cada_digito_verificador_e_conferido(self):
        bom = "11222333000181"
        for pos in (12, 13):
            for d in "0123456789":
                if d != bom[pos]:
                    self.assertFalse(fiscal_cnpj.cnpj_valido(bom[:pos] + d + bom[pos + 1:]), (pos, d))

    def test_todas_as_posicoes_entram_na_conta(self):
        for base in ("123456789123", "987654321987", "314159265358", "271828182845", "999999999991"):
            self.assertTrue(fiscal_cnpj.cnpj_valido(cnpj(base)), base)

    def test_primeiro_digito_errado_com_o_segundo_coerente(self):
        bom = "11222333000181"
        for d in "012345679":   # o certo é 8
            resto = sum(int(x) * w for x, w in zip(bom[:12] + d, (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))) % 11
            self.assertFalse(fiscal_cnpj.cnpj_valido(bom[:12] + d + str(0 if resto < 2 else 11 - resto)), d)

    def test_resto_menor_que_dois_vira_zero(self):
        # procura um CNPJ de cada resto (0 e 1) para o primeiro dígito
        achados = set()
        for n in range(1, 400):
            base = "%012d" % (n * 10000 + 1)
            resto = sum(int(d) * w for d, w in zip(base, (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))) % 11
            if resto < 2 and resto not in achados:
                achados.add(resto)
                completo = cnpj(base)
                self.assertEqual(completo[12], "0")
                self.assertTrue(fiscal_cnpj.cnpj_valido(completo), completo)
        self.assertEqual(achados, {0, 1})


RECEITA = {"razao_social": "EMPRESA EXEMPLO LTDA", "nome_fantasia": "Exemplo", "municipio": "MARINGA",
           "codigo_municipio_ibge": 4115200, "uf": "PR", "cnae_fiscal": 4711301, "opcao_pelo_simples": True,
           "opcao_pelo_mei": False, "descricao_situacao_cadastral": "ATIVA", "socios": ["não sai"]}


class Receita:
    """No lugar do urlopen: guarda o pedido e responde o que o teste mandar."""

    def __init__(self, corpo=None, status=200, erro=None):
        self.corpo, self.status, self.erro, self.pedidos = RECEITA if corpo is None else corpo, status, erro, []

    def __call__(self, pedido, timeout=None):
        self.pedidos.append((pedido, timeout))
        if self.erro:
            raise self.erro
        if self.status >= 300:
            raise urllib.error.HTTPError(pedido.full_url, self.status, "x", {}, io.BytesIO(b"{}"))
        cru = self.corpo if isinstance(self.corpo, bytes) else json.dumps(self.corpo).encode("utf-8")
        return io.BytesIO(cru)


class ConsultaCnpjTests(Base):
    def test_so_o_cnpj_sai_com_10_segundos_e_sem_dado_de_ninguem(self):
        r = Receita()
        fiscal_cnpj.lookup_cnpj(EMPRESA, r)
        (pedido, timeout), = r.pedidos
        self.assertEqual(pedido.full_url, "https://brasilapi.com.br/api/cnpj/v1/" + EMPRESA)
        self.assertEqual((pedido.get_method(), pedido.data, timeout), ("GET", None, 10))
        self.assertEqual(pedido.header_items(), [("User-agent", "cnpj-lookup")])

    def test_resposta_vira_o_cadastro(self):
        self.assertEqual(fiscal_cnpj.lookup_cnpj(EMPRESA, Receita()), {
            "cnpj": EMPRESA, "name": "EMPRESA EXEMPLO LTDA", "tradeName": "Exemplo", "city": "MARINGA",
            "cityCode": "4115200", "uf": "PR", "cnae": "4711-3/01", "simplesOptante": True,
            "regime": "SIMPLES_NACIONAL", "situacao": "ATIVA"})

    def test_resposta_vazia(self):
        vazio = {"cnpj": EMPRESA, "name": "", "tradeName": None, "city": None, "cityCode": None, "uf": None,
                 "cnae": None, "simplesOptante": None, "regime": "A_DEFINIR", "situacao": None}
        self.assertEqual(fiscal_cnpj.lookup_cnpj(EMPRESA, Receita({})), vazio)
        brancos = {k: "" for k in RECEITA}
        brancos.update(razao_social=None, codigo_municipio_ibge=0, cnae_fiscal=0, opcao_pelo_simples=None)
        self.assertEqual(fiscal_cnpj.lookup_cnpj(EMPRESA, Receita(brancos)), vazio)

    def test_regime(self):
        for simples, mei, optante, regime in (
                (True, True, True, "MEI"), (False, True, False, "MEI"), (None, True, None, "MEI"),
                (False, False, False, "A_DEFINIR"), ("true", "true", None, "A_DEFINIR"), (1, 1, None, "A_DEFINIR"),
                (True, None, True, "SIMPLES_NACIONAL")):
            d = fiscal_cnpj.lookup_cnpj(EMPRESA, Receita({"opcao_pelo_simples": simples, "opcao_pelo_mei": mei}))
            self.assertEqual((d["simplesOptante"], d["regime"]), (optante, regime), (simples, mei))

    def test_cnae_so_formata_sete_digitos(self):
        for cru, saida in ((4711301, "4711-3/01"), ("4711301", "4711-3/01"), (111301, "111301"),
                           ("47113012", "47113012"), ("4711-3/01", "4711-3/01")):
            self.assertEqual(fiscal_cnpj.lookup_cnpj(EMPRESA, Receita({"cnae_fiscal": cru}))["cnae"], saida, cru)

    def test_nao_encontrado(self):
        self.assertIsNone(fiscal_cnpj.lookup_cnpj(EMPRESA, Receita(status=404)))

    def test_fora_do_ar(self):
        for status in (301, 400, 403, 429, 500, 503):
            with self.assertRaises(fiscal_db.ApiError) as pego:
                fiscal_cnpj.lookup_cnpj(EMPRESA, Receita(status=status))
            self.assertEqual((pego.exception.status, str(pego.exception)), (502, CNPJ_FORA), status)

    def test_rota(self):
        r = Receita()
        with mock.patch("urllib.request.urlopen", r):
            d = self.chamar("GET", "cnpj/11.222.333%2F0001-81")
        self.assertEqual((d["cnpj"], d["name"]), ("11222333000181", "EMPRESA EXEMPLO LTDA"))
        self.assertTrue(r.pedidos[0][0].full_url.endswith("/11222333000181"))

    def test_rota_recusa_cnpj_ruim_sem_consultar(self):
        for ruim in ("11111111111111", "123", "abc", "11222333000182"):
            self.assertEqual(self.erro(400, "GET", "cnpj/" + ruim), CNPJ_RUIM)
        urllib.request.urlopen.assert_not_called()

    def test_rota_404_e_502(self):
        for status, esperado, texto in ((404, 404, CNPJ_SUMIDO), (500, 502, CNPJ_FORA)):
            with mock.patch("urllib.request.urlopen", Receita(status=status)):
                self.assertEqual(self.erro(esperado, "GET", "cnpj/" + EMPRESA), texto)

    def test_sem_rede_ou_resposta_ilegivel_e_erro_generico(self):
        # como no original: falha do fetch ou do JSON não é tratada
        for falso in (Receita(erro=urllib.error.URLError("sem rede")), Receita(erro=TimeoutError()),
                      Receita(b"<html>")):
            with mock.patch("urllib.request.urlopen", falso), self.assertLogs("nest.server", "ERROR"):
                self.assertEqual(self.erro(500, "GET", "cnpj/" + EMPRESA), fiscal_db.GENERIC)

    def test_sem_a_permissao_nada_sai(self):
        ctx = self.analista(["clientes", "gestao", "dados.apagar"])
        self.assertEqual(self.erro(403, "GET", "cnpj/" + EMPRESA, ctx=ctx), SEM_ACESSO)
        urllib.request.urlopen.assert_not_called()


# ----------------------------------------------------------------------------------------------------------- clientes

class CadastroClienteTests(Base):
    def corpo(self, **mais) -> dict:
        return {"cnpj": NOVA, "name": "Nova Ltda", "regime": "SIMPLES_NACIONAL", **mais}

    def criar(self, **mais) -> str:
        return self.chamar("POST", "clients", b=self.corpo(**mais))["id"]

    def estabelecimentos(self, cid) -> list:
        return fiscal_db.rows(self.db, "SELECT cnpj, label, isMatriz FROM Establishment WHERE clientId = ?", (cid,))

    def test_cria_com_a_matriz(self):
        out = self.chamar("POST", "clients", b=self.corpo(
            cnpj="%s.%s.%s/%s-%s" % (NOVA[:2], NOVA[2:5], NOVA[5:8], NOVA[8:12], NOVA[12:]), name="  Nova Ltda  ",
            tradeName=" Nova ", city=" Curitiba ", uf=" pr ", cityCode=" 4106902 ", cnae=" 4711-3/01 ", extra="x"))
        self.assertEqual(list(out), ["id"])
        c = self.linha("Client", out["id"])
        self.assertEqual({k: c[k] for k in c if k not in ("id", "createdAt")}, {
            "cnpj": NOVA, "name": "Nova Ltda", "tradeName": "Nova", "regime": "SIMPLES_NACIONAL", "city": "Curitiba",
            "cityCode": "4106902", "uf": "PR", "cnae": "4711-3/01"})
        self.assertEqual(self.estabelecimentos(out["id"]), [{"cnpj": NOVA, "label": "Matriz", "isMatriz": 1}])

    def test_ausente_nulo_e_vazio_viram_nulo(self):
        for i, extra in enumerate(({}, dict.fromkeys(("tradeName", "city", "cityCode", "uf", "cnae")),
                                   dict.fromkeys(("tradeName", "city", "cityCode", "uf", "cnae"), ""),
                                   dict.fromkeys(("tradeName", "city", "cnae"), "   "))):
            cid = self.criar(cnpj=cnpj("9000000%d0001" % i), **extra)
            c = self.linha("Client", cid)
            self.assertEqual([c[k] for k in ("tradeName", "city", "cityCode", "uf", "cnae")], [None] * 5, extra)

    def test_filial_ganha_o_nome_da_cidade_ou_o_numero(self):
        com = self.criar(cnpj=FILIAL, city="Maringá")
        sem = self.criar(cnpj=cnpj("999999990007"))
        self.assertEqual(self.estabelecimentos(com), [{"cnpj": FILIAL, "label": "Filial Maringá", "isMatriz": 0}])
        self.assertEqual(self.estabelecimentos(sem)[0]["label"], "Filial 0007")

    def test_cidade_em_branco_na_filial_como_no_original(self):
        cid = self.criar(cnpj=FILIAL, city="  ")
        self.assertEqual(self.estabelecimentos(cid)[0]["label"], "Filial ")

    def test_cada_regime(self):
        for i, r in enumerate(("SIMPLES_NACIONAL", "MEI", "LUCRO_PRESUMIDO", "LUCRO_REAL", "A_DEFINIR")):
            cid = self.criar(cnpj=cnpj("8000000%d0001" % i), regime=r)
            self.assertEqual(self.linha("Client", cid)["regime"], r)

    def test_recusa_entrada_fora_do_formato(self):
        ruins = [None, [], "x", 1, {}]
        for campo in ("cnpj", "name", "regime"):
            ruins.append({k: v for k, v in self.corpo().items() if k != campo})
        for campo, valores in (
                ("cnpj", ("11111111111111", "123", 11222333000181, None)),
                ("name", ("X", " X ", "", "n" * 201, 12, None, "a\ud800b")),
                ("tradeName", ("t" * 201, 1, False)),
                ("regime", ("lucro_real", "", None, 1, ["MEI"])),
                ("city", ("c" * 101, 1)),
                ("cityCode", ("410690", "41069022", "41069o2", "   ", 4106902, "٤١٠٦٩٠٢")),
                ("uf", ("P", "PRR", "P1", "  ", 41)),
                ("cnae", ("9" * 21, 4711301))):
            ruins += [self.corpo(**{campo: v}) for v in valores]
        for b in ruins:
            self.assertEqual(self.erro(400, "POST", "clients", b=b), INVALIDO, b)
        self.assertEqual(self.conta("Client") + self.conta("Establishment"), 0)

    def test_limites_aceitos(self):
        cid = self.criar(name=" " + "n" * 200 + " ", tradeName="t" * 200, city="c" * 100, cnae="9" * 20)
        self.assertEqual(len(self.linha("Client", cid)["name"]), 200)
        self.criar(cnpj=cnpj("700000000001"), name="ab")
        # emoji conta 1, como no zod do original (pontos de código, não unidades UTF-16)
        self.criar(cnpj=cnpj("700000010001"), name="\U0001F600" * 200)
        self.criar(cnpj=cnpj("700000030001"), name="\U0001F600" * 2)
        for ruim in ("\U0001F600", "\U0001F600" * 201):
            self.assertEqual(self.erro(400, "POST", "clients", b=self.corpo(cnpj=cnpj("700000020001"), name=ruim)),
                             INVALIDO, len(ruim))

    def test_raiz_repetida(self):
        self.criar(cnpj=EMPRESA, name="Empresa")
        texto = "Já existe o cliente Empresa com esta raiz de CNPJ. Matriz e filiais ficam no mesmo cliente."
        for repetido in (EMPRESA, FILIAL):
            self.assertEqual(self.erro(409, "POST", "clients", b=self.corpo(cnpj=repetido)), texto)
        self.assertEqual((self.conta("Client"), self.conta("Establishment")), (1, 1))

    def test_raiz_de_um_estabelecimento_tambem_conta(self):
        cid = self.novo_cliente(name="Grupo", cnpj=NOVA)
        fiscal_db.insert(self.db, "Establishment", {"clientId": cid, "label": "Filial", "cnpj": FILIAL})
        self.assertIn("o cliente Grupo ", self.erro(409, "POST", "clients", b=self.corpo(cnpj=EMPRESA)))

    def test_raiz_so_do_cadastro_do_cliente(self):
        self.novo_cliente(name="Sem estabelecimento", cnpj=EMPRESA)
        self.erro(409, "POST", "clients", b=self.corpo(cnpj=FILIAL))

    def test_raiz_parecida_entra(self):
        self.criar(cnpj=EMPRESA)
        self.criar(cnpj=cnpj("556677890001"))
        self.assertEqual(self.conta("Client"), 2)

    def test_falha_no_estabelecimento_nao_deixa_cliente(self):
        original = fiscal_db.insert

        def falha(db, tabela, valores):
            if tabela == "Establishment":
                raise RuntimeError("disco")
            return original(db, tabela, valores)

        with mock.patch.object(fiscal_db, "insert", falha), self.assertLogs("nest.server", "ERROR"):
            self.erro(500, "POST", "clients", b=self.corpo())
        self.assertEqual(self.conta("Client"), 0)

    def test_edita_tudo_menos_o_cnpj(self):
        cid = self.criar(tradeName="Antigo", city="Curitiba", uf="PR", cityCode="4106902", cnae="1")
        self.assertEqual(self.chamar("PATCH", "clients/" + cid, b={
            "name": " Nova S.A. ", "regime": "LUCRO_PRESUMIDO", "uf": "sp", "cnpj": EMPRESA}), {"ok": True})
        c = self.linha("Client", cid)
        self.assertEqual({k: c[k] for k in c if k not in ("id", "createdAt")}, {
            "cnpj": NOVA, "name": "Nova S.A.", "tradeName": None, "regime": "LUCRO_PRESUMIDO", "city": None,
            "cityCode": None, "uf": "SP", "cnae": None})

    def test_edita_sem_mandar_cnpj_e_ignora_cnpj_ruim(self):
        cid = self.criar()
        self.chamar("PATCH", "clients/" + cid, b={"name": "Outra", "regime": "MEI", "cnpj": 5})
        self.assertEqual(self.linha("Client", cid)["name"], "Outra")

    def test_edicao_invalida_nao_muda(self):
        cid = self.criar()
        for b in (None, [], {}, {"name": "X", "regime": "MEI"}, {"name": "Outra"}, {"name": "Outra", "regime": "x"}):
            self.assertEqual(self.erro(400, "PATCH", "clients/" + cid, b=b), INVALIDO, b)
        self.assertEqual(self.linha("Client", cid)["name"], "Nova Ltda")

    def test_edita_cliente_que_nao_existe(self):
        for b in (self.corpo(), None):
            self.assertEqual(self.erro(404, "PATCH", "clients/nao-existe", b=b), SEM_CLIENTE)

    def test_exclui_com_confirmacao(self):
        cid = self.criar()
        outro = self.criar(cnpj=EMPRESA, name="Fica")
        self.nova_nota(cid, items=[{}], findings=[{"itemN": 1}])
        self.nova_nota(cid)
        self.nova_nota(outro)
        fiscal_db.insert(self.db, "Upload", {"clientId": cid, "fileName": "l.zip", "kind": "ZIP"})
        fiscal_db.insert(self.db, "DocumentEvent", {"clientId": cid, "key": "k", "number": "1", "type": "recusada"})
        caminho = "clients/" + cid
        for b in (None, {}, {"confirm": "apagar"}, {"confirm": "APAGAR "}, {"confirm": ""}):
            self.assertEqual(self.erro(400, "DELETE", caminho, b=b), DIGITE, b)
        for b in ("APAGAR", ["APAGAR"], {"confirm": 1}, {"confirm": None}, {"confirm": True}):
            self.assertEqual(self.erro(400, "DELETE", caminho, b=b), INVALIDO, b)
        self.assertEqual((self.conta("Client"), self.conta("Document"), self.avisos()), (2, 3, []))

        self.assertEqual(self.chamar("DELETE", caminho, b={"confirm": "APAGAR"}), {"notes": 2})
        self.assertIsNone(self.linha("Client", cid))
        self.assertEqual([self.conta(t) for t in ("Client", "Establishment", "Document", "DocumentItem", "Finding",
                                                   "Upload", "DocumentEvent")], [1, 1, 1, 0, 0, 0, 1])
        self.assertEqual(self.avisos(), [{
            "type": "CLIENT_DELETED", "title": "Cliente excluído", "severity": "INFO", "userId": None, "link": None,
            "message": "Computador principal excluiu Nova Ltda e 2 nota(s)."}])

    def test_exclui_cliente_que_nao_existe(self):
        self.assertEqual(self.erro(404, "DELETE", "clients/nao-existe", b={"confirm": "APAGAR"}), SEM_CLIENTE)
        self.assertEqual(self.erro(404, "DELETE", "clients/nao-existe"), SEM_CLIENTE)

    def test_exclusao_que_falha_no_aviso_nao_apaga(self):
        cid = self.criar()
        with mock.patch.object(fiscal_avisos, "create_notification", side_effect=RuntimeError("x")), \
                self.assertLogs("nest.server", "ERROR"):
            self.erro(500, "DELETE", "clients/" + cid, b={"confirm": "APAGAR"})
        self.assertEqual(self.conta("Client"), 1)

    def test_permissoes(self):
        cid = self.criar()
        ver = self.analista(["clientes", "notas", "gestao"], login="vera")
        for method, path, b in (("POST", "clients", self.corpo(cnpj=EMPRESA)),
                                ("PATCH", "clients/" + cid, self.corpo()),
                                ("DELETE", "clients/" + cid, {"confirm": "APAGAR"})):
            self.assertEqual(self.erro(403, method, path, b=b, ctx=ver), SEM_ACESSO, method)
        gere = self.analista(["clientes.gerenciar"], login="gil")
        self.chamar("POST", "clients", b=self.corpo(cnpj=EMPRESA), ctx=gere)
        self.chamar("PATCH", "clients/" + cid, b=self.corpo(), ctx=gere)
        self.erro(403, "DELETE", "clients/" + cid, b={"confirm": "APAGAR"}, ctx=gere)
        apaga = self.analista(["dados.apagar"], login="duda")
        self.erro(403, "POST", "clients", b=self.corpo(cnpj=cnpj("123123120001")), ctx=apaga)
        self.erro(403, "PATCH", "clients/" + cid, b=self.corpo(), ctx=apaga)
        self.assertEqual(self.chamar("DELETE", "clients/" + cid, b={"confirm": "APAGAR"}, ctx=apaga), {"notes": 0})
        self.assertEqual(self.avisos()[-1]["message"], "duda excluiu Nova Ltda e 0 nota(s).")


class ListaDeClientesTests(Base):
    def setUp(self):
        super().setUp()
        self.b = self.novo_cliente(name="Beta", cnpj=EMPRESA, tradeName="B", regime="MEI", city="Maringá",
                                   cityCode="4115200", uf="PR", cnae="4711301")
        self.e1 = fiscal_db.insert(self.db, "Establishment", {"clientId": self.b, "label": "Matriz", "cnpj": EMPRESA,
                                                              "isMatriz": True})
        self.e2 = fiscal_db.insert(self.db, "Establishment", {"clientId": self.b, "label": "Filial", "cnpj": FILIAL})
        self.a = self.novo_cliente(name="Alfa", cnpj=NOVA)

    def test_dados_completos_em_ordem_de_nome(self):
        lista = self.chamar("GET", "clients")
        self.assertEqual([c["name"] for c in lista], ["Alfa", "Beta"])
        self.assertEqual(lista[1], {
            "id": self.b, "name": "Beta", "tradeName": "B", "cnpj": EMPRESA, "regime": "MEI", "city": "Maringá",
            "uf": "PR", "cityCode": "4115200", "cnae": "4711301", "totalNotes": 0, "conformity": None,
            "establishments": [{"id": self.e1, "label": "Matriz", "cnpj": EMPRESA},
                               {"id": self.e2, "label": "Filial", "cnpj": FILIAL}]})
        self.assertEqual(lista[0]["establishments"], [])

    def test_sem_clientes(self):
        self.db.execute("DELETE FROM Client")
        self.assertEqual(self.chamar("GET", "clients"), [])

    def test_contagem_e_conformidade_por_cliente(self):
        for status in ("ok", "atencao", "erro", "cancelada"):
            self.nova_nota(self.b, status=status)
        self.nova_nota(self.a, status="cancelada")
        alfa, beta = self.chamar("GET", "clients")
        self.assertEqual((beta["totalNotes"], beta["conformity"]), (4, 67))   # 2 de 3 que valem
        self.assertEqual((alfa["totalNotes"], alfa["conformity"]), (1, None))   # só canceladas

    def test_arredonda_como_o_javascript_e_pendente_conta_como_nao_conforme(self):
        self.nova_nota(self.b, status="ok")
        for _ in range(7):
            self.nova_nota(self.b, status="pendente")
        self.assertEqual(self.chamar("GET", "clients")[1]["conformity"], 13)   # 12,5

    def test_so_com_erro_a_conformidade_e_zero(self):
        self.nova_nota(self.b, status="erro")
        self.nova_nota(self.a, status="atencao")
        self.assertEqual([c["conformity"] for c in self.chamar("GET", "clients")], [100, 0])

    def test_sem_a_tela_clientes_so_o_bastante_para_escolher(self):
        self.nova_nota(self.b, status="ok")
        beta = self.chamar("GET", "clients", ctx=self.analista(["notas"]))[1]
        self.assertEqual(beta, {
            "id": self.b, "name": "Beta", "tradeName": "B", "cnpj": "", "regime": "MEI", "city": "Maringá",
            "uf": "PR", "cityCode": None, "cnae": None, "totalNotes": 1, "conformity": 100, "establishments": []})

    def test_com_a_tela_clientes_ou_a_acao_ve_tudo(self):
        for i, perm in enumerate(("clientes", "clientes.gerenciar")):
            beta = self.chamar("GET", "clients", ctx=self.analista([perm], login="c%d" % i))[1]
            self.assertEqual((beta["cnpj"], beta["cnae"], beta["cityCode"], len(beta["establishments"])),
                             (EMPRESA, "4711301", "4115200", 2), perm)

    def test_sem_vinculo_nao_ve_a_lista(self):
        self.usuario("semnada")
        self.erro(403, "GET", "clients", ctx=self.ctx_de("semnada"))


# ------------------------------------------------------------------------------------------------------- apagar dados

class ApagarTests(Base):
    def setUp(self):
        super().setUp()
        self.a1 = self.novo_cliente(name="Cliente A1", cnpj=EMPRESA)
        self.a2 = self.novo_cliente(name="Cliente A2", cnpj=NOVA)
        um = {"items": [{"cfop": "5102"}], "findings": [{"itemN": 1}]}
        self.doc = self.nova_nota(self.a1, number="0001", **um)
        self.nova_nota(self.a1, number="0002", **um)
        self.nova_nota(self.a2, number="0003", items=[{}, {}], findings=[{"itemN": 1}, {}, {"itemN": 2}])
        fiscal_db.insert(self.db, "Upload", {"clientId": self.a2, "fileName": "lote.zip", "kind": "ZIP"})
        self.solto = fiscal_db.insert(self.db, "Upload", {"fileName": "sem-cliente.zip", "kind": "ZIP"})
        fiscal_db.insert(self.db, "AuditRun", {"clientId": self.a2, "status": "CONCLUIDA"})
        fiscal_db.insert(self.db, "DocumentEvent", {"clientId": self.a2, "key": "k", "number": "3", "type": "recusada"})
        fiscal_db.insert(self.db, "SpedFile", {"clientId": self.a2, "fileName": "s.txt", "cnpj": NOVA,
                                               "periodStart": 0, "periodEnd": 1, "entries": 0})

    def totais(self) -> list:
        return [self.conta(t) for t in ("Document", "DocumentItem", "Finding", "Upload", "AuditRun")]

    def test_analista_recebe_403_em_todas(self):
        ctx = self.analista(["inicio", "notas", "auditoria", "gestao", "clientes.gerenciar"])
        antes = self.totais()
        for method, path, b in (("DELETE", "notes/" + self.doc, None),
                                ("DELETE", "clients/%s/documents" % self.a1, None),
                                ("DELETE", "data/documents", {"confirm": "APAGAR"}),
                                ("DELETE", "clients/" + self.a1, {"confirm": "APAGAR"}),
                                ("GET", "admin/summary", None)):
            self.assertEqual(self.erro(403, method, path, b=b, ctx=ctx), SEM_ACESSO, path)
        self.assertEqual((self.totais(), self.avisos()), (antes, []))

    def test_analista_com_a_acao_apaga(self):
        ctx = self.analista(["dados.apagar"])
        self.chamar("DELETE", "notes/" + self.doc, ctx=ctx)
        self.assertEqual(self.avisos()[0]["message"], "ana apagou 1 nota (NF-e 0001).")

    def test_apaga_uma_nota_com_itens_e_achados(self):
        self.assertEqual(self.chamar("DELETE", "notes/" + self.doc),
                         {"documents": 1, "items": 1, "findings": 1, "uploads": 0, "auditRuns": 0})
        self.assertIsNone(self.linha("Document", self.doc))
        self.assertEqual(self.totais(), [2, 3, 4, 2, 1])
        self.assertEqual(self.avisos(), [{
            "type": "DADOS_APAGADOS", "title": "Notas apagadas", "severity": "WARN", "userId": None, "link": None,
            "message": "Computador principal apagou 1 nota (NF-e 0001)."}])

    def test_contagem_so_da_nota_apagada(self):
        grande = fiscal_db.one(self.db, "SELECT id FROM Document WHERE number = '0003'")["id"]
        out = self.chamar("DELETE", "notes/" + grande)
        self.assertEqual((out["items"], out["findings"]), (2, 3))

    def test_nome_do_modelo_no_aviso(self):
        for model, rotulo in (("57", "CT-e"), ("65", "NFC-e"), ("55", "NF-e"), ("NFSE", "NF-e")):
            doc = self.nova_nota(self.a1, model=model, number="9")
            self.chamar("DELETE", "notes/" + doc)
            self.assertEqual(self.avisos()[-1]["message"], "Computador principal apagou 1 nota (%s 9)." % rotulo)

    def test_id_inexistente_404(self):
        self.assertEqual(self.erro(404, "DELETE", "notes/de-outro-escritorio"), "Nota não encontrada.")
        self.assertEqual(self.erro(404, "DELETE", "clients/de-outro-escritorio/documents"), SEM_CLIENTE)
        self.assertEqual((self.totais(), self.avisos()), ([3, 4, 5, 2, 1], []))

    def test_resumo_por_cliente(self):
        self.assertEqual(self.chamar("GET", "admin/summary"), [
            {"id": self.a1, "name": "Cliente A1", "cnpj": EMPRESA, "notes": 2, "uploads": 0},
            {"id": self.a2, "name": "Cliente A2", "cnpj": NOVA, "notes": 1, "uploads": 1}])

    def test_resumo_em_ordem_de_nome(self):
        self.novo_cliente(name="Antes", cnpj=cnpj("123123120001"))
        self.assertEqual([c["name"] for c in self.chamar("GET", "admin/summary")],
                         ["Antes", "Cliente A1", "Cliente A2"])

    def test_apaga_as_notas_de_um_cliente(self):
        self.assertEqual(self.chamar("DELETE", "clients/%s/documents" % self.a1),
                         {"documents": 2, "items": 2, "findings": 2, "uploads": 0, "auditRuns": 0})
        self.assertEqual((self.conta("Document", "clientId = ?", self.a1),
                          self.conta("Document", "clientId = ?", self.a2)), (0, 1))
        self.assertEqual(self.totais(), [1, 2, 3, 2, 1])
        self.assertEqual(self.conta("Client"), 2)
        self.assertEqual(self.avisos()[0]["message"], "Computador principal apagou 2 notas de Cliente A1.")

    def test_apaga_envios_e_auditorias_do_cliente(self):
        self.assertEqual(self.chamar("DELETE", "clients/%s/documents" % self.a2),
                         {"documents": 1, "items": 2, "findings": 3, "uploads": 1, "auditRuns": 1})
        self.assertEqual(self.totais(), [2, 2, 2, 1, 0])
        self.assertEqual((self.conta("DocumentEvent"), self.conta("SpedFile")), (1, 1))
        self.assertEqual(self.avisos()[0]["message"], "Computador principal apagou 1 nota de Cliente A2.")
        self.chamar("DELETE", "clients/%s/documents" % self.a2)
        self.assertEqual(self.avisos()[1]["message"], "Computador principal apagou 0 notas de Cliente A2.")

    def test_limpeza_geral_exige_confirmacao(self):
        for b in (None, {}, {"confirm": "apagar"}, {"confirm": 1}, "APAGAR", ["APAGAR"], True, {"confirm": " APAGAR"}):
            self.assertEqual(self.erro(400, "DELETE", "data/documents", b=b), DIGITE, b)
        self.assertEqual((self.totais(), self.avisos()), ([3, 4, 5, 2, 1], []))

    def test_limpeza_geral_mantem_usuarios_clientes_e_historico(self):
        ctx = self.analista(["inicio"])
        regra = fiscal_db.insert(self.db, "Rule", {
            "code": "r", "field": "f", "title": "t", "mode": "m", "description": "d", "what": "w", "why": "y",
            "how": "h", "legalBasis": "l"})
        self.assertEqual(self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR", "x": 1}),
                         {"documents": 3, "items": 4, "findings": 5, "uploads": 1, "auditRuns": 1})
        self.assertEqual(self.totais(), [0, 0, 0, 1, 0])
        solto = self.linha("Upload", self.solto)   # envio sem cliente fica, mas não segue importando
        self.assertEqual((solto["status"], solto["message"]), ("ERRO", fiscal_wipe.APAGADO))
        self.assertEqual([self.conta(t) for t in ("Client", "Profile", "UserBinding", "DocumentEvent", "SpedFile")],
                         [2, 1, 1, 1, 1])
        self.assertIsNotNone(self.linha("Rule", regra))
        self.assertEqual(usuarios.obter("ana")["login"], "ana")
        self.assertEqual(ctx["usuario"], "ana")
        self.assertEqual(self.avisos()[0]["message"],
                         "Computador principal apagou 3 notas de todos os clientes do escritório.")

    def test_limpeza_geral_encerra_so_o_envio_que_nao_terminou(self):
        por_status = {}
        for status in ("PENDENTE", "PROCESSANDO", "CONCLUIDO", "ERRO"):
            por_status[status] = fiscal_db.insert(self.db, "Upload", {
                "fileName": status, "kind": "ZIP", "status": status, "message": "antes"})
        self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR"})
        ficou = {s: (self.linha("Upload", i)["status"], self.linha("Upload", i)["message"])
                 for s, i in por_status.items()}
        interrompido = ("ERRO", "Interrompido: as notas foram apagadas durante a importação. Envie de novo.")
        self.assertEqual(ficou, {"PENDENTE": interrompido, "PROCESSANDO": interrompido,
                                 "CONCLUIDO": ("CONCLUIDO", "antes"), "ERRO": ("ERRO", "antes")})

    def test_limpar_um_cliente_nao_mexe_no_envio_sem_cliente(self):
        self.chamar("DELETE", "clients/%s/documents" % self.a1)
        self.assertEqual(self.linha("Upload", self.solto)["status"], "PROCESSANDO")

    def test_limpeza_sem_clientes(self):
        self.db.execute("DELETE FROM Client")
        out = self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR"})
        self.assertEqual(out, {"documents": 0, "items": 0, "findings": 0, "uploads": 0, "auditRuns": 0})
        self.assertEqual(self.conta("Upload"), 1)

    def test_funcao_sem_lista_apaga_de_todos_inclusive_envio_solto(self):
        self.assertEqual(fiscal_wipe.wipe_client_data(self.db),
                         {"documents": 3, "items": 4, "findings": 5, "uploads": 2, "auditRuns": 1})
        self.assertEqual(self.totais(), [0, 0, 0, 0, 0])
        self.assertEqual((self.conta("Client"), self.avisos()), (2, []))

    def test_funcao_com_lista(self):
        zero = {"documents": 0, "items": 0, "findings": 0, "uploads": 0, "auditRuns": 0}
        self.assertEqual(fiscal_wipe.wipe_client_data(self.db, []), zero)
        self.assertEqual(fiscal_wipe.wipe_client_data(self.db, ["nao-existe"]), zero)
        self.assertEqual(self.totais(), [3, 4, 5, 2, 1])
        self.assertEqual(fiscal_wipe.wipe_client_data(self.db, [self.a1, self.a2])["documents"], 3)
        self.assertEqual(self.totais(), [0, 0, 0, 1, 0])

    def test_muitos_clientes(self):
        ids = ["x%d" % i for i in range(40000)] + [self.a1]
        self.assertEqual(fiscal_wipe.wipe_client_data(self.db, ids)["documents"], 2)

    def test_falha_no_meio_nao_apaga_nada(self):
        self.db.execute("CREATE TRIGGER trava BEFORE DELETE ON AuditRun BEGIN SELECT RAISE(ABORT, 'trava'); END")
        with self.assertRaises(Exception):
            fiscal_wipe.wipe_client_data(self.db)
        self.assertEqual(self.totais(), [3, 4, 5, 2, 1])

    def test_aviso_que_falha_desfaz_a_limpeza(self):
        with mock.patch.object(fiscal_avisos, "create_notification", side_effect=RuntimeError("x")):
            for method, path, b in (("DELETE", "notes/" + self.doc, None),
                                    ("DELETE", "clients/%s/documents" % self.a1, None),
                                    ("DELETE", "data/documents", {"confirm": "APAGAR"})):
                with self.assertLogs("nest.server", "ERROR"):
                    self.erro(500, method, path, b=b)
        self.assertEqual(self.totais(), [3, 4, 5, 2, 1])


MARCA = "CONTEUDO-SIGILOSO-DA-NOTA-"


class EspacoTests(Base):
    """Apagar em massa devolve o espaço e não deixa o conteúdo no arquivo nem no -wal."""

    def setUp(self):
        super().setUp()
        self.cliente = self.novo_cliente(name="Cliente", cnpj=EMPRESA)
        self.encher()

    def encher(self):
        for i in range(60):
            self.nova_nota(self.cliente, number=str(i), xml=MARCA * 800, items=[{"description": MARCA}])

    def arquivos(self) -> bytes:
        return b"".join(p.read_bytes() for p in sorted(self.data.glob("fiscal.db*")) if p.name != "fiscal.db-shm")

    def test_cada_limpeza_compacta(self):
        casos = (("DELETE", "data/documents", {"confirm": "APAGAR"}),
                 ("DELETE", "clients/%s/documents" % self.cliente, None),
                 ("DELETE", "clients/" + self.cliente, {"confirm": "APAGAR"}))   # apaga o cliente: por último
        arquivo = self.data / "fiscal.db"
        for method, path, b in casos:
            with self.subTest(path):
                if not self.conta("Document"):
                    self.encher()
                self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                antes, geracao = arquivo.stat().st_size, fiscal_jobs.generation()
                self.assertIn(MARCA.encode(), self.arquivos())
                inicio = time.monotonic()
                self.chamar(method, path, b=b)
                self.assertLess(time.monotonic() - inicio, 15)
                self.assertLess(arquivo.stat().st_size, antes // 3)
                self.assertNotIn(MARCA.encode(), self.arquivos())
                self.assertEqual(self.db.execute("PRAGMA freelist_count").fetchone()[0], 0)
                self.assertEqual(fiscal_jobs.generation(), geracao)   # o mesmo arquivo: tarefas e backup seguem
                self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_apagar_uma_nota_sobrescreve_o_conteudo(self):
        unica = self.nova_nota(self.cliente, number="9999", xml="SEGREDO-DE-UMA-NOTA-" * 600)
        self.db.close()
        self._db = None
        self.chamar("DELETE", "notes/" + unica)
        self.assertNotIn(b"SEGREDO-DE-UMA-NOTA-", self.arquivos())

    def test_leitor_aberto_nao_impede_a_limpeza(self):
        leitor = fiscal_db.connect(self.data / "fiscal.db")
        self.addCleanup(leitor.close)
        leitor.execute("BEGIN")
        self.assertEqual(leitor.execute("SELECT COUNT(*) FROM Document").fetchone()[0], 60)
        inicio = time.monotonic()
        with mock.patch.object(fiscal_db, "ESPERA_COMPACTAR_MS", 50), \
                self.assertLogs("nest.server", "WARNING") as log:
            self.chamar("DELETE", "data/documents", b={"confirm": "APAGAR"})
        self.assertLess(time.monotonic() - inicio, 10)
        self.assertIn("-wal", log.output[0])
        self.assertEqual(self.conta("Document"), 0)

    def test_compactar_que_falha_so_avisa_e_devolve_a_espera(self):
        self.db.execute("BEGIN")   # VACUUM dentro de transação é recusado pelo SQLite
        with self.assertLogs("nest.server", "WARNING") as log:
            fiscal_db.compact(self.db)
        self.assertIn("compact", log.output[0])
        self.db.execute("ROLLBACK")
        self.assertEqual(self.db.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
        fiscal_db.compact(self.db)
        self.assertEqual(self.db.execute("PRAGMA busy_timeout").fetchone()[0], 30000)

    def test_limpeza_recusada_nao_compacta(self):
        with mock.patch.object(fiscal_db, "compact") as compactar:
            self.erro(400, "DELETE", "data/documents", b={})
            self.erro(400, "DELETE", "clients/" + self.cliente, b={})
            self.erro(404, "DELETE", "clients/nao-existe/documents")
        compactar.assert_not_called()


# ------------------------------------------------------------------------------------------------------------- avisos

class AvisosTests(Base):
    def aviso(self, type="AVISO", **mais) -> str:
        return fiscal_avisos.create_notification(self.db, type, "Título", "Texto", **mais)

    def lista(self, ctx=None) -> list:
        return self.chamar("GET", "notifications", ctx=ctx)

    def marcar(self, b=None, ctx=None) -> int:
        return self.chamar("POST", "notifications/read", b=b, ctx=ctx)["marked"]

    def test_cria_e_devolve_no_formato_da_tela(self):
        nid = self.aviso()
        outro = self.aviso("X", severity="WARN", user_id="maquina", link="/notas")
        novo, velho = self.lista()
        self.assertRegex(velho.pop("createdAt"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        self.assertEqual(velho, {"id": nid, "officeId": "cutflow", "userId": None, "type": "AVISO", "title": "Título",
                                 "message": "Texto", "link": None, "severity": "INFO", "readAt": None})
        self.assertEqual((novo["id"], novo["severity"], novo["userId"], novo["link"]),
                         (outro, "WARN", "maquina", "/notas"))

    def test_os_15_mais_novos_primeiro(self):
        ids = [self.aviso() for _ in range(17)]
        for i, nid in enumerate(ids):
            self.db.execute("UPDATE Notification SET createdAt = ? WHERE id = ?", (1000 + i, nid))
        self.db.execute("UPDATE Notification SET createdAt = 5000 WHERE id = ?", (ids[0],))
        self.assertEqual([n["id"] for n in self.lista()], [ids[0], *reversed(ids[3:])])
        self.assertEqual(self.lista()[0]["createdAt"], "1970-01-01T00:00:05.000Z")

    def test_empate_de_data_o_mais_novo_primeiro(self):
        ids = [self.aviso() for _ in range(3)]
        self.db.execute("UPDATE Notification SET createdAt = 1")
        self.assertEqual([n["id"] for n in self.lista()], ids[::-1])

    def test_quem_ve_cada_tipo(self):
        for t in ("CLIENT_DELETED", "AVISO_GERAL", "DADOS_APAGADOS", "NOTAS_ALTERADAS"):
            self.aviso(t)
        casos = (("inicio", {"AVISO_GERAL"}),
                 ("notas", {"AVISO_GERAL", "DADOS_APAGADOS", "NOTAS_ALTERADAS"}),
                 ("importar", {"AVISO_GERAL", "NOTAS_ALTERADAS"}),
                 ("clientes", {"AVISO_GERAL", "CLIENT_DELETED"}),
                 ("gestao", {"AVISO_GERAL", "CLIENT_DELETED", "DADOS_APAGADOS", "NOTAS_ALTERADAS"}),
                 ("clientes.gerenciar", {"AVISO_GERAL"}))
        for i, (perm, tipos) in enumerate(casos):
            ctx = self.analista([perm], login="p%d" % i)
            self.assertEqual({n["type"] for n in self.lista(ctx)}, tipos, perm)
            self.assertEqual(self.marcar(ctx=ctx), len(tipos), perm)   # só marca o que vê
        self.assertEqual(len(self.lista()), 4)

    def test_escondido_nao_ocupa_lugar_nos_15(self):
        antigo = self.aviso()
        self.db.execute("UPDATE Notification SET createdAt = 1")
        for _ in range(20):
            self.aviso("CLIENT_DELETED")
        self.assertEqual([n["id"] for n in self.lista(self.analista(["inicio"]))], [antigo])

    def test_aviso_de_uma_pessoa_so_para_ela(self):
        ana = self.analista(["inicio"], login="ana")
        bia = self.analista(["inicio"], login="bia")
        uid = self.chamar("GET", "me", ctx=ana)["id"]
        meu = self.aviso(user_id=uid)
        self.assertEqual([n["id"] for n in self.lista(ana)], [meu])
        self.assertEqual(self.lista(bia), [])
        self.assertEqual(self.marcar({"ids": [meu]}, bia), 0)
        self.assertEqual(self.marcar(ctx=bia), 0)
        self.assertEqual(self.conta("NotificationRead"), 0)
        self.assertEqual(self.marcar({"ids": [meu]}, ana), 1)

    def test_o_geral_e_lido_por_pessoa(self):
        outro = self.analista(["inicio"], login="outro")
        geral = self.aviso()
        segundo = self.aviso()
        escondido = self.aviso("CLIENT_DELETED")
        self.assertIsNone(self.lista(outro)[0]["readAt"])
        with mock.patch.object(fiscal_db, "now_ms", return_value=5000):
            self.assertEqual(self.marcar({"ids": [geral, "inexistente", escondido, geral]}, outro), 1)
        lidos = {n["id"]: n["readAt"] for n in self.lista(outro)}
        self.assertEqual(lidos, {geral: "1970-01-01T00:00:05.000Z", segundo: None})
        self.assertEqual([n["readAt"] for n in self.lista()], [None] * 3)   # a outra pessoa ainda não leu
        self.assertEqual(self.conta("NotificationRead", "notificationId = ?", escondido), 0)
        self.assertEqual(self.marcar({"ids": [geral]}, outro), 0)
        self.assertEqual(self.marcar({}, outro), 1)
        self.assertEqual(self.marcar({}, outro), 0)
        self.assertEqual(self.marcar(None), 3)
        self.assertEqual(self.marcar(None), 0)

    def test_lista_vazia_de_ids_nao_marca_nada(self):
        self.aviso()
        self.assertEqual(self.marcar({"ids": []}), 0)
        self.assertEqual(self.conta("NotificationRead"), 0)

    def test_marca_ate_200_por_vez(self):
        with fiscal_db.tx(self.db):
            for _ in range(201):
                self.aviso()
        self.assertEqual((self.marcar(), self.marcar(), self.marcar()), (200, 1, 0))

    def test_corpo_invalido(self):
        self.aviso()
        for b in ("x", [], 1, {"ids": "x"}, {"ids": [1]}, {"ids": None}, {"ids": ["a" * 101]}, {"ids": ["a"] * 51},
                  {"outro": 1}, {"ids": [], "x": 1}, {"ids": {"a": 1}}):
            self.assertEqual(self.erro(400, "POST", "notifications/read", b=b), INVALIDO, b)
        self.assertEqual(self.conta("NotificationRead"), 0)
        self.assertEqual(self.marcar({"ids": ["a" * 100] * 50}), 0)
        self.assertEqual(self.marcar({"ids": ["\ud800", "x' OR 1=1 --"]}), 0)   # id estranho só não casa


# ---------------------------------------------------------------------------------------------------- Gestão: equipe

class Equipe(Base):
    """chefe: administrador do Piu Core; fabio: administrador no Fiscal; ana: analista (só lê a Gestão);
    bruno: sem vínculo; tablet: aparelho do chão."""

    def setUp(self):
        super().setUp()
        with mock.patch.object(usuarios.time, "strftime", return_value="2026-10-20 10:00"):
            self.usuario("chefe", admin=True, nome="Carla Chefe")
            self.usuario("fabio", nome="Fábio")
            self.usuario("ana", nome="Ana")
            self.usuario("bruno", nome="Bruno")
            self.usuario("tablet", chao=True, nome="Aparelho")
        self.fabio = self.vincular("fabio", role="ADMIN")
        self.ana = self.vincular("ana", permissions=["inicio", "gestao"])
        self.chefe = self.id_de("chefe")
        self.bruno = self.id_de("bruno")
        self.perfil = self.linha("UserBinding", self.ana)["profileId"]

    @staticmethod
    def id_de(login) -> str:
        return fiscal_perm.id_of(usuarios.obter(login))

    def pessoas(self, ctx=None) -> dict:
        return {u["email"]: u for u in self.chamar("GET", "admin/users", ctx=ctx)}

    def mudar(self, uid, b, ctx=None) -> dict:
        return self.chamar("PATCH", "admin/users/" + uid, b=b, ctx=ctx)

    def recusa(self, status, uid, b, ctx=None) -> str:
        return self.erro(status, "PATCH", "admin/users/" + uid, b=b, ctx=ctx)

    def vinculo(self, uid):
        v = self.linha("UserBinding", uid)
        return None if v is None else (v["role"], v["active"], v["profileId"])


class UsuariosTests(Equipe):
    def test_lista_por_nome_sem_aparelhos_do_chao(self):
        lista = self.chamar("GET", "admin/users")
        self.assertEqual([u["name"] for u in lista], ["Ana", "Bruno", "Carla Chefe", "Fábio"])
        ana, bruno, chefe, fabio = lista
        self.assertEqual(ana, {"id": self.ana, "name": "Ana", "email": "ana", "role": "ANALISTA", "active": True,
                               "profile": "Perfil ana", "profileId": self.perfil, "mustChangePassword": False,
                               "createdAt": "2026-10-20T13:00:00.000Z"})
        self.assertEqual((bruno["id"], bruno["role"], bruno["active"], bruno["profile"], bruno["profileId"]),
                         (self.bruno, "ANALISTA", True, None, None))
        self.assertEqual((chefe["role"], chefe["profile"], chefe["profileId"]), ("OWNER", None, None))
        self.assertEqual((fabio["role"], fabio["profileId"]), ("ADMIN", None))

    def test_administrador_com_marca_de_chao_aparece(self):
        self.usuario("dono2", admin=True, chao=True)
        self.assertEqual(self.pessoas()["dono2"]["role"], "OWNER")

    def test_administrador_do_cutflow_ignora_o_vinculo(self):
        self.vincular("chefe", permissions=["inicio"], active=False)
        chefe = self.pessoas()["chefe"]
        self.assertEqual((chefe["role"], chefe["active"], chefe["profile"], chefe["profileId"]),
                         ("OWNER", True, None, None))

    def test_situacao_junta_cutflow_e_vinculo(self):
        self.usuario("saiu", ativo=False)
        self.usuario("saiu2", ativo=False)
        self.usuario("chefe_saiu", admin=True, ativo=False)
        self.vincular("saiu2", role="ADMIN")
        self.vincular("ana", permissions=["inicio"], active=False)
        p = self.pessoas()
        self.assertEqual([p[n]["active"] for n in ("saiu", "saiu2", "chefe_saiu", "ana", "fabio")],
                         [False, False, False, False, True])

    def test_sem_data_de_criacao(self):
        lista = [dict(u) for u in usuarios._ler()]
        for u in lista:
            u.pop("criado")
            u.pop("id")
        usuarios._gravar(lista)
        self.assertIsNone(self.pessoas()["ana"]["createdAt"])
        out = self.mudar(self.id_de_sem_data("bruno"), {"role": "ADMIN"})
        self.assertEqual(out["role"], "ADMIN")
        self.assertEqual(self.pessoas()["bruno"]["role"], "ADMIN")
        self.assertEqual(self.linha("UserBinding", self.id_de_sem_data("bruno"))["criado"], "")

    @staticmethod
    def id_de_sem_data(login) -> str:
        return fiscal_perm.user_id(login, None)

    def test_criar_e_no_cutflow(self):
        for b in (None, {}, {"name": "X", "email": "x", "password": "senha-boa-123", "role": "ADMIN"}, "x"):
            self.assertEqual(self.erro(400, "POST", "admin/users", b=b), NO_CUTFLOW)
        self.assertIsNone(usuarios.obter("x"))

    def test_analista_com_gestao_le_mas_nao_altera(self):
        ctx = self.ctx_de("ana")
        self.chamar("GET", "admin/users", ctx=ctx)
        self.chamar("GET", "admin/profiles", ctx=ctx)
        novo = {"name": "Analista", "permissions": ["inicio", "gestao", "dados.apagar"]}
        for method, path, b in (("POST", "admin/users", {}),
                                ("PATCH", "admin/users/" + self.ana, {"role": "ADMIN"}),
                                ("POST", "admin/profiles", novo),
                                ("PUT", "admin/profiles/" + self.perfil, novo),
                                ("DELETE", "admin/profiles/" + self.perfil, None)):
            self.assertEqual(self.erro(403, method, path, b=b, ctx=ctx), SO_ADMIN, (method, path))
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))
        self.assertEqual(json.loads(self.linha("Profile", self.perfil)["permissions"]), ["inicio", "gestao"])
        self.assertEqual(self.conta("Profile"), 1)

    def test_sem_a_tela_gestao_nao_le(self):
        ctx = self.analista(["inicio", "clientes", "dados.apagar"], login="zeca")
        for path in ("admin/users", "admin/profiles"):
            self.assertEqual(self.erro(403, "GET", path, ctx=ctx), SEM_ACESSO)

    def test_promover_tira_o_perfil_e_analista_exige_perfil(self):
        r = self.mudar(self.ana, {"role": "ADMIN"})
        self.assertEqual((r["id"], r["role"], r["profileId"], r["profile"]), (self.ana, "ADMIN", None, None))
        self.assertEqual(self.vinculo(self.ana), ("ADMIN", 1, None))
        for b in ({"role": "ANALISTA"}, {"role": "ANALISTA", "profileId": None}, {"role": "ANALISTA", "profileId": ""}):
            self.assertEqual(self.recusa(400, self.ana, b), ESCOLHA_PERFIL, b)
        self.assertEqual(self.recusa(400, self.ana, {"role": "ANALISTA", "profileId": "de-outro"}), SEM_PERFIL)
        self.assertEqual(self.vinculo(self.ana), ("ADMIN", 1, None))
        r = self.mudar(self.ana, {"role": "ANALISTA", "profileId": self.perfil})
        self.assertEqual((r["role"], r["profile"], r["profileId"]), ("ANALISTA", "Perfil ana", self.perfil))
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))

    def test_administrador_ignora_o_perfil_enviado(self):
        r = self.mudar(self.ana, {"role": "ADMIN", "profileId": "qualquer"})
        self.assertIsNone(r["profileId"])
        r = self.mudar(self.ana, {"profileId": self.perfil})
        self.assertEqual((r["role"], r["profileId"]), ("ADMIN", None))

    def test_trocar_so_o_perfil(self):
        outro = fiscal_db.insert(self.db, "Profile", {"name": "Outro", "permissions": '["notas"]'})
        r = self.mudar(self.ana, {"profileId": outro})
        self.assertEqual((r["role"], r["profile"]), ("ANALISTA", "Outro"))
        self.assertEqual(self.chamar("GET", "me", ctx=self.ctx_de("ana"))["permissions"], ["notas"])
        for ruim in (None, ""):
            self.assertEqual(self.recusa(400, self.ana, {"profileId": ruim}), ESCOLHA_PERFIL)
        self.assertEqual(self.recusa(400, self.ana, {"profileId": "x"}), SEM_PERFIL)
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, outro))

    def test_mesmo_papel_sem_perfil_no_corpo_mantem_o_atual(self):
        self.mudar(self.ana, {"role": "ANALISTA"})
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))

    def test_quem_nao_tem_vinculo_ganha_um(self):
        self.assertIsNone(self.vinculo(self.bruno))
        self.assertEqual(self.recusa(400, self.bruno, {"role": "ANALISTA"}), ESCOLHA_PERFIL)
        self.assertIsNone(self.vinculo(self.bruno))
        r = self.mudar(self.bruno, {"role": "ANALISTA", "profileId": self.perfil})
        self.assertEqual((r["role"], r["active"], r["profileId"]), ("ANALISTA", True, self.perfil))
        v = self.linha("UserBinding", self.bruno)
        self.assertEqual((v["login"], v["criado"], v["role"], v["active"]),
                         ("bruno", "2026-10-20 10:00", "ANALISTA", 1))
        self.assertEqual(self.chamar("GET", "me", ctx=self.ctx_de("bruno"))["permissions"], ["inicio", "gestao"])

    def test_pedido_vazio_nao_grava(self):
        r = self.mudar(self.bruno, {})
        self.assertEqual((r["email"], r["role"], r["active"]), ("bruno", "ANALISTA", True))
        self.assertIsNone(self.vinculo(self.bruno))
        self.mudar(self.ana, {})
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))

    def test_desativar_corta_o_acesso_e_reativar_devolve(self):
        r = self.mudar(self.ana, {"active": False})
        self.assertEqual((r["active"], r["profileId"]), (False, self.perfil))
        ctx = self.ctx_de("ana")
        self.assertEqual(self.chamar("GET", "me", ctx=ctx)["permissions"], [])
        self.erro(403, "GET", "admin/users", ctx=ctx)
        self.assertTrue(self.mudar(self.ana, {"active": True})["active"])
        self.assertEqual(self.chamar("GET", "me", ctx=ctx)["permissions"], ["inicio", "gestao"])

    def test_desativar_quem_nao_tem_vinculo(self):
        self.assertFalse(self.mudar(self.bruno, {"active": False})["active"])
        self.assertEqual(self.vinculo(self.bruno), ("ANALISTA", 0, None))

    def test_mudar_o_papel_nao_reativa(self):
        self.mudar(self.ana, {"active": False})
        self.assertFalse(self.mudar(self.ana, {"role": "ADMIN"})["active"])
        self.assertEqual(self.vinculo(self.ana), ("ADMIN", 0, None))

    def test_inativo_no_cutflow_continua_inativo(self):
        self.usuario("saiu", ativo=False)
        uid = self.id_de("saiu")
        self.assertFalse(self.mudar(uid, {"active": True, "role": "ADMIN"})["active"])
        self.assertEqual(self.vinculo(uid), ("ADMIN", 1, None))
        self.mudar(uid, {"profileId": None})
        self.assertEqual(self.vinculo(uid), ("ADMIN", 1, None))

    def test_nao_muda_a_propria_conta(self):
        ctx = self.ctx_de("fabio")
        for b in ({"active": False}, {"role": "ANALISTA", "profileId": self.perfil}, {"role": "ANALISTA"}):
            self.assertEqual(self.recusa(400, self.fabio, b, ctx), PROPRIA, b)
        self.assertEqual(self.vinculo(self.fabio), ("ADMIN", 1, None))
        r = self.mudar(self.fabio, {"role": "ADMIN", "active": True}, ctx)   # igual ao que já é
        self.assertEqual((r["role"], r["active"]), ("ADMIN", True))

    def test_outro_administrador_pode_rebaixar(self):
        self.mudar(self.fabio, {"role": "ANALISTA", "profileId": self.perfil})
        self.assertEqual(self.vinculo(self.fabio), ("ANALISTA", 1, self.perfil))

    def test_so_o_dono_mexe_na_conta_do_dono(self):
        for b in ({}, {"active": True}, {"role": "ADMIN"}, {"profileId": self.perfil}):
            self.assertEqual(self.recusa(403, self.chefe, b, self.ctx_de("fabio")), DONO, b)
        self.assertIsNone(self.vinculo(self.chefe))

    def test_o_dono_nao_muda_de_papel_nem_desativa(self):
        for ctx in (self.ctx_maquina(), self.ctx_de("chefe")):
            for b in ({"role": "ADMIN"}, {"role": "ANALISTA", "profileId": self.perfil}):
                esperado = PROPRIA if ctx["usuario"] else DONO_FIXO
                self.assertEqual(self.recusa(400, self.chefe, b, ctx), esperado, b)
            self.assertEqual(self.recusa(400, self.chefe, {"active": False}, ctx),
                             PROPRIA if ctx["usuario"] else DONO_FIXO)
            r = self.mudar(self.chefe, {"active": True, "profileId": self.perfil}, ctx)
            self.assertEqual((r["role"], r["active"], r["profileId"]), ("OWNER", True, None))
        self.assertIsNone(self.vinculo(self.chefe))   # nada gravado: rebaixado no Piu Core, não herda nada daqui

    def test_vinculo_de_dono(self):
        self.vincular("bruno", role="OWNER", active=False)
        self.assertEqual(self.recusa(403, self.bruno, {"active": True}, self.ctx_de("fabio")), DONO)
        self.assertEqual(self.recusa(400, self.bruno, {"role": "ADMIN"}), DONO_FIXO)
        self.assertEqual(self.recusa(400, self.bruno, {"active": False}), DONO_FIXO)
        r = self.mudar(self.bruno, {"active": True})
        self.assertEqual((r["role"], r["active"]), ("OWNER", True))
        self.assertEqual(self.vinculo(self.bruno), ("OWNER", 1, None))
        self.mudar(self.bruno, {"profileId": self.perfil})
        self.assertEqual(self.vinculo(self.bruno), ("OWNER", 1, None))

    def test_nome_e_senha_sao_do_cutflow(self):
        for b in ({"name": "Outro"}, {"password": "senha-boa-123"}, {"name": "", "role": "ADMIN"},
                  {"role": "ADMIN", "password": None}):
            self.assertEqual(self.recusa(400, self.ana, b), NO_CUTFLOW, b)
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))
        self.assertEqual(usuarios.obter("ana")["nome"], "Ana")

    def test_corpo_invalido(self):
        for b in (None, [], "x", {"role": "OWNER"}, {"role": None}, {"role": "admin"}, {"role": ["ADMIN"]},
                  {"active": "false"}, {"active": 0}, {"active": None}, {"profileId": 5}, {"profileId": "p" * 101},
                  {"email": "x"}, {"role": "ADMIN", "x": 1}, {"profileId": "\ud800"}):
            self.assertEqual(self.recusa(400, self.ana, b), INVALIDO, b)
        self.assertEqual(self.recusa(400, self.ana, {"profileId": "p" * 100}), SEM_PERFIL)
        self.assertEqual(self.vinculo(self.ana), ("ANALISTA", 1, self.perfil))

    def test_usuario_que_nao_existe(self):
        for uid in ("de-outro-escritorio", self.id_de("tablet"), "maquina"):
            self.assertEqual(self.recusa(404, uid, {"role": "ADMIN"}), SEM_USUARIO, uid)
        self.assertEqual(self.conta("UserBinding"), 2)

    def test_login_apagado_nao_e_alterado(self):
        usuarios.excluir("ana")
        self.assertEqual(self.recusa(404, self.ana, {"role": "ADMIN"}), SEM_USUARIO)
        self.assertNotIn("ana", self.pessoas())


class PerfisTests(Equipe):
    def criar(self, name="Conferente", permissions=()) -> dict:
        return self.chamar("POST", "admin/profiles", b={"name": name, "permissions": list(permissions)})

    def editar(self, pid, name, permissions=()) -> dict:
        return self.chamar("PUT", "admin/profiles/" + pid, b={"name": name, "permissions": list(permissions)})

    def perfis(self) -> list:
        return self.chamar("GET", "admin/profiles")

    def test_cria_sem_repetidas(self):
        p = self.criar("  Conferente ", ["inicio", "notas", "notas", "auditoria.rodar", "inicio"])
        self.assertEqual(p, {"id": p["id"], "name": "Conferente",
                             "permissions": ["inicio", "notas", "auditoria.rodar"], "users": 0})
        self.assertEqual(json.loads(self.linha("Profile", p["id"])["permissions"]), p["permissions"])

    def test_aceita_todas_e_os_limites(self):
        p = self.criar("n" * 60, fiscal_perm.ALL_PERMISSIONS)
        self.assertEqual(p["permissions"], list(fiscal_perm.ALL_PERMISSIONS))
        self.assertEqual(self.criar("a", ["inicio"] * 60)["permissions"], ["inicio"])

    def test_permissao_desconhecida(self):
        for lista, chave in ((["inicio", "voar", "nadar"], "voar"), ([""], ""), (["x" * 60], "x" * 60),
                             (["Inicio"], "Inicio")):
            texto = self.erro(400, "POST", "admin/profiles", b={"name": "Novo", "permissions": lista})
            self.assertEqual(texto, "Permissão desconhecida: %s." % chave)
            texto = self.erro(400, "PUT", "admin/profiles/" + self.perfil, b={"name": "Novo", "permissions": lista})
            self.assertEqual(texto, "Permissão desconhecida: %s." % chave)
        self.assertEqual(self.conta("Profile"), 1)
        self.assertEqual(self.linha("Profile", self.perfil)["name"], "Perfil ana")

    def test_nome_repetido_sem_olhar_maiusculas(self):
        p = self.criar("Conferente")
        for nome in ("conferente", " CONFERENTE ", "Perfil Ana"):
            b = {"name": nome, "permissions": ["voar"]}   # o nome é conferido primeiro
            self.assertEqual(self.erro(409, "POST", "admin/profiles", b=b), NOME_REPETIDO)
        self.assertEqual(self.erro(409, "PUT", "admin/profiles/" + self.perfil,
                                   b={"name": "conferente", "permissions": []}), NOME_REPETIDO)
        self.assertEqual(self.editar(p["id"], "CONFERENTE")["name"], "CONFERENTE")
        self.criar("Ágil")
        self.assertEqual(self.erro(409, "POST", "admin/profiles", b={"name": "ágil", "permissions": []}), NOME_REPETIDO)

    def test_corpo_invalido(self):
        ruins = [None, [], "x", {}, {"name": "N"}, {"permissions": []}, {"name": "N", "permissions": [], "x": 1},
                 {"name": "", "permissions": []}, {"name": "   ", "permissions": []},
                 {"name": "n" * 61, "permissions": []}, {"name": 5, "permissions": []},
                 {"name": "a\ud800", "permissions": []},
                 {"name": "N", "permissions": "inicio"}, {"name": "N", "permissions": None},
                 {"name": "N", "permissions": {"inicio": 1}}, {"name": "N", "permissions": [1]},
                 {"name": "N", "permissions": ["x" * 61]}, {"name": "N", "permissions": ["inicio"] * 61}]
        for b in ruins:
            for method, path in (("POST", "admin/profiles"), ("PUT", "admin/profiles/" + self.perfil),
                                 ("PUT", "admin/profiles/nao-existe")):
                self.assertEqual(self.erro(400, method, path, b=b), INVALIDO, (method, b))
        self.assertEqual(self.conta("Profile"), 1)

    def test_a_mudanca_vale_na_hora(self):
        ctx = self.ctx_de("ana")
        self.erro(403, "GET", "admin/summary", ctx=ctx)
        r = self.editar(self.perfil, "Analista", ["inicio", "gestao", "dados.apagar"])
        self.assertEqual(r, {"id": self.perfil, "name": "Analista",
                             "permissions": ["inicio", "gestao", "dados.apagar"], "users": 1})
        self.chamar("GET", "admin/summary", ctx=ctx)

    def test_edita_um_so(self):
        p = self.criar("Outro", ["notas"])
        self.editar(self.perfil, "Mudou", [])
        self.assertEqual(self.linha("Profile", p["id"])["name"], "Outro")
        self.assertEqual(json.loads(self.linha("Profile", p["id"])["permissions"]), ["notas"])

    def test_lista_por_nome_com_a_contagem_de_quem_existe(self):
        z = self.criar("Zeta")["id"]
        a = self.criar("Alfa")["id"]
        self.usuario("some")
        for login in ("bruno", "some", "chefe"):
            self.vincular(login)
            self.db.execute("UPDATE UserBinding SET profileId = ? WHERE login = ?", (z, login))
        usuarios.excluir("some")
        self.assertEqual([(p["name"], p["users"]) for p in self.perfis()],
                         [("Alfa", 0), ("Perfil ana", 1), ("Zeta", 1)])
        self.assertEqual(self.perfis()[0]["id"], a)

    def test_permissoes_corrompidas_aparecem_vazias(self):
        for guardado, saida in (("{", []), ('{"a":1}', []), ('"inicio"', []), ('["inicio",1,null]', ["inicio"])):
            self.db.execute("UPDATE Profile SET permissions = ?", (guardado,))
            self.assertEqual(self.perfis()[0]["permissions"], saida, guardado)

    def test_nao_apaga_perfil_em_uso(self):
        self.assertEqual(self.erro(409, "DELETE", "admin/profiles/" + self.perfil),
                         "Há 1 usuário(s) com este perfil. Troque o perfil deles antes de apagar.")
        self.mudar(self.bruno, {"role": "ANALISTA", "profileId": self.perfil})
        self.mudar(self.ana, {"active": False})   # desativado ainda usa o perfil
        self.assertIn("Há 2 usuário(s)", self.erro(409, "DELETE", "admin/profiles/" + self.perfil))
        self.assertEqual(self.conta("Profile"), 1)

    def test_apaga_perfil_sem_usuarios(self):
        p = self.criar()["id"]
        self.assertEqual(self.chamar("DELETE", "admin/profiles/" + p), {"ok": True})
        self.assertIsNone(self.linha("Profile", p))
        self.assertEqual(self.conta("Profile"), 1)

    def test_vinculo_de_quem_nao_conta_nao_trava(self):
        usuarios.excluir("ana")
        self.vincular("chefe")
        self.db.execute("UPDATE UserBinding SET profileId = ? WHERE id = ?", (self.perfil, self.chefe))
        self.assertEqual(self.chamar("DELETE", "admin/profiles/" + self.perfil), {"ok": True})
        self.assertIsNone(self.linha("UserBinding", self.chefe)["profileId"])

    def test_perfil_que_nao_existe(self):
        self.assertEqual(self.erro(404, "PUT", "admin/profiles/de-outro", b={"name": "N", "permissions": ["voar"]}),
                         SEM_PERFIL)
        self.assertEqual(self.erro(404, "DELETE", "admin/profiles/de-outro"), SEM_PERFIL)


if __name__ == "__main__":
    unittest.main()
