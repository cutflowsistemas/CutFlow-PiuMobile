"""Persistência em JSON no servidor.

Arquivos (pasta `data/`, ou a variável NEST_DATA):
  store.json          projetos, modelos (cores), presets, configurações
  history.jsonl       histórico (uma linha por registro; um store.json antigo é copiado para cá)
  exports.jsonl       exportações, o mesmo formato
  project_<id>.json   peças, arquivos de origem e contadores de sequência de um projeto
Toda gravação é atômica (temporário + os.replace) e guarda a versão anterior em .bak.
Se o arquivo principal estiver corrompido, o .bak é usado e o arquivo ruim é preservado ao lado.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = threading.RLock()
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
HISTORY_MAX = 5000
EXPORTS_MAX = 2000
DETAIL_MAX = 20000  # caracteres do detalhe serializado de um registro
EDITABLE = ("projects", "products", "plans", "models", "presets", "settings", "library")
DEFAULT_SETTINGS = {"naming": "{projeto}_{material}_{espessura}MM_{seq}"}


class Conflict(Exception):
    """A revisão enviada não é a gravada: outra janela alterou os dados."""


class BadId(ValueError):
    pass


def data_dir() -> Path:
    path = Path(os.environ.get("NEST_DATA") or ROOT / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def empty() -> dict:
    return {
        "version": 1, "rev": 0, "projects": [], "products": [], "plans": [], "models": [], "presets": [], "library": [],
        "settings": dict(DEFAULT_SETTINGS),
    }


def _log_path(bucket: str) -> Path:
    if bucket not in ("history", "exports"):
        raise ValueError("Registro inválido.")
    return data_dir() / ("%s.jsonl" % bucket)


def _log_lines(path: Path) -> list:
    if not path.exists():
        return []
    return [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _append_many(bucket: str, entries: list, cap: int, skip_if_suffix: bool = False) -> None:
    """Acrescenta registros e corta no teto. skip_if_suffix evita duplicar numa migração repetida."""
    path = _log_path(bucket)
    existing = _log_lines(path)
    want = [json.dumps(item, ensure_ascii=False) for item in entries]
    if skip_if_suffix and want and len(existing) >= len(want) and existing[-len(want):] == want:
        return
    if not want:
        return
    if not skip_if_suffix and len(existing) + len(want) <= cap + cap // 10:
        # acrescenta no fim; o corte no teto só reescreve quando passa 10% dele (antes: o arquivo todo a cada registro)
        with open(path, "ab") as fh:
            fh.write(("\n".join(want) + "\n").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        return
    kept = (existing + want)[-cap:]
    _write_file(path, ("\n".join(kept) + ("\n" if kept else "")).encode("utf-8"))


def _migrate_logs(raw: dict) -> bool:
    """Copia history/exports do store.json para JSONL e tira as listas. Repetir não duplica."""
    changed = False
    for bucket, cap in (("history", HISTORY_MAX), ("exports", EXPORTS_MAX)):
        rows = raw.get(bucket)
        if not isinstance(rows, list):
            continue
        if rows:
            _append_many(bucket, rows, cap, skip_if_suffix=True)
        raw.pop(bucket)
        changed = True
    return changed


def check_id(value) -> str:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise BadId("Identificador inválido.")
    return value


def _replace(src: Path, dst: Path, temporario: bool = False) -> None:
    """temporario=True: src é um .tmp, apagado se a troca falhar. Arquivo de dados nunca é apagado aqui."""
    # No Windows, antivírus/indexador segurando o arquivo dá PermissionError passageiro.
    for wait in (0.05, 0.1, 0.2, 0.2, None):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if wait is None:
                if temporario:
                    _remove(src)  # não deixa .tmp órfão
                raise
            time.sleep(wait)


def _remove(path: Path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _tmp_file(path: Path, data: bytes) -> Path:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return tmp


def _write_file(path: Path, data: bytes) -> None:
    _replace(_tmp_file(path, data), path, temporario=True)


def atomic_write(path: Path, text: str) -> None:
    """Temporário com fsync; o atual vira .bak e o temporário vira o atual. Dois renomes, sem copiar o antigo.
    Entre os dois o principal não existe: _read_safe então lê o .bak sem gravar nada."""
    tmp = _tmp_file(path, text.encode("utf-8"))
    if path.exists():
        try:
            _replace(path, path.with_name(path.name + ".bak"))
        except OSError:
            _remove(tmp)
            raise
    _replace(tmp, path, temporario=True)


def _read_safe(path: Path):
    """None só quando não há arquivo nenhum. Corrompido sem .bak válido levanta erro (nunca vazio em silêncio)."""
    bak = path.with_name(path.name + ".bak")
    if not path.exists() and not bak.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:
            text = bak.read_text(encoding="utf-8")
            doc = json.loads(text)
        except (OSError, ValueError):
            # o arquivo ruim fica no lugar: renomear faria a próxima leitura achar "vazio"
            raise ValueError("Arquivo de dados corrompido e sem cópia válida: %s" % path.name)
        if not path.exists():
            # entre os dois renomes do atomic_write (ou queda ali): vale o .bak, e gravar aqui pisaria no .tmp
            # do escritor; a próxima gravação recria o principal
            return doc
        try:
            path.rename(path.with_name("%s.corrompido-%d" % (path.name, int(time.time()))))
        except FileNotFoundError:
            return doc   # um escritor trocou o arquivo agora mesmo
        # promove a cópia a principal: sem isso a 2ª leitura veria rev 0 e o .bak seria sobrescrito
        _write_file(path, text.encode("utf-8"))
        return doc


def load() -> dict:
    with LOCK:
        raw = _read_safe(data_dir() / "store.json") or {}
        if isinstance(raw, dict) and _migrate_logs(raw):
            _write(raw)  # .bak fica com as listas, para voltar atrás se o JSONL falhar
        if not isinstance(raw, dict):
            raw = {}
        base = empty()
        base.update({k: v for k, v in raw.items() if k in base})
        base["settings"] = {**DEFAULT_SETTINGS, **(base.get("settings") or {})}
        return base


def _write(doc: dict) -> None:
    atomic_write(data_dir() / "store.json", json.dumps(doc, ensure_ascii=False))


def _check_editable(patch: dict) -> None:
    """Validação comum de save() e save_ops(). Limpa o esboço das chapas no próprio patch."""
    if not isinstance(patch, dict):
        raise ValueError("Alteração inválida: esperado um objeto.")
    for key in EDITABLE:
        # tipo errado aqui quebraria a página no próximo carregamento
        want = dict if key == "settings" else list
        if key in patch and not isinstance(patch[key], want):
            raise ValueError("Campo '%s' inválido: esperado %s." % (key, "objeto" if want is dict else "lista"))
    if "library" in patch:
        for it in patch["library"]:
            if not isinstance(it, dict):
                raise ValueError("Biblioteca inválida: esperado objeto.")
            check_id(it.get("id"))
            _text(it.get("name"), "Nome da peça-modelo", 120)
    for sh in (patch.get("settings") or {}).get("sheets") or []:
        # chapa desenhada no editor de peças guarda o esboço: mesma validação do esboço de produto
        if isinstance(sh, dict) and "sketch" in sh:
            sh["sketch"] = validate_sketch(sh["sketch"])
            sh["params"] = validate_params(sh.get("params") or [])


def save(patch: dict, base_rev: int) -> dict:
    """Aplica só as chaves editáveis. Histórico e exportações só crescem pelo servidor (log)."""
    with LOCK:
        doc = load()
        if int(base_rev) != doc["rev"]:
            raise Conflict("Os dados mudaram em outra janela. Recarregue a página.")
        _check_editable(patch)
        for key in EDITABLE:
            if key in patch:
                doc[key] = patch[key]
        doc["rev"] += 1
        _write(doc)
        return {"rev": doc["rev"]}


ITEM_KEYS = ("projects", "products", "plans", "models", "library")   # listas de itens com "id"


def _item_id(v) -> str:
    if not isinstance(v, str) or not 0 < len(v) <= 200:
        raise ValueError("Item sem identificador.")
    return v


def save_ops(ops: dict) -> dict:
    """Gravação por item (vários aparelhos ao mesmo tempo). Merge de três vias: aplica se o atual é a `base`
    que o cliente viu, ignora se já é o novo, e senão fica o atual e o item volta em `conflicts`.
    `rev` só conta mudanças: não recusa nada.
    ops: {"<lista>": {"upsert": [{item, base}], "remove": [{id, base}]}, "presets": {list, base}, "settings": {set}}."""
    if not isinstance(ops, dict):
        raise ValueError("Alteração inválida: esperado um objeto.")
    for key in ITEM_KEYS:
        op = ops.get(key)
        if op is None:
            continue
        if not isinstance(op, dict) or not isinstance(op.get("upsert", []), list) or not isinstance(op.get("remove", []), list):
            raise ValueError("Alteração de '%s' inválida." % key)
        for u in op.get("upsert", []):
            if not isinstance(u, dict) or not isinstance(u.get("item"), dict):
                raise ValueError("Alteração de '%s' inválida: esperado item." % key)
            _item_id(u["item"].get("id"))
        for r in op.get("remove", []):
            if not isinstance(r, dict):
                raise ValueError("Remoção de '%s' inválida." % key)
            _item_id(r.get("id"))
        _check_editable({key: [u["item"] for u in op.get("upsert", [])]})
    presets, settings = ops.get("presets"), ops.get("settings")
    if presets is not None and not (isinstance(presets, dict) and isinstance(presets.get("list"), list)):
        raise ValueError("Presets inválidos: esperado lista.")
    if settings is not None:
        if not isinstance(settings, dict) or not isinstance(settings.get("set"), dict) \
                or not isinstance(settings.get("base", {}), dict):
            raise ValueError("Configurações inválidas: esperado objeto.")
        _check_editable({"settings": settings["set"]})
    with LOCK:
        doc = load()
        conflicts, changed = [], False
        for key in ITEM_KEYS:
            op = ops.get(key)
            if op is None:
                continue
            items = doc[key]
            for u in op.get("upsert", []):
                item, base = u["item"], u.get("base")
                at = next((i for i, it in enumerate(items) if isinstance(it, dict) and it.get("id") == item["id"]), None)
                cur = items[at] if at is not None else None
                if cur == item:
                    continue
                if cur != base:
                    conflicts.append({"key": key, "id": item["id"]})
                    continue
                if at is None:
                    items.append(item)
                else:
                    items[at] = item
                changed = True
            for r in op.get("remove", []):
                at = next((i for i, it in enumerate(items) if isinstance(it, dict) and it.get("id") == r["id"]), None)
                if at is None:
                    continue  # já removido por outro aparelho
                if items[at] != r.get("base"):
                    conflicts.append({"key": key, "id": r["id"]})
                    continue
                del items[at]
                changed = True
        if presets is not None and doc["presets"] != presets["list"]:
            if doc["presets"] != presets.get("base"):
                conflicts.append({"key": "presets", "id": None})
            else:
                doc["presets"], changed = presets["list"], True
        if settings is not None:
            # subchave a subchave; com base, merge de três vias (sheets é lista inteira: um aparelho apagaria o
            # do outro). Sem base (aba antiga), a última gravação vale.
            base = settings.get("base", {})
            for sub, value in settings["set"].items():
                cur = doc["settings"].get(sub)
                if cur == value:
                    continue
                if sub in base and cur != base[sub]:
                    conflicts.append({"key": "settings", "id": sub})
                    continue
                doc["settings"][sub], changed = value, True
        if changed:
            doc["rev"] += 1
            _write(doc)
        return {"rev": doc["rev"], "store": {k: doc[k] for k in EDITABLE}, "conflicts": conflicts}


def log(kind: str, detail: dict | None = None, project: str = "") -> dict:
    detail = detail or {}
    if not isinstance(detail, (dict, str)):
        raise ValueError("Detalhe do registro inválido: esperado objeto ou texto.")
    if len(json.dumps(detail, ensure_ascii=False)) > DETAIL_MAX:
        raise ValueError("Detalhe do registro grande demais.")
    with LOCK:
        doc = load()
        entry = {"t": now(), "kind": str(kind)[:60], "project": str(project)[:64], "detail": detail}
        _append_many("history", [entry], HISTORY_MAX)
        if kind == "export":
            _append_many("exports", [entry], EXPORTS_MAX)
        return {"rev": doc["rev"]}  # o histórico não muda `rev`: ele só controla os dados editáveis


def read_history(offset: int = 0, limit: int = 50, bucket: str = "history") -> dict:
    """Página mais recente primeiro. limit fica entre 1 e 100; bucket só history ou exports."""
    if bucket not in ("history", "exports"):
        raise ValueError("Registro inválido.")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset inválido.")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit inválido.")
    with LOCK:
        lines = _log_lines(_log_path(bucket))
    lines = lines[-(HISTORY_MAX if bucket == "history" else EXPORTS_MAX):]   # o arquivo passa até 10% do teto antes de aparar
    page = list(reversed(lines))[offset:offset + limit]
    items = []
    for line in page:
        try:
            items.append(json.loads(line))
        except ValueError:
            continue
    return {"total": len(lines), "offset": offset, "limit": limit, "items": items}


# Projetos (área de encaixe) e produtos (base de produtos) têm o mesmo formato de arquivo: <tipo>_<id>.json
KINDS = ("project", "product", "plan", "part")   # part = peça-modelo da biblioteca do editor


def _doc_path(kind: str, pid: str) -> Path:
    if kind not in KINDS:
        raise BadId("Tipo de arquivo inválido.")
    return data_dir() / ("%s_%s.json" % (kind, pid))


def load_project(pid: str, kind: str = "project") -> dict:
    check_id(pid)
    with LOCK:
        doc = _read_safe(_doc_path(kind, pid))
        if doc is not None and not isinstance(doc, dict):
            raise ValueError("O arquivo do projeto não é um objeto JSON.")
        doc = doc or {"parts": [], "files": [], "uid": 0, "seq": {}, "groups": {}}
        doc.setdefault("rev", 0)  # arquivo antigo, sem revisão, conta como 0
        return doc


def delete_project(pid: str, kind: str = "project") -> str:
    """Tira o projeto de uso sem apagar: o arquivo vira project_<id>.json.excluido-<hora>, que nada lê
    nem serve, e pode ser renomeado de volta para recuperar. Devolve o nome novo ('' se não havia arquivo)."""
    check_id(pid)
    with LOCK:
        path = _doc_path(kind, pid)
        if not path.exists():
            return ""
        dest = path.with_name("%s.excluido-%d" % (path.name, int(time.time())))
        _replace(path, dest)
        bak = path.with_name(path.name + ".bak")
        if bak.exists():  # a cópia vai junto: senão a próxima leitura promoveria o .bak e o documento "voltaria"
            _replace(bak, dest.with_name(dest.name + ".bak"))
        return dest.name


# ---------- Editor de Peças: esboço (sketch) da peça e parâmetros do produto (docs/EDITOR-CONTRATO.md §2/§3) ----------
# Só os campos do contrato são gravados; campo desconhecido é descartado, tipo ou valor errado recusa a gravação.
SK_ID = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
PARAM_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SK_MAX = {"ents": 2000, "cons": 4000, "dims": 1000, "feats": 200, "groups": 2000}
PARAMS_MAX = 200
NAME_MAX = 60
EXPR_MAX = 240
EXPR_DEPTH = 60
SKETCH_BYTES = 2 * 1024 * 1024
COORD_MAX = 1e6
LEN_MAX = 20000.0
CONS_T = ("coincident", "horizontal", "vertical", "parallel", "perpendicular", "tangent", "concentric", "equal",
          "symmetric", "midpoint", "collinear", "pointOn", "fix")
DIMS_T = ("dist", "hdist", "vdist", "len", "radius", "diameter", "angle", "arclen", "arcangle", "slotlen")
LEN_DIMS = ("dist", "hdist", "vdist", "len", "radius", "diameter", "arclen", "slotlen")
FEATS_T = ("hole", "holeRow", "holeCirc", "slot", "pocket", "blind", "fillet", "chamfer", "offset", "lpattern",
           "cpattern", "mirror")


def _num(v, what: str, lo: float = -COORD_MAX, hi: float = COORD_MAX) -> float:
    # bool é int em Python: true não pode virar coordenada 1
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        raise ValueError("%s inválido: esperado número finito entre %g e %g." % (what, lo, hi))
    return float(v) if isinstance(v, float) else v


def _text(v, what: str, limit: int = NAME_MAX, empty: bool = False) -> str:
    if not isinstance(v, str) or len(v) > limit or (not empty and not v.strip()) or any(ord(c) < 32 for c in v):
        raise ValueError("%s inválido: esperado texto de até %d caracteres." % (what, limit))
    return v


RESERVED = {"__proto__", "constructor", "prototype", "pi", "min", "max", "round", "floor", "ceil", "abs", "sqrt",
            "sin", "cos", "tan", "int", "sgn", "iif"}


def _ref_name(v, what: str) -> str:
    """Nome que aparece em expressão ("D1@Esboço1"): aspas, @ e ; quebrariam a referência."""
    _text(v, what)
    if any(c in v for c in '"@;'):
        raise ValueError('%s inválido: não use " @ ou ;.' % what)
    return v


def check_expr(v, what: str) -> str:
    """Só forma (tamanho, aninhamento, aspas fechadas): quem avalia é o editor, sem eval."""
    _text(v, what, EXPR_MAX)
    depth = top = 0
    quoted = False
    for c in v:
        if c == '"':
            quoted = not quoted
        elif not quoted and c == "(":
            depth += 1
            top = max(top, depth)
        elif not quoted and c == ")":
            depth -= 1
            if depth < 0:
                break
    if quoted or depth != 0:
        raise ValueError("%s inválido: parênteses ou aspas sem fechar." % what)
    if top > EXPR_DEPTH:
        raise ValueError("%s inválido: aninhamento acima de %d níveis." % (what, EXPR_DEPTH))
    return v


def _list(v, what: str, limit: int) -> list:
    if not isinstance(v, list):
        raise ValueError("%s inválido: esperado lista." % what)
    if len(v) > limit:
        raise ValueError("%s: no máximo %d itens." % (what, limit))
    return v


def _ids(items: list, what: str) -> set:
    seen = set()
    for it in items:
        if not isinstance(it, dict):
            raise ValueError("%s inválido: esperado objeto." % what)
        i = it.get("id")
        if not isinstance(i, str) or not SK_ID.match(i):
            raise ValueError("%s com identificador inválido." % what)
        if i in seen:
            raise ValueError("%s com identificador repetido: %s." % (what, i))
        seen.add(i)
    return seen


def _refs(v, what: str, known: set, lo: int = 1, hi: int = 4) -> list:
    if not isinstance(v, list) or not lo <= len(v) <= hi:
        raise ValueError("%s: lista de %d a %d referências esperada." % (what, lo, hi))
    for r in v:
        if not isinstance(r, str) or r not in known:
            raise ValueError("%s: referência inexistente %s." % (what, json.dumps(r, ensure_ascii=False)[:60]))
    return list(v)


def validate_sketch(sk) -> dict:
    """Esboço da peça já limpo (só campos do contrato). Levanta ValueError com a causa."""
    if not isinstance(sk, dict):
        raise ValueError("Esboço inválido: esperado objeto.")
    if len(json.dumps(sk, ensure_ascii=False).encode("utf-8")) > SKETCH_BYTES:
        raise ValueError("Esboço grande demais (máximo 2 MB).")
    if type(sk.get("v")) is not int or sk["v"] != 1:
        raise ValueError("Esboço em versão desconhecida.")
    lists = {k: _list(sk.get(k, []), "Esboço: '%s'" % k, n) for k, n in SK_MAX.items()}
    ents = lists["ents"]
    ent_ids = _ids(ents, "Entidade do esboço")
    pts = {e["id"] for e in ents if e.get("t") == "pt"}
    splines = {e["id"] for e in ents if e.get("t") == "spline"}  # o solver recusa restrição/cota na spline (contrato §9.1)
    group_ids = _ids(lists["groups"], "Grupo")
    known = ent_ids | group_ids  # restrição e cota podem apontar um grupo (ex.: comprimento do rasgo)
    out_e = []
    for e in ents:
        t, w = e.get("t"), "Entidade %s" % e["id"]
        o = {"id": e["id"], "t": t}
        if t == "pt":
            o["x"], o["y"] = _num(e.get("x"), w + ": x"), _num(e.get("y"), w + ": y")
        elif t == "line":
            o["a"], o["b"] = _refs([e.get("a"), e.get("b")], w, pts, 2, 2)
        elif t == "arc":
            o["c"], o["a"], o["b"] = _refs([e.get("c"), e.get("a"), e.get("b")], w, pts, 3, 3)
        elif t == "circle":
            o["c"] = _refs([e.get("c")], w, pts, 1, 1)[0]
            o["r"] = _num(e.get("r"), w + ": raio", 1e-9, COORD_MAX)
        elif t == "spline":
            o["p"] = _refs(e.get("p"), w, pts, 2, 500)
            if len(set(o["p"])) != len(o["p"]):
                raise ValueError("%s: ponto repetido na spline." % w)
            if "closed" in e:
                if not isinstance(e["closed"], bool):
                    raise ValueError("%s: 'closed' deve ser verdadeiro ou falso." % w)
                if e["closed"] and len(o["p"]) < 3:
                    raise ValueError("%s: spline fechada precisa de 3 pontos ou mais." % w)
                o["closed"] = e["closed"]
        else:
            raise ValueError("%s: tipo desconhecido." % w)
        for flag in ("aux", "pq"):   # construção / pique (linha aberta de referência, fora do contorno)
            if flag in e:
                if not isinstance(e[flag], bool):
                    raise ValueError("%s: '%s' deve ser verdadeiro ou falso." % (w, flag))
                o[flag] = e[flag]
        if o.get("aux") and o.get("pq"):
            raise ValueError("%s: pique não pode ser geometria de construção." % w)
        out_e.append(o)
    out_c = []
    _ids(lists["cons"], "Restrição")
    for c in lists["cons"]:
        w = "Restrição %s" % c["id"]
        if c.get("t") not in CONS_T:
            raise ValueError("%s: tipo desconhecido." % w)
        out_c.append({"id": c["id"], "t": c["t"], "e": _refs(c.get("e"), w, known)})
        if splines.intersection(out_c[-1]["e"]):
            raise ValueError("%s: “%s” não se aplica a spline." % (w, c["t"]))
    out_d, dim_names = [], set()
    _ids(lists["dims"], "Cota")
    for d in lists["dims"]:
        w = "Cota %s" % d["id"]
        if d.get("t") not in DIMS_T:
            raise ValueError("%s: tipo desconhecido." % w)
        o = {"id": d["id"], "name": _ref_name(d.get("name"), w + ": nome"), "t": d["t"], "e": _refs(d.get("e"), w, known)}
        if splines.intersection(o["e"]):
            raise ValueError("%s: “%s” não se aplica a spline." % (w, d["t"]))
        if o["name"].lower() in dim_names:
            raise ValueError("%s: nome repetido %s." % (w, o["name"]))
        dim_names.add(o["name"].lower())
        if "expr" in d:
            o["expr"] = check_expr(d["expr"], w + ": expressão")
            try:
                lit = float(o["expr"].replace(",", "."))
            except ValueError:
                lit = None
            if lit is not None and d["t"] in LEN_DIMS and not 0 < lit <= LEN_MAX:
                raise ValueError("%s: comprimento fora de (0, 20000] mm." % w)
            if lit is not None and d["t"] not in LEN_DIMS and not 0 < lit <= 360:
                raise ValueError("%s: ângulo fora de (0, 360] graus." % w)
        if "driven" in d:
            if not isinstance(d["driven"], bool):
                raise ValueError("%s: 'driven' deve ser verdadeiro ou falso." % w)
            o["driven"] = d["driven"]
        if "at" in d:
            at = d["at"]
            if not isinstance(at, list) or len(at) != 2:
                raise ValueError("%s: posição inválida." % w)
            o["at"] = [_num(at[0], w + ": posição"), _num(at[1], w + ": posição")]
        if not o.get("driven") and "expr" not in o:
            raise ValueError("%s: cota que comanda precisa de valor (expr)." % w)
        out_d.append(o)
    feat_ids = _ids(lists["feats"], "Recurso")
    clash = (ent_ids & group_ids) | (ent_ids & feat_ids) | (group_ids & feat_ids)
    if clash:   # referências (e/ref) apontam para o conjunto: o mesmo id em dois lugares seria ambíguo
        raise ValueError("Esboço com identificador repetido entre entidades, grupos e recursos: %s." % sorted(clash)[0])
    out_f = []
    for f in lists["feats"]:
        w = "Recurso %s" % f["id"]
        if f.get("t") not in FEATS_T:
            raise ValueError("%s: tipo desconhecido." % w)
        o = {"id": f["id"], "name": _ref_name(f.get("name"), w + ": nome"), "t": f["t"]}
        if "on" in f:
            if not isinstance(f["on"], bool):
                raise ValueError("%s: 'on' deve ser verdadeiro ou falso." % w)
            o["on"] = f["on"]
        p = f.get("p", {})
        if not isinstance(p, dict) or len(p) > 40:
            raise ValueError("%s: parâmetros inválidos." % w)
        o["p"] = {}
        for k, v in p.items():
            if not PARAM_NAME.match(k) or len(k) > NAME_MAX:
                raise ValueError("%s: parâmetro com nome inválido." % w)
            o["p"][k] = check_expr(v, "%s: parâmetro %s" % (w, k))
        if "names" in f:   # nome de cota de cada parâmetro do recurso ("D1"), usado em "D1@<recurso>"
            nm = f["names"]
            if not isinstance(nm, dict) or len(nm) > 40:
                raise ValueError("%s: nomes de cota inválidos." % w)
            o["names"] = {}
            for k, v in nm.items():
                if k not in o["p"]:
                    raise ValueError("%s: nome de cota para parâmetro inexistente %s." % (w, k[:60]))
                _ref_name(v, "%s: nome de cota de %s" % (w, k))
                if v.lower() in {x.lower() for x in o["names"].values()}:
                    raise ValueError("%s: nome de cota repetido %s." % (w, v))
                o["names"][k] = v
        if "ref" in f:
            o["ref"] = _refs(f["ref"], w, known | feat_ids, 0, 2000)
        if f["t"] == "lpattern" and "skip" in f:
            o["skip"] = []
            for s in _list(f["skip"], w + ": 'skip'", 500):
                if (not isinstance(s, list) or len(s) != 2 or any(type(i) is not int or not 0 <= i <= 499 for i in s)
                        or s == [0, 0]):   # [0,0] é a semente: pular a semente apagaria o original
                    raise ValueError("%s: 'skip' espera pares [i,j] de inteiros 0 a 499, sem [0,0]." % w)
                o["skip"].append(list(s))
        if f["t"] == "lpattern" and "dir" in f:
            lines = {e["id"] for e in ents if e.get("t") == "line"}
            o["dir"] = []
            for r in _list(f["dir"], w + ": 'dir'", 2):
                if r is not None and not (isinstance(r, str) and r in lines):
                    raise ValueError("%s: 'dir' deve apontar uma linha existente." % w)
                o["dir"].append(r)
        out_f.append(o)
    out_g = []
    for g in lists["groups"]:
        w = "Grupo %s" % g["id"]
        out_g.append({"id": g["id"], "t": _text(g.get("t"), w + ": tipo", 30), "e": _refs(g.get("e"), w, ent_ids, 1, 2000)})
    out = {"v": 1, "name": _text(sk.get("name", "Esboço1"), "Nome do esboço"), "ents": out_e, "cons": out_c,
           "dims": out_d, "feats": out_f, "groups": out_g}
    if "guides" in sk:   # linhas-guia: só edição, nunca contorno
        gs = _list(sk["guides"], "Esboço: 'guides'", 200)
        _ids(gs, "Guia")
        out["guides"] = []
        for g in gs:
            if g.get("o") not in ("h", "v"):
                raise ValueError("Guia %s: orientação deve ser h ou v." % g["id"])
            out["guides"].append({"id": g["id"], "o": g["o"], "at": _num(g.get("at"), "Guia %s: posição" % g["id"], -LEN_MAX, LEN_MAX)})
    return out


EXPR_FUNCS = {"min", "max", "round", "floor", "ceil", "abs", "sqrt", "sin", "cos", "tan", "int", "sgn", "iif"}
EXPR_TOKEN = re.compile(r'"[^"]*"|\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?|([A-Za-z_][A-Za-z0-9_]*)(\s*\()?')


def expr_names(expr: str) -> set:
    """Parâmetros que a expressão usa, só pela sintaxe (sem avaliar): fora de aspas (cotas), sem funções e sem pi."""
    out = set()
    for m in EXPR_TOKEN.finditer(expr):
        name, call = m.group(1), m.group(2)
        if name and not (call and name.lower() in EXPR_FUNCS) and name.lower() != "pi":
            out.add(name.lower())
    return out


def check_param_graph(exprs: dict, what: str = "Parâmetros") -> None:
    """exprs: {nome original: expr}. Recusa nome inexistente e referência circular, com o nome na mensagem."""
    by = {k.lower(): k for k in exprs}
    deps = {}
    for k, e in exprs.items():
        d = expr_names(e)
        for n in sorted(d):
            if n not in by:
                raise ValueError("%s: %s usa o nome desconhecido %s." % (what, k, n))
        deps[k.lower()] = d
    state = {}

    def visit(n, path):
        state[n] = 1
        for m in sorted(deps[n]):
            if state.get(m) == 1:
                loop = path[path.index(m):] + [m]
                raise ValueError("%s: referência circular %s." % (what, " → ".join(by[x] for x in loop)))
            if not state.get(m):
                visit(m, path + [m])
        state[n] = 2

    for n in deps:
        if not state.get(n):
            visit(n, [n])


def validate_params(params) -> list:
    """Parâmetros do produto: [{name, expr, desc}] em ordem; nome único sem diferenciar maiúsculas."""
    seen, out = set(), []
    for p in _list(params, "Parâmetros", PARAMS_MAX):
        if not isinstance(p, dict):
            raise ValueError("Parâmetro inválido: esperado objeto.")
        name = p.get("name")
        if not isinstance(name, str) or len(name) > NAME_MAX or not PARAM_NAME.match(name):
            raise ValueError("Parâmetro com nome inválido: use letras, números e _ (sem começar por número).")
        if name.lower() in RESERVED:
            raise ValueError("Parâmetro com nome reservado: %s." % name)
        if name.lower() in seen:
            raise ValueError("Parâmetro repetido: %s." % name)
        seen.add(name.lower())
        o = {"name": name, "expr": check_expr(p.get("expr"), "Parâmetro %s: expressão" % name)}
        if "desc" in p:
            o["desc"] = _text(p["desc"], "Parâmetro %s: descrição" % name, 200, empty=True)
        out.append(o)
    check_param_graph({o["name"]: o["expr"] for o in out})
    return out


def validate_variants(variants, params: list) -> list:
    names = {p["name"].lower() for p in params}
    ids, out = set(), []
    for v in _list(variants, "Variantes", PARAMS_MAX):
        if not isinstance(v, dict) or not isinstance(v.get("id"), str) or not SK_ID.match(v["id"]) or v["id"] in ids:
            raise ValueError("Variante com identificador inválido ou repetido.")
        ids.add(v["id"])
        w = "Variante %s" % v["id"]
        s = v.get("set", {})
        if not isinstance(s, dict) or len(s) > PARAMS_MAX:
            raise ValueError("%s: valores inválidos." % w)
        for k, e in s.items():
            if k.lower() not in names:
                raise ValueError("%s: parâmetro inexistente %s." % (w, k[:60]))
            check_expr(e, "%s: valor de %s" % (w, k))
        # o valor da variante troca a expressão do parâmetro: pode criar nome desconhecido ou ciclo
        over = {k.lower(): e for k, e in s.items()}
        check_param_graph({p["name"]: over.get(p["name"].lower(), p["expr"]) for p in params}, w)
        o = {"id": v["id"], "name": _text(v.get("name"), w + ": nome", 120), "set": dict(s)}
        if v.get("product") is not None:
            o["product"] = check_id(v["product"])
        out.append(o)
    return out


def validate_origin(o) -> dict:
    if not isinstance(o, dict):
        raise ValueError("Origem da variante inválida.")
    rev = o.get("baseRev")
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 0:
        raise ValueError("Origem da variante: revisão inválida.")
    return {"base": check_id(o.get("base")), "variant": _text(o.get("variant"), "Origem da variante", 40), "baseRev": rev}


CODE_MAX = 40


def clean_product(payload: dict) -> dict:
    """Produto com sketch/geo das peças e params/variants/origin conferidos. Produto antigo (sem nada disso) passa igual."""
    out = dict(payload)
    if "code" in out:   # código de referência, opcional
        out["code"] = _text(out["code"], "Código do produto", CODE_MAX, empty=True).strip()
    for key in ("params", "variants", "origin"):
        if out.get(key) is None:
            out.pop(key, None)
    if "params" in out:
        out["params"] = validate_params(out["params"])
    if "variants" in out:
        out["variants"] = validate_variants(out["variants"], out.get("params", []))
    if "origin" in out:
        out["origin"] = validate_origin(out["origin"])
    if "parts" in out:
        out["parts"] = [clean_part(part, i) for i, part in enumerate(out["parts"])]
    return out


SRC_MAX = 20000          # entidades de origem por peça
SRC_KINDS = {"L": 4, "A": 5, "C": 3}   # números depois do tipo; "P" = [closed 0|1, [x, y, bulge, ...]]


def validate_src(src) -> list:
    """Entidades DXF de origem (contrato §3): ["L",x1,y1,x2,y2] ["A",cx,cy,r,a0,a1] ["C",cx,cy,r] ["P",0|1,[x,y,b,...]], camada opcional no fim."""
    if len(json.dumps(src, ensure_ascii=False).encode("utf-8")) > SKETCH_BYTES:
        raise ValueError("Entidades de origem grandes demais (máximo 2 MB).")
    out = []
    for e in _list(src, "Entidades de origem", SRC_MAX):
        t = e[0] if isinstance(e, list) and e else None
        n = 2 if t == "P" else SRC_KINDS.get(t) if isinstance(t, str) else None
        if n is None or len(e) not in (n + 1, n + 2):
            raise ValueError("Entidade de origem inválida: tipo ou tamanho errado.")
        w = "Entidade de origem %s" % t
        if t == "P":
            if type(e[1]) is not int or e[1] not in (0, 1):
                raise ValueError("%s: 'fechada' deve ser 0 ou 1." % w)
            v = e[2]
            if not isinstance(v, list) or len(v) % 3 or not 6 <= len(v) <= 3 * SRC_MAX:
                raise ValueError("%s: vértices inválidos." % w)
            o = ["P", e[1], [_num(x, w) for x in v]]
        else:
            o = [t] + [_num(x, w) for x in e[1:n + 1]]
            if t in ("A", "C") and not o[3] > 0:
                raise ValueError("%s: raio inválido." % w)
        if len(e) == n + 2:
            o.append(_text(e[-1], w + ": camada", 255))
        out.append(o)
    return out


LN_MAX = 5000           # piques por peça
LN_POINTS = 200000      # pontos somando todos os piques da peça


def validate_ln(ln) -> list:
    """Piques: linhas abertas [[x, y], ...] (2 pontos ou mais) no referencial da peça."""
    out, total = [], 0
    for line in _list(ln, "Piques", LN_MAX):
        if not isinstance(line, list) or len(line) < 2:
            raise ValueError("Pique inválido: esperado 2 pontos ou mais.")
        total += len(line)
        if total > LN_POINTS:
            raise ValueError("Piques com pontos demais (máximo %d)." % LN_POINTS)
        pts = []
        for q in line:
            if not isinstance(q, list) or len(q) != 2:
                raise ValueError("Pique: ponto inválido.")
            pts.append([_num(q[0], "Pique: coordenada"), _num(q[1], "Pique: coordenada")])
        out.append(pts)
    return out


def clean_part(part, i: int = 0) -> dict:
    """Campos do editor numa peça (sketch, geo, src) e piques (ln); o resto da peça segue como sempre."""
    if not isinstance(part, dict):
        raise ValueError("Peça %d inválida: esperado objeto." % (i + 1))
    part = dict(part)
    for key in ("sketch", "geo", "src", "ln"):
        if part.get(key) is None:
            part.pop(key, None)
    if part.get("ln") == []:
        part.pop("ln")
    try:
        if "sketch" in part:
            part["sketch"] = validate_sketch(part["sketch"])
        if "src" in part:
            part["src"] = validate_src(part["src"])
        if "ln" in part:
            part["ln"] = validate_ln(part["ln"])
        if "geo" in part and not (isinstance(part["geo"], str) and re.fullmatch(r"[0-9a-fA-F]{1,64}", part["geo"])):
            raise ValueError("hash de geometria inválido.")
    except ValueError as exc:
        raise ValueError("Peça %s: %s" % (json.dumps(part.get("name") or i + 1, ensure_ascii=False)[:80], exc))
    return part


LIB_PART = ("rings", "w", "h", "A", "holes", "pk", "sketch", "geo", "src", "ln", "name")


def clean_library_part(payload: dict) -> dict:
    """Peça-modelo da biblioteca: {name, part}. Só esses campos; a peça precisa de contorno de verdade."""
    name = _text(payload.get("name"), "Nome da peça-modelo", 120)
    part = payload.get("part")
    if not isinstance(part, dict):
        raise ValueError("Peça-modelo inválida: esperado objeto.")
    rings = part.get("rings")
    if not isinstance(rings, list) or not 1 <= len(rings) <= 10000:
        raise ValueError("Peça-modelo sem contorno.")
    for r in rings:
        if not isinstance(r, list) or not 3 <= len(r) <= 200000:
            raise ValueError("Peça-modelo: contorno inválido.")
        for q in r:
            if not isinstance(q, list) or len(q) != 2:
                raise ValueError("Peça-modelo: ponto inválido.")
            _num(q[0], "Peça-modelo: coordenada")
            _num(q[1], "Peça-modelo: coordenada")
    part = clean_part({k: part[k] for k in LIB_PART if k in part})
    out = {"name": name, "part": part}
    if "rev" in payload:   # save_project confere a rev: 409 com rev velha
        out["rev"] = payload["rev"]
    return out


def save_project(pid: str, payload: dict, kind: str = "project") -> int:
    """Grava o projeto e devolve a nova revisão. Sem "rev" no payload, grava sem conferir (compatível)."""
    check_id(pid)
    if not isinstance(payload, dict):
        raise ValueError("Projeto inválido: esperado um objeto.")
    for key in ("parts", "files"):
        if key in payload and not isinstance(payload[key], list):
            raise ValueError("Campo '%s' do projeto inválido: esperado lista." % key)
    if kind == "product":
        payload = clean_product(payload)  # antes do arquivo: recusa não toca no gravado
    elif kind == "part":
        payload = clean_library_part(payload)
    elif kind == "project" and isinstance(payload.get("parts"), list):
        # encaixe só usa o contorno: esboço, guias e entidades de origem nunca entram no projeto
        payload = dict(payload, parts=[{k: v for k, v in q.items() if k not in ("sketch", "src", "guides")} if isinstance(q, dict) else q
                                       for q in payload["parts"]])
    with LOCK:
        path = _doc_path(kind, pid)
        current = (_read_safe(path) or {}).get("rev", 0)
        sent = payload.get("rev")
        if isinstance(sent, int) and not isinstance(sent, bool) and sent != current:
            raise Conflict("O projeto mudou em outra janela. Recarregue a página.")
        rev = (current if isinstance(current, int) else 0) + 1
        atomic_write(path, json.dumps({**payload, "rev": rev}, ensure_ascii=False))
        return rev


def snapshot(keep: int = 14) -> Path | None:
    """Cópia diária dos .json em backups/AAAA-MM-DD; guarda só as `keep` mais recentes."""
    with LOCK:
        root = data_dir() / "backups"
        day = root / time.strftime("%Y-%m-%d")
        if day.exists():
            return None
        tmp = root / (day.name + ".tmp")  # pasta parcial nunca fica com o nome do dia
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for pattern in ("*.json", "*.jsonl"):
            for src in data_dir().glob(pattern):
                shutil.copy2(src, tmp / src.name)
        tmp.rename(day)
        days = sorted(p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name))
        for old in days[:-keep] if keep > 0 else []:
            shutil.rmtree(old, ignore_errors=True)
        return day
