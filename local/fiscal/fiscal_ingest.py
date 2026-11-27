"""Importação (services/ingest e controllers/upload.ts): recebe XML, ZIP e SPED, grava e audita as notas em segundo plano.

- Com cliente escolhido: só entram notas em que o cliente é emitente ou destinatário.
- Sem cliente (detectar): usa o cliente cadastrado que aparece na nota; se nenhum aparece, cria o cliente com a empresa
  que mais se repete no lote (a empresa dona das notas).
- Uma nota autorizada (com protocolo) não é sobrescrita por conteúdo diferente com a mesma chave (decide()), e nota
  cancelada nunca volta a valer por reimportação. A assinatura do XML não é conferida.
"""
from __future__ import annotations

import base64
import binascii
import re
import threading
from contextlib import contextmanager, nullcontext
from functools import partial

import fiscal_audit
import fiscal_avisos
import fiscal_db
import fiscal_jobs
import fiscal_nfe
import fiscal_num
import fiscal_perm
import fiscal_rules
import fiscal_zip
from fiscal_db import ApiError

MAX_UPLOAD_FILES = 20
MAX_UPLOAD_FILE_BYTES = 50 * 1024 * 1024    # por arquivo enviado
MAX_UPLOAD_TOTAL_BYTES = 50 * 1024 * 1024   # soma dos arquivos de um envio
MAX_XML_BYTES = fiscal_zip.MAX_XML_BYTES    # um XML fiscal de verdade tem poucos KB

# textos do @fastify/multipart do original
MUITOS_ARQUIVOS = "reach files limit"
ARQUIVO_GRANDE = "request file too large"
ENVIO_GRANDE = "O envio passa de %d MB. Envie em partes."
SEM_CLIENTE = "Escolha o cliente antes de importar. Seu perfil não cria clientes."
SEM_ARQUIVO = "Escolha ao menos um arquivo."
FILA_CHEIA = "Há muitas importações na fila. Tente de novo em alguns minutos."
XML_GRANDE = "Arquivo grande demais para um XML fiscal."
FALHOU = "Falha ao processar."

_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")
_ENVIO = threading.Lock()   # conferir o espaço na fila e ocupá-lo é um passo só
_FORA = ("xml", "cStat", "protocol", "protocolAt")   # vem de fora do conteúdo assinado: não é mudança da nota
_PARTES_DO_AVISO = (("recusada", "recusada(s)"), ("substituida", "substituída(s)"), ("cancelada", "cancelada(s)"))
_CAMPOS_DA_PARTE = ("cnpj", "name", "city", "cityCode", "uf", "street", "number", "complement", "district", "cep", "ie")
_CAMPOS_DA_NOTA = ("model", "key", "number", "series", "issuedAt", "natOp", "exitAt", "protocolAt", "modFrete",
                   "additionalInfo", "cStat", "protocol", "xml", *fiscal_num.DOC_MONEY)
_CAMPOS_DO_ITEM = ("n", "code", "description", "ncm", "cfop", "unit", "qty", "unitValue", "total", "icmsTable",
                   "cstIcms", "vIcms", "cstPis", "vPis", "cstCofins", "vCofins", "hasIbsCbs", "cstIbsCbs",
                   "cClassTrib", "pIbs", "vIbs", "pCbs", "vCbs")


# ---------- direção (services/ingest/direction.ts) ----------

def roots_of(cliente: dict) -> set:
    """Raízes de CNPJ do cliente: a do cadastro e a de cada estabelecimento (pode haver mais de uma num cliente)."""
    todos = [cliente["cnpj"], *(e["cnpj"] for e in cliente.get("establishments") or ())]
    return {c[:8] for c in todos if len(c) == 14}


def direction_of(doc: dict, raizes) -> str:
    """Emitida pelo cliente = saída, salvo emissão própria de entrada (tpNF 0); emitente CPF ou de outra empresa =
    entrada. Só CNPJ (14 dígitos) tem raiz."""
    cnpj = doc["emitter"]["cnpj"]
    if len(cnpj) != 14 or cnpj[:8] not in raizes:
        return "entrada"
    return "entrada" if doc["tpNF"] == "0" else "saida"


# ---------- substituição (services/ingest/replacement.ts) ----------

def _conteudo(v):
    if isinstance(v, dict):
        return {k: _conteudo(x) for k, x in v.items() if k not in _FORA}
    if isinstance(v, list):
        return [_conteudo(x) for x in v]
    return v


def same_content(xml_guardado: str, parsed: dict, lidos=None) -> bool:
    """Os dois XMLs dizem a mesma coisa? Compara o que o leitor tira dos dois: espaços e formatação não contam."""
    if xml_guardado == parsed["xml"]:
        return True
    try:
        antigo = (lidos or {}).get(xml_guardado) or fiscal_nfe.parse_fiscal_xml(xml_guardado)
        return antigo["kind"] == "documento" and \
            fiscal_num.json_dumps(_conteudo(antigo)) == fiscal_num.json_dumps(_conteudo(parsed))
    except Exception:
        return False   # guardado ilegível: não dá para afirmar que é a mesma nota


def decide(existente, parsed: dict, lidos=None) -> str:
    """nova: ainda não existe; mesma: grava de novo e reaudita; substitui: o conteúdo mudou numa nota sem protocolo;
    recusa: mudaria uma nota autorizada; mantem: o mesmo conteúdo sem o protocolo não rebaixa a guardada."""
    if existente is None:
        return "nova"
    igual = same_content(existente["xml"], parsed, lidos)
    if not existente["protocol"]:
        return "mesma" if igual else "substitui"
    if not igual:
        return "recusa"
    if not parsed.get("protocol"):
        return "mantem"
    return "mesma" if parsed["protocol"] == existente["protocol"] else "recusa"


# ---------- uma nota (services/ingest/ingest-xml.ts) ----------

def _com_filiais(db, client_id: str) -> dict:
    cliente = fiscal_db.one(db, "SELECT * FROM Client WHERE id = ?", (client_id,))
    if cliente is None:
        raise fiscal_db.not_found()
    cliente["establishments"] = fiscal_db.rows(
        db, "SELECT cnpj FROM Establishment WHERE clientId = ? ORDER BY rowid", (client_id,))
    return cliente


def _colunas(client_id: str, upload_id, parsed: dict, direction: str) -> dict:
    """A linha de Document (dinheiro em centavos)."""
    dados = {k: parsed[k] for k in _CAMPOS_DA_NOTA}
    for prefixo, parte in (("emitter", parsed["emitter"]), ("recipient", parsed["recipient"])):
        for campo in _CAMPOS_DA_PARTE:
            dados[prefixo + campo[0].upper() + campo[1:]] = parte[campo]
    nfse = parsed.get("nfse")
    dados.update(clientId=client_id, uploadId=upload_id, direction=direction, emitterCrt=parsed["emitter"]["crt"],
                 nfse=fiscal_num.json_dumps(nfse) if nfse else None, cancelled=parsed["cStat"] in ("101", "151"))
    return fiscal_num.to_db(dados, fiscal_num.DOC_MONEY)


def _item(doc_id: str, item: dict) -> dict:
    if not isinstance(item["n"], int):   # fração ou ilegível: o SQLite aceitaria a fração calado
        raise ValueError("Número de item inválido no XML: %s" % item["n"])
    return {"documentId": doc_id, **fiscal_num.to_db({k: item[k] for k in _CAMPOS_DO_ITEM}, fiscal_num.ITEM_MONEY)}


def _mudanca(tipo: str, nota: dict) -> dict:
    return {"type": tipo, "key": nota["key"], "number": nota["number"]}


def ingest_xml(db, client_id: str, xml: str, upload_id=None, shared=None) -> dict:
    """Lê um XML, grava (ou atualiza) o documento e audita. shared: o que quem processa um lote já tem ("rules",
    "client" com establishments, "parsed", "lidos": XMLs guardados já lidos). Devolve {"outcome", "status"?, "change"?}."""
    shared = shared or {}
    cliente = shared.get("client") or _com_filiais(db, client_id)
    ctx = {"cnpjRoot": cliente["cnpj"][:8], "cityCode": cliente["cityCode"], "city": cliente["city"]}
    parsed = shared.get("parsed") or fiscal_nfe.parse_fiscal_xml(xml)
    rules, lidos = shared.get("rules"), shared.get("lidos")
    da_chave = ("SELECT id, key, number, xml, protocol, cancelled, direction FROM Document"
                " WHERE clientId = ? AND key = ?")

    if parsed["kind"] == "cancelamento":
        with fiscal_db.tx(db):
            nota = fiscal_db.one(db, da_chave, (client_id, parsed["key"]))
            if nota is None:
                return {"outcome": "ignorado"}
            fiscal_db.update(db, "Document", nota["id"], {"cancelled": True})
        status = fiscal_audit.audit_stored_document(db, nota["id"], rules, ctx, lidos)
        saida = {"outcome": "cancelamento", "status": status}
        if not nota["cancelled"]:
            saida["change"] = _mudanca("cancelada", nota)
        return saida

    dados = _colunas(client_id, upload_id, parsed, direction_of(parsed, roots_of(cliente)))
    with fiscal_db.tx(db):   # ler, decidir e gravar juntos: a nota entra inteira ou nada entra
        atual = fiscal_db.one(db, da_chave, (client_id, parsed["key"]))
        decisao = decide(atual, parsed, lidos)
        if decisao == "recusa":
            return {"outcome": "recusado", "change": _mudanca("recusada", atual)}
        if decisao == "mantem":
            return {"outcome": "mantido"}
        dados["cancelled"] = bool(dados["cancelled"] or (atual and atual["cancelled"]))
        if atual:
            doc_id = atual["id"]
            fiscal_db.update(db, "Document", doc_id, dados)
            db.execute("DELETE FROM DocumentItem WHERE documentId = ?", (doc_id,))
        else:
            doc_id = fiscal_db.insert(db, "Document", dados)
        for item in parsed["items"]:
            fiscal_db.insert(db, "DocumentItem", _item(doc_id, item))
    tipo = None
    if atual and decisao == "substitui":
        tipo = "substituida"
    elif atual and dados["cancelled"] and not atual["cancelled"]:
        tipo = "cancelada"
    if rules is None:
        rules = fiscal_rules.active_rules(db)
    guardada = {"id": doc_id, "direction": dados["direction"], "cancelled": dados["cancelled"]}
    saida = {"outcome": "atualizado" if atual else "novo",
             "status": fiscal_audit.audit_parsed_document(db, guardada, parsed, rules, ctx)}
    if tipo:
        saida["change"] = _mudanca(tipo, parsed)
    return saida


# ---------- de quem é a nota (services/ingest/client-resolver.ts) ----------

def _regime(crt) -> str:
    """Regime a partir do CRT do emitente: 1 e 2 = Simples; o resto fica a definir."""
    return "SIMPLES_NACIONAL" if crt in ("1", "2") else "A_DEFINIR"


def _filial(cnpj: str, city: str) -> dict:
    matriz = cnpj[8:12] == "0001"
    rotulo = "Matriz" if matriz else ("Filial %s" % (city or cnpj[8:12])).strip()
    return {"cnpj": cnpj, "label": rotulo, "isMatriz": matriz}


class _Clientes:
    """Raiz do CNPJ -> cliente (matriz e filiais dividem a raiz). Cria clientes e estabelecimentos com os dados da
    própria nota quando preciso."""

    def __init__(self, db):
        self.por_raiz = {}
        self.criados = []   # nomes
        filiais = {}
        for e in fiscal_db.rows(db, "SELECT clientId, cnpj FROM Establishment ORDER BY rowid"):
            filiais.setdefault(e["clientId"], []).append(e["cnpj"])
        for c in fiscal_db.rows(db, "SELECT id, name, cnpj FROM Client ORDER BY rowid"):
            dele = filiais.get(c["id"], [])
            entrada = {"id": c["id"], "name": c["name"], "filiais": {c["cnpj"], *dele}}
            for cnpj in (c["cnpj"], *dele):
                self.por_raiz[cnpj[:8]] = entrada

    def achar(self, cnpj: str):
        return self.por_raiz.get(cnpj[:8]) if len(cnpj) == 14 else None

    def garantir_filial(self, db, parte: dict) -> None:
        """O CNPJ exato (matriz ou filial) passa a constar nos estabelecimentos do cliente."""
        cnpj = parte["cnpj"]
        c = self.achar(cnpj)
        if c is None or cnpj in c["filiais"]:
            return
        fiscal_db.insert(db, "Establishment", {"clientId": c["id"], **_filial(cnpj, parte["city"])})
        c["filiais"].add(cnpj)

    def criar(self, db, parte: dict, crt) -> str:
        cnpj, nome = parte["cnpj"], parte["name"] or parte["cnpj"]
        with fiscal_db.tx(db):
            novo = fiscal_db.insert(db, "Client", {
                "name": nome, "cnpj": cnpj, "regime": _regime(crt), "city": parte["city"] or None,
                "cityCode": parte["cityCode"] or None, "uf": parte["uf"] or None})
            fiscal_db.insert(db, "Establishment", {"clientId": novo, **_filial(cnpj, parte["city"])})
        self.por_raiz[cnpj[:8]] = {"id": novo, "name": nome, "filiais": {cnpj}}
        self.criados.append(nome)
        return novo


# ---------- um envio (services/ingest/process-upload.ts e changes.ts) ----------

def failure_reason(exc: BaseException) -> str:
    """Última linha do erro, curta; com o código na frente quando o erro traz um."""
    linhas = [t.strip() for t in str(exc).split("\n") if t.strip()]
    linha = (linhas[-1] if linhas else "erro desconhecido")[:140]
    codigo = getattr(exc, "code", None)
    return "%s: %s" % (codigo, linha) if isinstance(codigo, str) and codigo else linha


def _avisar(db, autor: str, arquivo: str, mudancas: list) -> None:
    """Um aviso por envio (não um por nota), com os números das primeiras notas de cada tipo."""
    if not mudancas:
        return
    resumo = []
    for tipo, texto in _PARTES_DO_AVISO:
        numeros = [m["number"] for m in mudancas if m["type"] == tipo]
        if numeros:
            resumo.append("%d %s (nº %s%s)" % (len(numeros), texto, ", ".join(numeros[:5]),
                                               "…" if len(numeros) > 5 else ""))
    recusada = any(m["type"] == "recusada" for m in mudancas)
    fiscal_avisos.create_notification(
        db, "NOTAS_ALTERADAS", "Nota recusada na importação" if recusada else "Notas alteradas por importação",
        "%s enviou %s: %s." % (autor or "Importação", arquivo, "; ".join(resumo)),
        severity="WARN" if recusada else "INFO")


def _tentar_ler(xml: str) -> tuple:
    try:
        return fiscal_nfe.parse_fiscal_xml(xml), None
    except Exception as exc:
        return None, exc


def _frequencia(files: list) -> dict:
    """Em quantas notas do lote cada raiz de CNPJ aparece."""
    freq = {}
    for f in files:
        p = _tentar_ler(f["xml"])[0]
        if p and p["kind"] == "documento":
            for raiz in {p["emitter"]["cnpj"][:8], p["recipient"]["cnpj"][:8]} - {""}:
                freq[raiz] = freq.get(raiz, 0) + 1
    return freq


def _dono(db, p: dict, fixo, clientes: _Clientes, freq: dict):
    """(id do cliente da nota ou None, a nota é de outra empresa que não a escolhida)."""
    if p["kind"] == "cancelamento":
        if fixo:
            return fixo["id"], False
        nota = fiscal_db.one(db, "SELECT clientId FROM Document WHERE key = ? ORDER BY rowid LIMIT 1", (p["key"],))
        return (nota["clientId"] if nota else None), False
    partes = (p["emitter"], p["recipient"])
    if fixo:
        for x in partes:
            c = clientes.achar(x["cnpj"])
            if x["cnpj"][:8] == fixo["cnpj"][:8] or (c and c["id"] == fixo["id"]):
                clientes.garantir_filial(db, x)
                return fixo["id"], False
        return None, True
    for x in partes:
        if clientes.achar(x["cnpj"]):
            clientes.garantir_filial(db, x)
            return clientes.achar(x["cnpj"])["id"], False
    emitente, destino = partes
    do_emitente = freq.get(emitente["cnpj"][:8], 0)
    do_destino = freq.get(destino["cnpj"][:8], 0) if len(destino["cnpj"]) == 14 else -1
    if do_emitente == do_destino or len(emitente["cnpj"]) != 14:
        return None, False   # não dá para saber qual é a empresa
    if do_emitente > do_destino:
        return clientes.criar(db, emitente, emitente["crt"]), False
    return clientes.criar(db, destino, None), False


def _a_ler(db, parsed: dict) -> list:
    """Os XMLs já gravados com a chave da nota que o passo dela vai precisar ler: no cancelamento, o da nota a
    reauditar; na nota, o de conteúdo diferente, para comparar."""
    return [r["xml"] for r in fiscal_db.rows(db, "SELECT xml FROM Document WHERE key = ?", (parsed["key"],))
            if parsed["kind"] == "cancelamento" or r["xml"] != parsed["xml"]]


@contextmanager
def _passo(aberta, parsed: dict, lidos: dict):
    """A conexão do passo de uma nota, com os XMLs guardados de que ele precisa já em `lidos`. Ler é lento: se falta
    algum, fecha a conexão (solta o store.LOCK), lê e abre de novo, conferindo outra vez o banco e o envio."""
    while True:
        with aberta() as db:
            faltam = [x for x in _a_ler(db, parsed) if x not in lidos]
            if not faltam:
                yield db
                return
        lidos.update((x, _tentar_ler(x)[0]) for x in faltam)   # ilegível fica None


def process_upload(db, upload_id: str, files: list) -> None:
    """Processa os XMLs de um envio ([{"name", "xml"}]) na conexão dada."""
    _processar(partial(nullcontext, db), upload_id, files)


def _processar(aberta, upload_id: str, files: list) -> None:
    """aberta() dá a conexão de cada passo: na fila é uma conexão curta por nota (fiscal_jobs.session)."""
    total = len(files)
    with aberta() as db:
        rules = fiscal_rules.active_rules(db)   # uma vez por lote, não por nota
        fiscal_db.update(db, "Upload", upload_id, {"total": total})
        envio = fiscal_db.one(db, "SELECT * FROM Upload WHERE id = ?", (upload_id,))
        if envio is None:
            raise fiscal_db.not_found()
        clientes = _Clientes(db)
        fixo = fiscal_db.one(db, "SELECT * FROM Client WHERE id = ?", (envio["clientId"],))
    autor = fiscal_perm.user_name(envio["userId"]) if envio["userId"] else ""
    # O lote não fica lido na memória (cada nota ocupa várias vezes o texto dela): só a detecção de cliente conta os
    # CNPJs antes, e cada arquivo é lido de novo na hora de gravar. Com cliente escolhido, uma leitura por arquivo.
    freq = {} if fixo else _frequencia(files)

    feitos = certas = erradas = falhas = puladas = mantidas = 0
    motivos = []       # "arquivo — motivo", só os 3 primeiros vão para a mensagem
    mudancas = []      # notas já guardadas que este envio mudou (ou tentou mudar)
    de_outros = []
    usados = {}        # cliente -> notas
    cache = {}

    def falhou(nome, exc):
        nonlocal falhas
        falhas += 1
        motivo = failure_reason(exc)
        fiscal_db.LOG.warning("fiscal: arquivo não importado %s", fiscal_num.json_dumps(
            {"uploadId": upload_id, "file": nome, "reason": motivo}))
        if len(motivos) < 3:
            motivos.append("%s — %s" % (nome, motivo))

    for f in files:
        parsed, erro = _tentar_ler(f["xml"])
        try:
            if parsed is None:
                falhou(f["name"], erro)
                continue
            lidos = {}
            with _passo(aberta, parsed, lidos) as db:
                client_id, alheia = _dono(db, parsed, fixo, clientes, freq)
                if client_id is None:
                    puladas += 1
                    if alheia and len(de_outros) < 3:
                        de_outros.append(f["name"])
                    continue
                if client_id not in cache:
                    cache[client_id] = _com_filiais(db, client_id)
                r = ingest_xml(db, client_id, f["xml"], upload_id,
                               {"rules": rules, "client": cache[client_id], "parsed": parsed, "lidos": lidos})
                usados[client_id] = usados.get(client_id, 0) + 1
                if r["outcome"] == "mantido":
                    mantidas += 1
                if "change" in r:
                    mudancas.append({**r["change"], "file": f["name"]})
                    fiscal_db.insert(db, "DocumentEvent", {
                        "clientId": client_id, **r["change"], "userId": envio["userId"], "userName": autor,
                        "uploadId": upload_id})
                if r.get("status") == "erro":
                    erradas += 1
                elif r.get("status"):
                    certas += 1
        except Exception as exc:
            falhou(f["name"], exc)
        finally:
            feitos += 1
            if feitos % 5 == 0 or feitos == total:
                with aberta() as db:
                    fiscal_db.update(db, "Upload", upload_id, {
                        "processed": feitos, "okCount": certas, "errorCount": erradas, "skipped": puladas})
                fiscal_jobs.bump()

    mensagens = []
    if falhas:
        mensagens.append("%d arquivo(s) não importado(s)%s"
                         % (falhas, " (%s)" % "; ".join(motivos) if motivos else ""))
    recusadas = [m for m in mudancas if m["type"] == "recusada"]
    if recusadas:
        mensagens.append("%d nota(s) recusada(s): já há nota autorizada com a mesma chave e conteúdo diferente (ex.: %s)."
                         " Para trocar, apague a nota guardada e importe de novo"
                         % (len(recusadas), ", ".join(m["file"] for m in recusadas[:3])))
    if mantidas:
        mensagens.append("%d nota(s) mantida(s): a guardada tem o protocolo da SEFAZ e o arquivo não" % mantidas)
    if puladas and fixo:
        mensagens.append("%d nota(s) não são de %s%s"
                         % (puladas, fixo["name"], " (ex.: %s)" % ", ".join(de_outros) if de_outros else ""))
    elif puladas:
        mensagens.append("%d nota(s) sem cliente identificado: cadastre o cliente ou escolha-o antes de importar"
                         % puladas)
    principal = fixo["id"] if fixo else max(usados, key=usados.get, default=None)   # empate: o primeiro que apareceu
    with aberta() as db, fiscal_db.tx(db):
        fiscal_db.update(db, "Upload", upload_id, {
            "status": "CONCLUIDO", "processed": feitos, "okCount": certas, "errorCount": erradas, "skipped": puladas,
            "clientId": principal, "createdClients": fiscal_num.json_dumps(clientes.criados),
            "message": ". ".join(mensagens) or None})
        _avisar(db, autor, envio["fileName"], mudancas)


# ---------- envio de arquivos (controllers/upload.ts) ----------

def _importar(gen, upload_id: str, kind: str, nome: str, dados: bytes) -> None:
    """A tarefa de um arquivo na fila."""
    aberta = partial(fiscal_jobs.session, gen, "Upload", upload_id, "PROCESSANDO")
    try:
        if kind == "SPED":
            import fiscal_sped
            lido = fiscal_sped.read_sped(dados)   # fora da trava
            fiscal_sped.import_sped(aberta, upload_id, nome, lido)
            return
        if kind == "XML" and len(dados) > MAX_XML_BYTES:
            raise ValueError(XML_GRANDE)
        xmls = fiscal_zip.xmls_from_zip(dados) if kind == "ZIP" else \
            [{"name": nome, "xml": dados.decode("utf-8", "replace")}]
        _processar(aberta, upload_id, xmls)
    except fiscal_jobs.Stale:
        pass   # banco restaurado ou envio apagado: não há onde gravar
    except Exception as exc:
        fiscal_db.LOG.warning("fiscal: falha ao processar o envio %s", upload_id, exc_info=True)
        try:
            with aberta() as db:
                fiscal_db.update(db, "Upload", upload_id,
                                 {"status": "ERRO", "message": (str(exc) or FALHOU)[:300]})
        except fiscal_jobs.Stale:
            pass
    finally:
        fiscal_jobs.bump(force=True)


def _nome_seguro(nome: str) -> str:
    """Nome só para exibir: sem caminho, sem caracteres de controle, tamanho limitado."""
    nome = _CONTROLE.sub("", re.split(r"[\\/]", nome)[-1])[:200]
    return nome.encode("utf-8", "replace").decode("utf-8") or "arquivo"   # meio par substituto não entra no banco


def _arquivos(lista) -> tuple:
    """([(nome, bytes)], total) de [{"name", "b64"}], com os limites conferidos antes de decodificar."""
    if not isinstance(lista, list):
        raise fiscal_db.invalid()
    if len(lista) > MAX_UPLOAD_FILES:
        raise ApiError(413, MUITOS_ARQUIVOS)
    arquivos, total = [], 0
    for f in lista:
        if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not isinstance(f.get("b64"), str):
            raise fiscal_db.invalid()
        b64 = f["b64"]
        if len(b64) // 4 * 3 - b64[-2:].count("=") > MAX_UPLOAD_FILE_BYTES:
            raise ApiError(413, ARQUIVO_GRANDE)
        try:
            dados = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raise fiscal_db.invalid() from None
        total += len(dados)
        if total > MAX_UPLOAD_TOTAL_BYTES:
            raise ApiError(413, ENVIO_GRANDE % (MAX_UPLOAD_TOTAL_BYTES // (1024 * 1024)))
        arquivos.append((_nome_seguro(f["name"]), dados))
    return arquivos, total


def _linha_dto(u: dict) -> dict:
    """UploadRowDTO: a linha como foi criada."""
    return {"id": u["id"], "officeId": fiscal_perm.OFFICE_ID,
            **{k: u[k] for k in ("userId", "clientId", "fileName", "skipped", "createdClients", "kind", "status",
                                 "total", "processed", "okCount", "errorCount", "message")},
            "createdAt": fiscal_num.iso(u["createdAt"])}


def create_uploads(req) -> list:
    b = {} if req.b is None else req.b
    if not isinstance(b, dict):
        raise fiscal_db.invalid()
    arquivos, total = _arquivos(b.get("files", []))
    escolhido = b.get("clientId")
    if escolhido is not None and not isinstance(escolhido, str):
        raise fiscal_db.invalid()
    # sem clientId (ou "auto"): o cliente é detectado pelo CNPJ das notas e criado se faltar
    cliente = None
    if escolhido and escolhido != "auto":
        cliente = fiscal_perm.own_client(req.db, escolhido[:100])
    if cliente is None and "clientes.gerenciar" not in req.me["permissions"]:
        raise ApiError(403, SEM_CLIENTE)
    if not arquivos:
        raise ApiError(400, SEM_ARQUIVO)
    criados = []
    with _ENVIO:
        if fiscal_jobs.queued_bytes() + total > fiscal_jobs.MAX_QUEUED_BYTES:
            raise ApiError(503, FILA_CHEIA)
        gen = fiscal_jobs.generation()
        for nome, dados in arquivos:
            minusculo = nome.lower()
            kind = "ZIP" if minusculo.endswith(".zip") else "SPED" if minusculo.endswith(".txt") else "XML"
            upload_id = fiscal_db.insert(req.db, "Upload", {
                "userId": req.me["id"], "clientId": cliente["id"] if cliente else None, "fileName": nome,
                "kind": kind})
            criados.append(_linha_dto(fiscal_db.one(req.db, "SELECT * FROM Upload WHERE id = ?", (upload_id,))))
            fiscal_jobs.enqueue(partial(_importar, gen, upload_id, kind, nome, dados), len(dados))
    return criados


_ENVIOS = ("SELECT u.*, c.name AS clientName FROM Upload u LEFT JOIN Client c ON c.id = u.clientId")


def _dto(u: dict) -> dict:
    return {**{k: u[k] for k in ("id", "fileName", "kind", "status", "total", "processed", "okCount", "errorCount",
                                 "skipped", "message", "clientName")},
            "createdAt": fiscal_num.iso(u["createdAt"]),
            "createdClients": fiscal_db.safe_json(u["createdClients"], [])}


def list_uploads(req) -> list:
    """Os 30 envios mais recentes do escritório."""
    return [_dto(u) for u in fiscal_db.rows(req.db, _ENVIOS + " ORDER BY u.createdAt DESC, u.id DESC LIMIT 30")]


def get_upload(req) -> dict:
    u = fiscal_db.one(req.db, _ENVIOS + " WHERE u.id = ?", (req.params["id"],))
    if u is None:
        raise fiscal_db.not_found()
    return _dto(u)
