"""O que fazer com cada achado e como mostrá-lo (engine/actions.ts e services/present.ts).

Recebe as linhas do banco como dicts (Finding, Rule, DocumentItem, Document com o dinheiro em reais) e devolve o
FindingDTO e a mensagem pronta para o fornecedor.
"""
from __future__ import annotations

import re

import fiscal_num

# Regras cujo erro está num campo que define o imposto: a CC-e não corrige.
CANCELAR_REEMITIR = [
    "cfop-cclasstrib-remessa",
    "cfop-sem-valores-ibs-cbs",
    "ibscbs-obrigatorio",
    "cst-cclasstrib-coerencia",
    "cst-ibscbs-formato",
    "crt1-icms-por-cst",
    "crt3-icms-por-csosn",
    # NFS-e: código, alíquota e valor do ISS definem o imposto
    "nfse-codigo-servico",
    "nfse-aliquota-iss",
    "nfse-calculo-iss",
    "nfse-iss-sem-tributacao",
]

# Por que não basta a Carta de Correção.
CCE_EXPLICACAO = (
    "A Carta de Correção (CC-e) não corrige base de cálculo, alíquota, valor do imposto nem campos que definem o "
    "imposto (Convênio SINIEF s/nº de 1970, art. 7º, §1º-A). Nesse caso, cancele a nota dentro do prazo da SEFAZ e "
    "emita outra, ou fale com o contador.")

# campo conferido -> tag que a tela destaca no trecho do XML
FIELD_TAG = {
    "cclass_trib": "cClassTrib",
    "valores_ibs_cbs": "gIBSCBS",
    "cst_ibs_cbs": "IBSCBS",
    "tabela_icms": "ICMS",
    "cst_pis": "PIS",
    "cst_cofins": "COFINS",
    "cfop": "CFOP",
    "grupo_ibscbs": "imposto",
    "codigo_servico": "cTribNac",
    "aliquota_iss": "pAliqAplic",
    "valor_iss": "vISSQN",
    "tributacao_iss": "tribISSQN",
    "retencao_iss": "tpRetISSQN",
    "mei_iss": "vISSQN",
    "valor_liquido": "vLiq",
}

# título do achado "ok", por regra
OK_TITLE = {
    "chave-dv": "Chave de acesso válida (DV {observado})",
    "situacao-sefaz": "Autorizada na SEFAZ (cStat 100)",
    "ibscbs-obrigatorio": "Grupo IBS/CBS presente",
    "destino-cadastro": "Destino igual ao cadastro",
    "nfse-codigo-servico": "Código do serviço válido",
    "nfse-aliquota-iss": "Alíquota de ISS dentro de 2% a 5%",
    "nfse-calculo-iss": "ISS = base × alíquota",
    "nfse-iss-sem-tributacao": "Sem ISS em serviço não tributado",
    "nfse-mei-iss": "MEI sem ISS destacado",
    "nfse-retencao-tomador": "Retenção de ISS por tomador empresa",
    "nfse-valor-liquido": "Valor líquido confere",
    "nfse-ibscbs": "Grupo IBS/CBS presente",
    "cfop-cclasstrib-remessa": "cClassTrib da remessa correto",
    "cfop-sem-valores-ibs-cbs": "Remessa sem IBS/CBS destacado",
    "cst-ibscbs-formato": "CST de IBS/CBS no formato certo",
    "cst-cclasstrib-coerencia": "cClassTrib combina com o CST",
    "crt1-icms-por-cst": "ICMS coerente com o regime do emitente",
    "crt3-icms-por-csosn": "ICMS coerente com o regime do emitente",
    "cst-pis-atipico-simples": "CST de PIS coerente",
    "cst-cofins-atipico-simples": "CST de COFINS coerente",
}

# o que String.prototype.trim e o \s das expressões do JavaScript tratam como espaço
_ESPACOS = ("\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
            "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
_ENTRE_TAGS_RE = re.compile(">[%s]*<" % _ESPACOS)
_ABRE_COM_TEXTO_RE = re.compile(r"<[^/][^>]*>[^<]+")
_CIFRAO_RE = re.compile(r"\$([$&`'])")


def action_for(code: str) -> str:
    return "cancelar_reemitir" if code in CANCELAR_REEMITIR else "conferir"


def _troca(texto: str, marca: str, valor: str) -> str:
    """texto.replaceAll(marca, valor) do JavaScript, em que "$$", "$&", "$`" e "$'" no valor têm significado."""
    partes = texto.split(marca)
    saida = [partes[0]]
    fim = len(partes[0])   # onde a ocorrência atual começa no texto original
    for parte in partes[1:]:
        antes, depois = texto[:fim], texto[fim + len(marca):]
        especiais = {"$": "$", "&": marca, "`": antes, "'": depois}
        saida += (_CIFRAO_RE.sub(lambda m: especiais[m.group(1)], valor), parte)
        fim += len(marca) + len(parte)
    return "".join(saida)


def _preencher(modelo, achado: dict, item, doc: dict):
    """Texto da regra com os marcadores do achado; modelo vazio ou ausente vira None."""
    if not modelo:
        return None
    cst = achado["expected"][:3]

    def campo(linha, nome):
        valor = linha.get(nome) if linha else None
        return "" if valor is None else valor

    for marca, valor in (
            ("{cfop}", campo(item, "cfop")),
            ("{item}", str(item["n"]) if item else ""),
            ("{ncm}", campo(item, "ncm")),
            ("{crt}", campo(doc, "emitterCrt")),
            ("{cst}", cst if re.fullmatch(r"[0-9]{3}", cst) else "410"),
            ("{observado}", achado["observed"]),
            ("{esperado}", achado["expected"])):
        modelo = _troca(modelo, marca, valor)
    return modelo


def _indentar(xml: str) -> str:
    """Uma tag por linha, recuada, para exibir trechos (prettyXml)."""
    linhas = []
    nivel = 0
    for pedaco in re.split(r"(?=<)", _ENTRE_TAGS_RE.sub("><", xml)):
        if not pedaco.strip(_ESPACOS):
            continue
        if pedaco.startswith("</"):
            nivel = max(0, nivel - 1)
            # junta "<x>valor" + "</x>" na mesma linha
            ultima = linhas[-1].strip(_ESPACOS) if linhas else ""
            if _ABRE_COM_TEXTO_RE.fullmatch(ultima):
                linhas[-1] += pedaco
                continue
            linhas.append("  " * nivel + pedaco)
        else:
            linhas.append("  " * nivel + pedaco)
            if not pedaco.endswith("/>") and not pedaco.startswith("<?"):
                nivel += 1
    return "\n".join(linhas)


def _bloco(xml: str, abre: str, fecha: str, desde: int = 0):
    """(início, fim) do primeiro "abre ... fecha" a partir de `desde`, ou None. Faz o papel das expressões
    `abre[\\s\\S]*?fecha` do original sem o custo quadrático num XML com muitas aberturas sem fechamento."""
    i = xml.find(abre, desde)
    if i < 0:
        return None
    j = xml.find(fecha, i + len(abre))
    return None if j < 0 else (i, j + len(fecha))


def _recorte(xml: str, nome: str, desde: int = 0) -> str:
    achou = _bloco(xml, "<%s>" % nome, "</%s>" % nome, desde)
    return xml[achou[0]:achou[1]] if achou else ""


def _trecho_nfse(xml: str):
    """Valores calculados pela Sefin e serviço e tributos declarados na DPS."""
    inf = xml.find("<infNFSe")
    da_nfse = _recorte(xml, "valores", inf + len("<infNFSe")) if inf >= 0 else ""
    dps = xml[xml.find("<infDPS"):]   # sem a DPS sobra o último caractere, como o slice(-1) do original
    partes = (("<!-- valores da NFS-e -->\n", da_nfse), ("<!-- servico (DPS) -->\n", _recorte(dps, "serv")),
              ("<!-- valores (DPS) -->\n", _recorte(dps, "valores")))
    return "\n".join(titulo + _indentar(trecho) for titulo, trecho in partes if trecho) or None


def _trecho_xml(doc: dict, item):
    """Recorta o <det> do item no XML para o botão "Ver no XML"."""
    xml = doc.get("xml")
    if not xml:
        return None   # a exportação carrega a nota sem o XML
    if doc["model"] == "NFSE":
        return _trecho_nfse(xml)
    if not item:
        return None
    abre = '<det nItem="%s">' % item["n"]
    achou = _bloco(xml, abre, "</det>")
    if not achou:
        return None
    dentro = xml[achou[0] + len(abre):achou[1] - len("</det>")]
    extra = _bloco(dentro, "<infAdProd>", "</infAdProd>")
    if extra:
        dentro = dentro[:extra[0]] + dentro[extra[1]:]
    return '<!-- det nItem="%s" -->\n' % item["n"] + _indentar(dentro)


def present_finding(achado: dict, regra, item, doc: dict) -> dict:
    """FindingDTO (presentFinding). `regra` e `item` podem ser None; `doc` pode vir sem "xml"."""
    code = achado["ruleCode"]
    r = regra or {}
    titulo_regra = r.get("title")
    if titulo_regra is None:
        titulo_regra = code
    if achado["severity"] == "ok":
        if code == "situacao-sefaz" and doc["model"] == "NFSE":
            titulo = "NFS-e autorizada na Sefin Nacional"
        elif code in OK_TITLE:
            titulo = OK_TITLE[code].replace("{observado}", achado["observed"])
        else:
            titulo = titulo_regra + ": conforme"
    elif code == "situacao-sefaz" and achado["observed"] == "cancelada":
        titulo = "Nota cancelada na SEFAZ"
    elif code == "cfop-cclasstrib-remessa" and achado["observed"] == "ausente":
        titulo = "Remessa sem cClassTrib"
    else:
        titulo = titulo_regra
    acao = r.get("action")
    return {
        "id": achado["id"],
        "ruleCode": code,
        "field": achado["field"],
        "title": titulo,
        "severity": achado["severity"],
        "kind": achado["kind"],
        "itemNumber": item["n"] if item else None,
        "observed": achado["observed"],
        "expected": achado["expected"],
        "what": _preencher(r.get("what"), achado, item, doc),
        "why": _preencher(r.get("why"), achado, item, doc),
        "how": _preencher(r.get("how"), achado, item, doc),
        "fixTag": _preencher(r.get("fixTag"), achado, item, doc),
        "legalBasis": r.get("legalBasis"),
        "xmlSnippet": None if achado["severity"] == "ok" else _trecho_xml(doc, item),
        "highlight": FIELD_TAG.get(achado["field"]),
        "action": action_for(code) if acao is None else acao,
    }


def supplier_message(doc: dict, checks: list, cce_note: str):
    """Texto pronto para mandar ao fornecedor quando a nota de entrada tem erro; None nos outros casos."""
    erros = [c for c in checks if c["severity"] == "erro"]
    if doc["direction"] != "entrada" or not erros:
        return None
    linhas = [
        "Olá, %s." % doc["emitterName"],
        "",
        "Recebemos a NF-e nº %s, série %s, emitida em %s." % (
            doc["number"], doc["series"], fiscal_num.date_br(doc["issuedAt"])),
        "Chave de acesso: %s" % doc["key"],
        "",
        "Na conferência encontramos um erro que precisa de correção:" if len(erros) == 1
        else "Na conferência encontramos %d erros que precisam de correção:" % len(erros),
    ]
    for i, e in enumerate(erros, 1):
        no_item = " (item %s)" % e["itemNumber"] if e["itemNumber"] else ""
        linhas += ("", "%d. %s%s" % (i, e["title"], no_item))
        linhas.append("   Está no XML: %s" % e["observed"])
        linhas.append("   Deveria ser: %s" % e["expected"])
        if e["how"]:
            linhas.append("   Como corrigir: %s" % (e["how"][0].upper() + e["how"][1:]))
        if e["legalBasis"]:
            linhas.append("   Base: %s" % e["legalBasis"])
    if any(e["action"] == "cancelar_reemitir" for e in erros):
        linhas += ("", cce_note)
    linhas += ("", "Com a nota corrigida, conseguimos tomar o crédito de IBS/CBS. Aguardamos o retorno.", "",
               "Obrigado.")
    return "\n".join(linhas)
