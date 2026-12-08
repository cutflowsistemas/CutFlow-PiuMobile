"""Inventário: aparelhos e máquinas da fábrica. Grava data/inventario.json e data/inventario-anexos/.

GET  /api/local/inventario              -> vista {rev, locais, itens, categorias, proximo, pode_apagar}
GET  /api/local/inventario/anexo/<aid>  -> {nome, tipo, dados (base64)}
POST salvar {item}  (novo)  ou  {rev, item com id}
POST mover {rev, id, local, pos, resp, motivo} | manutencao {rev, id, em, motivo}
POST local/salvar {local: {nome}}  ou  {rev, local: {id, nome}}
POST anexo/enviar {id, classe: "foto"|"doc", nome, dados}
POST (computador principal ou administrador) baixa {rev, id, motivo} | reativar {rev, id} | excluir {rev, id}
     | anexo/apagar {rev, id, aid} | local/apagar {rev, id}
As respostas dos POST são a vista, com "id" do item mexido quando houver.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from urllib.parse import unquote

import inventario_anexos as anexos
import inventario_calc as calc
import store
from inventario_calc import ApiError

INFO = {"nome": "Inventário", "descricao": "Aparelhos e máquinas da fábrica", "icone": "i-inventario"}
STATIC = ("inventario.js", "inventario.css", "inventario_qr.js")
PAGE = ("inventario.css", "inventario_qr.js", "inventario.js")
REV_FILE = "inventario.json"

MAX_ITENS = 3000
MAX_LOCAIS = 100
MAX_HIST = 200
RUIM = "Dados do inventário ilegíveis."


def _arquivo():
    return store.data_dir() / REV_FILE


def _carregar() -> dict:
    try:
        doc = store._read_safe(_arquivo())
    except ValueError:
        raise ApiError(503, RUIM) from None
    if doc is None:   # nunca houve gravação: os locais de partida, com ids fixos
        return {"rev": 0, "itens": [],
                "locais": [{"id": "loc%d" % n, "nome": nome, "_rv": 0} for n, nome in enumerate(calc.LOCAIS_PADRAO)]}
    if not (isinstance(doc, dict) and type(doc.get("rev")) is int
            and all(isinstance(doc.get(k), list) and all(isinstance(i, dict) for i in doc[k])
                    for k in ("itens", "locais"))):
        raise ApiError(503, RUIM)   # nunca gravar por cima do que não entendeu
    return doc


def _pode_apagar(ctx: dict) -> bool:
    return ctx.get("papel") == "maquina" or ctx.get("admin") is True


def _exigir(ctx: dict) -> None:
    if not _pode_apagar(ctx):
        raise ApiError(403, "Só o computador principal ou um administrador pode fazer isso.")


def _vista(doc: dict, ctx: dict) -> dict:
    return {**doc, "categorias": list(calc.CATEGORIAS), "proximo": calc.proximo_codigo(doc["itens"]),
            "pode_apagar": _pode_apagar(ctx)}


def _achar(lista: list, ident, rev, o_que: str) -> dict:
    """O registro que a tela quer mudar; 409 se ele mudou depois da revisão que ela viu."""
    reg = next((i for i in lista if isinstance(ident, str) and i.get("id") == ident), None)
    if reg is None:
        raise ApiError(404, "%s não encontrado." % o_que)
    if type(rev) is not int or reg.get("_rv", 0) > rev:
        raise ApiError(409, "Alterado em outro aparelho. A tela foi atualizada; confira e repita.")
    return reg


def _item(doc: dict, body: dict) -> dict:
    return _achar(doc["itens"], body.get("id"), body.get("rev"), "Item")


def _ativo(item: dict) -> None:
    if item.get("sit") == "baixado":
        raise ApiError(400, "O item está baixado. Reative antes.")


def _anotar(item: dict, ctx: dict, texto: str, detalhe: str = "") -> None:
    por = ctx.get("nome") or ctx.get("usuario") or "Computador principal"
    hist = item.setdefault("hist", [])
    hist.append({"t": int(time.time()), "texto": texto, "detalhe": detalhe, "por": por})
    if len(hist) > MAX_HIST:   # o cadastro (primeiro) fica; sai o mais antigo depois dele
        del hist[1:len(hist) - MAX_HIST + 1]


def _nome_local(doc: dict, ident) -> str:
    return next((x.get("nome") for x in doc["locais"] if x.get("id") == ident), "local removido")


def _anotar_mudanca(doc: dict, item: dict, ctx: dict, antes: dict, motivo: str = "") -> None:
    if antes["local"] != item["local"]:
        _anotar(item, ctx, "Movido de %s para %s" % (_nome_local(doc, antes["local"]),
                                                      _nome_local(doc, item["local"])), motivo)
    elif antes["pos"] != item["pos"]:
        _anotar(item, ctx, "Mudou de posição em %s" % _nome_local(doc, item["local"]), motivo)


def _motivo(body: dict, obrigatorio: bool = False) -> str:
    return calc.texto(body.get("motivo"), "Motivo", 120, obrigatorio)


def _salvar(doc, body, ctx, nova, depois):
    row = body.get("item")
    if not isinstance(row, dict):
        raise ApiError(400, "Item inválido.")
    novo = row.get("id") is None
    item = None if novo else _achar(doc["itens"], row.get("id"), body.get("rev"), "Item")
    if item is not None and item.get("sit") == "baixado":
        row = {**row, "sit": "uso"}   # só para validar: a baixa continua valendo
    campos = calc.campos(row, {x.get("id") for x in doc["locais"]})
    cod = calc.codigo(row.get("cod")) if row.get("cod") or not novo else calc.proximo_codigo(doc["itens"])
    if any(i.get("cod") == cod and i is not item for i in doc["itens"]):
        raise ApiError(409, "Já existe um item com o código %s." % cod)
    if novo:
        if len(doc["itens"]) >= MAX_ITENS:
            raise ApiError(400, "Limite de itens atingido.")
        item = {"id": "it" + secrets.token_hex(8), "cod": cod, **campos, "fotos": [], "docs": [], "_rv": nova}
        _anotar(item, ctx, "Cadastrado")
        doc["itens"].append(item)
    else:
        antes = dict(item)
        if antes.get("sit") == "baixado":
            campos["sit"] = "baixado"
        item.update(campos, cod=cod, _rv=nova)
        _anotar_mudanca(doc, item, ctx, antes)
        if antes.get("sit") != item["sit"]:
            _anotar(item, ctx, "Situação: %s" % calc.SITUACOES[item["sit"]])
    return item["id"]


def _mover(doc, body, ctx, nova, depois):
    item = _item(doc, body)
    _ativo(item)
    antes = dict(item)
    item.update(local=calc.local(body.get("local"), {x.get("id") for x in doc["locais"]}),
                pos=calc.texto(body.get("pos"), "Posição", 60), resp=calc.texto(body.get("resp"), "Responsável", 60),
                _rv=nova)
    if (antes["local"], antes["pos"]) == (item["local"], item["pos"]):
        raise ApiError(400, "O item já está nesse lugar.")
    _anotar_mudanca(doc, item, ctx, antes, _motivo(body))
    return item["id"]


def _manutencao(doc, body, ctx, nova, depois):
    item = _item(doc, body)
    _ativo(item)
    em = body.get("em")
    if not isinstance(em, bool) or em == (item.get("sit") == "manut"):
        raise ApiError(400, "O item já está nessa situação.")
    item.update(sit="manut" if em else "uso", _rv=nova)
    _anotar(item, ctx, "Enviado para manutenção" if em else "Voltou da manutenção", _motivo(body))
    return item["id"]


def _baixa(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    _ativo(item)
    item.update(sit="baixado", _rv=nova)
    _anotar(item, ctx, "Baixado", _motivo(body, True))
    return item["id"]


def _reativar(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    if item.get("sit") != "baixado":
        raise ApiError(400, "O item não está baixado.")
    item.update(sit="parado", _rv=nova)
    _anotar(item, ctx, "Reativado")
    return item["id"]


def _excluir(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    doc["itens"].remove(item)
    # os arquivos só somem depois de o cadastro estar gravado: falha antes deixa os dois
    depois.extend((a.get("id"), a.get("tipo")) for k in ("fotos", "docs") for a in item.get(k, []))


def _local_salvar(doc, body, ctx, nova, depois):
    row = body.get("local")
    if not isinstance(row, dict):
        raise ApiError(400, "Local inválido.")
    nome = calc.texto(row.get("nome"), "Nome do local", 40, True)
    reg = None if row.get("id") is None else _achar(doc["locais"], row.get("id"), body.get("rev"), "Local")
    if any(x.get("nome", "").casefold() == nome.casefold() and x is not reg for x in doc["locais"]):
        raise ApiError(409, "Já existe um local com esse nome.")
    if reg is not None:
        reg.update(nome=nome, _rv=nova)
        return
    if len(doc["locais"]) >= MAX_LOCAIS:
        raise ApiError(400, "Limite de locais atingido.")
    doc["locais"].append({"id": "loc" + secrets.token_hex(8), "nome": nome, "_rv": nova})


def _local_apagar(doc, body, ctx, nova, depois):
    _exigir(ctx)
    reg = _achar(doc["locais"], body.get("id"), body.get("rev"), "Local")
    if any(i.get("local") == reg["id"] for i in doc["itens"]):
        raise ApiError(400, "Há item neste local. Mova-o antes de apagar.")
    doc["locais"].remove(reg)


def _anexo_enviar(doc, body, ctx, nova, depois):
    classe = body.get("classe")
    if classe not in ("foto", "doc"):
        raise ApiError(400, "Tipo de anexo inválido.")
    item = next((i for i in doc["itens"] if i.get("id") == body.get("id")), None)
    if item is None:
        raise ApiError(404, "Item não encontrado.")
    lista = item.setdefault("fotos" if classe == "foto" else "docs", [])
    if len(lista) >= anexos.POR_ITEM:
        raise ApiError(400, "No máximo %d por item." % anexos.POR_ITEM)
    nome = calc.texto(body.get("nome"), "Nome do arquivo", 120, True)
    dados, tipo = anexos.decodificar(body.get("dados"), classe)
    lista.append({"id": anexos.salvar(dados, tipo), "nome": nome, "tipo": tipo, "bytes": len(dados)})
    item["_rv"] = nova
    return item["id"]


def _anexo_apagar(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    for k in ("fotos", "docs"):
        for a in item.get(k, []):
            if a.get("id") == body.get("aid"):
                item[k].remove(a)
                item["_rv"] = nova
                depois.append((a.get("id"), a.get("tipo")))
                return item["id"]
    raise ApiError(404, "Arquivo não encontrado.")


ESCRITAS = {"salvar": _salvar, "mover": _mover, "manutencao": _manutencao, "baixa": _baixa, "reativar": _reativar,
            "excluir": _excluir, "local/salvar": _local_salvar, "local/apagar": _local_apagar,
            "anexo/enviar": _anexo_enviar, "anexo/apagar": _anexo_apagar}


def _ler_anexo(doc: dict, aid: str) -> dict:
    for item in doc["itens"]:
        for a in [*item.get("fotos", []), *item.get("docs", [])]:
            if a.get("id") == aid:
                dados = anexos.ler(aid, a.get("tipo"))
                return {"id": aid, "nome": a.get("nome"), "tipo": a.get("tipo"),
                        "dados": base64.b64encode(dados).decode("ascii")}
    raise ApiError(404, "Arquivo não encontrado.")


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    with store.LOCK:   # a mesma trava da restauração de backup: nada é lido ou gravado no meio dela
        if method == "GET" and rest == "":
            return _vista(_carregar(), ctx)
        if method == "GET" and rest.startswith("anexo/"):
            return _ler_anexo(_carregar(), unquote(rest[len("anexo/"):]))
        escrita = ESCRITAS.get(rest) if method == "POST" else None
        if escrita is None:
            raise ApiError(404, "Caminho do inventário desconhecido.")
        doc = _carregar()
        depois: list = []
        ident = escrita(doc, body, ctx, doc["rev"] + 1, depois)
        doc["rev"] += 1
        try:
            store.atomic_write(_arquivo(), json.dumps(doc, ensure_ascii=False))
        except BaseException:
            if escrita is _anexo_enviar:   # o arquivo já foi para o disco: sem o cadastro ele ficaria solto
                item = next(i for i in doc["itens"] if i.get("id") == ident)
                novo = item["fotos" if body.get("classe") == "foto" else "docs"][-1]
                anexos.apagar(novo["id"], novo["tipo"])
            raise
        for aid, tipo in depois:
            try:
                anexos.apagar(aid, tipo)
            except (OSError, ApiError):
                pass   # arquivo preso ou registro estranho: o cadastro já saiu, sobra só o arquivo
        out = _vista(doc, ctx)
        if ident is not None:
            out["id"] = ident
        return out
