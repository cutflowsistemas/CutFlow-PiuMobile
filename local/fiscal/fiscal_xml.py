"""Leitor de XML com o comportamento do fast-xml-parser 5.12 como o original o configura (xml/nfe-parser.ts):
ignoreAttributes false, attributeNamePrefix "@", removeNSPrefix, parseTagValue false e "det"/"infQ" sempre em lista.

Não é um leitor de XML estrito: não confere a tag de fechamento, aceita documento cortado e perde o texto depois da
última tag. A biblioteca padrão recusaria esses arquivos, por isso a varredura é a mesma da biblioteca.
Referências numéricas ("&#233;") ficam como texto; só as proibidas (nulo, substitutos, controles no XML 1.0) somem.

Também ficam aqui os acessos e conversões do JavaScript sobre o resultado e as datas comuns à NF-e e à NFS-e.
"""
import re

from fiscal_num import _JS_ESPACOS as _ESPACOS
from fiscal_num import parse_date, to_number

MAX_XML_CHARS = 5 * 1024 * 1024
_MAX_ANINHADAS = 100
_SEMPRE_LISTA = ("det", "infQ")
_PROIBIDOS = ("__proto__", "constructor", "prototype")
_PERIGOSOS = ("hasOwnProperty", "toString", "valueOf", "__defineGetter__", "__defineSetter__", "__lookupGetter__",
              "__lookupSetter__")
_NOMEADAS = {"amp": "&", "apos": "'", "gt": ">", "lt": "<", "quot": '"'}

# re.ASCII: o /i do JavaScript não iguala letras de fora do ASCII (U+0130, por exemplo) a "I"
_DOCTYPE_RE = re.compile(r"<!DOCTYPE|<!ENTITY", re.IGNORECASE | re.ASCII)
_S = "[%s]" % _ESPACOS                       # o \s do JavaScript
_ESPACO_RE = re.compile(_S)
_ATRIBUTO_RE = re.compile(r"""([^%s=]+)%s*(=%s*(['"])(.*?)\3)?""" % (_ESPACOS, _S, _S), re.DOTALL)
# fim de uma tag fora de aspas; escritas sem alternativas ambíguas, para não haver retrocesso exponencial
_FIM_TAG = {">": re.compile(r"""[^"'>]*(?:(?:"[^"]*"|'[^']*')[^"'>]*)*>"""),
            "?>": re.compile(r"""[^"'?]*(?:(?:"[^"]*"|'[^']*'|\?(?!>))[^"'?]*)*\?>""")}
_TAB_RE = re.compile(r"""("[^"]*"|'[^']*')|\t""")
_REF_RE = {10: re.compile(r"%s*([+-]?)([0-9]+)" % _S),                                  # parseInt(texto, 10)
           16: re.compile(r"%s*([+-]?)(?:0[xX]|(?!0[xX]))([0-9a-fA-F]+)" % _S)}         # parseInt(texto, 16)
_INDICE_RE = re.compile(r"0|[1-9][0-9]{0,8}")


def assert_safe_xml(xml: str) -> None:
    """XML fiscal nunca tem DOCTYPE nem entidades declaradas: recusa antes de interpretar (expansão de entidades, XXE).
    O tamanho é contado como no JavaScript (unidades UTF-16)."""
    if len(xml) > MAX_XML_CHARS or len(xml.encode("utf-16-le", "surrogatepass")) // 2 > MAX_XML_CHARS:
        raise ValueError("XML grande demais.")
    if _DOCTYPE_RE.search(xml):
        raise ValueError("XML com DOCTYPE/ENTITY não é aceito.")


def parse_xml(xml: str) -> dict:
    """XML em dicts: texto como str, atributos "@nome", tags repetidas em lista. Erro de leitura = ValueError."""
    assert_safe_xml(xml)
    return _compactar(_arvore(xml.replace("\r\n", "\n").replace("\r", "\n")))


# ---------- varredura (OrderedObjParser) ----------

def _nome_seguro(nome):
    if nome in _PROIBIDOS:
        raise ValueError('[SECURITY] Invalid name: "%s" is a reserved JavaScript keyword that could cause prototype '
                         "pollution" % nome)
    return "__" + nome if nome in _PERIGOSOS else nome


def _referencia(token, xml11):
    """O que entra no lugar de "&token;"; None deixa como está."""
    if not token.startswith("#"):
        return _NOMEADAS.get(token)
    base, ini = (16, 2) if token[1:2] in ("x", "X") else (10, 1)
    m = _REF_RE[base].match(token, ini)
    if not m:
        return None
    cp = int(m[2], base) * (-1 if m[1] == "-" else 1)
    proibida = cp == 0 or 0xD800 <= cp <= 0xDFFF or (not xml11 and 0 < cp < 32 and cp not in (9, 10, 13))
    return "" if proibida else None   # a biblioteca não decodifica referências numéricas com estas opções


def _decodificar(texto, xml11):
    i = texto.find("&")
    if i < 0:
        return texto
    partes, feito = [], 0
    while i >= 0:
        j = texto.find(";", i + 1, i + 34)   # a janela da biblioteca: nomes de até 32 caracteres
        troca = _referencia(texto[i + 1:j], xml11) if j > i + 1 else None
        if troca is None:
            i = texto.find("&", i + 1)
        else:
            partes += (texto[feito:i], troca)
            feito = j + 1
            i = texto.find("&", feito)
    partes.append(texto[feito:])
    return "".join(partes)


def _ler_tag(dados, i, sem_ns, fim=">"):
    """(nome, resto, posição do fim, tem atributos) da tag que começa em dados[i] == "<"; None se ela não fecha."""
    m = _FIM_TAG[fim].match(dados, i + 1)
    if not m:
        return None
    pos = m.end() - len(fim)
    tudo = dados[i + 1:pos]
    if "\t" in tudo:
        tudo = _TAB_RE.sub(lambda t: t[1] or " ", tudo)
    nome = resto = tudo
    corte = _ESPACO_RE.search(tudo)
    if corte:
        nome = tudo[:corte.start()]
        resto = tudo[corte.end():].lstrip(_ESPACOS)
    atributos = True
    if sem_ns:
        dois = nome.find(":")
        if dois >= 0:
            nome = nome[dois + 1:]
            atributos = nome != tudo[dois + 1:]
    return nome, resto, pos, atributos


def _atributos(resto, xml11):
    achados = {}
    for m in _ATRIBUTO_RE.finditer(resto):
        partes = m[1].split(":")
        if partes[0] == "xmlns":
            continue
        nome = partes[1] if len(partes) == 2 else m[1]
        if len(partes) == 2 and m[1].startswith("/"):
            nome = "/" + nome
        if nome and m[4] is not None:   # atributo sem valor é ignorado
            achados["@" + nome] = _decodificar(m[4].strip(_ESPACOS), xml11)
    return achados or None


def _erro_tag(dados, i):
    """Mensagem da biblioteca para tag que não fecha; posição e trecho contados em UTF-16, como no JavaScript."""
    bruto = dados.encode("utf-16-le", "surrogatepass")
    pos = len(dados[:i].encode("utf-16-le", "surrogatepass")) // 2
    trecho = bruto[max(0, pos - 50) * 2:(pos + 50) * 2].decode("utf-16-le", "replace")
    return 'readTagExp returned undefined at position %d. Context: "%s"' % (pos, trecho)


def _fim(dados, marca, i, mensagem):
    pos = dados.find(marca, i)
    if pos < 0:
        raise ValueError(mensagem)
    return pos


def _arvore(dados):
    """Nós [nome, filhos, atributos]; um filho em str é texto. Devolve os filhos da raiz."""
    raiz = ["!xml", [], None]
    atual, pilha, texto, lido, xml11 = raiz, [], [], 0, False

    def guardar_texto():
        junto = "".join(texto).strip(_ESPACOS)
        texto.clear()
        if junto:
            junto = _decodificar(junto, xml11)
            if junto:
                atual[1].append(junto)

    while True:
        i = dados.find("<", lido)
        if i < 0:
            return raiz[1]   # o texto depois da última tag se perde, como no original
        texto.append(dados[lido:i])
        if dados.startswith("</", i):
            pos = _fim(dados, ">", i, "Closing Tag is not closed.")
            nome = dados[i + 2:pos].strip(_ESPACOS)
            _nome_seguro(nome[nome.find(":") + 1:])
            guardar_texto()
            atual = pilha.pop() if pilha else raiz   # o nome do fechamento não é conferido
            lido = pos + 1
        elif dados.startswith("<?", i):
            tag = _ler_tag(dados, i, False, "?>")
            if tag is None:
                raise ValueError("Pi Tag is not closed.")
            guardar_texto()
            nome, resto, pos, _ = tag
            atributos = _atributos(resto, xml11)
            if atributos:
                xml11 = to_number(atributos.get("@version")) == 1.1
            atual[1].append([nome, [], atributos if nome != resto else None])
            lido = pos + 2
        elif dados.startswith("<!--", i):
            lido = _fim(dados, "-->", i + 4, "Comment is not closed.") + 3   # o texto em volta se junta
        elif dados.startswith("<!D", i):
            raise ValueError("Invalid Tag instead of DOCTYPE")   # DOCTYPE de verdade já foi recusado
        elif dados.startswith("<![", i):
            pos = _fim(dados, "]]>", i, "CDATA is not closed.")
            ini, ate = sorted((i + 9, pos))   # o substring do JavaScript troca limites invertidos
            guardar_texto()
            atual[1].append(dados[ini:ate])
            lido = pos + 3
        else:
            tag = _ler_tag(dados, i, True)
            if tag is None:
                raise ValueError(_erro_tag(dados, i))
            nome, resto, pos, com_atributos = tag
            nome = _nome_seguro(nome)
            if nome == "#text":
                raise ValueError("Invalid tag name: #text")
            if atual[0] != "!xml":
                guardar_texto()
            sozinha = resto.endswith("/")
            if sozinha:
                if nome.endswith("/"):
                    nome = resto = nome[:-1]
                else:
                    resto = resto[:-1]
                com_atributos = nome != resto
            atributos = _atributos(resto, xml11) if com_atributos and nome != resto else None
            if sozinha:
                atual[1].append([_nome_seguro(nome), [], atributos])
            else:
                if len(pilha) > _MAX_ANINHADAS:
                    raise ValueError("Maximum nested tags exceeded")
                no = [nome, [], atributos]
                atual[1].append(no)
                pilha.append(atual)
                atual = no
            texto.clear()
            lido = pos + 1


def _compactar(filhos):
    """compress() de node2json.js."""
    saida, textos = {}, []
    for filho in filhos:
        if isinstance(filho, str):
            textos.append(filho)
            continue
        nome, netos, atributos = filho
        valor = _compactar(netos)
        if atributos:
            valor.update(atributos)
        elif not valor:
            valor = ""
        elif len(valor) == 1 and "#text" in valor:
            valor = valor["#text"]
        if nome not in saida:
            saida[nome] = [valor] if nome in _SEMPRE_LISTA else valor
        elif isinstance(saida[nome], list):
            saida[nome].append(valor)
        else:
            saida[nome] = [saida[nome], valor]
    junto = "".join(textos)
    if junto:
        saida["#text"] = junto
    return saida


# ---------- o resultado visto como no JavaScript ----------

def truthy(v) -> bool:
    """Boolean(v): só ausente e texto vazio são falsos; grupos e listas são verdadeiros."""
    return v is not None and v != ""


def get(obj, nome):
    """obj?.nome: None quando não há."""
    return obj.get(nome) if isinstance(obj, dict) else None


def coalesce(*valores):
    """a ?? b: o primeiro valor presente."""
    return next((v for v in valores if v is not None), None)


def first_truthy(*valores):
    """a || b: o primeiro valor "verdadeiro", senão o último."""
    return next((v for v in valores if truthy(v)), valores[-1])


def prop(obj, nome):
    """obj.nome: como no original, falha quando obj não existe."""
    if obj is None:
        raise ValueError("Cannot read properties of undefined (reading '%s')" % nome)
    return get(obj, nome)


def keys(obj):
    """Object.keys: nomes que são índices vêm primeiro, em ordem; o resto na ordem de chegada."""
    if isinstance(obj, list):
        return range(len(obj))
    if not any("0" <= k[:1] <= "9" for k in obj):   # o caso normal, sem ordenar
        return obj
    return sorted(obj, key=lambda k: int(k) if _INDICE_RE.fullmatch(k) else 10 ** 9)


def js_text(v) -> str:
    """String(v) para um valor presente."""
    if isinstance(v, dict):
        return "[object Object]"
    if isinstance(v, list):
        return ",".join(js_text(x) for x in v)
    return v


# ---------- datas ----------

def opt_date(v):
    """Data opcional em ms; ausente ou ilegível = None."""
    return parse_date(js_text(v)) if truthy(v) else None


def req_date(v, campo: str) -> int:
    """Data obrigatória (emissão): sem ela a nota não entra, e o motivo aparece no envio."""
    ms = parse_date("" if v is None else js_text(v))
    if ms is None:
        raise ValueError("%s ausente ou inválida no XML" % campo)
    return ms
