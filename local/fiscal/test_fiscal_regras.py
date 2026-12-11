"""Regras do módulo Fiscal: catálogo, motor de NF-e e NFS-e, faixa do ISS, veredito, tabela Rule e apresentação.

Porta engine.test.ts (motor, veredito, datas da Reforma, regra por NCM), nfse.test.ts (regras e faixa do ISS),
units.test.ts (present.ts) e o cache de regras do pipeline.test.ts. Os documentos são montados direto no formato
ParsedDocument (a leitura do XML é testada em test_fiscal_xml.py). Os valores esperados literais foram conferidos
com o motor original.
"""
import ast
import json
import math
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from fiscal_apoio import FiscalTest, cnpj, fiscal_db  # noqa: E402

import fiscal_acoes  # noqa: E402
import fiscal_catalog  # noqa: E402
import fiscal_iss  # noqa: E402
import fiscal_num  # noqa: E402
import fiscal_rules  # noqa: E402
import fiscal_rules_nfse  # noqa: E402

RULES = fiscal_catalog.RULES
CODIGOS = [
    "cfop-cclasstrib-remessa", "cfop-sem-valores-ibs-cbs", "cfop-sem-regra-ibs-cbs", "cst-ibscbs-formato",
    "cst-cclasstrib-coerencia", "crt1-icms-por-cst", "crt3-icms-por-csosn", "cst-pis-atipico-simples",
    "cst-cofins-atipico-simples", "chave-dv", "situacao-sefaz", "ibscbs-obrigatorio", "destino-cadastro",
    "nfse-codigo-servico", "nfse-aliquota-iss", "nfse-calculo-iss", "nfse-iss-sem-tributacao", "nfse-mei-iss",
    "nfse-retencao-tomador", "nfse-valor-liquido", "nfse-ibscbs",
]
CLIENTE = cnpj("112223330001")
FORNECEDOR = cnpj("112233440001")
PRESTADOR = cnpj("778899110001")
CTX = {"cnpjRoot": CLIENTE[:8], "cityCode": "4115200", "city": "Maringá"}
CHAVE = "3526102694750800019555001000004236144820635" "5"   # os 43 dígitos do teste original e o DV deles


def quando(texto):
    return fiscal_num.parse_date(texto)


def regra(base, **troca):
    return {**next(r for r in RULES if r["code"] == base), **troca}


def parte(doc, cidade="Maringá", codigo="4115200", **extra):
    return {"cnpj": doc, "name": "Parte", "city": cidade, "cityCode": codigo, "uf": "PR", **extra}


def item(n=1, cfop="5102", ncm="94016100", tabela="CST", icms="00", pis="01", cofins=None, ibs=("000", "000001"),
         valores=True):
    """Item como o construtor de XML do original gera. ibs=None: item sem o grupo IBSCBS."""
    com = ibs is not None and valores
    return {"n": n, "code": "1", "description": "Item", "ncm": ncm, "cfop": cfop, "unit": "UN", "qty": 1.0,
            "unitValue": 100.0, "total": 100.0, "icmsTable": tabela, "cstIcms": icms, "vIcms": 12.0, "cstPis": pis,
            "vPis": 0.0, "cstCofins": pis if cofins is None else cofins, "vCofins": 0.0, "hasIbsCbs": ibs is not None,
            "cstIbsCbs": ibs[0] if ibs else None, "cClassTrib": ibs[1] if ibs else None,
            "pIbs": 0.1 if com else 0.0, "vIbs": 0.1 if com else 0.0, "pCbs": 0.9 if com else 0.0,
            "vCbs": 0.9 if com else 0.0}


def nota(items=None, crt="3", data="2026-10-20T10:00:00-03:00", cstat="100", **troca):
    return {"kind": "documento", "model": "55", "key": CHAVE, "number": "4236", "series": "1",
            "issuedAt": quando(data), "emitter": parte(FORNECEDOR, crt=crt), "recipient": parte(CLIENTE),
            "cStat": cstat, "items": [item()] if items is None else items, **troca}


def nfse(rate=5.0, valor=1000.0, retencao="1", irrf=0.0, iss=None, tributacao="1", ibscbs=True, simples="1",
         codigo="170101", tomador=None, data="2026-10-15T10:00:00-03:00", cstat="100", **dados):
    """NFS-e como o construtor de XML do original gera; `dados` troca campos de doc["nfse"]."""
    if iss is None:
        iss = fiscal_num.js_round(valor * rate) / 100 if tributacao == "1" and simples != "2" else 0.0
    retido = (iss if retencao == "2" else 0.0) + irrf
    detalhe = {"serviceCode": codigo, "issTributacao": tributacao, "issRetention": retencao, "issBase": valor,
               "issRate": rate, "issValue": iss, "serviceValue": valor, "discounts": 0.0, "retentionsTotal": retido,
               "netValue": valor - retido, "incidenceCityCode": "4115200", "simplesOption": simples,
               "hasIbsCbs": ibscbs}
    detalhe.update(dados)
    crt = {"2": "1", "3": "1", "1": "3"}.get(simples)
    return {"kind": "documento", "model": "NFSE", "key": "4" * 50, "number": "501", "series": "1",
            "issuedAt": quando(data), "emitter": parte(PRESTADOR, crt=crt), "recipient": parte(tomador or CLIENTE),
            "cStat": cstat, "items": [item(ibs=None)], "nfse": detalhe}


def auditar(doc, regras=None, ctx=None, **kw):
    return fiscal_rules.audit_document(doc, RULES if regras is None else regras, ctx or CTX, **kw)


def sev(resultado, code):
    return [f["severity"] for f in resultado["findings"] if f["ruleCode"] == code]


def achado(resultado, code):
    achados = [f for f in resultado["findings"] if f["ruleCode"] == code]
    assert len(achados) == 1, (code, achados)
    return achados[0]


def veredito(direcao, doc):
    r = auditar(doc)
    return fiscal_rules.verdict_for(direcao, r["status"], r["findings"], RULES)


REMESSA_ERRADA = {"cfop": "5949", "icms": "41", "ibs": ("410", "000001"), "valores": False}


# ---------- catálogo ----------

class CatalogoTests(unittest.TestCase):
    def test_21_regras_na_ordem_e_com_a_acao(self):
        self.assertEqual([r["code"] for r in RULES], CODIGOS)
        pedem = [r["code"] for r in RULES if r["action"] == "cancelar_reemitir"]
        self.assertEqual(sorted(pedem), sorted(fiscal_acoes.CANCELAR_REEMITIR))
        self.assertEqual({r["action"] for r in RULES}, {"cancelar_reemitir", "conferir"})
        self.assertEqual(regra("destino-cadastro")["action"], "conferir")

    def test_acoes(self):
        self.assertEqual(fiscal_acoes.CANCELAR_REEMITIR, [
            "cfop-cclasstrib-remessa", "cfop-sem-valores-ibs-cbs", "ibscbs-obrigatorio", "cst-cclasstrib-coerencia",
            "cst-ibscbs-formato", "crt1-icms-por-cst", "crt3-icms-por-csosn", "nfse-codigo-servico",
            "nfse-aliquota-iss", "nfse-calculo-iss", "nfse-iss-sem-tributacao"])
        self.assertEqual(fiscal_acoes.action_for("nfse-calculo-iss"), "cancelar_reemitir")
        self.assertEqual(fiscal_acoes.action_for("nao-existe"), "conferir")

    def test_o_produto_se_chama_cutflow_fiscal(self):
        r = regra("cfop-sem-regra-ibs-cbs")
        self.assertEqual(r["what"], "o CFOP {cfop} não tem regra de IBS/CBS cadastrada no Piu Core Fiscal.")
        self.assertEqual(r["how"], "confira o item manualmente e peça à equipe do Piu Core Fiscal para incluir o CFOP "
                                   "{cfop} nas regras.")
        self.assertNotIn("Nay Fiscal", json.dumps(RULES, ensure_ascii=False))

    def test_datas_da_reforma(self):
        self.assertEqual(fiscal_catalog.REFORMA, {"cbsTeste": 0.009, "ibsTeste": 0.001, "inicio": "2026-01-01",
                                                  "grupoObrigatorioDesde": "2026-08-03"})
        self.assertEqual(fiscal_catalog.INICIO_REFORMA, quando("2026-01-01T03:00:00Z"))
        r = regra("ibscbs-obrigatorio")
        self.assertEqual(r["definition"], {"desde": fiscal_catalog.REFORMA["grupoObrigatorioDesde"]})
        self.assertIn("03/08/2026", r["description"])

    def test_mapas_de_cfop(self):
        mapa = fiscal_catalog.MAPA_CCLASS_POR_CFOP
        self.assertEqual(len(mapa), 48)
        self.assertEqual(list(mapa), sorted(mapa))   # a ordem das chaves do JavaScript
        self.assertEqual((fiscal_catalog.CCLASS_REMESSA, fiscal_catalog.CCLASS_ZFM), ("410999", "200022"))
        self.assertEqual((mapa["5901"], mapa["6949"], mapa["6109"], mapa["6110"]),
                         ("410999", "410999", "200022", "200022"))
        self.assertNotIn("5922", mapa)
        self.assertEqual(fiscal_catalog.MATRIZ_VENDA, [
            "1410", "2202", "1202", "5101", "5102", "5401", "5403", "5405", "6101", "6102", "6107", "6108", "6401",
            "6403", "6404"])
        self.assertEqual(regra("cfop-cclasstrib-remessa")["definition"], {"mapa": mapa, "exigir": "presenca"})
        sem = regra("cfop-sem-valores-ibs-cbs")["definition"]
        self.assertEqual(sem["exigir"], "ausencia")
        self.assertEqual(sem["mapa"], {c: "ausente" for c, v in mapa.items() if v == "410999"})
        self.assertEqual(regra("cfop-sem-regra-ibs-cbs")["definition"],
                         {"conhecidos": fiscal_catalog.MATRIZ_VENDA + list(mapa)})


class _Js:
    """Leitor mínimo dos literais de JavaScript usados no catálogo (objetos, listas, textos, spread e nomes)."""

    TOKEN = re.compile(r"\s*(\.\.\.|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|[A-Za-z_][\w.]*|\d+(?:\.\d+)?|[{}\[\]():,])")

    def __init__(self, texto, nomes):
        self.tokens = self.TOKEN.findall(texto)
        self.nomes = nomes
        self.i = 0

    def pega(self):
        self.i += 1
        return self.tokens[self.i - 1]

    @staticmethod
    def texto(token, nomes):
        corpo = re.sub(r"\\(.)", r"\1", token[1:-1])
        if token[0] == "`":
            corpo = re.sub(r"\$\{(\w+)\}", lambda m: nomes[m.group(1)], corpo)
        return corpo

    def valor(self):
        t = self.pega()
        if t in ("{", "["):
            fim = "}" if t == "{" else "]"
            saida = {} if t == "{" else []
            while self.tokens[self.i] != fim:
                if self.tokens[self.i] == "...":
                    self.i += 1
                    mais = self.valor()
                    saida.update(mais) if t == "{" else saida.extend(mais)
                elif t == "[":
                    saida.append(self.valor())
                else:
                    chave = self.pega()
                    chave = self.texto(chave, self.nomes) if chave[0] in "'`" else chave
                    assert self.pega() == ":"
                    saida[chave] = self.valor()
                if self.tokens[self.i] == ",":
                    self.i += 1
            self.i += 1
            return saida
        if t[0] in "'`":
            return self.texto(t, self.nomes)
        if t[0].isdigit():
            return float(t) if "." in t else int(t)
        if t == "null":
            return None
        if t == "Object.keys":
            assert self.pega() == "("
            chaves = list(self.valor())
            assert self.pega() == ")"
            return chaves
        return self.nomes[t]


ORIG = HERE.parents[2] / "nay-fiscal"
TEXTOS = ("code", "field", "title", "kind", "mode", "state", "severity", "description", "what", "why", "how",
          "fixTag", "legalBasis")
# cópia do catálogo original (nay-fiscal 843e5c5), para conferir também onde o código original não está (CI, mutação)
FOTO = HERE.parents[1] / "tests" / "fixtures" / "fiscal" / "catalogo.json"


class CatalogoIgualACopiaTests(unittest.TestCase):
    """Cada texto, definição e tabela do catálogo contra a cópia do original, na mesma ordem."""

    def setUp(self):
        self.copia = json.loads(FOTO.read_text(encoding="utf-8"))

    def test_tabelas_e_datas(self):
        for nome in ("REFORMA", "CCLASS_REMESSA", "CCLASS_ZFM", "MAPA_CCLASS_POR_CFOP", "MATRIZ_VENDA"):
            with self.subTest(nome):   # a ordem das chaves também vale: vira texto JSON no banco
                self.assertEqual(json.dumps(getattr(fiscal_catalog, nome)), json.dumps(self.copia[nome]))

    def test_cada_regra(self):
        self.assertEqual((len(RULES), len(self.copia["RULES"])), (21, 21))
        for original, portada in zip(self.copia["RULES"], RULES):
            with self.subTest(original["code"]):
                self.assertEqual(list(portada), [*original, "action"])
                for campo, valor in original.items():
                    self.assertEqual(json.dumps(portada[campo], ensure_ascii=False),
                                     json.dumps(valor, ensure_ascii=False), campo)


@unittest.skipUnless((ORIG / "apps/api/src/engine/catalog.ts").is_file(), "código original (nay-fiscal) ausente")
class CatalogoIgualAoOriginalTests(unittest.TestCase):
    """Cada texto do catálogo, das ações e dos títulos contra o código original."""

    @staticmethod
    def ler(caminho):
        return (ORIG / caminho).read_text(encoding="utf-8-sig")

    @staticmethod
    def produto(s):
        return s.replace("na Nay Fiscal", "no Piu Core Fiscal").replace("da Nay Fiscal", "do Piu Core Fiscal")

    @classmethod
    def catalogo_do_original(cls):
        """O catálogo como o código original o declara (só o nome do produto trocado): a origem da cópia em FOTO."""
        fonte = cls.ler("apps/api/src/engine/catalog.ts")
        shared = re.sub(r"(?s)/\*.*?\*/", "", cls.ler("packages/shared/src/index.ts"))
        reforma = _Js(shared[shared.index("{", shared.index("export const REFORMA")):], {}).valor()
        nomes = {n: re.search(r"export const %s = '(\d+)';" % n, fonte).group(1)
                 for n in ("CCLASS_REMESSA", "CCLASS_ZFM")}
        constantes = dict(nomes)
        nomes["GRUPO_DESDE"] = "/".join(reversed(reforma["grupoObrigatorioDesde"].split("-")))
        nomes["REFORMA.grupoObrigatorioDesde"] = reforma["grupoObrigatorioDesde"]

        def declarado(nome):
            m = re.search(r"const %s\b[^=]*= " % nome, fonte)
            return _Js(fonte[m.end():], nomes).valor()

        remessas = declarado("REMESSAS")
        mapa = dict.fromkeys(remessas, nomes["CCLASS_REMESSA"])
        zfm = re.findall(r"'(\d{4})': CCLASS_ZFM", fonte)
        mapa.update(dict.fromkeys(zfm, nomes["CCLASS_ZFM"]))
        nomes["MAPA_CCLASS_POR_CFOP"] = dict(sorted(mapa.items()))
        nomes["MAPA_SEM_VALORES"] = dict.fromkeys(remessas, "ausente")
        nomes["MATRIZ_VENDA"] = declarado("MATRIZ_VENDA")

        bloco = fonte[fonte.index("const RULES_BASE"):fonte.index("export const RULES:")]
        bloco = re.sub(r"(?m)^\s*//.*$", "", bloco)
        regras = _Js(bloco[bloco.index("= [") + 2:], nomes).valor()
        for r in regras:
            r.update({c: cls.produto(r[c]) for c in TEXTOS if r[c] is not None})
        return {"REFORMA": reforma, **constantes, "MAPA_CCLASS_POR_CFOP": nomes["MAPA_CCLASS_POR_CFOP"],
                "MATRIZ_VENDA": nomes["MATRIZ_VENDA"], "RULES": regras}

    def test_a_copia_do_catalogo_e_a_do_original(self):
        original = self.catalogo_do_original()
        self.assertEqual(len(original["RULES"]), 21)
        copia = json.loads(FOTO.read_text(encoding="utf-8"))
        self.assertEqual(json.dumps(copia, ensure_ascii=False), json.dumps(original, ensure_ascii=False))

    def test_acoes_e_carta_de_correcao(self):
        fonte = self.ler("apps/api/src/engine/actions.ts")
        bloco = fonte[fonte.index("export const CANCELAR_REEMITIR"):]
        self.assertEqual(fiscal_acoes.CANCELAR_REEMITIR,
                         re.findall(r"'([a-z0-9-]+)'", bloco[:bloco.index("];")]))
        cce = re.search(r"CCE_EXPLICACAO =\s*'([^']*)';", fonte).group(1)
        self.assertEqual(fiscal_acoes.CCE_EXPLICACAO, cce)

    def test_titulos_e_marcas_da_apresentacao(self):
        fonte = self.ler("apps/api/src/services/present.ts")

        def pares(inicio):
            bloco = fonte[fonte.index("{", fonte.index(inicio)):]
            return _Js(bloco, {}).valor()

        self.assertEqual(fiscal_acoes.FIELD_TAG, pares("const FIELD_TAG"))
        titulos = pares("const okTitle")
        titulos["chave-dv"] = titulos["chave-dv"].replace("${f.observed}", "{observado}")
        self.assertEqual(fiscal_acoes.OK_TITLE, titulos)
        arvore = ast.parse((HERE / "fiscal_acoes.py").read_text(encoding="utf-8"))
        textos = {n.value for n in ast.walk(arvore) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        frases = [f for f in re.findall(r"'([A-ZÁ][^'$\r\n]{15,})'", fonte) if not f.startswith("America/")]
        self.assertGreater(len(frases), 20)
        for frase in frases:
            self.assertIn(frase, textos, frase)


# ---------- motor ----------

class MotorTests(unittest.TestCase):
    def test_chave_com_dv_certo_e_errado(self):
        a = achado(auditar(nota()), "chave-dv")
        self.assertEqual(a, {"ruleCode": "chave-dv", "field": "chave_acesso", "kind": "tecnica", "severity": "ok",
                             "observed": "5", "expected": "5", "itemN": None})
        a = achado(auditar(nota(key=CHAVE[:43] + "7")), "chave-dv")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "7", "5"))

    def test_chave_fora_do_formato(self):
        for chave, visto in (("123", "123"), ("", "ausente"), (CHAVE + "\n", CHAVE + "\n"), (CHAVE + "0", CHAVE + "0"),
                             ("١" * 44, "١" * 44)):
            r = auditar(nota(key=chave))
            a = achado(r, "chave-dv")
            self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", visto, "44 dígitos"))
            self.assertEqual(r["status"], "erro")

    def test_venda_correta_fica_ok(self):
        r = auditar(nota())
        self.assertEqual(r["status"], "ok")
        self.assertEqual([(f["ruleCode"], f["severity"], f["observed"], f["expected"], f["itemN"])
                          for f in r["findings"]], [
            ("chave-dv", "ok", "5", "5", None),
            ("situacao-sefaz", "ok", "autorizada", "autorizada", None),
            ("ibscbs-obrigatorio", "ok", "presente", "grupo IBSCBS", None),
            ("destino-cadastro", "ok", "Maringá", "Maringá", None),
            ("cst-ibscbs-formato", "ok", "000", "formato ^\\d{3}$", 1),
            ("cst-cclasstrib-coerencia", "ok", "000001", "000", 1),
            ("crt3-icms-por-csosn", "ok", "CST", "nenhum de: CSOSN", 1),
        ])

    def test_remessa_sem_cclasstrib_410999_e_erro_e_nao_conta_a_coerencia(self):
        r = auditar(nota([item(**REMESSA_ERRADA)]))
        a = achado(r, "cfop-cclasstrib-remessa")
        self.assertEqual((a["severity"], a["observed"], a["expected"], a["itemN"], a["field"], a["kind"]),
                         ("erro", "000001", "410999", 1, "cclass_trib", "tributaria"))
        self.assertEqual(sev(r, "cst-cclasstrib-coerencia"), [])
        self.assertEqual(sev(r, "cfop-sem-valores-ibs-cbs"), ["ok"])
        self.assertEqual(sev(r, "crt3-icms-por-csosn"), ["ok"])   # as regras seguintes continuam valendo
        self.assertEqual(r["status"], "erro")

    def test_coerencia_so_e_pulada_no_item_com_remessa_errada(self):
        itens = [item(1, **REMESSA_ERRADA), item(2, cfop="5949", ibs=("200", "410999"), valores=False)]
        r = auditar(nota(itens))
        self.assertEqual([(f["severity"], f["itemN"]) for f in r["findings"]
                          if f["ruleCode"] == "cst-cclasstrib-coerencia"], [("erro", 2)])
        self.assertEqual([(f["severity"], f["itemN"]) for f in r["findings"]
                          if f["ruleCode"] == "cfop-cclasstrib-remessa"], [("erro", 1), ("ok", 2)])

    def test_a_ordem_das_regras_decide_o_pulo_da_coerencia(self):
        invertidas = [regra("cst-cclasstrib-coerencia"), regra("cfop-cclasstrib-remessa")]
        r = auditar(nota([item(**REMESSA_ERRADA)]), invertidas)
        self.assertEqual([f["ruleCode"] for f in r["findings"]], ["cst-cclasstrib-coerencia", "cfop-cclasstrib-remessa"])

    def test_remessa_sem_cclasstrib_informado(self):
        r = auditar(nota([item(cfop="6912", ibs=None)]))
        a = achado(r, "cfop-cclasstrib-remessa")
        self.assertEqual((a["severity"], a["observed"]), ("erro", "ausente"))
        a = achado(r, "cfop-sem-valores-ibs-cbs")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("ok", "ausente", "ausente"))

    def test_remessa_com_valores_de_ibs_cbs_e_erro(self):
        r = auditar(nota([item(cfop="6912", ibs=("410", "410999"))]))
        a = achado(r, "cfop-sem-valores-ibs-cbs")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "informado", "ausente"))

    def test_qualquer_um_dos_quatro_valores_conta_como_informado(self):
        for campo in ("pIbs", "vIbs", "pCbs", "vCbs"):
            it = item(cfop="6912", ibs=("410", "410999"), valores=False)
            it[campo] = 0.01
            self.assertEqual(sev(auditar(nota([it])), "cfop-sem-valores-ibs-cbs"), ["erro"], campo)
            it[campo] = math.nan
            self.assertEqual(sev(auditar(nota([it])), "cfop-sem-valores-ibs-cbs"), ["ok"], campo)

    def test_exigir_ausencia_ignora_o_valor_do_mapa(self):
        r = regra("cfop-sem-valores-ibs-cbs", definition={"mapa": {"6912": "qualquer"}, "exigir": "ausencia"})
        a = achado(auditar(nota([item(cfop="6912", ibs=None)]), [r]), r["code"])
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("ok", "ausente", "ausente"))

    def test_venda_para_zona_franca(self):
        r = auditar(nota([item(cfop="6109", ibs=("200", "200022"))]))
        self.assertEqual(sev(r, "cfop-cclasstrib-remessa"), ["ok"])
        self.assertEqual(sev(r, "cfop-sem-valores-ibs-cbs"), [])
        self.assertEqual(sev(auditar(nota([item(cfop="6110")])), "cfop-cclasstrib-remessa"), ["erro"])

    def test_grupo_obrigatorio_depois_de_3_de_agosto(self):
        r = auditar(nota([item(ibs=None)]))
        a = achado(r, "ibscbs-obrigatorio")
        self.assertEqual((a["severity"], a["observed"], a["expected"], a["itemN"]), ("erro", "ausente", "grupo IBSCBS", 1))
        self.assertEqual(r["status"], "erro")

    def test_um_erro_por_item_sem_o_grupo(self):
        r = auditar(nota([item(1, ibs=None), item(2), item(3, ibs=None)]))
        self.assertEqual([(f["severity"], f["itemN"]) for f in r["findings"] if f["ruleCode"] == "ibscbs-obrigatorio"],
                         [("erro", 1), ("erro", 3)])

    def test_no_dia_da_obrigatoriedade_ja_e_erro_na_vespera_nao(self):
        for data, esperado in (("2026-08-02T23:59:59-03:00", []), ("2026-08-03T00:00:00-03:00", ["erro"]),
                               ("2026-05-10T10:00:00-03:00", [])):
            r = auditar(nota([item(ibs=None)], data=data))
            self.assertEqual(sev(r, "ibscbs-obrigatorio"), esperado, data)

    def test_grupo_so_vale_para_nfe_e_nfce(self):
        for modelo, esperado in (("55", ["erro"]), ("65", ["erro"]), ("57", []), ("NFSE", [])):
            r = auditar(nota([item(ibs=None)], model=modelo))
            self.assertEqual(sev(r, "ibscbs-obrigatorio"), esperado, modelo)

    def test_data_da_regra_editada_ou_ilegivel(self):
        antes = regra("ibscbs-obrigatorio", definition={"desde": "2026-11-01"})
        self.assertEqual(sev(auditar(nota([item(ibs=None)]), [antes]), "ibscbs-obrigatorio"), [])
        for definicao in ({}, {"desde": "ontem"}, {"desde": None}):
            ruim = regra("ibscbs-obrigatorio", definition=definicao)
            self.assertEqual(auditar(nota([item(ibs=None)]), [ruim])["findings"], [], definicao)

    def test_crt1_com_cst_e_erro(self):
        r = auditar(nota(crt="1"))
        a = achado(r, "crt1-icms-por-cst")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "CST", "nenhum de: CST"))
        self.assertEqual(sev(r, "crt3-icms-por-csosn"), [])

    def test_crt_2_e_3_com_csosn_e_erro(self):
        for crt in ("2", "3"):
            r = auditar(nota([item(tabela="CSOSN", icms="102", pis="49")], crt=crt))
            self.assertEqual(sev(r, "crt3-icms-por-csosn"), ["erro"], crt)
        for crt in (None, "", "4"):
            r = auditar(nota([item(tabela="CSOSN", icms="102", pis="49")], crt=crt))
            self.assertEqual(sev(r, "crt3-icms-por-csosn") + sev(r, "crt1-icms-por-cst"), [], crt)

    def test_csosn_com_pis_01_e_atencao(self):
        r = auditar(nota([item(tabela="CSOSN", icms="102", pis="01", cofins="02")], crt="1"))
        a = achado(r, "cst-pis-atipico-simples")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("atencao", "01", "nenhum de: 01, 02"))
        self.assertEqual(sev(r, "cst-cofins-atipico-simples"), ["atencao"])
        self.assertEqual(r["status"], "atencao")
        r = auditar(nota([item(tabela="CSOSN", icms="102", pis="49", cofins=None)], crt="1"))
        self.assertEqual(sev(r, "cst-pis-atipico-simples"), ["ok"])

    def test_pis_ausente_nao_gera_achado(self):
        r = auditar(nota([item(tabela="CSOSN", icms="102", pis=None)], crt="1"))
        self.assertEqual(sev(r, "cst-pis-atipico-simples") + sev(r, "cst-cofins-atipico-simples"), [])

    def test_cclasstrib_que_nao_comeca_pelo_cst(self):
        r = auditar(nota([item(ibs=("200", "000001"))]))
        a = achado(r, "cst-cclasstrib-coerencia")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "000001", "200"))
        for ibs in (("", "000001"), ("000", None), (None, "000001"), ("000", "")):
            self.assertEqual(sev(auditar(nota([item(ibs=ibs)])), "cst-cclasstrib-coerencia"), [], ibs)

    def test_formato_do_cst(self):
        for cst, esperado in (("000", ["ok"]), ("00", ["erro"]), ("0000", ["erro"]), ("0a0", ["erro"]),
                              ("000\n", ["erro"]), ("١٢٣", ["erro"]), ("", []), (None, [])):
            r = auditar(nota([item(ibs=(cst, "000001"))]))
            self.assertEqual(sev(r, "cst-ibscbs-formato"), esperado, repr(cst))

    def test_cifrao_dentro_de_classe_ou_escapado_continua_literal(self):
        for padrao, valor, esperado in ((r"^[$]\d$", "$1", "ok"), (r"^\$\d$", "$1", "ok"), (r"^[\]$]+$", "]$", "ok"),
                                        (r"^\d$", "1\n", "erro"), (r"^[0-9]$", "1\n", "erro"),
                                        (r"^[0-9]$", "1", "ok")):
            r = regra("cst-ibscbs-formato", definition={"regex": padrao})
            self.assertEqual(sev(auditar(nota([item(ibs=(valor, None))]), [r]), r["code"]), [esperado], padrao)

    def test_cfop_sem_regra_vira_a_verificar_sem_mudar_o_status(self):
        r = auditar(nota([item(cfop="5551")]))
        a = achado(r, "cfop-sem-regra-ibs-cbs")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("a_verificar", "5551", "regra definida"))
        self.assertEqual(r["status"], "ok")
        for cfop in ("5102", "6949", ""):
            self.assertEqual(sev(auditar(nota([item(cfop=cfop)])), "cfop-sem-regra-ibs-cbs"), [], cfop)

    def test_cobertura_e_sempre_a_verificar(self):
        r = auditar(nota([item(cfop="5551")]), [regra("cfop-sem-regra-ibs-cbs", severity="erro")])
        self.assertEqual(sev(r, "cfop-sem-regra-ibs-cbs"), ["a_verificar"])

    def test_severidade_do_item_vem_da_regra(self):
        r = auditar(nota([item(ibs=("00", "000001"))]), [regra("cst-ibscbs-formato", severity="atencao")])
        self.assertEqual(sev(r, "cst-ibscbs-formato"), ["atencao"])
        self.assertEqual(r["status"], "atencao")

    def test_nota_cancelada(self):
        for cstat in ("101", "151"):
            r = auditar(nota([item(ibs=None)], cstat=cstat))
            a = achado(r, "situacao-sefaz")
            self.assertEqual((a["severity"], a["observed"], a["expected"]), ("atencao", "cancelada", "autorizada"))
            self.assertEqual(r["status"], "cancelada")
        r = auditar(nota(), cancelled=True)
        self.assertEqual((r["status"], achado(r, "situacao-sefaz")["observed"]), ("cancelada", "cancelada"))

    def test_situacao_pelo_cstat(self):
        for cstat, severidade, visto, status in (
                ("100", "ok", "autorizada", "ok"), ("150", "ok", "autorizada", "ok"),
                ("102", "atencao", "cStat 102", "atencao"), ("110", "atencao", "cStat 110", "atencao"),
                (None, "atencao", "sem protocolo", "atencao"), ("", "atencao", "sem protocolo", "atencao")):
            r = auditar(nota(cstat=cstat))
            a = achado(r, "situacao-sefaz")
            self.assertEqual((a["severity"], a["observed"], a["expected"], r["status"]),
                             (severidade, visto, "autorizada", status), cstat)

    def test_destino_diferente_do_cadastro(self):
        doc = nota(recipient=parte(CLIENTE, "Curitiba", "4106902"))
        a = achado(auditar(doc), "destino-cadastro")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("atencao", "Curitiba", "Maringá"))
        a = achado(auditar(nota(recipient=parte(CLIENTE, "", "4106902")), ctx={**CTX, "city": None}), "destino-cadastro")
        self.assertEqual((a["observed"], a["expected"]), ("4106902", "4115200"))
        a = achado(auditar(doc, ctx={**CTX, "city": ""}), "destino-cadastro")
        self.assertEqual(a["expected"], "")

    def test_destino_so_na_nota_recebida_de_outra_raiz(self):
        outra = parte(cnpj("998887770001"))
        for troca in ({"recipient": outra}, {"emitter": parte(CLIENTE[:8] + "000262", crt="3")},
                      {"recipient": parte(CLIENTE, codigo="")}):
            self.assertEqual(sev(auditar(nota(**troca)), "destino-cadastro"), [], troca)
        for codigo in (None, ""):
            self.assertEqual(sev(auditar(nota(), ctx={**CTX, "cityCode": codigo}), "destino-cadastro"), [], codigo)

    def test_regras_por_item_so_a_partir_da_reforma(self):
        ruim = [item(cfop="5551", ibs=("00", "000001"))]
        antes = auditar(nota(ruim, data="2025-12-31T23:59:59-03:00"))
        self.assertEqual({f["ruleCode"] for f in antes["findings"]},
                         {"chave-dv", "situacao-sefaz", "destino-cadastro"})
        depois = auditar(nota(ruim, data="2026-01-01T00:00:00-03:00"))
        self.assertEqual(sev(depois, "cst-ibscbs-formato"), ["erro"])
        self.assertEqual(sev(depois, "cfop-sem-regra-ibs-cbs"), ["a_verificar"])

    def test_regra_fora_da_lista_nao_gera_achado(self):
        self.assertEqual(auditar(nota([item(ibs=None)], crt="1"), []), {"findings": [], "status": "ok"})
        r = auditar(nota(key="x", cstat=None), [regra("situacao-sefaz")])
        self.assertEqual([f["ruleCode"] for f in r["findings"]], ["situacao-sefaz"])

    def test_cancelada_mesmo_sem_a_regra_de_situacao(self):
        self.assertEqual(auditar(nota(cstat="101"), [])["status"], "cancelada")

    def test_cte_nao_exige_o_grupo_e_audita_o_item(self):
        frete = item(cfop="6353", pis=None, cofins=None, ibs=None)
        r = auditar(nota([frete], model="57"))
        self.assertEqual([(f["ruleCode"], f["severity"]) for f in r["findings"]], [
            ("chave-dv", "ok"), ("situacao-sefaz", "ok"), ("destino-cadastro", "ok"),
            ("cfop-sem-regra-ibs-cbs", "a_verificar"), ("crt3-icms-por-csosn", "ok")])

    def test_nfse_sem_dados_de_servico_cai_nas_regras_de_nota(self):
        r = auditar(nota(model="NFSE", key="4" * 50))
        self.assertEqual(sev(r, "chave-dv"), ["erro"])

    def test_modo_desconhecido_e_regra_de_nfse_nao_olham_itens(self):
        regras = [regra("cst-ibscbs-formato", mode="novidade"), regra("cst-ibscbs-formato", mode="nfse"),
                  regra("cst-ibscbs-formato", kind="tecnica")]
        self.assertEqual(auditar(nota([item(ibs=("00", "000001"))]), regras)["findings"], [])


class RegraPorNcmTests(unittest.TestCase):
    """Nenhuma regra do catálogo usa o modo ainda; garante que funciona quando uma for cadastrada."""

    def com(self, ncm, cclass, mapa={"94016100": ["000001", "000003"]}):
        extra = regra("cst-cclasstrib-coerencia", code="teste-ncm", mode="mapa_por_ncm",
                      definition={} if mapa is None else {"mapa": mapa})
        return auditar(nota([item(ncm=ncm, ibs=("000", cclass))]), [*RULES, extra])

    def test_dentro_e_fora_da_lista(self):
        a = achado(self.com("94016100", "000002"), "teste-ncm")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "000002", "000001 ou 000003"))
        self.assertEqual(sev(self.com("94016100", "000003"), "teste-ncm"), ["ok"])
        a = achado(self.com("94016100", None), "teste-ncm")
        self.assertEqual((a["severity"], a["observed"]), ("erro", "ausente"))

    def test_sem_ncm_no_mapa_nao_gera_achado(self):
        self.assertEqual(sev(self.com("12345678", "000002"), "teste-ncm"), [])
        self.assertEqual(sev(self.com("", "000002", {"": ["1"]}), "teste-ncm"), [])
        self.assertEqual(sev(self.com("94016100", "000002", None), "teste-ncm"), [])

    def test_valor_falso_no_mapa_nao_conta(self):
        for vazio in (None, "", 0, False):
            self.assertEqual(sev(self.com("94016100", "000001", {"94016100": vazio}), "teste-ncm"), [], repr(vazio))

    def test_lista_vazia_conta_como_cadastrada(self):
        a = achado(self.com("94016100", "000001", {"94016100": []}), "teste-ncm")
        self.assertEqual((a["severity"], a["expected"]), ("erro", ""))


# ---------- veredito ----------

class VereditoTests(unittest.TestCase):
    def test_entrada_correta_e_com_atencao_pode_creditar(self):
        self.assertEqual(veredito("entrada", nota()), "pode_creditar")
        self.assertEqual(veredito("entrada", nota([item(tabela="CSOSN", icms="102")], crt="1")), "pode_creditar")

    def test_entrada_com_erro_deixa_o_credito_em_risco(self):
        self.assertEqual(veredito("entrada", nota([item(**REMESSA_ERRADA)])), "credito_em_risco")

    def test_entrada_cancelada_ou_sem_autorizacao_nao_credita(self):
        self.assertEqual(veredito("entrada", nota(cstat="101")), "nao_creditar")
        self.assertEqual(veredito("entrada", nota(cstat=None)), "nao_creditar")
        self.assertEqual(fiscal_rules.verdict_for("entrada", "cancelada", [], RULES), "nao_creditar")
        achados = [{"ruleCode": "situacao-sefaz", "severity": "atencao"}]
        self.assertEqual(fiscal_rules.verdict_for("entrada", "atencao", achados, RULES), "nao_creditar")

    def test_saida(self):
        self.assertEqual(veredito("saida", nota()), "correta")
        self.assertEqual(veredito("saida", nota(cstat=None)), "correta")
        self.assertEqual(veredito("saida", nota([item(cfop="6912", ibs=("410", "410999"))])), "cancelar_reemitir")
        self.assertEqual(veredito("saida", nota([item(**REMESSA_ERRADA)], cstat="101")), "cancelada")

    def test_saida_com_erro_so_em_regra_de_conferir_pede_corrigir(self):
        achados = [{"ruleCode": "chave-dv", "severity": "erro"}]
        self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, RULES), "corrigir")
        achados.append({"ruleCode": "ibscbs-obrigatorio", "severity": "erro"})
        self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, RULES), "cancelar_reemitir")

    def test_so_o_erro_pede_acao(self):
        achados = [{"ruleCode": "ibscbs-obrigatorio", "severity": "atencao"},
                   {"ruleCode": "chave-dv", "severity": "erro"}]
        self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, RULES), "corrigir")

    def test_acao_da_regra_ou_a_padrao_do_codigo(self):
        achados = [{"ruleCode": "chave-dv", "severity": "erro"}]
        mudada = [regra("chave-dv", action="cancelar_reemitir")]
        self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, mudada), "cancelar_reemitir")
        achados = [{"ruleCode": "ibscbs-obrigatorio", "severity": "erro"}]
        for sem_acao in ({"code": "ibscbs-obrigatorio"}, {"code": "ibscbs-obrigatorio", "action": None}):
            self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, [sem_acao]), "cancelar_reemitir")
        self.assertEqual(fiscal_rules.verdict_for("saida", "erro", achados, []), "corrigir")


# ---------- NFS-e ----------

class NfseTests(unittest.TestCase):
    def test_nota_correta_fica_ok_e_o_tomador_pode_creditar(self):
        r = auditar(nfse())
        self.assertEqual(r["status"], "ok")
        self.assertEqual(fiscal_rules.verdict_for("entrada", r["status"], r["findings"], RULES), "pode_creditar")
        self.assertEqual([(f["ruleCode"], f["severity"], f["observed"], f["expected"], f["itemN"])
                          for f in r["findings"]], [
            ("situacao-sefaz", "ok", "autorizada", "autorizada", None),
            ("nfse-codigo-servico", "ok", "170101", "6 dígitos (item da LC 116)", 1),
            ("nfse-aliquota-iss", "ok", "5%", "entre 2% e 5% (LC 116)", 1),
            ("nfse-calculo-iss", "ok", "R$ 50,00", "R$ 50,00", 1),
            ("nfse-valor-liquido", "ok", "R$ 1.000,00", "R$ 1.000,00", None),
            ("nfse-ibscbs", "ok", "presente", "grupo IBSCBS", None),
        ])
        self.assertEqual(r["findings"][0]["kind"], "tecnica")
        self.assertEqual(r["findings"][1]["field"], "codigo_servico")

    def test_nao_aplica_regras_de_nfe(self):
        codes = [f["ruleCode"] for f in auditar(nfse())["findings"]]
        self.assertNotIn("chave-dv", codes)
        self.assertFalse([c for c in codes if c.startswith("cfop")])

    def test_aliquota_acima_de_5_pede_cancelar_e_reemitir(self):
        r = auditar(nfse(rate=6))
        self.assertEqual(sev(r, "nfse-aliquota-iss"), ["erro"])
        self.assertEqual(r["status"], "erro")
        self.assertEqual(fiscal_rules.verdict_for("saida", r["status"], r["findings"], RULES), "cancelar_reemitir")

    def test_iss_diferente_de_base_vezes_aliquota(self):
        a = achado(auditar(nfse(iss=30.0)), "nfse-calculo-iss")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("erro", "R$ 30,00", "R$ 50,00"))

    def test_tolerancia_do_calculo_de_2_centavos(self):
        for iss, esperado in ((50.019, "ok"), (49.981, "ok"), (50.021, "erro"), (49.979, "erro"), (math.inf, "erro")):
            self.assertEqual(sev(auditar(nfse(iss=iss)), "nfse-calculo-iss"), [esperado], iss)
        self.assertEqual(sev(auditar(nfse(rate=0.0, iss=0.02)), "nfse-calculo-iss"), ["ok"])   # exatamente 0,02

    def test_tolerancia_e_faixa_nao_vem_da_definicao_da_regra(self):
        regras = [regra("nfse-calculo-iss", definition={"tolerancia": 100}),
                  regra("nfse-aliquota-iss", definition={"min": 0, "max": 50})]
        r = auditar(nfse(rate=6, iss=70.0), regras)
        self.assertEqual([f["severity"] for f in r["findings"]], ["erro", "erro"])

    def test_calculo_arredonda_como_o_javascript(self):
        a = achado(auditar(nfse(valor=100.5, rate=2.5, iss=2.51)), "nfse-calculo-iss")
        self.assertEqual((a["severity"], a["expected"]), ("ok", "R$ 2,51"))
        a = achado(auditar(nfse(rate=math.nan, iss=10.0)), "nfse-calculo-iss")
        self.assertEqual((a["severity"], a["expected"]), ("erro", "R$ NaN"))

    def test_servico_nao_tributavel(self):
        for tributacao in ("2", "3", "4"):
            r = auditar(nfse(tributacao=tributacao, iss=50.0))
            a = achado(r, "nfse-iss-sem-tributacao")
            self.assertEqual((a["severity"], a["observed"], a["expected"], a["itemN"]),
                             ("erro", "R$ 50,00", "sem ISS", 1))
            self.assertEqual(sev(r, "nfse-aliquota-iss") + sev(r, "nfse-calculo-iss"), [])
        a = achado(auditar(nfse(tributacao="2")), "nfse-iss-sem-tributacao")
        self.assertEqual((a["severity"], a["observed"]), ("ok", "sem ISS"))

    def test_iss_menor_que_um_real_ainda_e_cobranca(self):
        a = achado(auditar(nfse(tributacao="2", iss=0.5)), "nfse-iss-sem-tributacao")
        self.assertEqual((a["severity"], a["observed"]), ("erro", "R$ 0,50"))
        a = achado(auditar(nfse(simples="2", iss=0.5)), "nfse-mei-iss")
        self.assertEqual((a["severity"], a["observed"]), ("atencao", "R$ 0,50"))

    def test_valores_com_duas_casas_e_liquido_negativo(self):
        a = achado(auditar(nfse(iss=12.505)), "nfse-calculo-iss")
        self.assertEqual(a["observed"], "R$ 12,51")
        a = achado(auditar(nfse(netValue=5.0, serviceValue=10.0, discounts=1500.25)), "nfse-valor-liquido")
        self.assertEqual((a["severity"], a["expected"]), ("atencao", "R$ -1.490,25"))

    def test_tributacao_vazia_conta_como_tributavel(self):
        r = auditar(nfse(tributacao="", iss=50.0))
        self.assertEqual(sev(r, "nfse-calculo-iss"), ["ok"])
        self.assertEqual(sev(r, "nfse-iss-sem-tributacao"), [])

    def test_sem_iss_nao_confere_aliquota(self):
        r = auditar(nfse(iss=0.0))
        self.assertEqual(sev(r, "nfse-aliquota-iss") + sev(r, "nfse-calculo-iss"), [])

    def test_mei(self):
        r = auditar(nfse(simples="2"))
        a = achado(r, "nfse-mei-iss")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("ok", "sem ISS", "sem ISS destacado"))
        r = auditar(nfse(simples="2", iss=12.5))
        a = achado(r, "nfse-mei-iss")
        self.assertEqual((a["severity"], a["observed"], a["itemN"]), ("atencao", "R$ 12,50", 1))
        self.assertEqual(sev(r, "nfse-aliquota-iss") + sev(r, "nfse-calculo-iss"), [])
        self.assertEqual(sev(auditar(nfse()), "nfse-mei-iss"), [])

    def test_codigo_de_servico(self):
        for codigo, esperado, visto in (("1701", "erro", "1701"), ("", "erro", "ausente"),
                                        ("1701011", "erro", "1701011"), ("170101\n", "erro", "170101\n"),
                                        ("170101", "ok", "170101")):
            a = achado(auditar(nfse(codigo=codigo)), "nfse-codigo-servico")
            self.assertEqual((a["severity"], a["observed"]), (esperado, visto))

    def test_retencao_pelo_tomador(self):
        a = achado(auditar(nfse(retencao="2", tomador="12345678909")), "nfse-retencao-tomador")
        self.assertEqual((a["severity"], a["observed"], a["expected"], a["itemN"]),
                         ("atencao", "tomador pessoa física", "tomador com CNPJ", 1))
        a = achado(auditar(nfse(retencao="2")), "nfse-retencao-tomador")
        self.assertEqual((a["severity"], a["observed"]), ("ok", "tomador empresa"))
        for retencao in ("1", "3"):
            self.assertEqual(sev(auditar(nfse(retencao=retencao)), "nfse-retencao-tomador"), [])

    def test_valor_liquido(self):
        r = auditar(nfse(retencao="2", irrf=15.0))
        a = achado(r, "nfse-valor-liquido")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("ok", "R$ 935,00", "R$ 935,00"))
        for liquido, esperado in ((949.95, "ok"), (950.05, "ok"), (949.94, "atencao"), (950.06, "atencao")):
            r = auditar(nfse(netValue=liquido, discounts=40.0, retentionsTotal=10.0))
            self.assertEqual(sev(r, "nfse-valor-liquido"), [esperado], liquido)
        exato = auditar(nfse(netValue=0.05, serviceValue=0.0))   # exatamente 0,05 de diferença
        self.assertEqual(sev(exato, "nfse-valor-liquido"), ["ok"])
        a = achado(auditar(nfse(netValue=1000.0, discounts=50.0)), "nfse-valor-liquido")
        self.assertEqual((a["expected"], a["itemN"]), ("R$ 950,00", None))
        for liquido in (0.0, -1.0, math.nan):
            self.assertEqual(sev(auditar(nfse(netValue=liquido)), "nfse-valor-liquido"), [], liquido)

    def test_liquido_que_zera_por_baixo_mantem_o_sinal_do_javascript(self):
        a = achado(auditar(nfse(netValue=10.0, serviceValue=0.3, discounts=0.1, retentionsTotal=0.2)),
                   "nfse-valor-liquido")
        self.assertEqual(a["expected"], "R$ -0,00")

    def test_falta_do_grupo_ibs_cbs_e_atencao_a_partir_da_reforma(self):
        r = auditar(nfse(ibscbs=False))
        a = achado(r, "nfse-ibscbs")
        self.assertEqual((a["severity"], a["observed"], a["expected"]), ("atencao", "ausente", "grupo IBSCBS"))
        self.assertEqual(r["status"], "atencao")
        self.assertEqual(sev(auditar(nfse(ibscbs=False, data="2025-12-31T23:59:59-03:00")), "nfse-ibscbs"), [])
        self.assertEqual(sev(auditar(nfse(data="2026-01-01T00:00:00-03:00")), "nfse-ibscbs"), ["ok"])

    def test_situacao(self):
        for cstat, severidade, visto, status in (
                ("100", "ok", "autorizada", "ok"), ("", "ok", "autorizada", "ok"), (None, "ok", "autorizada", "ok"),
                ("101", "atencao", "cancelada", "cancelada"), ("102", "atencao", "cancelada", "cancelada"),
                ("150", "atencao", "cStat 150", "atencao"), ("151", "atencao", "cStat 151", "atencao")):
            r = auditar(nfse(cstat=cstat))
            a = achado(r, "situacao-sefaz")
            self.assertEqual((a["severity"], a["observed"], a["expected"], r["status"]),
                             (severidade, visto, "autorizada", status), cstat)
        r = auditar(nfse(rate=6), cancelled=True)
        self.assertEqual((r["status"], achado(r, "situacao-sefaz")["observed"]), ("cancelada", "cancelada"))

    def test_status_conta_ate_regra_desligada(self):
        self.assertEqual(auditar(nfse(rate=6), []), {"findings": [], "status": "erro"})
        self.assertEqual(auditar(nfse(ibscbs=False), []), {"findings": [], "status": "atencao"})

    def test_audit_nfse_usa_o_push_recebido(self):
        vistos = []
        status = fiscal_rules_nfse.audit_nfse(nfse(), lambda *a: vistos.append(a), cancelled=True)
        self.assertEqual(status, "cancelada")
        self.assertEqual(vistos[0], ("situacao-sefaz", "atencao", "cancelada", "autorizada", None))
        self.assertEqual(fiscal_rules_nfse.audit_nfse(nfse(), lambda *a: None), "ok")

    def test_municipio_da_incidencia_ou_do_prestador_com_tabela_municipal(self):
        faixa = {"min": 3, "max": 4, "fonte": "lei de teste", "vigencia": "2026-01-01"}
        with mock.patch.dict(fiscal_iss.ISS_MUNICIPAL, {"4106902": faixa}):
            a = achado(auditar(nfse(rate=2.5, incidenceCityCode="4106902")), "nfse-aliquota-iss")
            self.assertEqual((a["severity"], a["observed"], a["expected"]),
                             ("erro", "2,5%", "entre 3% e 4% (faixa do município)"))
            doc = nfse(rate=2.5, incidenceCityCode="")
            doc["emitter"]["cityCode"] = "4106902"
            self.assertEqual(sev(auditar(doc), "nfse-aliquota-iss"), ["erro"])
            self.assertEqual(sev(auditar(nfse(rate=2.5)), "nfse-aliquota-iss"), ["ok"])

    def test_abaixo_de_2_por_cento_e_a_verificar(self):
        r = auditar(nfse(rate=1))
        self.assertEqual(sev(r, "nfse-aliquota-iss"), ["a_verificar"])
        self.assertEqual(r["status"], "ok")
        self.assertEqual(sev(auditar(nfse(rate=1, codigo="070201")), "nfse-aliquota-iss"), ["ok"])
        self.assertEqual(sev(auditar(nfse(rate=1, simples="3")), "nfse-aliquota-iss"), ["ok"])


class FaixaIssTests(unittest.TestCase):
    TABELA = {"4115200": {"min": 3, "max": 4, "fonte": "lei municipal de teste", "vigencia": "2026-01-01"}}

    def faixa(self, *a, **kw):
        return fiscal_iss.faixa_iss(*a, **kw)

    def test_lc116(self):
        self.assertEqual((fiscal_iss.ISS_PISO_LC116, fiscal_iss.ISS_TETO_LC116, fiscal_iss.ISS_MUNICIPAL), (2, 5, {}))
        self.assertEqual(self.faixa("4115200", "170101", "1"),
                         {"min": 2, "max": 5, "origem": "lc116", "semPiso": False})
        for codigo in ("070201", "070501", "160101", "1601"):
            self.assertTrue(self.faixa("4115200", codigo, "1")["semPiso"], codigo)
        for codigo in ("070301", "170702", "0701", ""):
            self.assertFalse(self.faixa("4115200", codigo, "1")["semPiso"], codigo)
        self.assertTrue(self.faixa("4115200", "170101", "3")["semPiso"])
        self.assertFalse(self.faixa("4115200", "170101", "2")["semPiso"])

    def test_julgar_nos_limites(self):
        normal = self.faixa("4115200", "170101", "1")
        for taxa, esperado in ((5.01, "erro"), (5, "ok"), (2, "ok"), (1.99, "a_verificar"), (math.nan, "a_verificar")):
            self.assertEqual(fiscal_iss.julgar_aliquota(taxa, normal), esperado, taxa)
        sem_piso = self.faixa("4115200", "070201", "1")
        self.assertEqual(fiscal_iss.julgar_aliquota(1, sem_piso), "ok")
        self.assertEqual(fiscal_iss.julgar_aliquota(5.01, sem_piso), "erro")

    def test_faixa_do_municipio(self):
        f = self.faixa("4115200", "070201", "3", self.TABELA)
        self.assertEqual(f, {"min": 3, "max": 4, "origem": "municipio", "semPiso": False})
        for taxa, esperado in ((2, "erro"), (3, "ok"), (3.5, "ok"), (4, "ok"), (4.5, "erro")):
            self.assertEqual(fiscal_iss.julgar_aliquota(taxa, f), esperado, taxa)
        self.assertEqual(self.faixa("9999999", "170101", "1", self.TABELA)["origem"], "lc116")

    def test_nenhuma_lei_municipal_passa_do_teto(self):
        f = self.faixa("9999999", "170101", "1", {"9999999": {"min": 2, "max": 6}})
        self.assertEqual(f["max"], 5)
        self.assertEqual(fiscal_iss.julgar_aliquota(5.01, f), "erro")


# ---------- tabela Rule ----------

class TabelaDeRegrasTests(FiscalTest):
    def test_abrir_o_banco_grava_o_catalogo_na_ordem(self):
        linhas = fiscal_db.rows(self.db, "SELECT * FROM Rule ORDER BY rowid")
        self.assertEqual([x["code"] for x in linhas], CODIGOS)
        for linha, r in zip(linhas, RULES):
            for campo in (*TEXTOS, "action"):
                self.assertEqual(linha[campo], r[campo], "%s.%s" % (r["code"], campo))
            self.assertEqual((linha["active"], linha["version"], linha["source"]), (1, 1, None))
            self.assertEqual(json.loads(linha["definition"]), r["definition"])
        textos = {x["code"]: x["definition"] for x in linhas}
        self.assertEqual(textos["cst-ibscbs-formato"], '{"regex":"^\\\\d{3}$"}')
        self.assertEqual(textos["chave-dv"], "{}")
        self.assertEqual(textos["nfse-calculo-iss"], '{"tolerancia":0.02}')
        self.assertTrue(textos["cfop-cclasstrib-remessa"].startswith('{"mapa":{"5901":"410999","5902":"410999",'))

    def test_sync_nao_duplica_nem_mexe_em_active(self):
        antes = {x["code"]: x["id"] for x in fiscal_db.rows(self.db, "SELECT * FROM Rule")}
        self.db.execute("UPDATE Rule SET active=0, title='x', definition='{', action='x', fixTag='x', source='escritório',"
                        " version=7 WHERE code='chave-dv'")
        self.assertEqual(fiscal_rules.sync(self.db), 21)
        depois = fiscal_db.rows(self.db, "SELECT * FROM Rule")
        self.assertEqual({x["code"]: x["id"] for x in depois}, antes)
        linha = fiscal_rules.rule_map(self.db)["chave-dv"]
        self.assertEqual((linha["title"], linha["definition"], linha["action"], linha["fixTag"]),
                         ("Chave de acesso válida", "{}", "conferir", None))
        self.assertEqual((linha["active"], linha["source"], linha["version"]), (0, "escritório", 7))

    def test_sync_recria_a_regra_apagada(self):
        self.db.execute("DELETE FROM Rule WHERE code='chave-dv'")
        fiscal_rules.sync(self.db)
        self.assertEqual(fiscal_rules.rule_map(self.db)["chave-dv"]["active"], 1)
        self.assertEqual(len(fiscal_rules.rule_map(self.db)), 21)

    def test_sync_grava_tudo_ou_nada(self):
        self.db.execute("DELETE FROM Rule")
        ruins = [RULES[0], {**RULES[1], "title": None}]
        with mock.patch.object(fiscal_catalog, "RULES", ruins), self.assertRaises(Exception):
            fiscal_rules.sync(self.db)
        self.assertEqual(fiscal_rules.rule_map(self.db), {})

    def test_edicao_aparece_na_hora_e_regra_desligada_sai_das_ativas(self):
        self.assertEqual(fiscal_rules.rule_map(self.db)["chave-dv"]["title"], "Chave de acesso válida")
        self.db.execute("UPDATE Rule SET title='EDITADA NO BANCO' WHERE code='chave-dv'")
        self.assertEqual(fiscal_rules.rule_map(self.db)["chave-dv"]["title"], "EDITADA NO BANCO")
        self.db.execute("UPDATE Rule SET active=0 WHERE code='chave-dv'")
        self.assertEqual([r["code"] for r in fiscal_rules.active_rules(self.db)],
                         [c for c in CODIGOS if c != "chave-dv"])
        self.assertIn("chave-dv", fiscal_rules.rule_map(self.db))

    def test_ativas_viram_as_mesmas_regras_do_catalogo(self):
        self.assertEqual(fiscal_rules.active_rules(self.db), RULES)
        r = auditar(nota([item(**REMESSA_ERRADA)]), fiscal_rules.active_rules(self.db))
        self.assertEqual(r, auditar(nota([item(**REMESSA_ERRADA)])))

    def test_definicao_ilegivel_vira_vazia(self):
        self.db.execute("UPDATE Rule SET definition='{ruim' WHERE code='chave-dv'")
        linha = fiscal_rules.rule_map(self.db)["chave-dv"]
        semente = fiscal_rules.to_rule_seed(linha)
        self.assertEqual(semente["definition"], {})
        self.assertEqual(list(semente), list(RULES[0]))
        self.assertNotIn("active", semente)


# ---------- apresentação ----------

def linha_regra(code, **troca):
    return {**regra(code), "id": code, "active": 1, "version": 1, "source": None, "definition": "{}", **troca}


def linha_achado(**troca):
    return {"id": "f1", "documentId": "d1", "itemId": "i1", "ruleCode": "cfop-cclasstrib-remessa",
            "field": "cclass_trib", "kind": "tributaria", "severity": "erro", "observed": "000001",
            "expected": "410999", "createdAt": 0, **troca}


ITEM = {"n": 1, "cfop": "5949", "ncm": "94016100"}
XML_NFE = ('<NFe><infNFe><det nItem="1"><prod><cProd>1</cProd></prod><imposto><cClassTrib>000001</cClassTrib>'
           '</imposto><infAdProd>texto interno</infAdProd></det><det nItem="2"><prod><cProd>2</cProd></prod></det>'
           '</infNFe></NFe>')
XML_NFSE = ('<NFSe><infNFSe><valores><vLiq>950.00</vLiq></valores><DPS><infDPS><serv><cServ><cTribNac>170101'
            '</cTribNac></cServ></serv><valores><vServPrest><vServ>1000.00</vServ></vServPrest></valores></infDPS>'
            '</DPS></infNFSe></NFSe>')


def apresentar(achado_=None, doc=None, it=ITEM, regra_=...):
    f = linha_achado(**(achado_ or {}))
    if regra_ is ...:
        regra_ = linha_regra(f["ruleCode"])
    return fiscal_acoes.present_finding(f, regra_, it, {"model": "55", "emitterCrt": "3", **(doc or {})})


class ApresentacaoTests(unittest.TestCase):
    def test_dto_completo(self):
        self.assertEqual(apresentar(doc={"xml": XML_NFE}), {
            "id": "f1", "ruleCode": "cfop-cclasstrib-remessa", "field": "cclass_trib",
            "title": "cClassTrib errado em remessa", "severity": "erro", "kind": "tributaria", "itemNumber": 1,
            "observed": "000001", "expected": "410999",
            "what": "o item 1 usa o CFOP 5949, uma operação sem venda, mas o cClassTrib está 000001.",
            "why": "desde a fase de testes da Reforma o grupo IBS/CBS precisa indicar o tratamento correto da operação. "
                   "Com a classe errada, o destinatário pode tomar crédito indevido.",
            "how": "no ERP, associe o CFOP 5949 ao CST 410 e cClassTrib 410999.",
            "fixTag": "<cClassTrib>410999</cClassTrib>",
            "legalBasis": "LC 214/2025 e tabela cClassTrib da NT 2025.002",
            "xmlSnippet": '<!-- det nItem="1" -->\n<prod>\n  <cProd>1</cProd>\n</prod>\n<imposto>\n'
                          "  <cClassTrib>000001</cClassTrib>\n</imposto>",
            "highlight": "cClassTrib", "action": "cancelar_reemitir"})

    def test_marca_do_trecho_por_campo(self):
        marcas = {"cclass_trib": "cClassTrib", "valores_ibs_cbs": "gIBSCBS", "cst_ibs_cbs": "IBSCBS",
                  "tabela_icms": "ICMS", "cst_pis": "PIS", "cst_cofins": "COFINS", "cfop": "CFOP",
                  "grupo_ibscbs": "imposto", "codigo_servico": "cTribNac", "aliquota_iss": "pAliqAplic",
                  "valor_iss": "vISSQN", "tributacao_iss": "tribISSQN", "retencao_iss": "tpRetISSQN",
                  "mei_iss": "vISSQN", "valor_liquido": "vLiq", "chave_acesso": None}
        for campo, marca in marcas.items():
            self.assertEqual(apresentar({"field": campo})["highlight"], marca, campo)

    def test_dto_tem_as_chaves_do_contrato(self):
        contrato = json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))
        self.assertEqual(list(apresentar()), list(contrato["dtos"]["FindingDTO"]))

    def marcas(self, texto, achado_=None, doc=None, it=ITEM):
        return apresentar(achado_, doc, it, linha_regra("cfop-cclasstrib-remessa", what=texto))["what"]

    def test_todas_as_marcas_repetidas(self):
        texto = "{cfop}|{item}|{ncm}|{crt}|{cst}|{observado}|{esperado}|{cfop}|{outra}"
        self.assertEqual(self.marcas(texto, {"observed": "ausente", "expected": "200022"}),
                         "5949|1|94016100|3|200|ausente|200022|5949|{outra}")

    def test_marcas_sem_item_e_sem_crt(self):
        texto = "[{cfop}{item}{ncm}{crt}]"
        self.assertEqual(self.marcas(texto, doc={"emitterCrt": None}, it=None), "[]")
        self.assertEqual(self.marcas(texto, doc={"emitterCrt": None}, it={"n": 0, "cfop": None, "ncm": None}), "[0]")

    def test_cst_padrao_quando_o_esperado_nao_comeca_com_3_digitos(self):
        for esperado, cst in (("ausente", "410"), ("20", "410"), ("200", "200"), ("0001", "000"), ("1a2", "410"),
                              ("١٢٣", "410")):
            self.assertEqual(self.marcas("{cst}", {"expected": esperado}), cst, esperado)

    def test_substituicao_em_sequencia_e_cifrao_como_no_javascript(self):
        self.assertEqual(self.marcas("{observado}", {"observed": "{esperado}", "expected": "E"}), "E")
        self.assertEqual(self.marcas("<{observado}>", {"observed": "a$$b$&c$1$"}), "<a$b{observado}c$1$>")
        self.assertEqual(self.marcas("<{observado}>", {"observed": "$`|$'"}), "<<|>>")
        self.assertEqual(self.marcas("x{observado}y{observado}z", {"observed": "[$`]"}), "x[x]y[x{observado}y]z")

    def test_texto_vazio_da_regra_vira_nulo(self):
        p = apresentar(regra_=linha_regra("cfop-cclasstrib-remessa", what="", why="", how="", fixTag=None))
        self.assertEqual((p["what"], p["why"], p["how"], p["fixTag"]), (None, None, None, None))

    def test_regra_desconhecida(self):
        p = apresentar({"ruleCode": "ibscbs-obrigatorio", "field": "outro"}, regra_=None)
        self.assertEqual((p["title"], p["what"], p["why"], p["how"], p["fixTag"], p["legalBasis"], p["highlight"],
                          p["action"]),
                         ("ibscbs-obrigatorio", None, None, None, None, None, None, "cancelar_reemitir"))
        p = apresentar({"ruleCode": "nova", "severity": "ok"}, regra_=None)
        self.assertEqual((p["title"], p["action"]), ("nova: conforme", "conferir"))

    def test_acao_vem_da_regra_gravada(self):
        p = apresentar(regra_=linha_regra("cfop-cclasstrib-remessa", action="conferir"))
        self.assertEqual(p["action"], "conferir")

    def test_ok_nao_traz_trecho_e_usa_o_titulo_de_conforme(self):
        p = apresentar({"severity": "ok", "observed": "410999"}, {"xml": XML_NFE})
        self.assertIsNone(p["xmlSnippet"])
        self.assertEqual(p["title"], "cClassTrib da remessa correto")

    def test_titulos_de_conforme(self):
        esperados = {
            "chave-dv": "Chave de acesso válida (DV 5)", "situacao-sefaz": "Autorizada na SEFAZ (cStat 100)",
            "ibscbs-obrigatorio": "Grupo IBS/CBS presente", "destino-cadastro": "Destino igual ao cadastro",
            "nfse-codigo-servico": "Código do serviço válido",
            "nfse-aliquota-iss": "Alíquota de ISS dentro de 2% a 5%", "nfse-calculo-iss": "ISS = base × alíquota",
            "nfse-iss-sem-tributacao": "Sem ISS em serviço não tributado", "nfse-mei-iss": "MEI sem ISS destacado",
            "nfse-retencao-tomador": "Retenção de ISS por tomador empresa",
            "nfse-valor-liquido": "Valor líquido confere", "nfse-ibscbs": "Grupo IBS/CBS presente",
            "cfop-cclasstrib-remessa": "cClassTrib da remessa correto",
            "cfop-sem-valores-ibs-cbs": "Remessa sem IBS/CBS destacado",
            "cst-ibscbs-formato": "CST de IBS/CBS no formato certo",
            "cst-cclasstrib-coerencia": "cClassTrib combina com o CST",
            "crt1-icms-por-cst": "ICMS coerente com o regime do emitente",
            "crt3-icms-por-csosn": "ICMS coerente com o regime do emitente",
            "cst-pis-atipico-simples": "CST de PIS coerente", "cst-cofins-atipico-simples": "CST de COFINS coerente",
            "cfop-sem-regra-ibs-cbs": "CFOP sem regra de IBS/CBS definida: conforme",
        }
        self.assertEqual(sorted(esperados), sorted(CODIGOS))
        for code, titulo in esperados.items():
            self.assertEqual(apresentar({"ruleCode": code, "severity": "ok", "observed": "5"})["title"], titulo, code)

    def test_situacao_ok_na_nfse(self):
        f = {"ruleCode": "situacao-sefaz", "severity": "ok"}
        self.assertEqual(apresentar(f, {"model": "NFSE"})["title"], "NFS-e autorizada na Sefin Nacional")
        self.assertEqual(apresentar(f)["title"], "Autorizada na SEFAZ (cStat 100)")   # o padrão não fica alterado

    def test_titulos_especiais(self):
        cancelada = {"ruleCode": "situacao-sefaz", "severity": "atencao", "observed": "cancelada"}
        self.assertEqual(apresentar(cancelada)["title"], "Nota cancelada na SEFAZ")
        self.assertEqual(apresentar({**cancelada, "observed": "sem protocolo"})["title"], "Autorizada na SEFAZ")
        self.assertEqual(apresentar({"observed": "ausente"})["title"], "Remessa sem cClassTrib")
        outro = {"ruleCode": "cfop-sem-valores-ibs-cbs", "observed": "ausente"}
        self.assertEqual(apresentar(outro)["title"], "IBS/CBS destacado em remessa sem venda")

    def test_sem_xml_ou_sem_item_nao_ha_trecho(self):
        self.assertIsNone(apresentar()["xmlSnippet"])
        self.assertIsNone(apresentar(doc={"xml": ""})["xmlSnippet"])
        self.assertIsNone(apresentar(doc={"xml": XML_NFE}, it=None)["xmlSnippet"])
        self.assertIsNone(apresentar(doc={"xml": "<NFe/>"})["xmlSnippet"])
        self.assertIsNone(apresentar(doc={"xml": '<det nItem="1"><prod/>'})["xmlSnippet"])
        self.assertIsNone(apresentar(doc={"xml": XML_NFE}, it={**ITEM, "n": 3})["xmlSnippet"])

    def trecho(self, miolo, n=1):
        s = apresentar(doc={"xml": '<det nItem="%d">%s</det>' % (n, miolo)}, it={**ITEM, "n": n})["xmlSnippet"]
        cabeca = '<!-- det nItem="%d" -->\n' % n
        self.assertTrue(s.startswith(cabeca), s)
        return s[len(cabeca):]

    def test_recorta_so_o_det_do_item(self):
        s = apresentar(doc={"xml": XML_NFE}, it={**ITEM, "n": 2})["xmlSnippet"]
        self.assertEqual(s, '<!-- det nItem="2" -->\n<prod>\n  <cProd>2</cProd>\n</prod>')

    def test_indentacao(self):
        self.assertEqual(self.trecho("\n  <a>\n    <b/>\n    <c></c>\n    <d x=\"1\">v</d>\n  </a>\n"),
                         '<a>\n  <b/>\n  <c>\n  </c>\n  <d x="1">v</d>\n</a>\n')   # o fim do texto fica
        self.assertEqual(self.trecho('<?pi x?><a><?pi y?></a>'), "<?pi x?>\n<a>\n  <?pi y?>\n</a>")
        self.assertEqual(self.trecho("</x></y><a>1</a></a>"), "</x>\n</y>\n<a>1</a>\n</a>")
        self.assertEqual(self.trecho("solto<a>1</a>"), "solto\n  <a>1</a>")
        self.assertEqual(self.trecho("\u00a0<a>1</a>\ufeff"), "<a>1</a>\ufeff")
        self.assertEqual(self.trecho("X<a>X</a>X"), "X\n  <a>X</a>X")

    def test_so_o_primeiro_infadprod_sai(self):
        miolo = "<infAdProd>um</infAdProd><a>1</a><infAdProd>dois</infAdProd>"
        self.assertEqual(self.trecho(miolo), "<a>1</a>\n<infAdProd>dois</infAdProd>")
        self.assertEqual(self.trecho("<infAdProd>sem fim"), "<infAdProd>sem fim")

    def nfse(self, xml, it=None):
        return apresentar({"ruleCode": "nfse-aliquota-iss", "field": "aliquota_iss"}, {"model": "NFSE", "xml": xml},
                          it)["xmlSnippet"]

    def test_nfse_junta_os_blocos_de_valores_e_servico(self):
        self.assertEqual(self.nfse(XML_NFSE), "\n".join((
            "<!-- valores da NFS-e -->", "<valores>", "  <vLiq>950.00</vLiq>", "</valores>",
            "<!-- servico (DPS) -->", "<serv>", "  <cServ>", "    <cTribNac>170101</cTribNac>", "  </cServ>", "</serv>",
            "<!-- valores (DPS) -->", "<valores>", "  <vServPrest>", "    <vServ>1000.00</vServ>", "  </vServPrest>",
            "</valores>")))

    def test_nfse_com_blocos_faltando(self):
        self.assertIsNone(self.nfse("<NFSe/>"))
        self.assertIsNone(self.nfse("<NFSe><infNFSe><valores><vLiq>1</vLiq>"))
        so_serv = self.nfse("<valores><a>1</a></valores><infDPS><serv><b>2</b></serv></infDPS>")
        self.assertEqual(so_serv, "<!-- servico (DPS) -->\n<serv>\n  <b>2</b>\n</serv>")
        so_nfse = self.nfse("<infNFSe><valores><a>1</a></valores></infNFSe><infDPS></infDPS>")
        self.assertEqual(so_nfse, "<!-- valores da NFS-e -->\n<valores>\n  <a>1</a>\n</valores>")

    def test_trecho_de_xml_enorme_sem_fechamento_e_rapido(self):
        xml = "<infNFSe" * 20000 + "<valores>" * 20000 + "<serv>" * 20000
        self.assertIsNone(self.nfse(xml))


class MensagemAoFornecedorTests(unittest.TestCase):
    DOC = {"direction": "entrada", "emitterName": "Fornecedor X", "number": "77", "series": "1", "key": "K" * 44,
           "issuedAt": quando("2026-10-21T01:30:00Z")}

    @staticmethod
    def erro(**troca):
        return {"severity": "erro", "title": "cClassTrib errado em remessa", "itemNumber": 1, "observed": "000001",
                "expected": "410999", "how": "associe o CFOP ao cClassTrib 410999", "legalBasis": "LC 214/2025",
                "action": "conferir", **troca}

    def msg(self, checks, doc=None, cce="USE A CC-E"):
        return fiscal_acoes.supplier_message(doc or self.DOC, checks, cce)

    def test_so_existe_para_entrada_com_erro(self):
        self.assertIsNone(self.msg([self.erro()], {**self.DOC, "direction": "saida"}))
        self.assertIsNone(self.msg([]))
        self.assertIsNone(self.msg([self.erro(severity="atencao")]))

    def test_um_erro_texto_inteiro(self):
        self.assertEqual(self.msg([self.erro(), self.erro(severity="atencao", title="Fora")]), "\n".join((
            "Olá, Fornecedor X.", "",
            "Recebemos a NF-e nº 77, série 1, emitida em 20/10/2026.",
            "Chave de acesso: " + "K" * 44, "",
            "Na conferência encontramos um erro que precisa de correção:", "",
            "1. cClassTrib errado em remessa (item 1)",
            "   Está no XML: 000001",
            "   Deveria ser: 410999",
            "   Como corrigir: Associe o CFOP ao cClassTrib 410999",
            "   Base: LC 214/2025", "",
            "Com a nota corrigida, conseguimos tomar o crédito de IBS/CBS. Aguardamos o retorno.", "", "Obrigado.")))

    def test_varios_erros_e_nota_da_carta_de_correcao(self):
        m = self.msg([self.erro(),
                      self.erro(title="Outro erro", itemNumber=None, how=None, legalBasis="",
                                action="cancelar_reemitir")])
        self.assertIn("\n\nNa conferência encontramos 2 erros que precisam de correção:\n\n1. ", m)
        self.assertIn("\n\n2. Outro erro\n   Está no XML: 000001\n   Deveria ser: 410999\n\nUSE A CC-E\n\n"
                      "Com a nota corrigida", m)

    def test_carta_de_correcao_so_com_cancelar_e_reemitir_em_erro(self):
        m = self.msg([self.erro(), self.erro(severity="atencao", action="cancelar_reemitir")])
        self.assertNotIn("USE A CC-E", m)

    def test_texto_da_carta_de_correcao(self):
        self.assertEqual(fiscal_acoes.CCE_EXPLICACAO, (
            "A Carta de Correção (CC-e) não corrige base de cálculo, alíquota, valor do imposto nem campos que definem "
            "o imposto (Convênio SINIEF s/nº de 1970, art. 7º, §1º-A). Nesse caso, cancele a nota dentro do prazo da "
            "SEFAZ e emita outra, ou fale com o contador."))


class DaNotaGravadaTests(FiscalTest):
    """Do motor ao banco e à apresentação, com as linhas como a B6 as carrega."""

    def test_auditar_gravar_e_apresentar(self):
        regras = fiscal_rules.active_rules(self.db)
        doc = nota([item(**REMESSA_ERRADA)])
        r = auditar(doc, regras)
        cliente = self.novo_cliente()
        xml = XML_NFE
        achados = [{k: f[k] for k in ("ruleCode", "field", "kind", "severity", "observed", "expected")}
                   | ({"itemN": f["itemN"]} if f["itemN"] else {}) for f in r["findings"]]
        doc_id = self.nova_nota(cliente, [{"cfop": "5949", "ncm": "94016100"}], achados, emitterCrt="3", xml=xml,
                                number="4236")
        d = fiscal_db.one(self.db, "SELECT * FROM Document WHERE id=?", (doc_id,))
        itens = {i["id"]: i for i in fiscal_db.rows(self.db, "SELECT * FROM DocumentItem")}
        mapa = fiscal_rules.rule_map(self.db)
        checks = [fiscal_acoes.present_finding(f, mapa.get(f["ruleCode"]), itens.get(f["itemId"]), d)
                  for f in fiscal_db.rows(self.db, "SELECT * FROM Finding ORDER BY rowid")]
        remessa = next(c for c in checks if c["ruleCode"] == "cfop-cclasstrib-remessa")
        self.assertEqual(remessa["itemNumber"], 1)
        self.assertEqual(remessa["how"], "no ERP, associe o CFOP 5949 ao CST 410 e cClassTrib 410999.")
        self.assertIn("<cClassTrib>000001</cClassTrib>", remessa["xmlSnippet"])
        msg = fiscal_acoes.supplier_message(d, checks, fiscal_acoes.CCE_EXPLICACAO)
        self.assertIn("NF-e nº 4236, série 1, emitida em 20/10/2026.", msg)
        self.assertIn(fiscal_acoes.CCE_EXPLICACAO, msg)


if __name__ == "__main__":
    unittest.main()
