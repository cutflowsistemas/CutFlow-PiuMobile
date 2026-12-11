"""Mede o custo do Monitoramento nesta máquina, com o histórico cheio. Não toca nos dados reais.

    py -3 local/monitoramento/bench_monitoramento.py                 # 10 min parado + 3 min com uma tela
    py -3 local/monitoramento/bench_monitoramento.py --minutos 1 --com-tela 1

Metas: responder o ao-vivo em menos de 5 ms (p95), menos de 1% da CPU total e menos de 30 MB a mais que o servidor
sem o módulo. A primeira parte roda neste processo, com o leitor de verdade; a segunda sobe dois servidores em pastas
temporárias (um sem módulo e um só com o Monitoramento) e acompanha os dois por fora.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
META_MS, META_CPU, META_MB = 5.0, 1.0, 30.0
CHEIO = 0.89   # logo abaixo da poda (90% do teto): o maior arquivo que o módulo lê
ROTAS = ["/api/eu", "/api/store", "/api/presence", "/api/history", "/api/modules", "/api/project/:id", "/api/eps",
         "/api/nest/poll/:id"] + ["/api/local/demandas/rota%02d" % i for i in range(12)]


def p(valores, q):
    v = sorted(valores)
    return v[min(len(v) - 1, int(len(v) * q / 100))]


def mede(funcao, vezes):
    tempos = []
    for _ in range(vezes):
        a = time.perf_counter()
        funcao()
        tempos.append((time.perf_counter() - a) * 1000)
    return statistics.median(tempos), p(tempos, 95)


# ---------- histórico cheio ----------

def _minuto(t, rotas, faixas):
    tempos = {"GET %s" % r: [{20 + k: 12 for k in range(faixas)}, 12 * faixas, 0] for r in ROTAS[:rotas]}
    par = [23.4, 61.2]
    return {"n": 60, "cpu": par, "mem": par, "rede_in": [90210.4, 801233.1], "rede_out": [8278.6, 108171.6],
            "disco_le": [41606.7, 1031264.6], "disco_grava": [438192.7, 5963958.3], "telas": 4, "t": t, "vida": "9f2c41d0a7be",
            "req": 312, "erros": 0, "rotas": tempos, "api": [1204.5, 312], "store_lento": False, "srv": 31457280, "av": 0.9,
            "disco": [157936091136, 238992486400]}


def _grava(caminho, teto, linha_de, passo_ms, agora):
    """Linhas para trás no tempo até encher CHEIO do teto; devolve (linhas, bytes)."""
    linhas, total, t = [], 0, agora
    while True:
        texto = json.dumps(linha_de(t), separators=(",", ":")) + "\n"
        if total + len(texto) > teto * CHEIO:
            break
        linhas.append(texto)
        total += len(texto)
        t -= passo_ms
    caminho.write_text("".join(reversed(linhas)), encoding="utf-8", newline="\n")
    return len(linhas), total


def historico_cheio(pasta: Path, tetos: dict) -> None:
    agora = int(time.time() * 1000)
    destino = pasta / "monitoramento"
    destino.mkdir(parents=True)
    fim = agora - agora % 60_000 - 60_000
    receitas = {
        "minutos": (lambda t: _minuto(t, 20, 10), 60_000),
        "horas": (lambda t: _minuto(t - t % 3_600_000, 16, 20), 3_600_000),
        "batimentos": (lambda t: {"t": t, "tipo": "batimento", "vida": "9f2c41d0a7be", "sono": 10 ** 10}, 60_000),
        "alertas": (lambda t: {"evento": "fechou", "id": "9f2c41d0a7be-%d" % (t % 10 ** 6), "t": t, "motivo": "voltou ao normal"},
                    600_000),
    }
    for nome, (linha, passo) in receitas.items():
        n, total = _grava(destino / (nome + ".jsonl"), tetos[nome], linha, passo, fim)
        print("  %-11s %6d linhas, %5.2f MiB (teto %.2f)" % (nome, n, total / 2 ** 20, tetos[nome] / 2 ** 20))


# ---------- parte 1: neste processo ----------

def no_processo(pasta: Path) -> dict:
    os.environ["NEST_DATA"] = str(pasta)
    sys.path[:0] = [str(ROOT), str(HERE)]
    import api
    import monitoramento_dados as md
    import server
    from monitoramento_coleta import leitor
    from monitoramento_coletor import Coletor
    from monitoramento_gancho import Medidor

    relogio = [time.monotonic()]
    medidor = Medidor()
    coletor = Coletor(leitor(), server._nucleo(), relogio=lambda: relogio[0], medidor=medidor, dados=md.Dados())
    inicio = time.perf_counter()
    coletor.abrir_registros()
    saida = {"partida_ms": (time.perf_counter() - inicio) * 1000}
    coletor.passo_lento()
    coletor.passo_processos()

    def pedidos():
        for aba in range(5):
            medidor.observar("POST", "/api/presence", 200, 2.0, 100, "192.0.2.%d" % aba, "completo", "Mozilla/5.0 Android",
                             "tela-de-teste-%04d" % aba)
        for i, rota in enumerate(ROTAS):
            medidor.observar("GET", rota.replace(":id", "abc123"), 200, 1.0 + i, 500, "192.0.2.1", "completo", "Mozilla/5.0", None)

    voltas = []
    for _ in range(900):
        pedidos()
        relogio[0] += 1.0
        a = time.perf_counter()
        coletor.passo()
        voltas.append((time.perf_counter() - a) * 1000)
    saida["volta_rapida"] = (statistics.median(voltas), p(voltas, 95))
    saida["volta_processos"] = mede(lambda: (relogio.__setitem__(0, relogio[0] + 1), coletor.passo_processos()), 100)
    saida["volta_lenta"] = mede(coletor.passo_lento, 5)

    api._COLETOR = coletor
    dono = {"papel": "maquina"}
    seq = coletor.ao_vivo(0)["seq"]

    def pede(rota):
        return json.dumps(api.handle("GET", rota, {}, dono), ensure_ascii=False).encode("utf-8")

    saida["ao_vivo"] = mede(lambda: pede("ao-vivo/%d" % (seq - 1)), 1000)
    saida["ao_vivo_bytes"] = len(pede("ao-vivo/%d" % (seq - 1)))
    saida["primeira_carga"] = mede(lambda: pede("ao-vivo/0"), 50)
    saida["primeira_bytes"] = len(pede("ao-vivo/0"))
    for periodo in ("15min", "1h", "24h", "7d"):
        saida["historico_" + periodo] = mede(lambda: pede("historico/" + periodo), 5)

    def fecha_minuto():
        relogio[0] += 61.0
        coletor.passo_gravar()

    coletor.passo_gravar()
    saida["gravar_minuto"] = mede(fecha_minuto, 5)
    a = time.perf_counter()
    for _ in range(20000):
        medidor.observar("GET", "/api/eu", 200, 3.0, 100, "192.0.2.1", "completo", "Mozilla/5.0", None)
    saida["observar_us"] = (time.perf_counter() - a) / 20000 * 1e6
    coletor.parar()
    return saida


# ---------- parte 2: dois servidores, vistos de fora ----------

class Memoria(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("falhas", ctypes.c_uint32)] + [
        (n, ctypes.c_size_t) for n in ("pico_ws", "ws", "q1", "q2", "q3", "q4", "paginacao", "pico_paginacao", "privada")]


def uso(pid: int, leitor) -> tuple:
    """(segundos de CPU, memória privada em uso, memória privada reservada) do processo."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.OpenProcess(0x1000, False, pid))   # só consulta limitada
    if not h.value:
        raise OSError("não consegui consultar o processo %d" % pid)
    try:
        tempos = [ctypes.c_ulonglong() for _ in range(4)]
        k.GetProcessTimes(h, *[ctypes.byref(t) for t in tempos])
        m = Memoria()
        m.cb = ctypes.sizeof(m)
        k.K32GetProcessMemoryInfo(h, ctypes.byref(m), m.cb)
    finally:
        k.CloseHandle(h)
    em_uso = next(x["memoria"] for x in leitor.processos() if x["pid"] == pid)
    return (tempos[2].value + tempos[3].value) / 1e7, em_uso, m.privada


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pede_http(base, caminho, corpo=None, cab=None) -> bytes:
    r = urllib.request.Request(base + caminho, data=None if corpo is None else json.dumps(corpo).encode(), headers=cab or {})
    with urllib.request.urlopen(r, timeout=10) as f:
        return f.read()


def sobe(nome: str, dados: Path, modulos: Path):
    porta = porta_livre()
    codigo = "import sys; sys.path.insert(0, sys.argv[1]); import server; server.PORT = int(sys.argv[2]); server.main()"
    env = dict(os.environ, NEST_DATA=str(dados), NEST_LOCAL="1", NEST_LOCAL_DIR=str(modulos), PYTHONDONTWRITEBYTECODE="1")
    env.pop("NEST_MODULES", None)
    env.pop("NEST_HOSTS", None)
    comeco = time.perf_counter()
    proc = subprocess.Popen([sys.executable, "-c", codigo, str(ROOT), str(porta)], env=env, cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % porta
    for _ in range(300):
        try:
            pede_http(base, "/api/eu")
            return proc, base, (time.perf_counter() - comeco) * 1000
        except OSError:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("o servidor %s não subiu" % nome)


def acompanha(processos, leitor, minutos, tela=None) -> dict:
    """CPU (% da máquina) e maior memória de cada processo durante `minutos`. Com `tela`, faz o que a tela mais pesada
    faz: o ao-vivo a cada 1 s, a presença a cada 5 s e o histórico de 24 h a cada 60 s."""
    antes = {n: uso(x.pid, leitor) for n, x in processos.items()}
    maior = {n: list(v[1:]) for n, v in antes.items()}
    comeco = time.monotonic()
    seq, volta, idas = 0, 0, []
    while time.monotonic() - comeco < minutos * 60:
        if tela:
            a = time.perf_counter()
            corpo = pede_http(tela, "/api/local/monitoramento/ao-vivo/%d" % seq)
            idas.append((time.perf_counter() - a) * 1000)
            seq = json.loads(corpo)["seq"]
            if volta % 5 == 0:
                pede_http(tela, "/api/presence", {"tab": "tela-do-bench-000001"}, {"X-Tab": "tela-do-bench-000001"})
            if volta % 60 == 0:
                pede_http(tela, "/api/local/monitoramento/historico/24h")
        volta += 1
        time.sleep(max(0.0, comeco + volta - time.monotonic()))
        if volta % 10 == 0:
            for n, x in processos.items():
                agora = uso(x.pid, leitor)
                maior[n] = [max(maior[n][0], agora[1]), max(maior[n][1], agora[2])]
    passou = time.monotonic() - comeco
    out = {}
    for n, x in processos.items():
        agora = uso(x.pid, leitor)
        out[n] = {"cpu": 100 * (agora[0] - antes[n][0]) / (passou * os.cpu_count()),
                  "em_uso": max(maior[n][0], agora[1]), "reservada": max(maior[n][1], agora[2])}
    out["idas"] = idas
    return out


def meta(nome, valor, limite, unidade) -> str:
    return "%-52s %8.2f %-3s meta < %g  %s" % (nome, valor, unidade, limite, "ATINGIDA" if valor < limite else "NÃO ATINGIDA")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutos", type=float, default=10.0, help="medição dos servidores sem tela aberta")
    ap.add_argument("--com-tela", type=float, default=3.0, help="medição com uma tela pedindo a cada segundo")
    a = ap.parse_args()
    if os.name != "nt":
        print("bench do Monitoramento: só no Windows")
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    base = Path(tempfile.mkdtemp(prefix="nest-bench-mon-"))
    processos = {}
    try:
        sys.path[:0] = [str(ROOT), str(HERE)]
        import monitoramento_dados as md
        from monitoramento_coleta import leitor
        print("histórico cheio:", flush=True)
        cheio = base / "cheio"
        historico_cheio(cheio, md.TETOS)
        for nome in ("dados-processo", "dados-com"):
            shutil.copytree(cheio, base / nome)
        so_ele = base / "modulos-com" / "monitoramento"
        shutil.copytree(HERE, so_ele, ignore=shutil.ignore_patterns("__pycache__", "test_*"))
        (base / "modulos-sem").mkdir()

        r = no_processo(base / "dados-processo")
        print("\nneste processo (900 amostras, histórico cheio):")
        print(meta("ao-vivo incremental, handle + JSON (p95)", r["ao_vivo"][1], META_MS, "ms"))
        print("  mediana %.2f ms, %d bytes por pedido" % (r["ao_vivo"][0], r["ao_vivo_bytes"]))
        for chave, nome in (("primeira_carga", "primeira carga, 900 amostras (%d bytes)" % r["primeira_bytes"]),
                            ("volta_rapida", "volta da coleta de 1 s"), ("volta_processos", "leitura dos processos"),
                            ("volta_lenta", "volta lenta de 30 s"), ("gravar_minuto", "gravação do minuto"),
                            ("historico_15min", "historico/15min"), ("historico_1h", "historico/1h"),
                            ("historico_24h", "historico/24h"), ("historico_7d", "historico/7d")):
            print("  %-50s mediana %8.2f ms   p95 %8.2f ms" % (nome, *r[chave]))
        print("  partida (ler o histórico gravado) %.0f ms" % r["partida_ms"])
        print("  observador por pedido %.1f µs" % r["observar_us"])

        so_leitor = leitor()
        shutil.copytree(cheio, base / "dados-sem")
        sem, url_sem, partida_sem = sobe("sem módulo", base / "dados-sem", base / "modulos-sem")
        processos["sem"] = sem
        com, url_com, partida_com = sobe("com o módulo", base / "dados-com", base / "modulos-com")
        processos["com"] = com
        pede_http(url_com, "/api/local/monitoramento/ao-vivo/0")   # prova que o módulo está no ar
        print("\ndois servidores (primeira resposta: sem %.0f ms, com %.0f ms)" % (partida_sem, partida_com))
        time.sleep(20)   # a partida não entra na conta
        for titulo, minutos, tela in (("sem tela aberta", a.minutos, None), ("com uma tela aberta em 24 h", a.com_tela, url_com)):
            if minutos <= 0:
                continue
            m = acompanha(processos, so_leitor, minutos, tela)
            mib = 2 ** 20
            print("\n%s, %g min:" % (titulo, minutos))
            for n in ("sem", "com"):
                print("  %-4s CPU %.3f%% da máquina | memória em uso %.1f MiB | reservada %.1f MiB"
                      % (n, m[n]["cpu"], m[n]["em_uso"] / mib, m[n]["reservada"] / mib))
            print(meta("CPU a mais com o módulo", m["com"]["cpu"] - m["sem"]["cpu"], META_CPU, "%"))
            print(meta("memória em uso a mais (maior leitura)", (m["com"]["em_uso"] - m["sem"]["em_uso"]) / mib, META_MB, "MiB"))
            print(meta("memória reservada a mais (maior leitura)", (m["com"]["reservada"] - m["sem"]["reservada"]) / mib,
                       META_MB, "MiB"))
            if m["idas"]:   # inclui abrir a conexão; a meta de 5 ms é a do handle, medida acima
                print("  ao-vivo ida e volta neste computador: mediana %.2f ms   p95 %.2f ms"
                      % (statistics.median(m["idas"]), p(m["idas"], 95)))

        idas = {"sem": [], "com": []}
        for _ in range(1000):
            for n, url in (("sem", url_sem), ("com", url_com)):
                t = time.perf_counter()
                pede_http(url, "/api/eu")
                idas[n].append((time.perf_counter() - t) * 1000)
        print("\nGET /api/eu, 1000 vezes em cada:")
        for n in ("sem", "com"):
            print("  %-4s mediana %.2f ms   p95 %.2f ms" % (n, statistics.median(idas[n]), p(idas[n], 95)))
        print("  (o processador filho do PowerShell, que lê os discos a cada 10 min, não entra na CPU acima)")
        return 0
    finally:
        for x in processos.values():
            x.kill()
            x.wait(10)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
