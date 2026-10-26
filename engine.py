"""Escolhe o motor de encaixe e acompanha encaixes em andamento.

O motor compilado (pasta `motor/`, em Rust) usa o mesmo método do `nest.py` e dá as
mesmas posições para a mesma ordem de peças, só que dezenas de vezes mais rápido.
Quando o executável não existe ou falha, o encaixe segue pelo `nest.py`.

Um encaixe pode rodar de uma vez (`nest_all`) ou como tarefa (`start`): a tarefa
guarda a melhor solução achada até o momento, para a tela mostrar a prévia, e pode
ser parada antes do prazo ficando com o melhor até ali.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import nest

ROOT = Path(__file__).resolve().parent
EXE = "motor.exe" if os.name == "nt" else "motor"
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
JOBS: dict = {}
JOBS_LOCK = threading.Lock()
KEEP = 600  # segundos que uma tarefa terminada fica disponível
MAX_RUNNING = 2  # encaixes simultâneos: cada um já usa todos os núcleos
MAX_QUEUED = 6  # esperando a vez; acima disso o pedido é recusado (429)
QUEUE: list = []  # jobs na fila, em ordem de chegada (protegida por JOBS_LOCK)


class Busy(Exception):
    """Já há encaixes demais rodando e na fila."""


def _limits(payload: dict, workers: int) -> dict:
    """O pedido vem da página: prazo finito e núcleos limitados aos da máquina."""
    try:
        seconds = float(payload.get("seconds", 20))
        want = int(payload.get("workers", 0)) or workers
    except (TypeError, ValueError):
        raise ValueError("Tempo de otimização ou núcleos inválidos.") from None
    if not (math.isfinite(seconds) and 0 < seconds <= 7200):
        raise ValueError("O tempo de otimização precisa ficar entre 0 e 7200 segundos.")
    return dict(payload, seconds=seconds, workers=max(1, min(want, os.cpu_count() or 1)))


def find_motor() -> str | None:
    """Caminho do motor compilado: variável NEST_MOTOR, ao lado do programa ou na pasta de build.

    Um exe mais velho que o fonte marca gap_ok com peças sobrepostas. Esse arquivo é ignorado
    e o encaixe segue no nest.py até o próximo build.
    """
    env = os.environ.get("NEST_MOTOR", "").strip()
    src = ROOT / "motor" / "src" / "main.rs"
    fresh = src.stat().st_mtime if src.is_file() else None
    for candidate in (env, ROOT / EXE, ROOT / "motor" / "target" / "release" / EXE):
        if not candidate or not Path(candidate).is_file():
            continue
        exe = Path(candidate)
        if fresh is not None and fresh > exe.stat().st_mtime:
            print("Ignorando %s: motor/src/main.rs é mais novo. Rode cargo build --release." % exe, file=sys.stderr)
            continue
        return str(exe)
    return None


def run_motor(tool: str, payload: dict, workers: int) -> dict:
    body = dict(payload, workers=int(payload.get("workers", 0)) or workers)
    seconds = float(payload.get("seconds", 20))
    done = subprocess.run(
        [tool],
        input=json.dumps(body).encode("utf-8"),
        capture_output=True,
        timeout=seconds * 3 + 60,
        creationflags=FLAGS,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", errors="replace").strip() or "motor compilado falhou")
    return json.loads(done.stdout.decode("utf-8"))


def _python(payload: dict, pool, workers: int, stop_file: str | None = None) -> dict:
    out = nest.nest_all(payload, pool, workers, stop_file=stop_file)
    for res in out.values():
        res["engine"] = "python"
    return out


# ---------- canto de início, sentido e peças paralelas ----------
#
# Os dois motores sempre encaixam a partir do canto inferior esquerdo, avançando no
# comprimento (colunas). Os outros cantos e o sentido em linhas saem de espelhar ou
# trocar os eixos da chapa e das peças na entrada e desfazer na saída: a peça volta à
# orientação original (o veio e o "sem espelhar" continuam valendo) e a compactação
# encosta no canto escolhido. "Peças paralelas" gira cada peça de giro livre para o
# lado mais longo ficar deitado e limita o giro a 0/90/180/270 a partir daí.

START = {"bl": (False, False), "tl": (False, True), "br": (True, False), "tr": (True, True)}


def _free(mode: str, rot: int) -> bool:
    return mode == "free" or (mode == "auto" and rot not in (0, 90, 180))


def _lin(rings, f):
    return [[list(f(float(p[0]), float(p[1]))) for p in r] for r in rings]


def _shape_block(g: dict) -> list:
    """Chapa desenhada (shape: contorno e recortes, em mm da chapa) vira áreas bloqueadas para o
    motor: o que fica entre um retângulo bem maior que a chapa e o contorno, e cada recorte."""
    sh = g.get("shape")
    if not isinstance(sh, dict) or len(sh.get("outline") or []) < 3:
        return []
    w, h, far = float(g.get("w", 0)), float(g.get("h", 0)), 1000.0
    big = [[-far, -far], [w + far, -far], [w + far, h + far], [-far, h + far]]
    return [[big, sh["outline"]]] + [[r] for r in sh.get("holes") or [] if len(r) >= 3]


def orient(payload: dict):
    """Devolve (payload para o motor, função que traz o resultado de volta à chapa real)."""
    sx, sy = START.get(str(payload.get("start") or "bl"), (False, False))
    rows = payload.get("dir") == "row"
    par = bool(payload.get("parallel"))
    if any(isinstance(g, dict) and g.get("shape") for g in payload.get("groups", {}).values()):
        payload = dict(payload, groups={k: dict(g, block=_shape_block(g)) for k, g in payload["groups"].items()})
    if not (sx or sy or rows or par) or "order" in payload:
        same = lambda res: res
        same.group = lambda key, res: res   # a prévia do motor também passa por aqui
        return payload, same
    rot = int(payload.get("rot", 90))
    flip = (-1 if sx else 1, -1 if sy else 1)
    if rows:
        to_e = lambda u, v: (flip[1] * v, flip[0] * u)
    else:
        to_e = lambda u, v: (flip[0] * u, flip[1] * v)
    a0: dict = {}  # id -> giro aplicado antes (peças paralelas)
    groups = {}
    for key, g in payload.get("groups", {}).items():
        items = []
        for it in g.get("items", []):
            rings, mode = it.get("rings") or [], str(it.get("rot", "auto"))
            it = dict(it)
            if par and _free(mode, rot) and rings:
                if it["id"] not in a0:
                    h = nest.hull_angles(rings)
                    a0[it["id"]] = h[0] if h else 0.0
                rings = nest.transform(rings, a0[it["id"]], False)[0]
                it["rot"] = "90"
            it["rings"] = _lin(rings, to_e)
            items.append(it)
        w, h = float(g.get("w", 0)), float(g.get("h", 0))
        # áreas bloqueadas estão em mm da chapa: espelhar é refletir dentro dela, não em torno de 0
        if rows:
            at = lambda u, v, w=w, h=h: [h - v if sy else v, w - u if sx else u]
        else:
            at = lambda u, v, w=w, h=h: [w - u if sx else u, h - v if sy else v]
        block = [[[at(float(p[0]), float(p[1])) for p in r] for r in rs] for rs in g.get("block") or []]
        fixed = [dict(f, rings=[[at(float(p[0]), float(p[1])) for p in r] for r in f.get("rings") or []]) for f in g.get("fixed") or []]
        groups[key] = dict(g, items=items, w=h if rows else w, h=w if rows else h, block=block, fixed=fixed)
    k = sx + sy + rows
    real = {key: (float(g.get("w", 0)), float(g.get("h", 0))) for key, g in payload.get("groups", {}).items()}
    eng_rings = {key: {it["id"]: it["rings"] for it in g["items"]} for key, g in groups.items()}
    size: dict = {}

    def back_group(key, res):
        if not isinstance(res, dict) or key not in real:
            return res
        Wr, Hr = real[key]
        out = []
        for sheet in res.get("sheets") or []:
            row = []
            for q in sheet:
                a, mi = float(q["a"]), bool(q["mi"])
                sk = (key, q["id"], a, mi)
                if sk not in size:
                    _, w, h = nest.transform(eng_rings[key][q["id"]], a, mi)
                    size[sk] = (w, h)
                w, h = size[sk]
                X0, Y0 = float(q["x"]), float(q["y"])
                if rows:
                    y = Hr - X0 - w if sy else X0
                    x = Wr - Y0 - h if sx else Y0
                else:
                    x = Wr - X0 - w if sx else X0
                    y = Hr - Y0 - h if sy else Y0
                a1 = -a if k % 2 else a
                if rows and mi:
                    a1 += 180.0
                if q["id"] in a0:
                    a1 = a1 - a0[q["id"]] if mi else a1 + a0[q["id"]]
                row.append(dict(q, a=round(a1 % 360.0, 6), x=x, y=y))
            out.append(row)
        return dict(res, sheets=out)

    def back(result):
        return {key: back_group(key, res) for key, res in result.items()} if isinstance(result, dict) else result

    back.group = back_group
    return dict(payload, groups=groups), back


# ---------- corte comum ----------
#
# Peças iguais viram blocos antes do motor: a peça (deitada pelo lado maior, se gira) e, quando
# a cópia girada 180° fecha melhor, o par; sem par, duas peças encostadas pelo lado maior. Dentro
# do bloco a distância é `d` mm (0 no laser ou faca, o diâmetro da fresa). O bloco entra no motor como uma peça só e
# sai desmontado em peças, cada uma marcada com "blk" para a exportação cortar a divisa uma vez.

def _slide_dist(a_rings, b_rings, u, g, lim=1e6):
    """Quanto o desenho `a` anda na direção u até ficar a g mm de `b` (os dois já posicionados)."""
    A, B = nest._Body(a_rings, 0, 0, 0, 0), nest._Body(b_rings, 0, 0, 0, 0)
    t = nest._sweep_pts(A, B, u, g, lim)
    return nest._sweep_pts(B, A, (-u[0], -u[1]), g, t)


def _moved(rings, dx, dy):
    return [[(x + dx, y + dy) for x, y in r] for r in rings]


def _area(rings):
    def ring(r):
        return sum(r[i][0] * r[(i + 1) % len(r)][1] - r[(i + 1) % len(r)][0] * r[i][1] for i in range(len(r))) / 2
    return abs(ring(rings[0])) - sum(abs(ring(r)) for r in rings[1:])


def _unit(rings, a0, pair: bool, d: float):
    """Unidade do bloco: [(giro, dx, dy)] com a caixa (w, h), a peça sozinha ou o par 180°."""
    p0, w, h = nest.transform(rings, a0, False)
    best = ([(a0, 0.0, 0.0)], w, h)
    if pair:
        p1, w1, h1 = nest.transform(rings, a0 + 180.0, False)
        far = w + d + 10.0
        t = _slide_dist(_moved(p1, far, 0.0), p0, (-1.0, 0.0), d, far)
        dx = far - t
        pw, ph = max(w, dx + w1), max(h, h1)
        if 2 * w * h / (pw * ph) > 1.02:   # o par ocupa menos caixa que duas peças soltas
            best = ([(a0, 0.0, 0.0), (a0 + 180.0, dx, 0.0)], pw, ph)
    return best


def blocks(payload: dict):
    """Devolve (payload com blocos, função que desmonta os blocos no resultado)."""
    cc = payload.get("common") or {}
    mode = cc.get("mode")
    if mode not in ("laser", "fresa") or "order" in payload:
        same = lambda res: res
        same.group = lambda key, res: res
        return payload, same
    d = max(0.0, float(cc.get("d") or 0)) if mode == "fresa" else 0.0
    rot = int(payload.get("rot", 90))
    mar = float(payload.get("mar", 5))
    members: dict = {}   # id do bloco -> [(id da peça, giro, anéis no quadro do bloco)]
    groups = {}
    for key, g in payload.get("groups", {}).items():
        by_id: dict = {}
        for it in g.get("items", []):
            by_id.setdefault(it["id"], []).append(it)
        items = []
        Wu, Hu = float(g.get("w", 0)) - 2 * mar, float(g.get("h", 0)) - 2 * mar
        for pid, lst in by_id.items():
            it0 = lst[0]
            mode_r = str(it0.get("rot", "auto"))
            fixed = mode_r == "0" or (mode_r == "auto" and rot == 0)
            if len(lst) < 2 or not it0.get("rings"):
                items += lst
                continue
            rings = it0["rings"]
            a0 = 0.0
            if _free(mode_r, rot):
                h_ = nest.hull_angles(rings)
                a0 = h_[0] if h_ else 0.0
            unit, uw, uh = _unit(rings, a0, not fixed, d)
            ur = [r for a, dx, dy in unit for r in _moved(nest.transform(rings, a, False)[0], dx, dy)]
            sx = uw + d + 10.0
            sx -= _slide_dist(_moved(ur, sx, 0.0), ur, (-1.0, 0.0), d, sx)
            sy = uh + d + 10.0
            sy -= _slide_dist(_moved(ur, 0.0, sy), ur, (0.0, -1.0), d, sy)
            cols = max(1, int((Wu - uw) // sx) + 1) if sx > 0 else 1
            rows = max(1, int((Hu - uh) // sy) + 1) if sy > 0 else 1
            per = len(unit)
            # Bloco de 2 peças no máximo (o par, ou duas encostadas): bloco maior fica rígido e o motor
            # não consegue intercalar outras peças nele (medido: a última chapa ia de 205 para 1555 mm).
            if per > 1:
                k, c = 1, 1
            elif rows >= 2 and (uw >= uh or cols < 2):
                k, c = 2, 1   # uma sobre a outra: a divisa é o lado deitado, o maior
            elif cols >= 2:
                k, c = 2, 2
            else:
                items += lst
                continue
            n_units, rest = divmod(len(lst), per)
            nb = 0
            while n_units >= k:
                mem = []
                for u in range(k):
                    ox, oy = (u % c) * sx, (u // c) * sy
                    for a, dx, dy in unit:
                        mem.append((pid, a, _moved(nest.transform(rings, a, False)[0], dx + ox, dy + oy)))
                bid = "blk:%s:%s:%d" % (key, pid, nb)
                nb += 1
                members[bid] = mem
                block_rings = [r for _, _, rs in mem for r in rs]
                items.append(dict(it0, id=bid, rings=block_rings, area=it0.get("area", 0) * len(mem), mirror=False,
                                  rot="0" if fixed else ("180" if mode_r == "180" or (mode_r == "auto" and rot == 180) else "90")))
                n_units -= k
            items += lst[: n_units * per + rest]   # sobrou uma peça: entra solta
        groups[key] = dict(g, items=items)
    norm: dict = {}

    def explode_group(key, res):
        if not isinstance(res, dict):
            return res
        out = []
        for sheet in res.get("sheets") or []:
            row = []
            for q in sheet:
                mem = members.get(q["id"])
                if not mem:
                    row.append(q)
                    continue
                a, mi = float(q["a"]), bool(q["mi"])
                # mesmo giro e espelho do bloco (a conta do nest.transform, sem levar à origem):
                # o canto da peça sai da posição dela no bloco
                c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
                turn = lambda rs: [((-x if mi else x) * c - y * s, (-x if mi else x) * s + y * c) for r in rs for x, y in r]
                if (q["id"], a, mi) not in norm:
                    t = turn([r for _, _, rs in mem for r in rs])
                    norm[(q["id"], a, mi)] = (min(p[0] for p in t), min(p[1] for p in t))
                x0b, y0b = norm[(q["id"], a, mi)]
                for pid, ma, rs in mem:
                    pts = turn(rs)
                    row.append({"id": pid, "a": round(((a - ma) if mi else (a + ma)) % 360.0, 6), "mi": int(mi),
                                "x": q["x"] - x0b + min(p[0] for p in pts), "y": q["y"] - y0b + min(p[1] for p in pts), "blk": q["id"]})
            out.append(row)
        fail, why = [], []
        for i, fid in enumerate(res.get("fail") or []):
            mem = members.get(fid)
            w_ = (res.get("fail_why") or [])[i] if i < len(res.get("fail_why") or []) else "tamanho"
            fail += [m[0] for m in mem] if mem else [fid]
            why += [w_] * (len(mem) if mem else 1)
        return dict(res, sheets=out, fail=fail, fail_why=why)

    def explode(result):
        return {k: explode_group(k, r) for k, r in result.items()} if isinstance(result, dict) else result

    explode.group = explode_group
    return dict(payload, groups=groups), explode


def _pin_back(payload: dict):
    """Peças fixadas à mão (fixed: {sheet, rings em mm da chapa, gap, place}) voltam para as chapas delas."""
    pins = {k: g.get("fixed") or [] for k, g in payload.get("groups", {}).items() if isinstance(g, dict) and g.get("fixed")}

    def group(key, res):
        if key not in pins or not isinstance(res, dict):
            return res
        sheets = [list(s) for s in res.get("sheets") or []]
        for f in pins[key]:
            k = int(f.get("sheet", 0))
            while len(sheets) <= k:
                sheets.append([])
            sheets[k].append(dict(f["place"]))
        return dict(res, sheets=sheets)

    def back(result):
        return {k: group(k, r) for k, r in result.items()} if isinstance(result, dict) else result

    back.group = group
    return back


def prepare(payload: dict):
    """Blocos de corte comum e depois canto/sentido/paralelas; a volta desfaz na ordem inversa e
    devolve as peças fixadas à mão às chapas delas."""
    unpin = _pin_back(payload)
    payload, unblock = blocks(payload)
    payload, unorient = orient(payload)
    back = lambda res: unpin(unblock(unorient(res)))
    back.group = lambda key, res: unpin.group(key, unblock.group(key, unorient.group(key, res)))
    return payload, back


def nest_all(payload: dict, pool=None, workers: int = 1, motor: str = "auto") -> dict:
    """motor: "auto" (compilado se houver), "rust" (exige o compilado) ou "python"."""
    payload, back = prepare(_limits(payload, workers))
    return back(_nest_all(payload, pool, workers, motor))


def _nest_all(payload: dict, pool, workers: int, motor: str) -> dict:
    tool = find_motor() if motor != "python" else None
    if motor == "rust" and not tool:
        raise RuntimeError("Motor compilado não encontrado. Rode `cargo build --release` na pasta motor/.")
    if tool:
        try:
            return run_motor(tool, payload, workers)
        except Exception as exc:
            if motor == "rust":
                raise
            print("Motor compilado falhou (%s); usando o nest.py." % exc, file=sys.stderr)
    return _python(payload, pool, workers)


class Job:
    """Um encaixe em andamento. `best` é a melhor solução de cada grupo até agora."""

    def __init__(self, payload: dict, pool, workers: int):
        self.id = uuid.uuid4().hex
        self.seconds = float(payload.get("seconds", 20))
        self.started = None  # só ao sair da fila: o prazo e o elapsed não contam a espera
        self.ended = None
        self.best: dict = {}
        self.rev = 0
        self.result = None
        self.error = ""
        self.engine = "python"
        self.proc = None
        self.timed_out = False
        self.stopping = False
        self.stop_file = Path(tempfile.gettempdir()) / ("nest-stop-%s" % self.id)
        self.lock = threading.Lock()
        self.args = (payload, pool, workers)  # a thread só nasce quando a fila libera (_pump)
        self.shared = False   # começou com outro encaixe rodando (_pump)

    def _run(self, payload: dict, pool, workers: int) -> None:
        try:
            payload, self.back = prepare(payload)  # dentro do try: falha aqui também libera a vaga da fila
            tool = find_motor()
            if tool:
                try:
                    self.engine = "rust"
                    self.result = self.back(self._rust(tool, payload, workers))
                    return
                except Exception as exc:
                    if self.timed_out:  # estouro de prazo é final: não refaz tudo no nest.py
                        raise
                    print("Motor compilado falhou (%s); usando o nest.py." % exc, file=sys.stderr)
                    self.engine = "python"
            # o pool está ocupado pelo outro encaixe: na fila dele, este estouraria o prazo sem rodar
            self.result = self.back(_python(payload, None if self.shared else pool, workers, str(self.stop_file)))
        except Exception as exc:
            self.error = str(exc) or "falha no encaixe"
        finally:
            self.ended = time.time()
            try:
                self.stop_file.unlink()
            except OSError:
                pass
            _pump()

    def _rust(self, tool: str, payload: dict, workers: int) -> dict:
        body = dict(
            payload,
            workers=int(payload.get("workers", 0)) or workers,
            progress=True,
            stop_file=str(self.stop_file),
        )
        # stderr num arquivo: um PIPE cheio sem leitor travaria o motor e esta thread
        with tempfile.TemporaryFile() as errf:
            self.proc = subprocess.Popen(
                [tool], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errf, creationflags=FLAGS
            )
            # prazo: motor travado é morto e o erro fica registrado
            late = threading.Event()
            limit = self.seconds * 3 + 60
            timer = threading.Timer(limit, lambda: (late.set(), self.proc.kill()))
            timer.start()
            final = None
            try:
                try:
                    self.proc.stdin.write(json.dumps(body).encode("utf-8"))
                    self.proc.stdin.close()
                except OSError as exc:  # motor morreu antes de ler a entrada: o motivo está no stderr
                    self.proc.kill()
                    self.proc.wait()
                    errf.seek(0)
                    err = errf.read().decode("utf-8", errors="replace").strip()
                    raise RuntimeError(err or "motor compilado fechou a entrada (%s)" % exc) from exc
                for raw in self.proc.stdout:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    doc = json.loads(line)
                    step = doc.get("progress") if len(doc) == 1 else None
                    if isinstance(step, dict) and "key" in step and "sheets" in step:
                        key = step.pop("key")
                        step = self.back.group(key, step)
                        with self.lock:
                            self.best[key] = step
                            self.rev += 1
                    else:
                        final = doc
                timer.cancel()
                code = self.proc.wait()
            except BaseException:
                self.proc.kill()
                self.proc.wait()
                raise
            finally:
                timer.cancel()
            errf.seek(0)
            err = errf.read().decode("utf-8", errors="replace").strip()
        if late.is_set() and code != 0:  # código 0: o timer disparou depois de o motor terminar bem
            self.timed_out = True
            raise RuntimeError("motor compilado passou do prazo de %.0f s e foi encerrado" % limit)
        if code != 0 or final is None:
            raise RuntimeError(err or "motor compilado falhou")
        return final

    def stop(self) -> None:
        """Pede para fechar com o melhor até agora. O compilado e o nest.py leem este arquivo."""
        with JOBS_LOCK:
            if self in QUEUE:  # nem começou: sai da fila e termina sem resultado
                QUEUE.remove(self)
                self.stopping = True
                self.error = "Encaixe parado na fila, antes de começar."
                self.ended = time.time()
                return
            self.stopping = True
        try:
            self.stop_file.touch()
        except OSError:
            pass
        _pump()  # quem está parando já não ocupa vaga

    def status(self, rev: int = -1) -> dict:
        with self.lock:
            out = {
                "id": self.id,
                "done": self.ended is not None,
                "elapsed": round((self.ended or time.time()) - self.started, 1) if self.started else 0.0,
                "seconds": self.seconds,
                "engine": self.engine,
                "rev": self.rev,
            }
            try:  # sem JOBS_LOCK: a fila pode andar no meio, e aí o job já não está nela
                out["queued"] = QUEUE.index(self) + 1
            except ValueError:
                pass
            if self.error:
                out["error"] = self.error
            elif self.result is not None:
                out["result"] = self.result
            elif self.rev != rev:
                out["best"] = dict(self.best)
            return out


def start(payload: dict, pool=None, workers: int = 1) -> Job:
    payload = _limits(payload, workers)
    now = time.time()
    with JOBS_LOCK:
        for key in [k for k, j in JOBS.items() if j.ended and now - j.ended > KEEP]:
            del JOBS[key]
        if len(QUEUE) >= MAX_QUEUED:
            raise Busy("Já há %d encaixes rodando e %d na fila: espere um terminar ou pare um deles." % (MAX_RUNNING, MAX_QUEUED))
        job = Job(payload, pool, workers)
        JOBS[job.id] = job
        QUEUE.append(job)
    _pump()
    return job


def _pump() -> None:
    """Tira da fila (FIFO) quantos couberem nas vagas livres. Decide sob JOBS_LOCK, inicia as threads fora dele."""
    go = []
    with JOBS_LOCK:
        running = sum(1 for j in JOBS.values() if j.started and j.ended is None and not j.stopping)
        while QUEUE and running < MAX_RUNNING:
            job = QUEUE.pop(0)
            job.started = time.time()  # marcado aqui: outro _pump já conta esta vaga como ocupada
            if running:   # já há encaixe rodando: este divide os núcleos em vez de disputar todos
                p, pool, w = job.args
                job.args = (dict(p, workers=max(1, int(p.get("workers") or w) // MAX_RUNNING)), pool, w)
                job.shared = True
            go.append(job)
            running += 1
    for job in go:
        threading.Thread(target=job._run, args=job.args, daemon=True).start()


def get(job_id: str) -> Job | None:
    with JOBS_LOCK:
        return JOBS.get(job_id)
