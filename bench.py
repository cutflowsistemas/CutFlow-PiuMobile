"""Mede o encaixe de um projeto gravado, para comparar versões do motor.

    py -3 bench.py                                  # todos os projetos em data/
    py -3 bench.py data/project_x.json --seconds 60 --cs 1
    py -3 bench.py --repeticoes 3 --salvar antes.json
    py -3 bench.py --repeticoes 3 --comparar antes.json

Só lê os projetos. Para cada grupo (material · espessura) mostra chapas usadas,
comprimento usado na última chapa e o aproveitamento efetivo: área das peças
dividida pela área realmente consumida (chapas cheias + trecho usado da última).

O motor é sorteado e limitado por tempo, então duas execuções iguais não dão o
mesmo número. Para comparar antes e depois de uma mudança, use `--repeticoes 3`
(ou mais): o relatório usa a mediana e mostra a dispersão.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys
import time

import engine
import store

MEDIR = ("efetivo", "bruto", "chapas", "ultima_mm", "fora", "segundos", "iters")


def groups_of(doc: dict) -> dict:
    out = {}
    sizes = doc.get("groups") or {}
    for p in doc.get("parts") or []:
        if not p.get("on"):
            continue
        key = "%s · %s mm" % (p["mat"], p["th"])
        size = sizes.get(key) or {"w": 3000, "h": 1500}
        g = out.setdefault(key, {"w": size["w"], "h": size["h"], "items": []})
        for _ in range(int(p["qty"])):
            g["items"].append({
                "id": p["id"], "rings": p["rings"], "area": p["A"],
                "mirror": bool(p.get("mirror")), "rot": p.get("rot", "auto"), "gid": p.get("groupId") or "",
            })
    return out


def measure(path: str, args) -> list:
    doc = json.load(open(path, encoding="utf-8"))
    groups = groups_of(doc)
    if not groups:
        return []
    payload = {"gap": args.gap, "mar": args.mar, "rot": args.rot, "cs": args.cs, "seconds": args.seconds, "groups": groups}
    t0 = time.time()
    res = engine.nest_all(payload, args.workers)
    took = time.time() - t0
    rows = []
    for key, g in groups.items():
        r = res[key]
        n = len(r["sheets"])
        placed = {}
        for sh in r["sheets"]:
            for q in sh:
                placed[q["id"]] = placed.get(q["id"], 0) + 1
        area_of = {i["id"]: i["area"] for i in g["items"]}
        area = sum(area_of[i] * c for i, c in placed.items())
        last = r["extent"][-1] if r["extent"] else 0
        consumed = (max(0, n - 1) * g["w"] + last) * g["h"]
        rows.append({
            "grupo": key, "pecas": len(g["items"]), "fora": len(r["fail"]), "chapas": n, "ultima_mm": last,
            "bruto": area / (n * g["w"] * g["h"]) * 100 if n else 0.0,
            "efetivo": area / consumed * 100 if consumed else 0.0,
            "iters": r.get("iters", 0), "segundos": took, "motor": r.get("engine", "?"),
        })
    return rows


def _medianas(corridas: list) -> list:
    """Junta as repetições de um arquivo: mediana de cada número, por grupo."""
    por_grupo: dict = {}
    for rows in corridas:
        for r in rows:
            por_grupo.setdefault(r["grupo"], []).append(r)
    out = []
    for grupo, rs in por_grupo.items():
        row = dict(rs[0])
        for campo in MEDIR:
            vals = [r[campo] for r in rs]
            row[campo] = statistics.median(vals)
            row[campo + "_min"], row[campo + "_max"] = min(vals), max(vals)
        row["repeticoes"] = len(rs)
        out.append(row)
    return out


def _linha(r: dict) -> str:
    spread = ""
    if r.get("repeticoes", 1) > 1 and r["efetivo_max"] - r["efetivo_min"] >= 0.05:
        spread = " (%.1f a %.1f)" % (r["efetivo_min"], r["efetivo_max"])
    return "  %-22s %3d peças  %g chapa(s)  última %4.0f mm  efetivo %5.1f%%%s  bruto %5.1f%%  fora %g" % (
        r["grupo"], r["pecas"], r["chapas"], r["ultima_mm"], r["efetivo"], spread, r["bruto"], r["fora"])


def _comparar(antes: dict, agora: dict) -> None:
    print("\nAntes → agora (aproveitamento efetivo, chapas, última chapa):")
    for caso, rows in agora.items():
        base = {r["grupo"]: r for r in antes.get(caso, [])}
        for r in rows:
            b = base.get(r["grupo"])
            if not b:
                print("  %-22s %-22s  (sem base)" % (os.path.basename(caso), r["grupo"]))
                continue
            d = r["efetivo"] - b["efetivo"]
            print("  %-20s %-20s %5.1f%% → %5.1f%%  (%+.1f)   chapas %g → %g   última %4.0f → %4.0f mm" % (
                os.path.basename(caso)[:20], r["grupo"][:20], b["efetivo"], r["efetivo"], d,
                b["chapas"], r["chapas"], b["ultima_mm"], r["ultima_mm"]))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # console do Windows em cp1252
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--cs", type=float, default=2, help="resolução da grade em mm")
    ap.add_argument("--gap", type=float, default=4)
    ap.add_argument("--mar", type=float, default=5)
    ap.add_argument("--rot", type=int, default=-1, help="-1 = livre 360°")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--repeticoes", type=int, default=1, help="execuções por projeto; o relatório usa a mediana")
    ap.add_argument("--salvar", help="grava os números deste run num JSON, para comparar depois")
    ap.add_argument("--comparar", help="JSON de um run anterior: imprime a tabela antes → agora")
    args = ap.parse_args()
    files = args.files or sorted(glob.glob(str(store.data_dir() / "project_*.json")))
    if not files:
        print("Nenhum projeto para medir. Passe os arquivos ou grave um projeto em data/.")
        return
    agora: dict = {}
    for path in files:
        corridas = [rows for rows in (measure(path, args) for _ in range(max(1, args.repeticoes))) if rows]
        if not corridas:
            continue
        rows = _medianas(corridas)
        agora[path] = rows
        print("%s  (motor %s, pedido %.0f s, levou %.0f s, grade %g mm, espaço %g, margem %g, %d núcleos, %d execução(ões))" % (
            os.path.basename(path), rows[0]["motor"], args.seconds, rows[0]["segundos"], args.cs, args.gap,
            args.mar, args.workers, args.repeticoes))
        for r in rows:
            print(_linha(r))
    if args.salvar:
        json.dump(agora, open(args.salvar, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("\nGravado em %s" % args.salvar)
    if args.comparar:
        _comparar(json.load(open(args.comparar, encoding="utf-8")), agora)


if __name__ == "__main__":
    main()
