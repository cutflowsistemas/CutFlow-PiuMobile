"""Inventário: aparelhos e máquinas da fábrica, itens de TI e computadores. Grava data/inventario.json e data/inventario-anexos/.

GET  /api/local/inventario              -> vista {rev, locais, itens, categorias, proximo, rede, pode_apagar, ...}
GET  /api/local/inventario/anexo/<aid>  -> {nome, tipo, dados (base64)}
POST salvar {item}  (novo)  ou  {rev, item com id}
     computador novo: {rev, item, pecas: {slot: id}}; peça nova já instalada: {rev, item, instalar: {id, slot}}
POST peca {rev, id do computador, slot, nova?, destino?, venda?, motivo?}  (instala, retira ou substitui)
POST venda {rev, id, venda: {valor, comprador, data, vendida}}
POST separar {rev, id, qtd, sit, motivo?}  (unidades de um lote viram outro cadastro)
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
import os
import re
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
_NUCLEO: dict = {}   # o que o servidor oferece (só o "rede" é usado: endereço que a etiqueta leva no QR)


def iniciar(nucleo: dict):
    """O servidor chama ao subir (e ao recarregar o módulo). Nada trabalha sozinho aqui: só guarda o núcleo."""
    _NUCLEO.clear()
    _NUCLEO.update(nucleo or {})


def _dominio() -> str:
    """O primeiro domínio próprio de NEST_HOSTS (local/hospedado.txt), já com https://; vazio se não houver."""
    for h in re.split(r"[\s,;]+", (os.environ.get("NEST_HOSTS") or "").lower()):
        if re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", h):
            return "https://" + h
    return ""


def _rede() -> dict:
    """Dados para a etiqueta montar o link: {on, porta, enderecos, dominio}. Sem o núcleo (ou se falhar), a rede vem vazia."""
    try:
        r = _NUCLEO["rede"]()
        rede = {"on": bool(r["on"]), "porta": int(r["porta"]), "enderecos": [str(e) for e in r["enderecos"]]}
    except Exception:
        rede = {"on": False, "porta": 0, "enderecos": []}
    return {**rede, "dominio": _dominio()}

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
            "categorias_pc": list(calc.CATEGORIAS_PC),
            "tipos_ti": {t: {"campos": list(c), "rede": rede} for t, (c, rede) in calc.TIPOS_TI.items()},
            "rotulos": {k: rotulo for k, (rotulo, _) in calc.ATRIBUTOS.items()},
            "slots": [{"id": k, "nome": nome, "tipo": tipo} for k, (nome, tipo) in calc.SLOTS.items()],
            "proximos": {a: calc.proximo_codigo(doc["itens"], a) for a in calc.PREFIXOS},
            "rede": _rede(), "pode_apagar": _pode_apagar(ctx)}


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
    if item.get("sit") == "vendido":
        raise ApiError(400, "O item já foi vendido.")


def _area(item: dict) -> str:
    return item.get("area", "geral")


def _pecas_de(doc: dict, comp: dict) -> list:
    return [i for i in doc["itens"] if i.get("pc") == comp.get("id")]


def _solta(item: dict) -> None:
    if item.get("pc"):
        raise ApiError(400, "Peça instalada: retire do computador antes.")


def _sem_pecas(doc: dict, item: dict) -> None:
    if _pecas_de(doc, item):
        raise ApiError(400, "O computador tem peças instaladas. Retire-as antes, dando um destino a cada uma.")


def _levar_pecas(doc: dict, comp: dict, nova: int) -> None:
    """As peças instaladas ficam onde o computador está e com quem o usa."""
    for peca in _pecas_de(doc, comp):
        if (peca.get("local"), peca.get("resp")) != (comp["local"], comp["resp"]):
            peca.update(local=comp["local"], resp=comp["resp"], pos="", _rv=nova)


def _computador(doc: dict, ident, rev) -> dict:
    comp = _achar(doc["itens"], ident, rev, "Computador")
    if _area(comp) != "pc":
        raise ApiError(400, "Escolha um computador.")
    _ativo(comp)
    return comp


def _slot(v) -> str:
    if not isinstance(v, str) or v not in calc.SLOTS:
        raise ApiError(400, "Posição de peça inválida.")
    return v


def _instalada(doc: dict, comp: dict, slot: str):
    return next((i for i in _pecas_de(doc, comp) if i.get("slot") == slot), None)


def _criar(doc: dict, ctx: dict, area: str, cod: str, dados: dict, nova: int) -> dict:
    if len(doc["itens"]) >= MAX_ITENS:
        raise ApiError(400, "Limite de itens atingido.")
    item = {"id": "it" + secrets.token_hex(8), "cod": cod, "area": area, **dados, "fotos": [], "docs": [],
            "_rv": nova}
    _anotar(item, ctx, "Cadastrado")
    doc["itens"].append(item)
    return item


def _dividir(doc: dict, ctx: dict, lote: dict, quantas: int, nova: int) -> dict:
    """Tira unidades do lote para um cadastro com código e histórico próprios; o resto dos centavos fica no lote."""
    area = _area(lote)
    valor = lote.get("valor", 0) * quantas // lote["qtd"]
    copia = {k: v for k, v in lote.items() if k not in ("id", "cod", "area", "fotos", "docs", "hist", "venda", "_rv")}
    parte = _criar(doc, ctx, area, calc.proximo_codigo(doc["itens"], area),
                   {**copia, "qtd": quantas, "valor": valor}, nova)
    lote.update(qtd=lote["qtd"] - quantas, valor=lote["valor"] - valor, _rv=nova)
    return parte


def _separar(doc, body, ctx, nova, depois):
    lote = _item(doc, body)
    _ativo(lote)
    _solta(lote)
    total = lote.get("qtd", 1)
    quantas = body.get("qtd")
    if total < 2:
        raise ApiError(400, "Só há uma unidade neste cadastro.")
    if type(quantas) is not int or not 1 <= quantas < total:
        raise ApiError(400, "Separe de 1 a %d unidade(s)." % (total - 1))
    sit = body.get("sit")
    if sit not in calc.SITUACOES_LIVRES:
        raise ApiError(400, "Escolha o status das unidades separadas.")
    motivo = _motivo(body)
    parte = _dividir(doc, ctx, lote, quantas, nova)
    parte["sit"] = sit
    _anotar(parte, ctx, "Separado de %s: %s" % (lote["cod"], calc.SITUACOES[sit]), motivo)
    _anotar(lote, ctx, "Separada(s) %d unidade(s): %s, %s" % (quantas, parte["cod"], calc.SITUACOES[sit]), motivo)
    return parte["id"]


def _instalar(doc: dict, ctx: dict, comp: dict, slot: str, peca: dict, nova: int) -> None:
    rotulo, tipo = calc.SLOTS[slot]
    if _area(peca) != "ti" or peca.get("cat") != tipo:
        raise ApiError(400, "%s: escolha uma peça do tipo %s cadastrada no TI." % (rotulo, tipo))
    if peca.get("pc") or peca.get("sit") not in calc.ESTOQUE:
        raise ApiError(400, "A peça %s não está no estoque." % peca.get("cod"))
    if peca.get("qtd", 1) > 1:   # do lote sai uma unidade, que passa a ter código e histórico próprios
        lote, peca = peca, _dividir(doc, ctx, peca, 1, nova)
        _anotar(lote, ctx, "Saiu uma unidade do lote: %s" % peca["cod"])
    peca.update(pc=comp["id"], slot=slot, sit="uso", local=comp["local"], resp=comp["resp"], pos="", _rv=nova)
    comp["_rv"] = nova
    _anotar(peca, ctx, "Instalada no %s" % comp["cod"])
    _anotar(comp, ctx, "%s instalada: %s %s" % (rotulo, peca["cod"], peca["nome"]))


def _retirar(doc: dict, ctx: dict, comp: dict, peca: dict, body: dict, nova: int) -> None:
    destino = body.get("destino")
    if not isinstance(destino, str) or destino not in calc.DESTINOS:
        raise ApiError(400, "Diga o destino da peça que sai.")
    rotulo = calc.SLOTS[peca["slot"]][0]
    onde = calc.DESTINOS[destino]
    sit = {"estoque": "usado", "aguarda": "aguarda", "lixo": "lixo", "venda": "venda"}[destino]
    peca.pop("venda", None)
    if destino == "venda":
        peca["venda"], vendida = calc.venda(body.get("venda"))
        sit = "vendido" if vendida else "venda"
        onde = "%s por %s" % (calc.SITUACOES[sit], _reais(peca["venda"]["valor"]))
    almox = next((x["id"] for x in doc["locais"] if x.get("nome") == "Almoxarifado"), comp["local"])
    peca.update(pc="", slot="", sit=sit, local=almox, resp="", pos="", _rv=nova)
    comp["_rv"] = nova
    motivo = _motivo(body)
    _anotar(peca, ctx, "Retirada do %s: %s" % (comp["cod"], onde), motivo)
    _anotar(comp, ctx, "%s retirada: %s, %s" % (rotulo, peca["cod"], onde), motivo)


def _reais(valor: int) -> str:
    inteiro = format(valor // 100, ",").replace(",", ".")
    return "R$ %s,%02d" % (inteiro, valor % 100)


def _peca(doc, body, ctx, nova, depois):
    comp = _computador(doc, body.get("id"), body.get("rev"))
    slot = _slot(body.get("slot"))
    velha = _instalada(doc, comp, slot)
    nova_peca = None
    if body.get("nova") is not None:
        nova_peca = _achar(doc["itens"], body.get("nova"), body.get("rev"), "Peça")
    if velha is None and nova_peca is None:
        raise ApiError(400, "Escolha a peça.")
    if nova_peca is not None and nova_peca is velha:
        raise ApiError(400, "A peça já está nessa posição.")
    if velha is not None:
        _achar(doc["itens"], velha["id"], body.get("rev"), "Peça")
        _retirar(doc, ctx, comp, velha, body, nova)
    if nova_peca is not None:
        _instalar(doc, ctx, comp, slot, nova_peca, nova)
    return comp["id"]


def _venda(doc, body, ctx, nova, depois):
    item = _item(doc, body)
    _solta(item)
    if item.get("sit") == "baixado":
        raise ApiError(400, "O item está baixado. Reative antes.")
    if item.get("sit") == "vendido":
        _exigir(ctx)   # mexer em venda já feita é como reativar
    dados, vendida = calc.venda(body.get("venda"))
    if vendida:
        _sem_pecas(doc, item)
    item.update(venda=dados, sit="vendido" if vendida else "venda", _rv=nova)
    _anotar(item, ctx, "%s por %s" % (calc.SITUACOES[item["sit"]], _reais(dados["valor"])), dados["comprador"])
    return item["id"]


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
    area = row.get("area", "geral") if novo else _area(item)   # a área não muda depois do cadastro
    if not isinstance(area, str) or area not in calc.PREFIXOS:
        raise ApiError(400, "Área inválida.")
    antes = {} if novo else dict(item)
    fixa = None   # situação que o cadastro não troca
    if antes.get("pc"):   # peça instalada: lugar, usuário e situação são os do computador
        row = {**row, **{k: antes.get(k) for k in ("local", "pos", "resp")}, "sit": "uso", "qtd": 1}
    elif antes.get("sit") == "baixado" or (antes.get("sit") in ("venda", "vendido")
                                           and row.get("sit", antes["sit"]) == antes["sit"]):
        fixa, row = antes["sit"], {**row, "sit": "uso"}   # "uso" só para validar
    elif antes.get("sit") == "vendido":
        _exigir(ctx)
    campos = calc.campos(row, {x.get("id") for x in doc["locais"]}, area)
    if antes.get("pc") and campos["cat"] != antes["cat"]:
        raise ApiError(400, "Peça instalada: retire do computador para mudar o tipo.")
    cod = (calc.codigo(row.get("cod")) if row.get("cod") or not novo
           else calc.proximo_codigo(doc["itens"], area))
    if any(i.get("cod") == cod and i is not item for i in doc["itens"]):
        raise ApiError(409, "Já existe um item com o código %s." % cod)
    if novo:
        item = _criar(doc, ctx, area, cod, campos, nova)
        _ligar(doc, body, ctx, item, nova)
    else:
        if fixa:
            campos["sit"] = fixa
        item.update(campos, cod=cod, _rv=nova)
        if item["sit"] not in ("venda", "vendido", "baixado"):
            item.pop("venda", None)
        _anotar_mudanca(doc, item, ctx, antes)
        if antes.get("sit") != item["sit"]:
            _anotar(item, ctx, "Status: %s" % calc.SITUACOES[item["sit"]])
        _levar_pecas(doc, item, nova)
    return item["id"]


def _ligar(doc: dict, body: dict, ctx: dict, item: dict, nova: int) -> None:
    """Cadastro novo já com peças (computador) ou já instalado num computador (peça)."""
    pecas = body.get("pecas")
    if pecas:
        if _area(item) != "pc" or not isinstance(pecas, dict):
            raise ApiError(400, "Peças inválidas.")
        # todas conferidas antes: instalar uma muda a revisão do lote de onde saiu
        achadas = [(_slot(s), _achar(doc["itens"], i, body.get("rev"), "Peça")) for s, i in pecas.items()]
        for slot, peca in achadas:
            _instalar(doc, ctx, item, slot, peca, nova)
    alvo = body.get("instalar")
    if alvo is not None:
        if not isinstance(alvo, dict):
            raise ApiError(400, "Computador inválido.")
        comp = _computador(doc, alvo.get("id"), body.get("rev"))
        slot = _slot(alvo.get("slot"))
        if _instalada(doc, comp, slot) is not None:
            raise ApiError(400, "Essa posição já tem uma peça.")
        item["sit"] = "novo"   # veio para ser instalada: a situação escolhida no cadastro não vale
        _instalar(doc, ctx, comp, slot, item, nova)


def _mover(doc, body, ctx, nova, depois):
    item = _item(doc, body)
    _ativo(item)
    _solta(item)
    antes = dict(item)
    item.update(local=calc.local(body.get("local"), {x.get("id") for x in doc["locais"]}),
                pos=calc.texto(body.get("pos"), "Posição", 60), resp=calc.texto(body.get("resp"), "Responsável", 60),
                _rv=nova)
    if (antes["local"], antes["pos"]) == (item["local"], item["pos"]):
        raise ApiError(400, "O item já está nesse lugar.")
    _anotar_mudanca(doc, item, ctx, antes, _motivo(body))
    _levar_pecas(doc, item, nova)
    return item["id"]


def _manutencao(doc, body, ctx, nova, depois):
    item = _item(doc, body)
    _ativo(item)
    _solta(item)
    em = body.get("em")
    if not isinstance(em, bool) or em == (item.get("sit") == "manut"):
        raise ApiError(400, "O item já está nessa situação.")
    item.pop("venda", None)
    item.update(sit="manut" if em else "uso", _rv=nova)
    _anotar(item, ctx, "Enviado para manutenção" if em else "Voltou da manutenção", _motivo(body))
    return item["id"]


def _baixa(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    _ativo(item)
    _solta(item)
    _sem_pecas(doc, item)
    item.update(sit="baixado", _rv=nova)
    _anotar(item, ctx, "Baixado", _motivo(body, True))
    return item["id"]


def _reativar(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    if item.get("sit") != "baixado":
        raise ApiError(400, "O item não está baixado.")
    item.pop("venda", None)
    item.update(sit="parado", _rv=nova)
    _anotar(item, ctx, "Reativado")
    return item["id"]


def _excluir(doc, body, ctx, nova, depois):
    _exigir(ctx)
    item = _item(doc, body)
    _solta(item)
    _sem_pecas(doc, item)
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
            "anexo/enviar": _anexo_enviar, "anexo/apagar": _anexo_apagar, "peca": _peca, "venda": _venda,
            "separar": _separar}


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
