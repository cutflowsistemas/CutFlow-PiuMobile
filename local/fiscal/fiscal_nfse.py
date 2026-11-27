"""Leitura da NFS-e do padrão nacional, leiaute 1.00 (xml/nfse-parser.ts):
<NFSe><infNFSe> ... dados gerados pela Sefin ... <DPS><infDPS> ... declaração do prestador.
As tags são procuradas por nome dentro de cada grupo, para tolerar pequenas variações de leiaute.
Quem entrega o XML já lido é fiscal_nfe.parse_fiscal_xml.
"""
import math

from fiscal_num import to_number
from fiscal_xml import coalesce, first_truthy, get, keys, opt_date, req_date, truthy


def _achar(o, nome):
    """A primeira ocorrência de uma tag em qualquer nível."""
    if isinstance(o, dict):
        if nome in o:
            return o[nome]
        filhos = (o[k] for k in keys(o) if not k.startswith("@"))
    elif isinstance(o, list):
        filhos = o
    else:
        return None
    for filho in filhos:
        if isinstance(filho, (dict, list)):
            achado = _achar(filho, nome)
            if achado is not None:
                return achado
    return None


def _num(v) -> float:
    return to_number(v) if isinstance(v, str) else 0.0


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _opt(v):
    return _str(v) or None


def _ou(a, b):
    """a || b para números: zero e NaN passam para b."""
    return a if a and not math.isnan(a) else b


def _campos(v) -> dict:
    return v if isinstance(v, dict) else {}


def _parte(p, cidade_reserva="") -> dict:
    end = coalesce(get(p, "end"), get(p, "enderNac"), {})
    nac = coalesce(get(end, "endNac"), end)
    return {
        "cnpj": _str(first_truthy(get(p, "CNPJ"), get(p, "CPF"), get(p, "NIF"))),
        "name": _str(get(p, "xNome")),
        "city": _str(_achar(end, "xMun")) or cidade_reserva,
        "cityCode": _str(coalesce(get(nac, "cMun"), _achar(end, "cMun"))),
        "uf": _str(_achar(end, "UF")),
        "street": _str(_achar(end, "xLgr")),
        "number": _str(_achar(end, "nro")),
        "complement": _str(_achar(end, "xCpl")),
        "district": _str(_achar(end, "xBairro")),
        "cep": _str(coalesce(get(nac, "CEP"), _achar(end, "CEP"))),
        "ie": "",
        "im": _str(get(p, "IM")),
    }


def parse_nfse(doc: dict, xml: str) -> dict:
    inf = coalesce(get(doc.get("NFSe"), "infNFSe"), {})
    dps = coalesce(_achar(inf, "infDPS"), {})
    serv = get(dps, "serv")
    v_dps = get(dps, "valores")
    v_nfse = get(inf, "valores")
    trib_mun = _achar(v_dps, "tribMun")
    trib_fed = _achar(v_dps, "tribFed")
    reg_trib = _achar(get(dps, "prest"), "regTrib")

    # prestador: dados completos no grupo emit da NFS-e; documento do prest na DPS
    emit = _parte({**_campos(get(dps, "prest")), **_campos(get(inf, "emit"))}, _str(get(inf, "xLocEmi")))
    toma = _parte(get(dps, "toma"))

    service_value = _num(_achar(v_dps, "vServ"))
    incondicional = _num(_achar(v_dps, "vDescIncond"))
    discounts = incondicional + _num(_achar(v_dps, "vDescCond"))
    iss_base = _ou(_num(get(v_nfse, "vBC")), service_value - incondicional)
    iss_rate = _ou(_num(get(v_nfse, "pAliqAplic")), _num(get(trib_mun, "pAliq")))
    iss_value = _num(get(v_nfse, "vISSQN"))
    retido = _str(_achar(trib_fed, "tpRetPisCofins")) == "1"
    ret_pis = _ou(_num(_achar(trib_fed, "vPis")), 0.0) if retido else 0.0
    ret_cofins = _ou(_num(_achar(trib_fed, "vCofins")), 0.0) if retido else 0.0
    ret_irrf = _num(get(trib_fed, "vRetIRRF"))
    ret_csll = _num(get(trib_fed, "vRetCSLL"))
    ret_cp = _num(get(trib_fed, "vRetCP"))
    iss_retido = iss_value if _str(get(trib_mun, "tpRetISSQN")) == "2" else 0.0
    retentions = _ou(_num(get(v_nfse, "vTotalRet")),
                     ret_pis + ret_cofins + ret_irrf + ret_csll + ret_cp + iss_retido)
    ibs = coalesce(_achar(inf, "IBSCBS"), _achar(dps, "IBSCBS"))
    simples = _str(get(reg_trib, "opSimpNac"))

    data = {
        "serviceCode": _str(_achar(serv, "cTribNac")),
        "serviceMunicipalCode": _str(_achar(serv, "cTribMun")),
        "nbs": _str(_achar(serv, "cNBS")),
        "description": _str(_achar(serv, "xDescServ")),
        "competence": _opt(get(dps, "dCompet")),
        "issTributacao": _str(get(trib_mun, "tribISSQN")),
        "issRetention": _str(get(trib_mun, "tpRetISSQN")),
        "issBase": iss_base,
        "issRate": iss_rate,
        "issValue": iss_value,
        "serviceValue": service_value,
        "discounts": discounts,
        "retentionsTotal": retentions,
        "netValue": _ou(_num(get(v_nfse, "vLiq")), service_value - discounts - retentions),
        "incidenceCityCode": _str(get(inf, "cLocIncid")),
        "incidenceCity": _str(get(inf, "xLocIncid")),
        "serviceCityCode": _str(_achar(serv, "cLocPrestacao")),
        "simplesOption": simples,
        "providerIm": emit["im"],
        "retPis": ret_pis, "retCofins": ret_cofins, "retIrrf": ret_irrf, "retCsll": ret_csll, "retCp": ret_cp,
        "hasIbsCbs": truthy(ibs),
    }

    nat_op = _str(get(inf, "xTribNac"))
    v_ibs = _ou(_num(_achar(ibs, "vIBSTot")), _num(_achar(ibs, "vIBS")))
    v_cbs = _num(_achar(ibs, "vCBS"))
    return {
        "kind": "documento",
        "model": "NFSE",
        "key": _str(get(inf, "@Id")).removeprefix("NFS"),
        "number": _str(get(inf, "nNFSe")),
        "series": _str(get(dps, "serie")),
        "tpNF": "1",
        "issuedAt": req_date(_str(get(dps, "dhEmi")) or _str(get(inf, "dhProc")), "Data de emissão (dhEmi)"),
        "exitAt": None,
        "natOp": nat_op or "Prestação de serviço",
        "emitter": {**emit, "crt": "1" if simples in ("2", "3") else "3" if simples == "1" else None},
        "recipient": toma,
        "total": service_value,
        "vProd": service_value,
        "vFrete": 0.0, "vSeg": 0.0, "vDesc": discounts, "vOutro": 0.0, "vIpi": 0.0,
        "modFrete": None,
        "additionalInfo": _str(_achar(dps, "xInfComp")),
        "protocolAt": opt_date(get(inf, "dhProc")),
        "vBc": iss_base,
        "vIcms": 0.0,
        "vPis": ret_pis,
        "vCofins": ret_cofins,
        "vIbs": v_ibs,
        "vCbs": v_cbs,
        "cStat": _opt(get(inf, "cStat")),
        "protocol": _opt(get(inf, "nDFSe")),
        "items": [{
            "n": 1, "code": data["serviceCode"], "description": data["description"] or nat_op, "ncm": "", "cfop": "",
            "unit": "UN", "qty": 1.0, "unitValue": service_value, "total": service_value, "icmsTable": None,
            "cstIcms": None, "vIcms": 0.0, "cstPis": None, "vPis": 0.0, "cstCofins": None, "vCofins": 0.0,
            "hasIbsCbs": truthy(ibs), "cstIbsCbs": _opt(_achar(ibs, "CST")),
            "cClassTrib": _opt(_achar(ibs, "cClassTrib")), "pIbs": 0.0, "vIbs": v_ibs, "pCbs": 0.0, "vCbs": v_cbs,
        }],
        "nfse": data,
        "xml": xml,
    }


def nfse_cancel_key(doc: dict):
    """Evento de cancelamento da NFS-e nacional (e101101 ou e105102): a chave, ou None."""
    pedido = _achar(coalesce(doc.get("evento"), get(doc.get("procEventoNFSe"), "evento")), "infPedReg")
    if not truthy(pedido):
        return None
    if _achar(pedido, "e101101") is None and _achar(pedido, "e105102") is None:
        return None
    return _str(get(pedido, "chNFSe")) or None
