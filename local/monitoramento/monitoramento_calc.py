"""Cálculos puros do Monitoramento: nada aqui lê arquivo, relógio ou sistema.

Regras documentadas no CONTRATO.md. None é "sem leitura" e nunca vira zero.
"""

from __future__ import annotations

import math
import re
import time
from bisect import bisect_left

DT_MIN, DT_MAX = 0.2, 10.0   # intervalo (s) em que uma taxa é confiável
MEDIA_CPU_S = 60
MEDIA_CPU_MIN = 5             # leituras mínimas para a média do último minuto
AVALIADO_MIN = 50             # pontos mínimos para dar a nota
LIMITES = {"cpu": 85.0, "memoria": 90.0, "disco": 90.0, "api": 300.0, "sinal": 2.0}   # iguais aos das regras de alerta
FOLGA_BACKUP_S = 3600
PEDIDOS_MIN = 20              # menos que isso não dá percentil
BATIMENTOS_MIN = 20           # esperados em 5 min para julgar o sinal de um aparelho
BATIMENTO_S = 5               # o /api/presence de cada tela visível

# ---------- disponibilidade ----------

BURACO_MS = 150_000          # batimento a cada 60 s: mais que isso sem nenhum é um buraco
REINICIO_MAX_MS = 900_000    # parada limpa com volta até aqui é reinício; depois, desligado de propósito
DIAS_NO_AR = 30
PIOR_DIA = ("queda", "lento", "reinicio")
TEXTO_FORA = {"queda": "fora do ar", "reinicio": "reiniciado", "desligado": "desligado de propósito"}


def duracao_texto(s) -> str:
    s = int(s)
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min" % (s // 60)
    return "%d h %d min" % (s // 3600, s % 3600 // 60) if s % 3600 // 60 else "%d h" % (s // 3600)


def dia_de(ms) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))


def interrupcoes(registros) -> list:
    """Buracos entre batimentos, lidos na ordem em que foram gravados: queda, reinício ou desligado de propósito."""
    out, antes, parada = [], None, None
    for r in registros:
        if r["tipo"] == "parada":
            if antes and r["vida"] == antes["vida"]:
                parada = r
            continue
        if antes is not None and r["t"] >= antes["t"]:   # relógio que voltou não vira buraco
            if r["tipo"] == "inicio":
                if parada:
                    tipo = "reinicio" if r["t"] - parada["t"] <= REINICIO_MAX_MS else "desligado"
                    out.append({"de": parada["t"], "ate": r["t"], "tipo": tipo, "suspenso": False})
                else:
                    out.append({"de": antes["t"], "ate": r["t"], "tipo": "queda", "suspenso": False})
            elif r["t"] - antes["t"] > BURACO_MS:
                dormiu = r.get("sono", 0) - antes.get("sono", 0) >= (r["t"] - antes["t"]) / 2
                out.append({"de": antes["t"], "ate": r["t"], "tipo": "queda", "suspenso": dormiu})
        antes, parada = r, None
    return out


def _dias_atras(agora_ms, n) -> list:
    """[(data, começo ms)] dos últimos n dias, o mais antigo primeiro (meio-dia evita o horário de verão)."""
    hoje = time.localtime(agora_ms / 1000)
    out = []
    for i in range(n - 1, -1, -1):
        meio = time.mktime((hoje.tm_year, hoje.tm_mon, hoje.tm_mday - i, 12, 0, 0, 0, 0, -1))
        t = time.localtime(meio)
        comeco = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
        out.append((time.strftime("%Y-%m-%d", t), int(comeco * 1000)))
    return out


def disponibilidade(registros, agora_ms) -> dict:
    """Os últimos 30 dias: um estado por dia, o percentual no ar e os incidentes. `registros` é percorrido uma vez só:
    um mês de batimentos não precisa estar inteiro na memória."""
    dias = _dias_atras(agora_ms, DIAS_NO_AR)
    inicio_janela = dias[0][1]
    primeiro = None
    vivos, lentos = set(), {}

    def anotando():
        nonlocal primeiro
        for r in registros:
            if primeiro is None:
                primeiro = r["t"]
            if r["tipo"] != "parada" and r["t"] >= inicio_janela:
                data = dia_de(r["t"])
                vivos.add(data)
                if r.get("lento"):
                    lentos[data] = lentos.get(data, 0) + 1
            yield r

    fora = [dict(x, de=max(x["de"], inicio_janela)) for x in interrupcoes(anotando()) if x["ate"] > inicio_janela]
    saida = []
    for i, (data, comeco) in enumerate(dias):
        fim = dias[i + 1][1] if i + 1 < len(dias) else agora_ms + 1
        nele = [x for x in fora if x["de"] < fim and x["ate"] > comeco]
        estados = {x["tipo"] for x in nele} | ({"lento"} if data in lentos else set())
        estado = next((e for e in PIOR_DIA if e in estados), None)
        if estado is None:
            if primeiro is None or data < dia_de(primeiro):
                estado = "sem_dados"
            elif data in vivos:
                estado = "no_ar"
            else:
                estado = "desligado" if "desligado" in estados else "sem_dados"
        eventos = ["%s %s" % (TEXTO_FORA[x["tipo"]], duracao_texto((x["ate"] - x["de"]) / 1000)) for x in nele]
        if data in lentos:
            eventos.append("lento %s" % duracao_texto(lentos[data] * 60))
        saida.append({"data": data, "estado": estado, "eventos": eventos})
    duracoes = {t: [(x["ate"] - x["de"]) / 1000 for x in fora if x["tipo"] == t] for t in TEXTO_FORA}
    ruins = duracoes["queda"] + duracoes["reinicio"]
    pct_no_ar = None
    if primeiro is not None:
        total = (agora_ms - max(primeiro, inicio_janela)) / 1000
        no_ar = total - sum(ruins) - sum(duracoes["desligado"])
        if no_ar + sum(ruins) > 0:
            pct_no_ar = round(100 * max(0.0, no_ar) / (max(0.0, no_ar) + sum(ruins)), 2)
    incidentes = [(x["ate"], {"data": dia_de(x["ate"]), "tipo": x["tipo"], "duracao_s": int((x["ate"] - x["de"]) / 1000),
                              "texto": "Reiniciado." if x["tipo"] == "reinicio" else
                              "Computador suspenso." if x["suspenso"] else "Parou sem registro de parada."})
                  for x in fora if x["tipo"] != "desligado"]
    incidentes += [(comeco, {"data": data, "tipo": "lento", "duracao_s": lentos[data] * 60,
                             "texto": "Respostas acima do limite."}) for data, comeco in dias if data in lentos]
    incidentes.sort(key=lambda x: -x[0])
    return {"dias": saida, "pct": pct_no_ar, "quedas": len(duracoes["queda"]), "quedas_s": int(sum(duracoes["queda"])),
            "reinicios": len(duracoes["reinicio"]),
            "media_volta_s": int(sum(ruins) / len(ruins)) if ruins else None,
            "incidentes": [x for _, x in incidentes[:6]]}


# ---------- regras de aviso ----------

def _regra(ident, nome, titulo, limite, saida, minimo, maximo, duracao, som=False, nivel="atencao"):
    return {"id": ident, "nome": nome, "titulo": titulo, "limite": limite, "saida": saida, "min": minimo, "max": maximo,
            "duracao_s": duracao, "som": som, "nivel": nivel}


# limite None = regra sim/não, sem limite nem duração para editar
REGRAS = (
    _regra("cpu", "Processador acima do limite", "Processador alto", 85, 80, 50, 100, 300, nivel="ruim"),
    _regra("memoria", "Memória acima do limite", "Memória alta", 90, 85, 50, 99, 60, som=True, nivel="ruim"),
    _regra("api", "Resposta da API acima do limite", "Resposta lenta", 300, 240, 50, 10000, 60),
    _regra("sinal", "Aparelho perdendo sinal", "Aparelho perdendo batimentos", 2, 1, 1, 50, 60),
    _regra("disco", "Disco acima do limite", "Disco quase cheio", 90, 88, 50, 99, 60, som=True),
    _regra("estado_disco", "Disco com aviso de saúde", "Disco com aviso de saúde", None, None, None, None, 0, som=True),
    _regra("backup", "Backup falhou ou atrasou", "Backup com problema", None, None, None, None, 0, som=True, nivel="ruim"),
)
DURACAO_MIN, DURACAO_MAX = 10, 3600
SAIDA_S = 60   # tempo abaixo da saída para encerrar


def estado_alerta() -> dict:
    return {"ativo": False, "desde": None, "acima": None, "abaixo": None, "sem_leitura": False}


def passo_alerta(estado, valor, agora, limite, saida, dur_dispara, dur_sai=SAIDA_S):
    """(novo estado, "disparou" | "encerrou" | None). Sem leitura não dispara nem encerra e recomeça os tempos."""
    e = dict(estado)
    if valor is None:
        e.update(acima=None, abaixo=None, sem_leitura=True)
        return e, None
    e["sem_leitura"] = False
    if not e["ativo"]:
        if valor <= limite:
            e["acima"] = None
            return e, None
        e["acima"] = agora if e["acima"] is None else e["acima"]
        if agora - e["acima"] < dur_dispara:
            return e, None
        e.update(ativo=True, desde=agora, acima=None, abaixo=None)
        return e, "disparou"
    if valor >= saida:
        e["abaixo"] = None
        return e, None
    e["abaixo"] = agora if e["abaixo"] is None else e["abaixo"]
    if agora - e["abaixo"] < dur_sai:
        return e, None
    e.update(ativo=False, desde=None, abaixo=None)
    return e, "encerrou"


def saida_do_limite(regra, limite):
    """A saída acompanha o limite escolhido, na mesma proporção do padrão. Regra sim/não: 0,5."""
    return 0.5 if limite is None else limite * regra["saida"] / regra["limite"]


def _virgula(v) -> str:
    return ("%g" % v).replace(".", ",")


def texto_alerta(ident, valor, limite, duracao_s) -> str:
    if ident == "estado_disco":
        return "O Windows avisa um disco com problema."
    if ident == "backup":
        return "O backup automático falhou ou está atrasado."
    unidade = "" if ident == "api" else "%"
    limite_txt = ms_texto(limite) if ident == "api" else _virgula(limite) + unidade
    regra = "regra: acima de %s por %s" % (limite_txt, duracao_texto(duracao_s))
    if valor is None:
        return "sem leitura · " + regra
    agora = {"cpu": lambda: "%d%% na média do último minuto" % _inteiro(valor), "memoria": lambda: "%d%% agora" % _inteiro(valor),
             "api": lambda: "p95 " + ms_texto(valor), "disco": lambda: "%d%% cheio" % _inteiro(valor),
             "sinal": lambda: "perda de %s%% (pode ser aba escondida)" % ("%.1f" % valor).replace(".", ",")}[ident]()
    return "%s · %s" % (agora, regra)


# ---------- regressão, gargalos e capacidade ----------

MIB, GIB, DIA_S = 1024 ** 2, 1024 ** 3, 86400
DIAS_MIN = 7


def regressao(pontos):
    """(inclinação, valor em x=0, R²) dos pontos [(x, y)]; None se não dá para traçar uma reta."""
    n = len(pontos)
    if n < 2:
        return None
    mx = sum(x for x, _ in pontos) / n
    my = sum(y for _, y in pontos) / n
    sxx = sum((x - mx) ** 2 for x, _ in pontos)
    if not sxx:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in pontos)
    syy = sum((y - my) ** 2 for _, y in pontos)
    a = sxy / sxx
    return a, my - a * mx, (sxy * sxy / (sxx * syy) if syy else 0.0)


def _dias_cobertos(pontos) -> float:
    return (pontos[-1][0] - pontos[0][0]) / DIA_S if pontos else 0.0


def tamanho_texto(b) -> str:
    return ("%.1f GB" % (b / GIB)).replace(".", ",") if b >= GIB else "%d MB" % round(b / MIB)


def _achado(titulo, medida, texto, sugestao, impacto, nivel="atencao") -> dict:
    return {"titulo": titulo, "medida": medida, "texto": texto, "sugestao": sugestao, "nivel": nivel,
            "impacto": _inteiro(min(100.0, max(0.0, impacto)))}


def _encaixe(d):
    (com, n_com), (sem, n_sem) = d["p95_com"], d["p95_sem"]
    if d["motor_rodando"] is None or d["cpu"] is None:
        return None
    if not d["motor_rodando"] or d["cpu"] < LIMITES["cpu"]:
        return False
    if n_com < PEDIDOS_MIN or n_sem < PEDIDOS_MIN:
        return None
    vezes = com / sem
    if vezes < 1.5:
        return False
    return _achado("Encaixe ocupa quase todo o processador", "processador em %d%%" % _inteiro(d["cpu"]),
                   "Com o encaixe rodando, a API responde %s× mais devagar (p95 %s contra %s sem encaixe)." % (
                       _virgula(round(vezes, 1)), ms_texto(com), ms_texto(sem)),
                   "Pode ajudar encaixar com menos núcleos ou fora do horário de pico.", (vezes - 1) * 100, "ruim")


def _gravacoes(d):
    p95 = d["store_p95"]
    if p95 is None:
        return None
    if d["store_juntos"] < 2 or p95 <= LIMITES["api"]:
        return False
    return _achado("Gravações ao mesmo tempo", "p95 " + ms_texto(p95),
                   "Houve %d gravações dos dados ao mesmo tempo e a gravação passou do limite nos últimos 5 minutos." % d["store_juntos"],
                   "Pode ajudar espalhar as gravações grandes ao longo do dia.", (p95 / LIMITES["api"] - 1) * 100)


def _antivirus(d):
    coincidem, medidos = d["antivirus"]
    if not medidos:
        return None
    if coincidem < 3:
        return False
    return _achado("Antivírus junto com gravação lenta", "%d dos últimos %d min" % (coincidem, medidos),
                   "O uso alto do antivírus coincidiu com gravações acima do limite. Não prova que um provoca o outro.",
                   "Vale conferir com quem cuida do computador os horários das verificações.", 100 * coincidem / medidos)


def _sinal(d):
    if d["sinal"] is None:
        return None
    if d["sinal"] <= LIMITES["sinal"]:
        return False
    return _achado("Aparelho perdendo batimentos", "perda de %s%% em 5 min" % ("%.1f" % d["sinal"]).replace(".", ","),
                   "Pode ser rede fraca no local ou aba escondida: o servidor não distingue.",
                   "Pode ajudar conferir o sinal onde o aparelho fica.", (d["sinal"] / LIMITES["sinal"] - 1) * 100)


def _memoria(d):
    pontos = d["memoria_servidor"]
    pontos = [p for p in pontos if p[0] >= pontos[-1][0] - 3 * DIA_S] if pontos else []
    if _dias_cobertos(pontos) < 2:
        return None
    a, _, r2 = regressao(pontos)
    por_dia = a * DIA_S
    if r2 < 0.7 or por_dia < 10 * MIB * 0.999:
        return False
    return _achado("Memória do servidor crescendo", "+%s por dia" % tamanho_texto(por_dia),
                   "A memória usada pelo server.py sobe de forma contínua há %d horas." % _inteiro(_dias_cobertos(pontos) * 24),
                   "Reiniciar o Piu Core libera a memória; vale acompanhar até achar a causa.", por_dia / (100 * MIB) * 100)


def _dias_ate(pontos, alvo):
    """Dias até a reta chegar em `alvo`; None se ela não sobe."""
    a, b, _ = regressao(pontos)
    if a <= 0:
        return None
    return max(0.0, (alvo - (a * pontos[-1][0] + b)) / (a * DIA_S))


def _disco(d):
    pontos, total = d["disco"], d["disco_total"]
    if not total or _dias_cobertos(pontos) < DIAS_MIN:
        return None
    dias = _dias_ate(pontos, 0.9 * total)
    if dias is None or dias > 90:
        return False
    return _achado("Disco enchendo", "chega a 90%% em cerca de %d dias" % _inteiro(dias),
                   "No ritmo dos últimos %d dias o disco está ficando cheio." % _inteiro(_dias_cobertos(pontos)),
                   "Pode ajudar mover cópias antigas para outro disco.", (90 - dias) / 90 * 100)


DETECTORES = (("encaixe", _encaixe, 30), ("gravacoes", _gravacoes, 0), ("antivirus", _antivirus, 0),
              ("sinal", _sinal, 0), ("memoria", _memoria, 0), ("disco", _disco, 0))


def detectar(dados: dict) -> dict:
    """{id: achado, False (não está acontecendo) ou None (sem dados para dizer)}."""
    return {ident: funcao(dados) for ident, funcao, _ in DETECTORES}


def capacidade(d: dict) -> dict:
    itens, limites = [], {}
    dias = _inteiro(max(_dias_cobertos(d["disco"]), _dias_cobertos(d["memoria_pico"])) // 1)
    coletando = "Coletando dados · %d de %d dias." % (dias, DIAS_MIN)

    def projecao(ident, nome, pontos, alvo, ritmo):
        cobertos = _dias_cobertos(pontos)
        if cobertos < DIAS_MIN:
            return "Coletando dados · %d de %d dias." % (int(cobertos), DIAS_MIN)
        falta = _dias_ate(pontos, alvo)
        if falta is None:
            return "Sem crescimento nos últimos %d dias." % int(cobertos)
        limites[nome] = falta
        return "%s (últimos %d dias). Chega em 90%% em cerca de %d dias." % (
            ritmo(regressao(pontos)[0] * DIA_S), int(cobertos), _inteiro(falta))

    if d["disco_total"] and d["disco_usado"] is not None:
        total, usado = d["disco_total"], d["disco_usado"]
        itens.append({"id": "disco", "nome": "Disco", "pct": round(100 * usado / total, 1), "marca": 90.0,
                      "valor": ("%.1f de %.1f GB" % (usado / GIB, total / GIB)).replace(".", ","),
                      "texto": projecao("disco", "o disco", d["disco"], 0.9 * total,
                                        lambda v: "Cresce %s por dia" % tamanho_texto(v))})
    if d["memoria_pct"] is not None:
        pico = max([v for _, v in d["memoria_pico"][-24:]] + [d["memoria_pct"]])
        itens.append({"id": "memoria", "nome": "Memória no horário de pico", "pct": round(pico, 1),
                      "marca": round(d["memoria_pct"], 1), "valor": "pico %d%% · agora %d%%" % (_inteiro(pico), _inteiro(d["memoria_pct"])),
                      "texto": projecao("memoria", "a memória", d["memoria_pico"], 90.0,
                                        lambda v: "O pico sobe %s ponto por dia" % ("%.1f" % v).replace(".", ","))})
    if d["rodando"] is not None:
        itens.append({"id": "encaixes", "nome": "Encaixes ao mesmo tempo", "pct": min(100.0, 100.0 * d["rodando"] / 2),
                      "marca": None, "valor": "%d rodando · %d na fila" % (d["rodando"], d["fila"]),
                      "texto": "O Piu Core roda até 2 encaixes ao mesmo tempo e guarda 6 na fila."})
    if d["telas"] is not None:
        teto = None
        if len(d["carga"]) >= 5:
            reta = regressao(d["carga"])
            if reta and reta[0] > 0 and reta[2] >= 0.5:
                teto = max(1.0, (LIMITES["api"] - reta[1]) / reta[0])
        itens.append({"id": "usuarios", "nome": "Telas ao mesmo tempo",
                      "valor": "%d agora · pico %d hoje" % (d["telas"], d["pico"] or 0),
                      "pct": None if teto is None else round(min(100.0, 100 * d["telas"] / teto), 1),
                      "marca": None if teto is None else round(min(100.0, 100 * (d["pico"] or 0) / teto), 1),
                      "texto": "Sem base para estimar o teto." if teto is None else
                      "Pela relação medida, a resposta passa de %s com cerca de %d telas." % (ms_texto(LIMITES["api"]), _inteiro(teto))})
    if not itens:
        resumo = ""
    elif dias < DIAS_MIN:
        resumo = coletando
    elif limites:
        nome = min(limites, key=limites.get)
        resumo = "No ritmo atual, o primeiro limite é %s, em cerca de %d dias." % (nome, _inteiro(limites[nome]))
    else:
        resumo = "No ritmo dos últimos %d dias, nenhum limite à vista." % dias
    return {"itens": itens, "resumo": resumo, "dias": dias}

# ---------- processos ----------

GRUPOS = (("servidor", "server.py", ""), ("motor", "Motor de encaixe", "motor (Rust)"), ("antivirus", "Antivírus", "MsMpEng.exe"),
          ("dwgconv", "Conversor DWG", "dwgconv.exe"), ("janela", "Janela do Piu Core", "Electron"),
          ("outros", "Windows e outros", "sistema"))
_PELO_NOME = {"motor.exe": "motor", "motor": "motor", "msmpeng.exe": "antivirus", "dwgconv.exe": "dwgconv",
              "dwgconv": "dwgconv", "cutflow.exe": "janela", "electron.exe": "janela"}


def processos_resumo(antes, agora, dt, threads: int, pid_servidor: int) -> list:
    """Processos juntos por papel. CPU em % da máquina inteira, como o Gerenciador de Tarefas."""
    anterior = None if antes is None or not DT_MIN <= dt <= DT_MAX else {p["pid"]: p["cpu"] for p in antes}
    somas, exes = {}, {}
    for p in agora:
        if p["pid"] == 0:   # tempo ocioso
            continue
        grupo = "servidor" if p["pid"] == pid_servidor else _PELO_NOME.get(p["nome"].lower(), "outros")
        s = somas.setdefault(grupo, [0, 0, 0])
        s[0] += max(0, p["cpu"] - anterior.get(p["pid"], p["cpu"])) if anterior is not None else 0
        s[1] += p["memoria"]
        s[2] += p["threads"]
        exes[grupo] = p["nome"]
    out = []
    for ident, nome, exe in GRUPOS:
        if ident not in somas and ident != "motor":
            continue
        delta, memoria, fios = somas.get(ident, (0, 0, 0))
        out.append({"id": ident, "nome": nome, "exe": exe or exes.get(ident, ""), "memoria": memoria, "threads": fios,
                    "cpu": None if anterior is None else round(100 * delta / (dt * 1e7 * threads), 1)})
    return out


# ---------- histograma de tempos ----------

TETO_MS = 120000.0
ACIMA = TETO_MS + 1           # "mais de 120 s"


def _faixas() -> list:
    out, v = [], 0.5
    while v < TETO_MS:
        out.append(v)
        v *= 1.15
    return out + [TETO_MS]


FAIXAS = _faixas()            # limite de cima de cada faixa, em ms


def faixa(ms) -> int:
    return bisect_left(FAIXAS, ms)


def percentil(hist: dict, q: int):
    """Limite de cima da faixa onde está o q-ésimo percentil: nunca abaixo do valor real e até 15% acima."""
    n = sum(hist.values())
    if not n:
        return None
    alvo, soma = max(1, math.ceil(q * n / 100)), 0
    for i in sorted(hist):
        soma += hist[i]
        if soma >= alvo:
            break
    return FAIXAS[i] if i < len(FAIXAS) else ACIMA


def percentil_dos(valores, q: int):
    """Percentil exato (posto mais próximo) de poucos valores guardados um a um."""
    if not valores:
        return None
    return sorted(valores)[max(1, math.ceil(q * len(valores) / 100)) - 1]


def ms_texto(ms) -> str:
    if ms > TETO_MS:
        return "mais de 120 s"
    if ms >= 1000:
        return ("%.1f s" % (ms / 1000)).replace(".", ",")
    return "%d ms" % math.ceil(ms)


# ---------- rotas ----------

_FIXAS = frozenset({
    "/", "/index.html", "/app.js", "/geomopt.js", "/geomopt.worker.js", "/api/eu", "/api/modules", "/api/presence",
    "/api/login", "/api/logout", "/api/store", "/api/history", "/api/rede", "/api/usuarios", "/api/usuarios/criar",
    "/api/usuarios/editar", "/api/usuarios/excluir", "/api/backup", "/api/backup/config", "/api/backup/agora",
    "/api/backup/restaurar", "/api/modulos", "/api/modulos/instalar", "/api/modulos/remover", "/api/licenca",
    "/api/dwg", "/api/cdr", "/api/eps", "/api/dxf-dwg", "/api/nest/start"})
_LONGAS = frozenset({"/api/dwg", "/api/cdr", "/api/eps", "/api/dxf-dwg", "/api/nest/start", "/api/login"})
_ENCAIXE = re.compile(r"/api/nest/(poll|stop)/[^/]+")
_DOCUMENTO = re.compile(r"/api/(project|product|plan|part)/[^/]+(/delete)?")
_ARQUIVO = re.compile(r"/local/([a-z][a-z0-9]{1,19})/[^/]+")
_MODULO = re.compile(r"[a-z][a-z0-9]{1,19}")
_PALAVRA = re.compile(r"[a-z][a-z_-]{1,23}")


def rota(caminho: str, status: int) -> str:
    """Nome da rota sem identificadores. Tabela fechada: o desconhecido vira "outras"."""
    if caminho in _FIXAS:
        return caminho
    m = _ENCAIXE.fullmatch(caminho)
    if m:
        return "/api/nest/%s/:id" % m.group(1)
    m = _DOCUMENTO.fullmatch(caminho)
    if m:
        return "/api/%s/:id%s" % (m.group(1), m.group(2) or "")
    if status == 404:   # varredura de endereços não cria rotas
        return "outras"
    m = _ARQUIVO.fullmatch(caminho)
    if m:
        return "/local/%s/:arquivo" % m.group(1)
    if not caminho.startswith("/api/local/"):
        return "outras"
    modulo, *resto = caminho[len("/api/local/"):].split("/")
    if not _MODULO.fullmatch(modulo):
        return "outras"
    partes = ["/api/local", modulo]
    for i, parte in enumerate(resto):   # até duas palavras; daí em diante é identificador
        if i >= 2 or not _PALAVRA.fullmatch(parte):
            partes.append(":id")
            break
        partes.append(parte)
    return "/".join(partes)


def conta_na_api(nome: str) -> bool:
    """Entra no tempo de resposta da API: rotas /api/ que deveriam ser rápidas."""
    return nome.startswith("/api/") and nome not in _LONGAS and not nome.startswith("/api/backup")


# ---------- aparelhos ----------

def faltas(intervalo_s) -> int:
    """Batimentos que não chegaram num intervalo de 10 a 60 s. Acima disso o aparelho saiu, não perdeu sinal."""
    if not 2 * BATIMENTO_S <= intervalo_s <= 60:
        return 0
    return int(math.floor(intervalo_s / BATIMENTO_S + 0.5)) - 1


def perda(faltaram: int, recebidos: int):
    total = faltaram + recebidos
    return 100.0 * faltaram / total if total else None


def aparelho(ua: str) -> str:
    """Só o tipo, pelo User-Agent."""
    if "iPhone" in ua:
        return "iPhone"
    if "iPad" in ua:
        return "iPad"
    if "Android" in ua:
        return "celular Android" if "Mobile" in ua else "tablet Android"
    for chave, nome in (("Windows", "computador Windows"), ("Macintosh", "Mac"), ("Linux", "computador Linux")):
        if chave in ua:
            return nome
    return "aparelho"


def cpu_pct(antes, agora):
    """100 × (1 − Δocioso / Δtotal) entre duas leituras (ocioso, total)."""
    if antes is None or agora is None:
        return None
    ocioso, total = agora[0] - antes[0], agora[1] - antes[1]
    if total <= 0 or ocioso < 0 or ocioso > total:   # sem tempo passado ou contador que voltou
        return None
    return round(100.0 * (total - ocioso) / total, 1)


def nucleos_pct(antes, agora):
    if not antes or not agora or len(antes) != len(agora):
        return None
    return [cpu_pct(a, b) for a, b in zip(antes, agora)]


def taxa(antes, agora, dt):
    """Unidades por segundo de um contador que só cresce, pelo intervalo medido."""
    if antes is None or agora is None or dt is None or not DT_MIN <= dt <= DT_MAX or agora < antes:
        return None
    return (agora - antes) / dt


def taxa_rede(antes, agora, dt):
    """Soma das placas presentes nas duas leituras ({id: (entrada, saída)}); placa zerada fica fora."""
    if antes is None or agora is None:
        return None
    soma_in = soma_out = 0.0
    validas = 0
    for placa in antes.keys() & agora.keys():
        entrada = taxa(antes[placa][0], agora[placa][0], dt)
        saida = taxa(antes[placa][1], agora[placa][1], dt)
        if entrada is None or saida is None:
            continue
        soma_in, soma_out, validas = soma_in + entrada, soma_out + saida, validas + 1
    return {"in": soma_in, "out": soma_out} if validas else None


def taxa_disco(antes, agora, dt):
    if agora is None:
        return None
    antes = antes or {}
    return {"le": taxa(antes.get("le"), agora.get("le"), dt), "grava": taxa(antes.get("grava"), agora.get("grava"), dt),
            "fila": agora.get("fila")}


def pct(usada, total):
    if usada is None or not total:
        return None
    return 100.0 * usada / total


def media_cpu(amostras, agora_ms):
    corte = agora_ms - MEDIA_CPU_S * 1000
    valores = [a["cpu"] for a in amostras if a["t"] > corte and a["cpu"] is not None]
    return sum(valores) / len(valores) if len(valores) >= MEDIA_CPU_MIN else None


def _inteiro(v) -> int:
    return int(math.floor(v + 0.5))


def _perda(peso, valor, limite) -> float:
    """Nada até 80% do limite; o peso inteiro no limite."""
    return peso * min(1.0, max(0.0, (valor - 0.8 * limite) / (0.2 * limite)))


def nota(perda, avaliado):
    if avaliado < AVALIADO_MIN:
        return None
    return _inteiro(100.0 * (avaliado - perda) / avaliado)


def titulo(valor, perdas) -> str:
    if valor is None:
        return "Coletando dados."
    if valor >= 85:
        return "Estável. Atenção a: %s." % perdas[0]["nome"] if perdas else "Estável. Tudo respondendo."
    if valor >= 70:
        return "Estável, com ponto de atenção."
    return "Sobrecarregado agora."


# id, nome na tela, peso, motivo quando não há dado
ITENS = (
    ("cpu", "processador", 20, "Ainda não há leituras suficientes do processador."),
    ("memoria", "memória", 20, "Memória sem leitura."),
    ("api", "tempo de resposta", 20, "Menos de 20 pedidos nos últimos 5 minutos."),
    ("disco", "espaço em disco", 15, "Espaço em disco sem leitura."),
    ("backup", "backup", 10, "Backup sem leitura."),
    ("estado_disco", "estado dos discos", 10, "O sistema não informou o estado dos discos."),
    ("sinal", "sinal dos aparelhos", 5, "Nenhum aparelho com batimentos suficientes nos últimos 5 minutos."),
)


PERDA_DISCO = {"Healthy": 0.0, "Warning": 5.0, "Unhealthy": 10.0}


def pior_disco(discos):
    """O pior estado informado pelo Windows; None se nenhum disco informou."""
    conhecidos = [d["estado"] for d in discos or [] if d["estado"] in PERDA_DISCO]
    return max(conhecidos, key=PERDA_DISCO.get, default=None)


def _avalia(item, peso, valor, limites):
    """(pontos perdidos, frase) de um item com dado."""
    if item == "cpu":
        return _perda(peso, valor, limites["cpu"]), "Processador em %d%% na média do último minuto (limite %s%%)." % (
            _inteiro(valor), _virgula(limites["cpu"]))
    if item == "memoria":
        return _perda(peso, valor, limites["memoria"]), "Memória em %d%% agora (limite %s%%)." % (
            _inteiro(valor), _virgula(limites["memoria"]))
    if item == "disco":
        return _perda(peso, valor["pct"], limites["disco"]), "Disco %s %d%% cheio (limite %s%%)." % (
            valor["nome"], _inteiro(valor["pct"]), _virgula(limites["disco"]))
    if item == "api":
        return _perda(peso, valor, limites["api"]), "Resposta da API em até %s nos últimos 5 minutos (limite %s)." % (
            ms_texto(valor), ms_texto(limites["api"]))
    if item == "sinal":
        return _perda(peso, valor, limites["sinal"]), (
            "Um aparelho perdeu %s%% dos batimentos em 5 minutos (limite %s%%); pode ser aba escondida."
            % (("%.1f" % valor).replace(".", ","), _virgula(limites["sinal"])))
    if item == "estado_disco":
        return PERDA_DISCO[valor], "O Windows informa um disco com aviso de saúde." if PERDA_DISCO[valor] else ""
    if valor == "falhou":
        return float(peso), "O último backup automático falhou."
    if valor == "atrasado":
        return float(peso), "O backup automático está atrasado."
    return 0.0, ""


def saude(entradas: dict, limites: dict = LIMITES) -> dict:
    """Nota de 0 a 100 só com o que tem leitura; o resto aparece em "fora" com o motivo."""
    perdas, fora, avaliado, perdido = [], [], 0, 0.0
    for item, nome, peso, motivo in ITENS:
        valor = entradas.get(item)
        if item == "backup" and valor == "desligado":
            valor, motivo = None, "O backup automático está desligado."
        if valor is None:
            fora.append({"id": item, "nome": nome, "motivo": motivo})
            continue
        avaliado += peso
        pontos, frase = _avalia(item, peso, valor, limites)
        perdido += pontos
        if pontos > 0.05:
            perdas.append({"id": item, "nome": nome, "pontos": round(pontos, 1), "texto": frase})
    perdas.sort(key=lambda p: -p["pontos"])
    valor = nota(perdido, avaliado)
    if valor is None:
        texto = "Faltam leituras para dar a nota."
    else:
        texto = " ".join(p["texto"] for p in perdas[:3]) or "Nenhuma das medidas avaliadas passou de 80% do limite."
    return {"nota": valor, "avaliado": avaliado, "titulo": titulo(valor, perdas), "texto": texto,
            "perdas": perdas, "fora": fora}


def estado_backup(resumo, agora_s):
    """ "ok", "falhou", "atrasado", "desligado" ou None (sem leitura). Datas do backup são hora local."""
    if resumo is None:
        return None
    if not resumo["auto"]:
        return "desligado"
    if resumo["ultimo"] and not resumo["ultimo"]["ok"]:
        return "falhou"
    if not resumo["recente"]:
        return "atrasado"
    feito = time.mktime(time.strptime(resumo["recente"]["data"], "%Y-%m-%dT%H:%M:%S"))
    return "atrasado" if agora_s - feito > resumo["intervalo_h"] * 3600 + FOLGA_BACKUP_S else "ok"


NIVEL_BACKUP = {"ok": "ok", "falhou": "ruim", "atrasado": "atencao", "desligado": "neutro"}


def pecas(motor, dwgconv, backup, p95_api=None, p95_store=None, limite_api=LIMITES["api"]) -> list:
    """Os selos da saúde. Sem fonte = "—"."""
    def peca(ident, nome, valor="—", nivel="neutro"):
        return {"id": ident, "nome": nome, "valor": valor, "nivel": nivel}

    def tempo(ident, nome, ms):
        return peca(ident, nome, "p95 " + ms_texto(ms), "atencao" if ms > limite_api else "ok")

    if motor is not None and motor["rodando"]:
        m = peca("motor", "motor", "ocupado", "atencao")
    elif motor is None or motor["disponivel"] is None:   # ainda não procurado
        m = peca("motor", "motor")
    elif motor["disponivel"]:
        m = peca("motor", "motor", "livre", "ok")
    else:
        m = peca("motor", "motor", "não encontrado", "ruim")
    if dwgconv is None:
        d = peca("dwgconv", "dwgconv")
    else:
        d = peca("dwgconv", "dwgconv", "pronto", "ok") if dwgconv else peca("dwgconv", "dwgconv", "ausente", "atencao")
    b = peca("backup", "backup") if backup is None else peca("backup", "backup", backup, NIVEL_BACKUP[backup])
    s = peca("servidor", "server.py", "no ar", "ok") if p95_api is None else tempo("servidor", "server.py", p95_api)
    g = peca("store", "store") if p95_store is None else tempo("store", "store", p95_store)
    return [s, m, g, d, b]


# ---------- agregados e histórico ----------

SERIES = ("cpu", "mem", "rede_in", "rede_out", "disco_le", "disco_grava")
# período -> (segundos, passo em segundos)
PERIODOS = {"15min": (900, 60), "1h": (3600, 60), "24h": (86400, 300), "7d": (7 * 86400, 3600)}


def agregar_amostras(amostras) -> dict:
    """Média e pico de cada série num trecho de amostras; o que falta não entra na conta."""
    leitores = (lambda a: a["cpu"], lambda a: pct(a["mem"]["usada"], a["mem"]["total"]) if a["mem"] else None,
                lambda a: a["rede"] and a["rede"]["in"], lambda a: a["rede"] and a["rede"]["out"],
                lambda a: a["disco"] and a["disco"]["le"], lambda a: a["disco"] and a["disco"]["grava"])
    out = {"n": len(amostras)}
    for nome, ler in zip(SERIES, leitores):
        v = [x for x in (ler(a) for a in amostras) if x is not None]
        out[nome] = [round(sum(v) / len(v), 1), round(max(v), 1)] if v else None
    out["telas"] = max((a["telas"] for a in amostras if a.get("telas") is not None), default=None)
    return out


def _ponderada(pares):
    """Média de [(valor, peso)] sem os valores ausentes."""
    validos = [(v, p) for v, p in pares if v is not None]
    peso = sum(p for _, p in validos)
    return sum(v * p for v, p in validos) / peso if peso else None


def juntar(registros, t) -> dict:
    """Vários registros (minutos ou horas) num só, ponderando pela quantidade de amostras."""
    out = {"t": t, "vida": registros[-1].get("vida"), "n": sum(r["n"] for r in registros)}
    for nome in SERIES:
        presentes = [r for r in registros if r.get(nome)]
        out[nome] = [round(_ponderada([(r[nome][0], r["n"]) for r in presentes]) or 0.0, 1),
                     max(r[nome][1] for r in presentes)] if presentes else None
    for nome in ("telas", "av"):
        out[nome] = max((r[nome] for r in registros if r.get(nome) is not None), default=None)
    out["req"] = sum(r.get("req", 0) for r in registros)
    out["erros"] = sum(r.get("erros", 0) for r in registros)
    rotas: dict = {}
    for r in registros:
        for chave, (hist, n, erros) in r.get("rotas", {}).items():
            soma = rotas.setdefault(chave, [{}, 0, 0])
            for i, q in hist.items():
                soma[0][int(i)] = soma[0].get(int(i), 0) + q   # do arquivo as chaves voltam como texto
            soma[1] += n
            soma[2] += erros
    out["rotas"] = rotas
    out["api"] = [sum(r["api"][0] for r in registros if r.get("api")), sum(r["api"][1] for r in registros if r.get("api"))]
    out["srv"] = _ponderada([(r.get("srv"), r["n"]) for r in registros])
    out["disco"] = next((r["disco"] for r in reversed(registros) if r.get("disco")), None)
    out["store_lento"] = any(r.get("store_lento") for r in registros)
    return out


def hist_api(registro) -> dict:
    out: dict = {}
    for chave, (hist, _n, _e) in registro.get("rotas", {}).items():
        if conta_na_api(chave.partition(" ")[2]):
            for i, q in hist.items():
                out[int(i)] = out.get(int(i), 0) + q
    return out


def ponto(registro) -> dict:
    hist = hist_api(registro)
    n = sum(hist.values())
    out = {"t": registro["t"], "telas": registro.get("telas"), "n": registro.get("req", 0), "erros": registro.get("erros", 0)}
    out.update({nome: registro.get(nome) for nome in SERIES})
    for q in (50, 95, 99):
        out["p%d" % q] = percentil(hist, q) if n >= PEDIDOS_MIN else None
    return out


def _tabela(registro, minutos) -> list:
    linhas = []
    for chave, (hist, n, erros) in registro["rotas"].items():
        metodo, _, nome = chave.partition(" ")
        if nome.startswith("/api/"):
            linhas.append({"metodo": metodo, "rota": nome, "n": n, "erros": erros, "por_min": round(n / minutos, 1),
                           "p95": percentil({int(i): q for i, q in hist.items()}, 95) if n >= PEDIDOS_MIN else None})
    linhas.sort(key=lambda x: (x["p95"] is None, -(x["p95"] or 0), -x["n"], x["rota"]))
    return linhas[:10]


def historico(periodo: str, registros, agora_ms: int) -> dict:
    """A resposta de historico/<periodo> a partir de registros por minuto ou por hora, em ordem de tempo. Cada grupo é
    somado assim que o seguinte começa: um dia de minutos não fica inteiro na memória."""
    duracao, passo = PERIODOS[periodo]
    de, passo_ms = agora_ms - duracao * 1000, passo * 1000
    grupos: dict = {}   # começo do ponto -> os registros dele já somados num só
    chave, lote = None, []

    def somar():
        if lote:
            grupos[chave] = juntar(([grupos[chave]] if chave in grupos else []) + lote, chave)

    for r in registros:
        if not de <= r["t"] <= agora_ms:
            continue
        novo = r["t"] - r["t"] % passo_ms if passo > 60 else r["t"]
        if novo != chave:
            somar()
            chave, lote = novo, []
        lote.append(r)
    somar()
    somados = [g for _, g in sorted(grupos.items())]
    pontos = [ponto(g) for g in somados]
    lacunas, fim = [], de
    for p in pontos:
        if p["t"] - fim > 1.5 * passo_ms:
            lacunas.append([fim, p["t"]])
        fim = p["t"] + passo_ms
    if agora_ms - fim > 1.5 * passo_ms:
        lacunas.append([fim if pontos else de, agora_ms])
    cpu = [p["cpu"] for p in pontos if p["cpu"]]
    todos = juntar(somados, de) if somados else None
    minutos = max(1.0, sum(g["n"] for g in somados) / 60)
    return {"v": 1, "periodo": periodo, "passo_s": passo, "de": de, "ate": agora_ms, "pontos": pontos, "lacunas": lacunas,
            "rotas": _tabela(todos, minutos) if todos else [],
            "nucleo": {"pico": max((c[1] for c in cpu), default=None),
                       "media": round(sum(c[0] for c in cpu) / len(cpu), 1) if cpu else None}}
