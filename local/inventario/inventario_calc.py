"""Validação e regras puras do Inventário (sem ler nem gravar arquivo). Dinheiro em centavos inteiros."""

from __future__ import annotations

import datetime
import re

CATEGORIAS = ("Máquina", "Ferramenta elétrica", "Medição", "Informática", "Movimentação", "Mobiliário técnico",
              "Outro")
LOCAIS_PADRAO = ("Corte", "Usinagem", "Montagem", "Pintura", "Expedição", "Almoxarifado", "Escritório")
SITUACOES = {"uso": "Em uso", "parado": "Parado", "manut": "Em manutenção", "baixado": "Baixado"}
CONDICOES = ("novo", "usado")
VALOR_MAX = 100_000_000_000   # centavos: R$ 1 bilhão
CODIGO_RE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,19}")
DATA_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SEQ_RE = re.compile(r"PM-([0-9]{1,9})")
# campo -> (rótulo, tamanho máximo)
TEXTOS = {"marca": ("Marca", 60), "modelo": ("Modelo", 60), "serie": ("Nº de série", 60), "pos": ("Posição", 60),
          "resp": ("Responsável", 60), "forn": ("Fornecedor", 80), "nf": ("Nota fiscal", 20)}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def texto(v, rotulo: str, maximo: int, obrigatorio: bool = False, multilinha: bool = False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise ApiError(400, "%s inválido." % rotulo)
    s = v.strip()
    if multilinha:
        s = s.replace("\r\n", "\n")
    if not (s.replace("\n", "").replace("\t", "") if multilinha else s).isprintable():
        raise ApiError(400, "%s tem caracteres inválidos." % rotulo)
    if len(s) > maximo:
        raise ApiError(400, "%s passa de %d caracteres." % (rotulo, maximo))
    if obrigatorio and not s:
        raise ApiError(400, "Preencha o campo %s." % rotulo)
    return s


def data_iso(v, rotulo: str) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, str) and DATA_RE.fullmatch(v):
        try:
            if 1950 <= datetime.date.fromisoformat(v).year <= 2100:
                return v
        except ValueError:
            pass
    raise ApiError(400, "%s inválida." % rotulo)


def centavos(v) -> int:
    if type(v) is not int or not 0 <= v <= VALOR_MAX:
        raise ApiError(400, "Valor pago inválido.")
    return v


def codigo(v) -> str:
    s = v.strip().upper() if isinstance(v, str) else ""
    if not CODIGO_RE.fullmatch(s):
        raise ApiError(400, "Código inválido: até 20 letras (sem acento), números, ponto, traço, barra ou _.")
    return s


def proximo_codigo(itens: list) -> str:
    usados = (SEQ_RE.fullmatch(str(i.get("cod"))) for i in itens)
    return "PM-%04d" % (max((int(m.group(1)) for m in usados if m), default=0) + 1)


def campos(row: dict, locais: set) -> dict:
    """Os campos do item que a tela pode escrever, já validados. Código, anexos e histórico ficam com o api.py."""
    out = {"nome": texto(row.get("nome"), "Nome", 120, True)}
    out["cat"] = row.get("cat")
    if out["cat"] not in CATEGORIAS:
        raise ApiError(400, "Escolha a categoria.")
    out["local"] = local(row.get("local"), locais)
    out["cond"] = row.get("cond")
    if out["cond"] not in CONDICOES:
        raise ApiError(400, "Diga se foi comprado novo ou usado.")
    out["valor"] = centavos(row.get("valor"))
    for k, (rotulo, maximo) in TEXTOS.items():
        out[k] = texto(row.get(k), rotulo, maximo)
    out["desc"] = texto(row.get("desc"), "Descrição", 1000, multilinha=True)
    out["data"] = data_iso(row.get("data"), "Data da compra")
    out["gar"] = data_iso(row.get("gar"), "Data da garantia")
    out["sit"] = row.get("sit", "uso")
    if out["sit"] not in ("uso", "parado", "manut"):   # baixa só pela rota própria, que exige permissão
        raise ApiError(400, "Situação inválida.")
    return out


def local(v, locais: set) -> str:
    if not isinstance(v, str) or v not in locais:
        raise ApiError(400, "Escolha o local.")
    return v
