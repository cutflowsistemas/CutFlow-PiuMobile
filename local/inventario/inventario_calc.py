"""Validação e regras puras do Inventário (sem ler nem gravar arquivo). Dinheiro em centavos inteiros."""

from __future__ import annotations

import datetime
import re

# áreas: itens da fábrica, coisas de TI e computadores (cadastro antigo sem "area" é item da fábrica)
PREFIXOS = {"geral": "PM", "ti": "TI", "pc": "PC"}
CATEGORIAS = ("Máquina", "Ferramenta elétrica", "Medição", "Informática", "Movimentação", "Mobiliário técnico",
              "Outro")
CATEGORIAS_PC = ("Desktop", "Notebook", "Servidor", "All-in-one")
# tipo de TI -> (campos próprios, tem dados de rede)
TIPOS_TI = {
    "Monitor": (("tela", "conexao"), False),
    "Impressora": (("tecnologia", "conexao"), True),
    "Rede": (("portas", "espec"), True),
    "Nobreak": (("potencia",), False),
    "HD / SSD": (("tecnologia", "cap"), False),
    "Processador": (("espec",), False),
    "Placa-mãe": (("espec",), False),
    "Memória RAM": (("espec",), False),
    "Placa de vídeo": (("espec",), False),
    "Fonte": (("espec",), False),
    "Outra peça": (("espec",), False),
    "Cabo / Adaptador": (("conexao", "comp"), False),
    "Periférico": (("conexao", "espec"), False),
    "Celular / Tablet": (("so", "disco", "imei"), False),
    "Outro": (("espec",), False),
}
# posição no computador -> (rótulo, tipo da peça no TI)
SLOTS = {"cpu": ("Processador", "Processador"), "placa": ("Placa-mãe", "Placa-mãe"),
         "ram1": ("Memória 1", "Memória RAM"), "ram2": ("Memória 2", "Memória RAM"),
         "video": ("Placa de vídeo", "Placa de vídeo"), "fonte": ("Fonte", "Fonte"),
         "disco1": ("Disco principal", "HD / SSD"), "disco2": ("Segundo disco", "HD / SSD")}
# campos além dos comuns: nome -> (rótulo, tamanho máximo)
ATRIBUTOS = {
    "tela": ("Tamanho da tela", 40), "conexao": ("Conexão", 60), "tecnologia": ("Tecnologia", 60),
    "portas": ("Portas", 20), "potencia": ("Potência", 40), "cap": ("Capacidade", 40), "comp": ("Comprimento", 40),
    "espec": ("Especificação", 80), "imei": ("IMEI", 20), "so": ("Sistema operacional", 60),
    "disco": ("Armazenamento", 60), "programas": ("Programas principais", 200), "host": ("Nome na rede", 63),
    "ip": ("IP", 45), "mac": ("MAC", 17), "remoto": ("Código de acesso remoto", 40),
}
REDE = ("host", "ip", "mac")
CAMPOS_PC = ("so", "programas", "host", "ip", "mac", "remoto")
LOCAIS_PADRAO = ("Corte", "Usinagem", "Montagem", "Pintura", "Expedição", "Almoxarifado", "Escritório")
SITUACOES = {"novo": "Novo", "uso": "Em uso", "usado": "Usado (em estoque)", "aguarda": "Aguardando manutenção",
             "manut": "Em manutenção", "parado": "Parado", "venda": "À venda", "vendido": "Vendido",
             "lixo": "Lixo / descarte", "baixado": "Baixado"}
# as que o cadastro escolhe; venda e baixa têm caminho próprio
SITUACOES_LIVRES = ("novo", "uso", "usado", "aguarda", "manut", "parado", "lixo")
ESTOQUE = ("novo", "usado")   # peça nessas situações pode ser instalada
DESTINOS = {"estoque": "Estoque do TI", "aguarda": "Aguardando manutenção", "venda": "Venda",
            "lixo": "Lixo / descarte"}
CONDICOES = ("novo", "usado")
VALOR_MAX = 100_000_000_000   # centavos: R$ 1 bilhão
QTD_MAX = 9999
CODIGO_RE = re.compile(r"[A-Z0-9][A-Z0-9._/-]{0,19}")
DATA_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SEQ_RE = re.compile(r"([A-Z]{2})-([0-9]{1,9})")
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


def centavos(v, rotulo: str = "Valor pago") -> int:
    if type(v) is not int or not 0 <= v <= VALOR_MAX:
        raise ApiError(400, "%s inválido." % rotulo)
    return v


def quantidade(v) -> int:
    if v is None:
        return 1
    if type(v) is not int or not 1 <= v <= QTD_MAX:
        raise ApiError(400, "Quantidade deve ser um número de 1 a %d." % QTD_MAX)
    return v


def codigo(v) -> str:
    s = v.strip().upper() if isinstance(v, str) else ""
    if not CODIGO_RE.fullmatch(s):
        raise ApiError(400, "Código inválido: até 20 letras (sem acento), números, ponto, traço, barra ou _.")
    return s


def proximo_codigo(itens: list, area: str = "geral") -> str:
    prefixo = PREFIXOS[area]
    usados = (SEQ_RE.fullmatch(str(i.get("cod"))) for i in itens)
    return "%s-%04d" % (prefixo, max((int(m.group(2)) for m in usados if m and m.group(1) == prefixo), default=0) + 1)


def campos(row: dict, locais: set, area: str = "geral") -> dict:
    """Os campos do item que a tela pode escrever, já validados. Código, anexos, histórico e a ligação da peça com o
    computador ficam com o api.py."""
    out = {"nome": texto(row.get("nome"), "Nome", 120, True)}
    out["cat"] = row.get("cat")
    validas = {"geral": CATEGORIAS, "ti": tuple(TIPOS_TI), "pc": CATEGORIAS_PC}[area]
    if out["cat"] not in validas:
        raise ApiError(400, "Escolha a categoria." if area == "geral" else "Escolha o tipo.")
    out["local"] = local(row.get("local"), locais)
    out["cond"] = row.get("cond")
    if out["cond"] not in CONDICOES:
        raise ApiError(400, "Diga se foi comprado novo ou usado.")
    out["valor"] = centavos(row.get("valor"))
    out["qtd"] = 1 if area == "pc" else quantidade(row.get("qtd"))   # cada computador é um cadastro
    for k, (rotulo, maximo) in TEXTOS.items():
        out[k] = texto(row.get(k), rotulo, maximo)
    out["desc"] = texto(row.get("desc"), "Descrição", 1000, multilinha=True)
    out["data"] = data_iso(row.get("data"), "Data da compra")
    out["gar"] = data_iso(row.get("gar"), "Data da garantia")
    out["sit"] = row.get("sit", "uso")
    if out["sit"] not in SITUACOES_LIVRES:
        raise ApiError(400, "Situação inválida.")
    if area == "pc":
        usados = CAMPOS_PC
    elif area == "ti":
        proprios, rede = TIPOS_TI[out["cat"]]
        usados = proprios + (REDE if rede else ())
    else:
        usados = ()
    if area != "geral":   # o que não é do tipo fica em branco, para a troca de tipo não deixar sobra
        for k, (rotulo, maximo) in ATRIBUTOS.items():
            out[k] = texto(row.get(k), rotulo, maximo) if k in usados else ""
    return out


def venda(row) -> tuple:
    """Dados de venda da tela -> (registro, já foi vendida)."""
    if not isinstance(row, dict):
        raise ApiError(400, "Informe os dados da venda.")
    vendida = row.get("vendida", False)
    if not isinstance(vendida, bool):
        raise ApiError(400, "Situação da venda inválida.")
    return {"valor": centavos(row.get("valor"), "Valor de venda"),
            "comprador": texto(row.get("comprador"), "Comprador", 60),
            "data": data_iso(row.get("data"), "Data da venda")}, vendida


def local(v, locais: set) -> str:
    if not isinstance(v, str) or v not in locais:
        raise ApiError(400, "Escolha o local.")
    return v
