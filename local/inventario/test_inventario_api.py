"""Rotas do Inventário chamadas direto no handle(): gravação, conflito, permissões, histórico, anexos e arquivo
danificado. Dados numa pasta temporária (NEST_DATA)."""

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import importlib.util  # noqa: E402

import inventario_anexos as anexos  # noqa: E402

_spec = importlib.util.spec_from_file_location("inventario_api_teste", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

MAQUINA = {"papel": "maquina", "admin": False, "usuario": None, "nome": None}
ADMIN = {"papel": "completo", "admin": True, "usuario": "chefe", "nome": "Chefe"}
COMUM = {"papel": "completo", "admin": False, "usuario": "ana", "nome": "Ana"}
JPG = b"\xff\xd8\xff" + b"j" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 20
PDF = b"%PDF-1.4 teste"


def b64(dados):
    return base64.b64encode(dados).decode("ascii")


class Base(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.tmp = tempfile.TemporaryDirectory(prefix="nest-inv-", ignore_cleanup_errors=True)
        self.data = Path(self.tmp.name)
        os.environ["NEST_DATA"] = str(self.data)

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data
        self.tmp.cleanup()

    def get(self, ctx=MAQUINA):
        return api.handle("GET", "", {}, ctx)

    def post(self, rota, corpo, ctx=MAQUINA):
        return api.handle("POST", rota, corpo, ctx)

    def falha(self, status, rota, corpo, ctx=MAQUINA, method="POST", trecho=None):
        with self.assertRaises(Exception) as e:
            api.handle(method, rota, corpo, ctx)
        self.assertEqual(getattr(e.exception, "status", None), status, str(e.exception))
        if trecho:
            self.assertIn(trecho, str(e.exception))

    def local(self, nome="Corte"):
        return next(x["id"] for x in self.get()["locais"] if x["nome"] == nome)

    def novo(self, ctx=MAQUINA, **mais):
        row = {"nome": "Serra", "cat": "Máquina", "local": self.local(), "cond": "novo", "valor": 100, **mais}
        out = self.post("salvar", {"item": row}, ctx)
        return out, next(i for i in out["itens"] if i["id"] == out["id"])

    def item(self, iid):
        return next(i for i in self.get()["itens"] if i["id"] == iid)

    def arquivo(self):
        return self.data / "inventario.json"


class VistaTests(Base):
    def test_vazio_traz_os_locais_padrao_sem_gravar(self):
        v = self.get()
        self.assertEqual((v["rev"], v["itens"], v["proximo"]), (0, [], "PM-0001"))
        self.assertEqual([x["nome"] for x in v["locais"]],
                         ["Corte", "Usinagem", "Montagem", "Pintura", "Expedição", "Almoxarifado", "Escritório"])
        self.assertEqual(len({x["id"] for x in v["locais"]}), 7)
        self.assertEqual(v["categorias"][0], "Máquina")
        self.assertFalse(self.arquivo().exists())

    def test_quem_pode_apagar(self):
        self.assertTrue(self.get(MAQUINA)["pode_apagar"])
        self.assertTrue(self.get(ADMIN)["pode_apagar"])
        self.assertFalse(self.get(COMUM)["pode_apagar"])
        self.assertFalse(self.get({"papel": "completo", "admin": "sim"})["pode_apagar"])

    def test_rotas_desconhecidas(self):
        for method, rota in (("GET", "salvar"), ("GET", "x"), ("POST", ""), ("POST", "x"), ("PUT", "")):
            self.falha(404, rota, {}, method=method)


class SalvarTests(Base):
    def test_cria_com_codigo_historico_e_revisao(self):
        with mock.patch("time.time", return_value=1_700_000_000):
            out, it = self.novo(COMUM)
        self.assertEqual((out["rev"], it["cod"], it["_rv"], it["valor"], it["sit"]), (1, "PM-0001", 1, 100, "uso"))
        self.assertEqual((it["fotos"], it["docs"]), ([], []))
        self.assertEqual(it["hist"], [{"t": 1_700_000_000, "texto": "Cadastrado", "detalhe": "", "por": "Ana"}])
        self.assertEqual(out["proximo"], "PM-0002")
        self.assertEqual(json.loads(self.arquivo().read_text(encoding="utf-8"))["itens"][0]["id"], it["id"])

    def test_computador_principal_assina_o_historico(self):
        self.assertEqual(self.novo()[1]["hist"][0]["por"], "Computador principal")

    def test_codigo_informado_e_repetido(self):
        self.novo(cod="pat-77")
        self.assertEqual(self.get()["itens"][0]["cod"], "PAT-77")
        with self.assertRaises(Exception) as e:
            self.novo(cod="PAT-77")
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(len(self.get()["itens"]), 1)

    def test_editar_mantem_codigo_e_nao_marca_o_proprio_como_repetido(self):
        out, it = self.novo()
        row = dict(it, nome="Serra nova")
        out = self.post("salvar", {"rev": 1, "item": row})
        novo = self.item(it["id"])
        self.assertEqual((out["rev"], novo["nome"], novo["cod"], novo["_rv"]), (2, "Serra nova", "PM-0001", 2))
        self.assertEqual(len(novo["hist"]), 1)   # nada de local ou situação mudou

    def test_editar_nao_aceita_historico_nem_anexos_do_cliente(self):
        _, it = self.novo()
        self.post("salvar", {"rev": 1, "item": dict(it, hist=[], fotos=[{"id": "a"}], docs=[{"id": "b"}], _rv=99)})
        novo = self.item(it["id"])
        self.assertEqual((len(novo["hist"]), novo["fotos"], novo["docs"], novo["_rv"]), (1, [], [], 2))

    def test_editar_local_e_situacao_entra_no_historico(self):
        _, it = self.novo()
        self.post("salvar", {"rev": 1, "item": dict(it, local=self.local("Pintura"), sit="parado")}, COMUM)
        textos = [h["texto"] for h in self.item(it["id"])["hist"]]
        self.assertEqual(textos, ["Cadastrado", "Movido de Corte para Pintura", "Situação: Parado"])

    def test_conflito_so_quando_o_item_mudou_depois(self):
        _, a = self.novo()
        _, b = self.novo(nome="B")
        # a tela viu a rev 1: o item A não mudou desde então, o B sim
        self.post("salvar", {"rev": 1, "item": dict(a, nome="A2")})
        self.falha(409, "salvar", {"rev": 1, "item": dict(b, nome="B2")})
        for rev in (None, True, "3", 1.0):
            self.falha(409, "salvar", {"rev": rev, "item": dict(b, nome="B2")})
        self.falha(409, "salvar", {"item": dict(b, nome="B2")})
        self.assertEqual(self.item(b["id"])["nome"], "B")

    def test_entradas_ruins(self):
        for corpo in ({}, {"item": "x"}, {"item": []}):
            self.falha(400, "salvar", corpo)
        self.falha(404, "salvar", {"item": {"id": "../x"}})
        self.falha(404, "salvar", {"rev": 0, "item": {"id": "nao-existe"}})
        self.assertFalse(self.arquivo().exists())

    def test_limite_de_itens(self):
        with mock.patch.object(api, "MAX_ITENS", 2):
            self.novo()
            self.novo()
            with self.assertRaises(Exception) as e:
                self.novo()
        self.assertEqual(e.exception.status, 400)
        self.assertEqual(api.MAX_ITENS, 3000)

    def test_historico_tem_teto_e_guarda_o_cadastro(self):
        _, it = self.novo()
        with mock.patch.object(api, "MAX_HIST", 3):
            for n, nome in enumerate(["Pintura", "Corte", "Pintura", "Corte"]):
                self.post("mover", {"rev": n + 1, "id": it["id"], "local": self.local(nome)})
        h = self.item(it["id"])["hist"]
        self.assertEqual([x["texto"] for x in h],
                         ["Cadastrado", "Movido de Corte para Pintura", "Movido de Pintura para Corte"])
        self.assertEqual(api.MAX_HIST, 200)


class MoverTests(Base):
    def test_move_e_registra(self):
        _, it = self.novo(resp="Ana", pos="P1")
        out = self.post("mover", {"rev": 1, "id": it["id"], "local": self.local("Pintura"), "pos": "Cabine",
                                  "resp": "Rui", "motivo": "layout"}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual((out["rev"], novo["local"], novo["pos"], novo["resp"], novo["_rv"]),
                         (2, self.local("Pintura"), "Cabine", "Rui", 2))
        self.assertEqual((novo["hist"][-1]["texto"], novo["hist"][-1]["detalhe"], novo["hist"][-1]["por"]),
                         ("Movido de Corte para Pintura", "layout", "Ana"))

    def test_so_a_posicao(self):
        _, it = self.novo(pos="P1")
        self.post("mover", {"rev": 1, "id": it["id"], "local": it["local"], "pos": "P2"})
        self.assertEqual(self.item(it["id"])["hist"][-1]["texto"], "Mudou de posição em Corte")

    def test_recusa(self):
        _, it = self.novo(pos="P1")
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": it["local"], "pos": "P1"}, trecho="já está")
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": "nenhum"})
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": self.local("Pintura"), "motivo": "m" * 121})
        self.falha(409, "mover", {"rev": 0, "id": it["id"], "local": self.local("Pintura")})
        self.assertEqual(self.item(it["id"])["_rv"], 1)


class SituacaoTests(Base):
    def test_manutencao_ida_e_volta(self):
        _, it = self.novo()
        self.post("manutencao", {"rev": 1, "id": it["id"], "em": True, "motivo": "correia"}, COMUM)
        self.assertEqual(self.item(it["id"])["sit"], "manut")
        self.post("manutencao", {"rev": 2, "id": it["id"], "em": False}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual(novo["sit"], "uso")
        self.assertEqual([(h["texto"], h["detalhe"]) for h in novo["hist"][1:]],
                         [("Enviado para manutenção", "correia"), ("Voltou da manutenção", "")])

    def test_manutencao_recusa(self):
        _, it = self.novo()
        for em in (None, "sim", 1):
            self.falha(400, "manutencao", {"rev": 1, "id": it["id"], "em": em})
        self.falha(400, "manutencao", {"rev": 1, "id": it["id"], "em": False})   # não está em manutenção
        self.post("manutencao", {"rev": 1, "id": it["id"], "em": True})
        self.falha(400, "manutencao", {"rev": 2, "id": it["id"], "em": True})

    def test_baixa_e_reativar(self):
        _, it = self.novo()
        self.falha(403, "baixa", {"rev": 1, "id": it["id"], "motivo": "queimou"}, COMUM)
        self.falha(400, "baixa", {"rev": 1, "id": it["id"], "motivo": "  "}, ADMIN)
        self.post("baixa", {"rev": 1, "id": it["id"], "motivo": "queimou"}, ADMIN)
        self.assertEqual(self.item(it["id"])["sit"], "baixado")
        self.falha(400, "baixa", {"rev": 2, "id": it["id"], "motivo": "de novo"}, ADMIN)
        self.falha(400, "manutencao", {"rev": 2, "id": it["id"], "em": True})
        self.falha(400, "mover", {"rev": 2, "id": it["id"], "local": self.local("Pintura")})
        self.falha(403, "reativar", {"rev": 2, "id": it["id"]}, COMUM)
        self.post("reativar", {"rev": 2, "id": it["id"]})
        novo = self.item(it["id"])
        self.assertEqual(novo["sit"], "parado")
        self.assertEqual([h["texto"] for h in novo["hist"][1:]], ["Baixado", "Reativado"])
        self.falha(400, "reativar", {"rev": 3, "id": it["id"]})

    def test_editar_item_baixado_nao_tira_a_baixa(self):
        _, it = self.novo()
        self.post("baixa", {"rev": 1, "id": it["id"], "motivo": "x"})
        self.post("salvar", {"rev": 2, "item": dict(it, nome="Outro", sit="uso")}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual((novo["nome"], novo["sit"]), ("Outro", "baixado"))

    def test_excluir(self):
        _, it = self.novo()
        _, outro = self.novo(nome="Fica")
        self.post("anexo/enviar", {"id": it["id"], "classe": "foto", "nome": "a.jpg", "dados": b64(JPG)})
        arq = list((self.data / "inventario-anexos").iterdir())
        self.assertEqual(len(arq), 1)
        self.falha(403, "excluir", {"rev": 3, "id": it["id"]}, COMUM)
        self.falha(409, "excluir", {"rev": 2, "id": it["id"]})   # o anexo mudou o item na rev 3
        out = self.post("excluir", {"rev": 3, "id": it["id"]}, ADMIN)
        self.assertEqual([i["id"] for i in out["itens"]], [outro["id"]])
        self.assertFalse(arq[0].exists())


class LocalTests(Base):
    def test_cria_e_renomeia(self):
        out = self.post("local/salvar", {"local": {"nome": " Expedição 2 "}}, COMUM)
        novo = out["locais"][-1]
        self.assertEqual((out["rev"], novo["nome"], novo["_rv"], len(out["locais"])), (1, "Expedição 2", 1, 8))
        out = self.post("local/salvar", {"rev": 1, "local": {"id": novo["id"], "nome": "Docas"}})
        self.assertEqual(out["locais"][-1]["nome"], "Docas")

    def test_nome_repetido_vazio_longo_e_conflito(self):
        self.falha(409, "local/salvar", {"local": {"nome": "corte"}})
        for nome in ("", "a" * 41, 5):
            self.falha(400, "local/salvar", {"local": {"nome": nome}})
        self.falha(400, "local/salvar", {"local": "x"})
        self.falha(404, "local/salvar", {"rev": 0, "local": {"id": "nada", "nome": "Y"}})
        ident = self.local()
        self.post("local/salvar", {"rev": 0, "local": {"id": ident, "nome": "Corte A"}})
        self.falha(409, "local/salvar", {"rev": 0, "local": {"id": ident, "nome": "Corte B"}})
        self.post("local/salvar", {"rev": 1, "local": {"id": ident, "nome": "CORTE A"}})   # só a caixa: pode

    def test_limite_de_locais(self):
        with mock.patch.object(api, "MAX_LOCAIS", 8):
            self.post("local/salvar", {"local": {"nome": "Oito"}})
            self.falha(400, "local/salvar", {"local": {"nome": "Nove"}})
        self.assertEqual(api.MAX_LOCAIS, 100)

    def test_apagar_so_vazio_e_so_quem_pode(self):
        _, it = self.novo()
        self.falha(403, "local/apagar", {"rev": 1, "id": self.local("Pintura")}, COMUM)
        self.falha(400, "local/apagar", {"rev": 1, "id": it["local"]}, ADMIN, trecho="item")
        out = self.post("local/apagar", {"rev": 1, "id": self.local("Pintura")}, ADMIN)
        self.assertNotIn("Pintura", [x["nome"] for x in out["locais"]])
        self.falha(404, "local/apagar", {"rev": 2, "id": "nada"}, ADMIN)


class AnexoTests(Base):
    def enviar(self, iid, dados=JPG, classe="foto", nome="a.jpg", ctx=MAQUINA):
        return self.post("anexo/enviar", {"id": iid, "classe": classe, "nome": nome, "dados": b64(dados)}, ctx)

    def test_envia_le_e_apaga(self):
        _, it = self.novo()
        out = self.enviar(it["id"], ctx=COMUM)
        foto = self.item(it["id"])["fotos"][0]
        self.assertEqual((out["rev"], foto["nome"], foto["tipo"], foto["bytes"]), (2, "a.jpg", "jpg", len(JPG)))
        self.assertRegex(foto["id"], r"^a[0-9a-f]{16}$")
        self.assertEqual((self.data / "inventario-anexos" / (foto["id"] + ".jpg")).read_bytes(), JPG)
        lido = api.handle("GET", "anexo/" + foto["id"], {}, COMUM)
        self.assertEqual((lido["nome"], lido["tipo"], base64.b64decode(lido["dados"])), ("a.jpg", "jpg", JPG))
        self.falha(403, "anexo/apagar", {"rev": 2, "id": it["id"], "aid": foto["id"]}, COMUM)
        self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": foto["id"]}, ADMIN)
        self.assertEqual(self.item(it["id"])["fotos"], [])
        self.assertEqual(list((self.data / "inventario-anexos").iterdir()), [])
        self.falha(404, "anexo/" + foto["id"], {}, method="GET")

    def test_documento_pdf(self):
        _, it = self.novo()
        self.enviar(it["id"], PDF, "doc", "nota.pdf")
        self.assertEqual(self.item(it["id"])["docs"][0]["tipo"], "pdf")
        self.enviar(it["id"], PNG, "doc", "x.png")
        self.assertEqual(self.item(it["id"])["docs"][1]["tipo"], "png")

    def test_recusa(self):
        _, it = self.novo()
        envio = lambda **k: {"id": it["id"], "classe": "foto", "nome": "a.jpg", "dados": b64(JPG), **k}  # noqa: E731
        self.falha(400, "anexo/enviar", envio(classe="video"))
        self.falha(400, "anexo/enviar", envio(dados="!!!"))
        self.falha(400, "anexo/enviar", envio(dados=""))
        self.falha(400, "anexo/enviar", envio(dados=7))
        self.falha(400, "anexo/enviar", envio(nome=""))
        self.falha(400, "anexo/enviar", envio(nome="n" * 121))
        self.falha(400, "anexo/enviar", envio(dados=b64(b"MZ executavel")))
        self.falha(400, "anexo/enviar", envio(dados=b64(PDF)), trecho="foto")   # PDF não é foto
        self.falha(404, "anexo/enviar", envio(id="nada"))
        self.falha(404, "anexo/aaaaaaaaaaaaaaaaa", {}, method="GET")
        self.falha(404, "anexo/..%2f..%2fstore", {}, method="GET")
        self.assertFalse((self.data / "inventario-anexos").exists())

    def test_tamanho_dos_dois_lados(self):
        _, it = self.novo()
        self.assertEqual((anexos.FOTO_MAX, anexos.DOC_MAX, anexos.COTA, anexos.POR_ITEM),
                         (5 * 1024 * 1024, 10 * 1024 * 1024, 150 * 1024 * 1024, 5))
        with mock.patch.object(anexos, "FOTO_MAX", len(JPG)), mock.patch.object(anexos, "DOC_MAX", len(PDF)):
            self.enviar(it["id"], JPG)
            self.falha(413, "anexo/enviar", {"id": it["id"], "classe": "foto", "nome": "a", "dados": b64(JPG + b"x")})
            self.enviar(it["id"], PDF, "doc")
            self.falha(413, "anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "a", "dados": b64(PDF + b"x")})

    def test_quantidade_por_item_e_cota(self):
        _, it = self.novo()
        with mock.patch.object(anexos, "POR_ITEM", 1):
            self.enviar(it["id"])
            with self.assertRaises(Exception) as e:
                self.enviar(it["id"])
            self.assertEqual(e.exception.status, 400)
            self.enviar(it["id"], PDF, "doc")   # a contagem é por tipo de lista
        with mock.patch.object(anexos, "COTA", len(JPG) + len(PDF) + len(PNG)):
            self.enviar(it["id"], PNG)
            with self.assertRaises(Exception) as e:
                self.enviar(it["id"], PNG)
            self.assertEqual(e.exception.status, 413)
        self.assertEqual(len(list((self.data / "inventario-anexos").iterdir())), 3)

    def test_falha_ao_gravar_o_cadastro_nao_deixa_arquivo_solto(self):
        _, it = self.novo()
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                self.enviar(it["id"])
        self.assertEqual(list((self.data / "inventario-anexos").iterdir()), [])
        self.assertEqual(self.item(it["id"])["fotos"], [])

    def test_falha_ao_gravar_a_exclusao_mantem_o_arquivo(self):
        _, it = self.novo()
        self.enviar(it["id"])
        aid = self.item(it["id"])["fotos"][0]["id"]
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": aid})
            with self.assertRaises(OSError):
                self.post("excluir", {"rev": 2, "id": it["id"]})
        self.assertTrue((self.data / "inventario-anexos" / (aid + ".jpg")).exists())

    def test_anexo_de_outro_item_nao_e_apagado(self):
        _, a = self.novo()
        _, b = self.novo()
        self.enviar(a["id"])
        aid = self.item(a["id"])["fotos"][0]["id"]
        self.falha(404, "anexo/apagar", {"rev": 3, "id": b["id"], "aid": aid})
        self.assertEqual(len(self.item(a["id"])["fotos"]), 1)

    def test_arquivo_sumido_do_disco(self):
        _, it = self.novo()
        self.enviar(it["id"])
        aid = self.item(it["id"])["fotos"][0]["id"]
        (self.data / "inventario-anexos" / (aid + ".jpg")).unlink()
        self.falha(404, "anexo/" + aid, {}, method="GET")
        self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": aid})   # o registro ainda sai


class DanoTests(Base):
    def test_arquivo_estragado_nao_e_sobrescrito(self):
        for ruim in ("{quebrado", "[1]", '{"rev": 1}', '{"rev": "1", "itens": [], "locais": []}',
                     '{"rev": 1, "itens": [7], "locais": []}', '{"rev": 1, "itens": [], "locais": [7]}',
                     '{"rev": 1, "itens": {}, "locais": []}'):
            self.arquivo().write_text(ruim, encoding="utf-8")
            self.falha(503, "", {}, method="GET")
            self.falha(503, "local/salvar", {"local": {"nome": "Z"}})
            self.assertEqual(self.arquivo().read_text(encoding="utf-8"), ruim)


class FrasesTests(Base):
    def frase(self, status, esperado, rota, corpo, ctx=MAQUINA, method="POST"):
        with self.assertRaises(Exception) as e:
            api.handle(method, rota, corpo, ctx)
        self.assertEqual((getattr(e.exception, "status", None), str(e.exception)), (status, esperado))

    def test_frases_das_recusas(self):
        out, it = self.novo()
        rev, iid = out["rev"], it["id"]
        loc = it["local"]
        self.frase(404, "Caminho do inventário desconhecido.", "nada", {})
        self.frase(403, "Só o computador principal ou um administrador pode fazer isso.", "excluir",
                   {"id": iid, "rev": rev}, COMUM)
        self.frase(404, "Item não encontrado.", "mover", {"id": "nao", "rev": rev})
        self.frase(404, "Item não encontrado.", "salvar", {"item": {"id": "nao"}, "rev": rev})
        self.frase(409, "Alterado em outro aparelho. A tela foi atualizada; confira e repita.", "excluir",
                   {"id": iid, "rev": rev - 1})
        self.frase(400, "Item inválido.", "salvar", {"item": 3})
        self.frase(409, "Já existe um item com o código PM-0001.", "salvar",
                   {"item": {**it, "id": None, "cod": "PM-0001"}})
        self.frase(400, "O item já está nesse lugar.", "mover", {"id": iid, "rev": rev, "local": loc})
        self.frase(400, "Posição passa de 60 caracteres.", "mover",
                   {"id": iid, "rev": rev, "local": loc, "pos": "a" * 61})
        self.frase(400, "Responsável passa de 60 caracteres.", "mover",
                   {"id": iid, "rev": rev, "local": loc, "resp": "a" * 61})
        self.frase(400, "Motivo passa de 120 caracteres.", "baixa", {"id": iid, "rev": rev, "motivo": "a" * 121})
        self.frase(400, "O item já está nessa situação.", "manutencao", {"id": iid, "rev": rev, "em": False})
        self.frase(400, "O item não está baixado.", "reativar", {"id": iid, "rev": rev})
        self.frase(404, "Arquivo não encontrado.", "anexo/apagar", {"id": iid, "rev": rev, "aid": "x"})
        self.frase(404, "Arquivo não encontrado.", "anexo/x", {}, method="GET")
        self.frase(400, "Tipo de anexo inválido.", "anexo/enviar", {"id": iid, "classe": "x"})
        self.frase(404, "Item não encontrado.", "anexo/enviar", {"id": "nao", "classe": "doc"})
        self.frase(400, "Nome do arquivo passa de 120 caracteres.", "anexo/enviar",
                   {"id": iid, "classe": "doc", "nome": "a" * 121, "dados": b64(PDF)})
        baixado = self.post("baixa", {"id": iid, "rev": rev, "motivo": "quebrou"})
        self.frase(400, "O item está baixado. Reative antes.", "mover",
                   {"id": iid, "rev": baixado["rev"], "local": loc})

    def test_frases_dos_locais_e_limites(self):
        out, it = self.novo()
        loc = it["local"]
        self.frase(400, "Local inválido.", "local/salvar", {"local": 3})
        self.frase(400, "Nome do local passa de 40 caracteres.", "local/salvar", {"local": {"nome": "a" * 41}})
        self.frase(404, "Local não encontrado.", "local/salvar", {"local": {"id": "x", "nome": "Z"}, "rev": 1})
        self.frase(404, "Local não encontrado.", "local/apagar", {"id": "x", "rev": 1})
        self.frase(409, "Já existe um local com esse nome.", "local/salvar", {"local": {"nome": "corte"}})
        self.frase(400, "Há item neste local. Mova-o antes de apagar.", "local/apagar",
                   {"id": loc, "rev": out["rev"]})
        with mock.patch.object(api, "MAX_ITENS", 1), mock.patch.object(api, "MAX_LOCAIS", 7):
            self.frase(400, "Limite de itens atingido.", "salvar", {"item": {**it, "id": None, "cod": ""}})
            self.frase(400, "Limite de locais atingido.", "local/salvar", {"local": {"nome": "Z"}})
        with mock.patch.object(anexos, "POR_ITEM", 0):
            self.frase(400, "No máximo 0 por item.", "anexo/enviar", {"id": it["id"], "classe": "doc"})

    def test_frase_do_arquivo_ilegivel(self):
        self.arquivo().write_text("{x", encoding="utf-8")
        self.frase(503, "Dados do inventário ilegíveis.", "", {}, method="GET")


class RegrasFinasTests(Base):
    def test_ids_e_locais_de_partida(self):
        self.assertEqual({x["_rv"] for x in self.get()["locais"]}, {0})
        out, it = self.novo()
        self.assertRegex(it["id"], r"^it[0-9a-f]{16}$")
        locais = self.post("local/salvar", {"local": {"nome": "Z"}})["locais"]
        self.assertRegex(locais[-1]["id"], r"^loc[0-9a-f]{16}$")

    def test_registro_sem_revisao_aceita_revisao_zero(self):
        self.arquivo().write_text(json.dumps({"rev": 0, "itens": [], "locais": [{"id": "a", "nome": "A"}]}),
                                  encoding="utf-8")
        out = self.post("local/salvar", {"rev": 0, "local": {"id": "a", "nome": "B"}})
        self.assertEqual(out["locais"][0]["nome"], "B")

    def test_historico_assina_pelo_usuario_sem_nome(self):
        _, it = self.novo({**COMUM, "nome": None})
        self.assertEqual(it["hist"][0]["por"], "ana")

    def test_historico_no_teto_guarda_o_cadastro_e_tira_so_o_mais_antigo(self):
        with mock.patch.object(api, "MAX_HIST", 3):
            out, it = self.novo()
            for n in range(3):
                out = self.post("manutencao", {"id": it["id"], "rev": out["rev"], "em": n % 2 == 0,
                                               "motivo": "m%d" % n})
        hist = self.item(it["id"])["hist"]
        self.assertEqual([h["detalhe"] for h in hist], ["", "m1", "m2"])
        self.assertEqual(hist[0]["texto"], "Cadastrado")

    def test_mudanca_pela_edicao_sai_sem_motivo_e_local_apagado_tem_nome(self):
        out, it = self.novo()
        doc = json.loads(self.arquivo().read_text(encoding="utf-8"))
        doc["itens"][0]["local"] = "sumiu"
        self.arquivo().write_text(json.dumps(doc), encoding="utf-8")
        out = self.post("salvar", {"rev": out["rev"], "item": {**it, "local": self.local("Pintura")}})
        ultima = self.item(it["id"])["hist"][-1]
        self.assertEqual((ultima["texto"], ultima["detalhe"]), ("Movido de local removido para Pintura", ""))

    def test_editar_item_baixado_mantem_a_baixa(self):
        out, it = self.novo()
        out = self.post("baixa", {"id": it["id"], "rev": out["rev"], "motivo": "quebrou"})
        self.post("salvar", {"rev": out["rev"], "item": {**it, "sit": "baixado", "nome": "Serra velha"}})
        depois = self.item(it["id"])
        self.assertEqual((depois["nome"], depois["sit"]), ("Serra velha", "baixado"))


class DocumentoTests(Base):
    def enviar(self):
        _, it = self.novo()
        out = self.post("anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "nota.pdf", "dados": b64(PDF)})
        return out, self.item(it["id"]), self.item(it["id"])["docs"][0]

    def arquivos(self):
        return list((self.data / anexos.PASTA).glob("*"))

    def test_le_o_documento(self):
        _, _, doc = self.enviar()
        lido = api.handle("GET", "anexo/" + doc["id"], {}, MAQUINA)
        self.assertEqual((lido["id"], lido["nome"], lido["tipo"]), (doc["id"], "nota.pdf", "pdf"))

    def test_apagar_o_documento_remove_o_arquivo_e_marca_a_revisao(self):
        out, it, doc = self.enviar()
        out = self.post("anexo/apagar", {"id": it["id"], "rev": out["rev"], "aid": doc["id"]})
        depois = self.item(it["id"])
        self.assertEqual((depois["docs"], depois["_rv"], self.arquivos()), ([], out["rev"], []))

    def test_excluir_o_item_remove_o_documento(self):
        out, it, _ = self.enviar()
        self.post("excluir", {"id": it["id"], "rev": out["rev"]})
        self.assertEqual(self.arquivos(), [])

    def test_gravacao_que_falha_nao_deixa_documento_solto(self):
        _, it = self.novo()
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("cheio")):
            with self.assertRaises(OSError):
                self.post("anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "n.pdf", "dados": b64(PDF)})
        self.assertEqual(self.arquivos(), [])


class ArquivoLimitesTests(Base):
    def frase(self, status, esperado, fn, *args):
        with self.assertRaises(Exception) as e:
            fn(*args)
        self.assertEqual((getattr(e.exception, "status", None), str(e.exception)), (status, esperado))

    def test_frases_do_arquivo(self):
        grande = b64(b"%PDF-" + b"x" * (5 * 1024 * 1024))
        self.frase(413, "Arquivo maior que 5 MB.", anexos.decodificar, grande, "foto")
        self.frase(413, "Arquivo maior que 10 MB.", anexos.decodificar, "A" * 15_000_000, "doc")
        self.frase(400, "Arquivo inválido.", anexos.decodificar, "", "doc")
        self.frase(400, "Arquivo inválido.", anexos.decodificar, b64(PNG) + "!!!!", "doc")
        self.frase(400, "Envie uma foto JPG ou PNG.", anexos.decodificar, b64(PDF), "foto")
        self.frase(400, "Envie PDF, JPG ou PNG.", anexos.decodificar, b64(b"outro"), "doc")

    def test_texto_longo_e_recusado_antes_de_decodificar(self):
        with mock.patch.object(anexos, "FOTO_MAX", 30):
            self.frase(413, "Arquivo maior que 0 MB.", anexos.decodificar, "!" * 41, "foto")
            self.frase(400, "Arquivo inválido.", anexos.decodificar, "!" * 40, "foto")

    def test_frase_da_cota(self):
        with mock.patch.object(anexos, "COTA", 2 * 1024 * 1024):
            self.frase(413, "O espaço para fotos e documentos acabou (2 MB).", anexos.salvar,
                       b"x" * (2 * 1024 * 1024 + 1), "pdf")

    def test_apagar_o_que_ja_sumiu_nao_reclama(self):
        anexos.apagar("a" + "0" * 16, "pdf")

    def test_nome_conferido_antes_de_virar_caminho(self):
        for aid, tipo in (("../x", "pdf"), ("a" + "0" * 16, "exe"), (None, "pdf")):
            self.frase(404, "Arquivo não encontrado.", anexos.ler, aid, tipo)
        self.frase(404, "Arquivo não encontrado.", anexos.ler, "a" + "0" * 16, "pdf")


if __name__ == "__main__":
    unittest.main()
