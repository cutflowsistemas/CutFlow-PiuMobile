"""Leitura de NF-e, NFC-e, CT-e e eventos de cancelamento (xml/nfe-parser.ts).

parse_fiscal_xml é a porta de entrada de todo XML fiscal; devolve ParsedDocument ou ParsedCancelEvent (CONTRATO.md,
seção 7). Dinheiro em reais (float, NaN quando ilegível), datas em ms. Os erros são ValueError com o texto do original.
"""
import math

from fiscal_num import NAN, to_number
from fiscal_nfse import nfse_cancel_key, parse_nfse
from fiscal_xml import coalesce, first_truthy, get, js_text, keys, opt_date, parse_xml, prop, req_date, truthy


def _num(v) -> float:
    return to_number(js_text(v)) if truthy(v) else 0.0


def _str(v) -> str:
    return "" if v is None else js_text(v)


def _opt(v):
    return js_text(v) if truthy(v) else None


def _endereco(ender, ie) -> dict:
    return {"street": _str(get(ender, "xLgr")), "number": _str(get(ender, "nro")),
            "complement": _str(get(ender, "xCpl")), "district": _str(get(ender, "xBairro")),
            "cep": _str(get(ender, "CEP")), "ie": _str(ie)}


def _parte(quem, documento, ender) -> dict:
    return {"cnpj": _str(documento), "name": _str(get(quem, "xNome")), "city": _str(get(ender, "xMun")),
            "cityCode": _str(get(ender, "cMun")), "uf": _str(get(ender, "UF"))}


def _emitente(emit, documento) -> dict:
    ender = get(emit, "enderEmit")
    return {**_parte(emit, documento, ender), "crt": _opt(get(emit, "CRT")), **_endereco(ender, get(emit, "IE"))}


def _ibs_cbs(ibs) -> dict:
    """Grupo IBSCBS (por item na NF-e, por documento no CT-e)."""
    g = get(ibs, "gIBSCBS")
    uf, mun, cbs = get(g, "gIBSUF"), get(g, "gIBSMun"), get(g, "gCBS")
    total = _num(get(g, "vIBS"))
    if not total or math.isnan(total):
        total = _num(get(uf, "vIBSUF")) + _num(get(mun, "vIBSMun"))
    return {"hasIbsCbs": truthy(ibs), "cstIbsCbs": _opt(get(ibs, "CST")), "cClassTrib": _opt(get(ibs, "cClassTrib")),
            "pIbs": _num(get(uf, "pIBSUF")) + _num(get(mun, "pIBSMun")), "vIbs": total,
            "pCbs": _num(get(cbs, "pCBS")), "vCbs": _num(get(cbs, "vCBS"))}


def _primeiro_filho(grupo):
    """O primeiro filho de um grupo de imposto (ICMS00, ICMSSN102...)."""
    if not isinstance(grupo, (dict, list)):
        return None
    for k in keys(grupo):
        if not str(k).startswith("@"):
            return grupo[k] if k != "" else None   # nome vazio é falso no JavaScript
    return None


def _icms(icms) -> dict:
    csosn = get(icms, "CSOSN")
    tem = truthy(icms)
    return {"icmsTable": ("CSOSN" if csosn is not None else "CST") if tem else None,
            "cstIcms": _opt(coalesce(csosn, get(icms, "CST"))) if tem else None,
            "vIcms": _num(get(icms, "vICMS"))}


def _numero_do_item(v):
    """Number(nItem): inteiro quando dá; senão o número como veio (NaN ou fração), para o banco recusar."""
    n = 0.0 if v is None else to_number(js_text(v))
    return int(n) if n.is_integer() else n


def _item(det) -> dict:
    p = coalesce(get(det, "prod"), {})
    imposto = get(det, "imposto")
    pis = _primeiro_filho(get(imposto, "PIS"))
    cofins = _primeiro_filho(get(imposto, "COFINS"))
    return {
        "n": _numero_do_item(get(det, "@nItem")),
        "code": _str(get(p, "cProd")),
        "description": _str(get(p, "xProd")),
        "ncm": _str(get(p, "NCM")),
        "cfop": _str(get(p, "CFOP")),
        "unit": _str(get(p, "uCom")),
        "qty": _num(get(p, "qCom")),
        "unitValue": _num(get(p, "vUnCom")),
        "total": _num(get(p, "vProd")),
        **_icms(_primeiro_filho(get(imposto, "ICMS"))),
        "cstPis": _opt(get(pis, "CST")),
        "vPis": _num(get(pis, "vPIS")),
        "cstCofins": _opt(get(cofins, "CST")),
        "vCofins": _num(get(cofins, "vCOFINS")),
        **_ibs_cbs(get(imposto, "IBSCBS")),
    }


def parse_fiscal_xml(xml: str) -> dict:
    doc = parse_xml(xml)

    # NFS-e nacional e seu evento de cancelamento
    if truthy(doc.get("NFSe")):
        return parse_nfse(doc, xml)
    chave = nfse_cancel_key(doc)
    if chave:
        return {"kind": "cancelamento", "key": chave}

    # evento de cancelamento (procEventoNFe / evento com tpEvento 110111)
    evento = coalesce(get(doc.get("procEventoNFe"), "evento"), doc.get("evento"))
    if truthy(evento):
        inf = get(evento, "infEvento")
        tipo = _str(get(inf, "tpEvento"))
        if tipo == "110111":
            return {"kind": "cancelamento", "key": _str(get(inf, "chNFe"))}
        raise ValueError("Evento %s não suportado" % tipo)

    if truthy(doc.get("cteProc")) or truthy(doc.get("CTe")):
        return _parse_cte(doc, xml)

    nfe = coalesce(get(doc.get("nfeProc"), "NFe"), doc.get("NFe"))
    if not truthy(nfe):
        raise ValueError("Arquivo não é NF-e, NFC-e, CT-e ou NFS-e nacional")
    inf = get(nfe, "infNFe")
    prot = get(get(doc.get("nfeProc"), "protNFe"), "infProt")
    ide = prop(inf, "ide")
    emit = get(inf, "emit")
    dest = coalesce(get(inf, "dest"), {})
    total = get(inf, "total")
    tot = get(total, "ICMSTot")
    ibs_tot = get(total, "IBSCBSTot")

    key = _str(get(inf, "@Id")).removeprefix("NFe") or _str(get(prot, "chNFe"))
    items = [_item(d) for d in coalesce(get(inf, "det"), [])]
    end_dest = get(dest, "enderDest")

    return {
        "kind": "documento",
        "model": _str(prop(ide, "mod")),
        "key": key,
        "number": _str(get(ide, "nNF")),
        "series": _str(get(ide, "serie")),
        "tpNF": "0" if _str(get(ide, "tpNF")) == "0" else "1",
        "issuedAt": req_date(_str(first_truthy(get(ide, "dhEmi"), get(ide, "dEmi"))), "Data de emissão (dhEmi)"),
        "exitAt": opt_date(first_truthy(get(ide, "dhSaiEnt"), get(ide, "dSaiEnt"))),
        "natOp": _str(get(ide, "natOp")),
        "emitter": _emitente(emit, first_truthy(prop(emit, "CNPJ"), get(emit, "CPF"))),
        "recipient": {**_parte(dest, first_truthy(get(dest, "CNPJ"), get(dest, "CPF")), end_dest),
                      **_endereco(end_dest, get(dest, "IE"))},
        "total": _num(get(tot, "vNF")),
        "vProd": _num(get(tot, "vProd")),
        "vFrete": _num(get(tot, "vFrete")),
        "vSeg": _num(get(tot, "vSeg")),
        "vDesc": _num(get(tot, "vDesc")),
        "vOutro": _num(get(tot, "vOutro")),
        "vIpi": _num(get(tot, "vIPI")),
        "modFrete": _opt(get(get(inf, "transp"), "modFrete")),
        "additionalInfo": _str(get(get(inf, "infAdic"), "infCpl")),
        "protocolAt": opt_date(get(prot, "dhRecbto")),
        "vBc": _num(get(tot, "vBC")),
        "vIcms": _num(get(tot, "vICMS")),
        "vPis": _num(get(tot, "vPIS")),
        "vCofins": _num(get(tot, "vCOFINS")),
        "vIbs": _num(get(get(ibs_tot, "gIBS"), "vIBS")),
        "vCbs": _num(get(get(ibs_tot, "gCBS"), "vCBS")),
        "cStat": _opt(get(prot, "cStat")),
        "protocol": _opt(get(prot, "nProt")),
        "items": items,
        "xml": xml,
    }


def _parse_cte(doc: dict, xml: str) -> dict:
    cte = coalesce(get(doc.get("cteProc"), "CTe"), doc.get("CTe"))
    inf = prop(cte, "infCte")
    prot = get(get(doc.get("cteProc"), "protCTe"), "infProt")
    ide = prop(inf, "ide")
    emit = get(inf, "emit")
    dest = coalesce(get(inf, "dest"), get(inf, "rem"), {})
    total = _num(get(get(inf, "vPrest"), "vTPrest"))
    imposto = get(inf, "imp")
    grupo = _primeiro_filho(get(imposto, "ICMS"))
    icms = _icms(grupo)
    # o CT-e tem um único serviço (vTPrest): o grupo IBSCBS vale para o documento e fica no único item
    ibs = _ibs_cbs(get(imposto, "IBSCBS"))
    key = _str(get(inf, "@Id")).removeprefix("CTe") or _str(get(prot, "chCTe"))
    number = _str(prop(ide, "nCT"))
    end_dest = coalesce(get(dest, "enderDest"), get(dest, "enderReme"))
    return {
        "kind": "documento",
        "model": "57",
        "key": key,
        "number": number,
        "series": _str(get(ide, "serie")),
        "tpNF": "1",
        "issuedAt": req_date(_str(get(ide, "dhEmi")), "Data de emissão (dhEmi)"),
        "exitAt": None,
        "natOp": _str(get(ide, "natOp")),
        "emitter": _emitente(emit, prop(emit, "CNPJ")),
        "recipient": {**_parte(dest, first_truthy(get(dest, "CNPJ"), get(dest, "CPF")), end_dest),
                      **_endereco(end_dest, get(dest, "IE"))},
        "total": total,
        "vProd": total,
        "vFrete": 0.0, "vSeg": 0.0, "vDesc": 0.0, "vOutro": 0.0, "vIpi": 0.0,
        "modFrete": None,
        "additionalInfo": _str(get(get(inf, "compl"), "xObs")),
        "protocolAt": opt_date(get(prot, "dhRecbto")),
        "vBc": _num(get(grupo, "vBC")),
        "vIcms": icms["vIcms"],
        "vPis": 0.0,
        "vCofins": 0.0,
        "vIbs": ibs["vIbs"],
        "vCbs": ibs["vCbs"],
        "cStat": _opt(get(prot, "cStat")),
        "protocol": _opt(get(prot, "nProt")),
        "items": [{
            "n": 1, "code": "FRETE", "description": "Prestação de serviço de transporte", "ncm": "",
            "cfop": _str(get(ide, "CFOP")), "unit": "UN", "qty": 1.0, "unitValue": total, "total": total,
            **icms, "cstPis": None, "vPis": 0.0, "cstCofins": None, "vCofins": 0.0, **ibs,
        }],
        "xml": xml,
    }


def access_key_dv(key43: str):
    """Dígito verificador da chave de acesso (módulo 11, pesos 2..9 da direita para a esquerda); NaN se ilegível."""
    soma, peso = 0.0, 2
    for c in reversed(key43):
        soma += to_number(c) * peso
        peso = 2 if peso == 9 else peso + 1
    if math.isnan(soma):
        return NAN
    resto = int(soma) % 11
    return 0 if resto < 2 else 11 - resto
