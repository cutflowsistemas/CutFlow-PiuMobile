"""Comandos de qualidade do CutFlow (regra em docs/QUALIDADE.md). Só biblioteca padrão + requirements-dev.txt.

    py -3 qa.py unit | js | lint | cover | all
    py -3 qa.py mutate [arquivo ...] [-j N]

unit/cover rodam o núcleo (tests/) e todo módulo em local/ que tenha api.py (o que não está no Git só existe na
máquina de quem desenvolve). mutate usa o motor de mutação do mutmut numa cópia do projeto, nunca nos arquivos
de verdade, e grava o resultado em .qa/mutacao.json.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".qa"
PY = sys.executable
META = 80.0   # % mínimo de cobertura de linhas e de mutação no escopo crítico (docs/QUALIDADE.md)

# Escopo crítico: arquivo -> (testes que o exercitam, funções a mutar ou None = arquivo inteiro).
# Os testes de cada alvo são os rápidos e diretos: o mutante roda contra eles, não contra a suíte inteira.
CRITICO = {
    "licenca.py": (["tests/test_licenca.py"], None),
    "assinatura.py": (["tests/test_licenca.py", "tests/test_modpack.py"], None),
    "modpack.py": (["tests/test_modpack.py"], None),
    "backup.py": (["tests/test_backup.py"], None),
    "server.py": (["tests/test_operador.py", "tests/test_rede.py", "tests/test_security.py", "tests/test_store.py",
                   "tests/test_local_modules.py",
                   "local/custos/test_custos_gate.py"],
                  ["_pin_ok", "_pin_novo", "net_config", "net_save", "sessions_load", "check_pin", "session_ok",
                   "_sess", "_operador_ok", "_auth_ok", "end_headers", "_static", "_local_static", "backup_loop",
                   "log_message"]),
    "store.py": (["tests/test_store.py"], ["_append_many", "read_history"]),
    "engine.py": (["tests/test_engine_queue.py"], ["_pump"]),
    "local/producao/producao_calc.py": (["local/producao/test_producao_chapa.py", "local/producao/test_producao_api.py",
                                         "tests/test_tempo_real_equiv.py"], None),
    "local/producao/api.py": (["local/producao/test_producao_api.py", "local/producao/test_producao_chapa.py",
                               "local/producao/test_producao_operador.py"], None),
    "local/custos/custos_calc.py": (["local/custos/test_custos_calc.py", "tests/test_tempo_real_equiv.py"], None),
    "local/custos/api.py": (["local/custos/test_custos_gate.py"], None),
    "local/indicadores/indicadores_calc.py": (["local/indicadores/test_indicadores_calc.py", "tests/test_tempo_real_equiv.py"], None),
    "local/indicadores/api.py": (["local/indicadores/test_indicadores_gate.py", "local/indicadores/test_indicadores_api.py"], None),
}
# alvos de módulos que só existem nesta máquina (fora do Git): local/qa_local.json, no mesmo formato
_extra = ROOT / "local" / "qa_local.json"
if _extra.is_file():
    CRITICO.update({k: tuple(v) for k, v in json.loads(_extra.read_text(encoding="utf-8")).items()})
# o que não entra na cópia usada pela mutação (pesado ou fora do código)
NAO_COPIA = {".git", ".qa", "data", "node_modules", "graphify-out", "build", "target", "out", "docs", "__pycache__",
             "AUDITORIA_COMERCIAL", ".mutmut-cache", ".claude"}


def modulos() -> list:
    return sorted(p for p in (ROOT / "local").glob("*") if (p / "api.py").is_file())


def suites() -> list:
    """[(rótulo, argumentos do unittest)]: núcleo + um por módulo."""
    out = [("tests", ["discover", "-s", "tests"])]
    out += [(m.name, ["discover", "-s", str(m.relative_to(ROOT)), "-p", "test_*.py"]) for m in modulos()]
    return out


def run(cmd, **kw) -> int:
    print("$", " ".join(map(str, cmd)), flush=True)
    return subprocess.call(cmd, cwd=kw.pop("cwd", ROOT), **kw)


def env_utf8(extra=None) -> dict:
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **(extra or {})}


# ---------- unit / lint / js ----------

def cmd_unit(_a) -> int:
    falhas = [nome for nome, args in suites() if run([PY, "-m", "unittest", *args], env=env_utf8())]
    print("unit:", "OK" if not falhas else "FALHOU em " + ", ".join(falhas))
    return 1 if falhas else 0


def cmd_lint(_a) -> int:
    return run([PY, "-m", "ruff", "check", "."])


def cmd_js(_a) -> int:
    node = shutil.which("node")
    if not node:
        print("js: node não encontrado")
        return 1
    arquivos = [ROOT / "app.js", *sorted((ROOT / "desktop").glob("*.js")), *sorted((ROOT / "editor").glob("*.js")),
                *[f for m in modulos() for f in sorted(m.glob("*.js"))]]
    erro = sum(run([node, "--check", str(f)]) != 0 for f in arquivos)
    tem_jsdom = subprocess.call([node, "-e", "require.resolve('jsdom')"], cwd=ROOT,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    checks = ["tests/sketch_check.js"] + (["tests/backup_ui_check.js", "tests/e2e_jsdom.js", "tests/editor_ui_check.js",
                                           "tests/editor_e2e.js", "tests/producao_check.js"] if tem_jsdom else [])
    if not tem_jsdom:
        print("js: jsdom não encontrado (NODE_PATH); checks de tela pulados")
    for c in checks:
        try:   # check travado vira falha; sem limite, o qa.py esperava para sempre
            p = subprocess.run([node, c], cwd=ROOT, env={**os.environ, "PYTHON": PY}, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=JS_TIMEOUT)
        except subprocess.TimeoutExpired:
            print("%s: FALHOU (passou de %d s)" % (c, JS_TIMEOUT))
            erro += 1
            continue
        falhas = [ln for ln in (p.stdout + p.stderr).splitlines() if ln.startswith("FAIL")]
        ok = p.returncode == 0 and not falhas
        print("%s: %s" % (c, "OK" if ok else "FALHOU (%d) %s" % (p.returncode, " | ".join(falhas[:5]))))
        erro += not ok
    return 1 if erro else 0


# ---------- cobertura ----------

def critico_existente() -> list:
    return [f for f in CRITICO if (ROOT / f).is_file()]


def cmd_cover(a) -> int:
    OUT.mkdir(exist_ok=True)
    env = env_utf8({"COVERAGE_FILE": str(OUT / ".coverage")})
    for f in OUT.glob(".coverage*"):
        f.unlink()
    falhou = [nome for nome, args in suites()
              if run([PY, "-m", "coverage", "run", "-p", "--branch", "--rcfile", str(ROOT / ".coveragerc"),
                      "-m", "unittest", *args], env=env)]
    run([PY, "-m", "coverage", "combine", "--rcfile", str(ROOT / ".coveragerc")], env=env)
    run([PY, "-m", "coverage", "report", "--rcfile", str(ROOT / ".coveragerc"), "--skip-empty"], env=env)
    run([PY, "-m", "coverage", "json", "--rcfile", str(ROOT / ".coveragerc"), "-q", "-o", str(OUT / "cobertura.json")], env=env)
    dados = json.loads((OUT / "cobertura.json").read_text(encoding="utf-8"))["files"]
    por_nome = {Path(k).resolve(): v["summary"] for k, v in dados.items()}
    print("\nEscopo crítico (meta %.0f%% de linhas):" % META)
    abaixo = []
    for f in critico_existente():
        s = por_nome.get((ROOT / f).resolve())
        if s is None:
            print("  %-42s sem dados" % f)
            abaixo.append(f)
            continue
        linhas = 100.0 * s["covered_lines"] / max(1, s["num_statements"])
        ramos = 100.0 * s.get("covered_branches", 0) / max(1, s.get("num_branches", 0)) if s.get("num_branches") else 100.0
        print("  %-42s linhas %5.1f%%  branches %5.1f%%" % (f, linhas, ramos))
        if linhas < META:
            abaixo.append(f)
    if falhou:
        print("cover: testes falharam em " + ", ".join(falhou))
    if abaixo:
        print("cover: abaixo da meta: " + ", ".join(abaixo))
    return 1 if falhou or (abaixo and a.estrito) else 0


# ---------- mutação ----------

def _linhas_das_funcoes(src: str, nomes) -> set | None:
    if not nomes:
        return None
    linhas = set()
    for no in ast.walk(ast.parse(src)):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and no.name in nomes:
            linhas.update(range(no.lineno, no.end_lineno + 1))
    return linhas


def _copia(destino: Path) -> Path:
    shutil.copytree(ROOT, destino, ignore=lambda d, nomes: [n for n in nomes if n in NAO_COPIA or n.endswith(".cfmod")])
    return destino


def _testa(copia: Path, testes) -> tuple:
    """(ok, segundos). Cada arquivo de teste roda no próprio processo, a partir da raiz da cópia."""
    t0 = time.monotonic()
    for t in testes:
        d, n = os.path.split(t)
        p = subprocess.run([PY, "-m", "unittest", "discover", "-s", d, "-p", n], cwd=copia, env=env_utf8(),
                           capture_output=True, timeout=MUT_TIMEOUT)
        if p.returncode:
            return False, time.monotonic() - t0
    return True, time.monotonic() - t0


MUT_TIMEOUT = 600
JS_TIMEOUT = 900   # por check de tela (jsdom)


def cmd_mutate(a) -> int:
    import mutmut   # dev: requirements-dev.txt
    alvos = a.arquivos or critico_existente()
    desconhecidos = [f for f in alvos if f not in CRITICO]
    if desconhecidos:
        print("mutate: sem testes definidos em CRITICO para " + ", ".join(desconhecidos))
        return 2
    OUT.mkdir(exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="cutflow-mut-"))
    copias = [_copia(base / ("w%d" % i)) for i in range(a.j)]
    relatorio, total_ok = {}, True
    try:
        for alvo in alvos:
            testes, funcoes = CRITICO[alvo]
            if a.funcoes:   # só as funções alteradas: minutos em vez de horas
                funcoes = a.funcoes
                if not _linhas_das_funcoes((ROOT / alvo).read_text(encoding="utf-8"), funcoes):
                    print("mutate: nenhuma função %s em %s" % (", ".join(funcoes), alvo))
                    relatorio[alvo] = {"erro": "funções não encontradas"}
                    total_ok = False
                    continue
            ok, seg = _testa(copias[0], testes)
            if not ok:
                print("%s: testes já falham sem mutação; alvo pulado" % alvo)
                relatorio[alvo] = {"erro": "testes falham sem mutação"}
                total_ok = False
                continue
            global MUT_TIMEOUT
            MUT_TIMEOUT = max(30, int(seg * 5) + 10)
            src = (ROOT / alvo).read_text(encoding="utf-8")
            faixa = _linhas_das_funcoes(src, funcoes)
            ids = [m for m in mutmut.list_mutations(mutmut.Context(source=src, filename=alvo))
                   if faixa is None or m.line_number + 1 in faixa]   # line_number do mutmut começa em 0
            livres = list(copias)
            from threading import Lock
            trava = Lock()

            def um(mid):
                with trava:
                    w = livres.pop()
                novo, n = mutmut.mutate(mutmut.Context(source=src, mutation_id=mid, filename=alvo))
                arq = w / alvo
                try:
                    if n == 0 or novo == src:
                        return mid, "invalido"
                    arq.write_text(novo, encoding="utf-8")
                    try:
                        vivo, _ = _testa(w, testes)
                        return mid, "sobreviveu" if vivo else "morto"
                    except subprocess.TimeoutExpired:
                        return mid, "timeout"
                finally:
                    arq.write_text(src, encoding="utf-8")
                    with trava:
                        livres.append(w)

            t0 = time.monotonic()
            res = []
            with cf.ThreadPoolExecutor(a.j) as ex:
                for mid, st in ex.map(um, ids):
                    res.append((mid, st))
            cont = {k: sum(1 for _, s in res if s == k) for k in ("morto", "timeout", "sobreviveu", "invalido")}
            validos = cont["morto"] + cont["timeout"] + cont["sobreviveu"]
            nota = 100.0 * (cont["morto"] + cont["timeout"]) / validos if validos else 100.0
            sobre = []
            for mid, st in res:
                if st == "sobreviveu":
                    novo, _ = mutmut.mutate(mutmut.Context(source=src, mutation_id=mid, filename=alvo))
                    a_ln = src.splitlines()[mid.line_number]
                    b_ln = novo.splitlines()[mid.line_number] if mid.line_number < len(novo.splitlines()) else ""
                    sobre.append({"linha": mid.line_number + 1, "antes": a_ln.strip(), "depois": b_ln.strip()})
            relatorio[alvo] = {**cont, "pontuacao": round(nota, 1), "segundos": round(time.monotonic() - t0),
                               "sobreviventes": sobre}
            print("%-42s mutantes %4d  mortos %4d  timeout %3d  sobreviventes %3d  inválidos %3d  -> %5.1f%%"
                  % (alvo, len(ids), cont["morto"], cont["timeout"], cont["sobreviveu"], cont["invalido"], nota), flush=True)
            if nota < META:
                total_ok = False
    finally:
        shutil.rmtree(base, ignore_errors=True)
    destino = OUT / ("mutacao.json" if not a.arquivos else "mutacao-parcial.json")
    destino.write_text(json.dumps(relatorio, ensure_ascii=False, indent=1), encoding="utf-8")
    print("relatório:", destino)
    return 0 if total_ok else 1


def cmd_all(a) -> int:
    return max(cmd_lint(a), cmd_js(a), cmd_unit(a), cmd_cover(a))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # console do Windows em cp1252
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["unit", "js", "lint", "cover", "mutate", "all"])
    ap.add_argument("arquivos", nargs="*", help="mutate: arquivos do escopo crítico (padrão: todos)")
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 1), help="mutate: processos em paralelo")
    ap.add_argument("--funcoes", type=lambda s: [x for x in s.split(",") if x.strip()], default=None,
                    help="mutate: só estas funções (separadas por vírgula), em vez do escopo do CRITICO")
    ap.add_argument("--estrito", action="store_true", help="cover: falha se o escopo crítico ficar abaixo da meta")
    a = ap.parse_args()
    return {"unit": cmd_unit, "js": cmd_js, "lint": cmd_lint, "cover": cmd_cover, "mutate": cmd_mutate, "all": cmd_all}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
