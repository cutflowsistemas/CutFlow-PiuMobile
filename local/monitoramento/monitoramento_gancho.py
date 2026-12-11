"""Medidor: o que o servidor vê de cada pedido, resumido em memória para o painel.

observar() é chamado pela thread do próprio pedido, então só faz conta curta sob uma trava e nunca grava em disco.
Corpo, cookie e login não chegam aqui. A identificação da aba fica só na memória: para fora sai um número local.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import date

import monitoramento_calc as calc

PROPRIO = "/api/local/monitoramento"
JANELA_ROTAS_MIN = 15
JANELA_ERROS_MIN = 60
JANELA_SAUDE_MIN = 5
MAX_ROTAS = 60
ROTAS_NA_TELA = 10
MAX_TELAS = 500
ATIVA_S = 60             # com batimento nesse prazo a tela conta
SOME_S = 600             # sem batimento além disso sai da lista
SEM_SINAL_S = 10
OCIOSO_S = 600           # sem POST que não seja o de presença
SINAL_JANELA_S = 300
EXTRA_S = 4              # batimento antes disso (a página bate de novo a cada ação) não conta
LENTO_CADA_S = 10        # um aviso de lentidão por rota nesse prazo
CALOR_DIAS = 7
CALOR_MIN = 5            # pedidos mínimos para pintar uma hora
DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
ETAPAS = (("store", "gravação dos dados", "/api/store"), ("eps", "conferência EPS", "/api/eps"),
          ("dwg", "conversor DWG", "/api/dwg"))
ACESSOS = {200: ("entradas", "entrada", "Entrada de %s"), 401: ("erradas", "errada", "Senha errada de %s"),
           429: ("bloqueadas", "bloqueada", "Acesso bloqueado: %s")}


def _junta(destino: dict, hist: dict) -> None:
    for i, n in hist.items():
        destino[i] = destino.get(i, 0) + n


def _sobrepostos(intervalos) -> int:
    """Quantos [(início, fim)] chegaram a estar abertos ao mesmo tempo (encostar não conta)."""
    marcas = sorted([(i, 1) for i, _ in intervalos] + [(f, -1) for _, f in intervalos])   # no empate o fim vem antes
    juntos = maior = 0
    for _, d in marcas:
        juntos += d
        maior = max(maior, juntos)
    return maior


def _nova_colheita() -> dict:
    return {"rotas": {}, "api": [0.0, 0], "store_lento": False}


def _p95(hist: dict):
    return calc.percentil(hist, 95) if sum(hist.values()) >= calc.PEDIDOS_MIN else None


class Medidor:
    def __init__(self, relogio=time.monotonic, hora=time.time):
        self.relogio, self.hora = relogio, hora
        self._trava = threading.Lock()
        self._inicio = relogio()
        self.desde = int(hora() * 1000)
        self._minutos: dict = {}      # minuto -> {(método, rota): [histograma, pedidos, erros]}
        self._rotas: set = set()
        self._segundo = [0, 0]        # pedidos e erros desde a última amostra
        self._andamento: deque = deque()   # (início, fim) dos pedidos do último minuto
        self._ultimo: dict = {}       # rota de etapa -> ms do último pedido
        self._telas: dict = {}        # aba -> tela
        self._numero = 0
        self._curva: dict = {}        # (dia, hora) -> mais telas ao mesmo tempo
        self._calor: dict = {}        # (dia ordinal, hora) -> [soma ms, pedidos]
        self._erros: dict = {}        # (método, rota, status) -> [ordem, horas]
        self._ordem = 0
        self._dia = None
        self._acessos = dict.fromkeys(("entradas", "erradas", "bloqueadas"), 0)
        self._acesso_eventos: deque = deque(maxlen=20)
        self._eventos: deque = deque(maxlen=50)
        self._evento_id = 0
        self._eventos_hoje = 0
        self._lento_em: dict = {}
        self.limite_api = calc.LIMITES["api"]   # o coletor troca pelo limite da regra
        self.motor_rodando = False
        self._colheita = _nova_colheita()       # o que juntar no registro do minuto
        self._por_motor: dict = {}              # minuto -> [histograma com encaixe, sem encaixe]
        self._gravacoes: deque = deque()        # (início, fim) dos POST /api/store dos últimos 5 min

    # ---------- entrada ----------

    def observar(self, metodo, caminho, status, ms, nbytes, ip, papel, ua, aba) -> None:
        """Observador do gancho do servidor."""
        if caminho == PROPRIO or caminho.startswith((PROPRIO + "/", "/local/monitoramento/")):
            return   # o painel olhando não conta como uso
        metodo = metodo if metodo in ("GET", "POST", "HEAD") else "OUTRO"
        nome = calc.rota(caminho, status)
        erro = status >= 500 or status == 0
        with self._trava:
            agora, parede = self.relogio(), self.hora()
            self._virar_dia(parede)
            if nome not in self._rotas:
                if len(self._rotas) >= MAX_ROTAS:
                    nome = "outras"
                self._rotas.add(nome)
            self._contar(agora, metodo, nome, ms, erro)
            if erro:
                self._erro(parede, metodo, nome, status)
            elif calc.conta_na_api(nome) and ms > self.limite_api:
                self._lento(agora, parede, metodo, nome, ms)
            if calc.conta_na_api(nome):
                self._esquentar(parede, ms)
            if nome == "/api/login" and metodo == "POST":
                self._acesso(parede, status, ip)
            if nome == "/api/presence":
                if aba and metodo == "POST" and status == 200:
                    self._batimento(agora, parede, aba, ip, papel, ua)
            elif status < 400:
                self._acao(agora, metodo, caminho, ip, ua, aba)

    def _contar(self, agora, metodo, nome, ms, erro) -> None:
        self._segundo[0] += 1
        self._segundo[1] += erro
        self._andamento.append((agora - ms / 1000, agora))
        while self._andamento and self._andamento[0][1] <= agora - 60:
            self._andamento.popleft()
        minuto = int(agora // 60)
        if minuto not in self._minutos:
            for velho in [m for m in self._minutos if m <= minuto - JANELA_ERROS_MIN]:
                del self._minutos[velho]
            self._minutos[minuto] = {}
        linha = self._minutos[minuto].setdefault((metodo, nome), [{}, 0, 0])
        i = calc.faixa(ms)
        linha[0][i] = linha[0].get(i, 0) + 1
        linha[1] += 1
        linha[2] += erro
        if metodo == "POST":
            self._ultimo[nome] = ms
        if nome.startswith("/api/"):
            junto = self._colheita["rotas"].setdefault("%s %s" % (metodo, nome), [{}, 0, 0])
            junto[0][i] = junto[0].get(i, 0) + 1
            junto[1] += 1
            junto[2] += erro
        if calc.conta_na_api(nome):
            self._colheita["api"][0] += ms
            self._colheita["api"][1] += 1
            if minuto not in self._por_motor:
                for velho in [x for x in self._por_motor if x <= minuto - JANELA_ERROS_MIN]:
                    del self._por_motor[velho]
                self._por_motor[minuto] = [{}, {}]
            lado = self._por_motor[minuto][0 if self.motor_rodando else 1]
            lado[i] = lado.get(i, 0) + 1
        if metodo == "POST" and nome == "/api/store":
            self._gravacoes.append((agora - ms / 1000, agora))
            while self._gravacoes[0][1] <= agora - SINAL_JANELA_S:
                self._gravacoes.popleft()
            if ms > self.limite_api:
                self._colheita["store_lento"] = True

    def _virar_dia(self, parede) -> None:
        dia = time.strftime("%Y-%m-%d", time.localtime(parede))
        if dia != self._dia:
            self._dia = dia
            self._acessos = dict.fromkeys(self._acessos, 0)
            self._eventos_hoje = 0
            self._curva = {}

    def _erro(self, parede, metodo, nome, status) -> None:
        self._ordem += 1
        linha = self._erros.setdefault((metodo, nome, status), [0, deque(maxlen=1000)])
        linha[0] = self._ordem
        linha[1].append(parede)
        self._evento(parede, "erro", "%s %s %s" % (metodo, nome, "respondeu %d" % status if status else "perdeu a conexão"))

    def _lento(self, agora, parede, metodo, nome, ms) -> None:
        if agora - self._lento_em.get(nome, -LENTO_CADA_S) >= LENTO_CADA_S:
            self._lento_em[nome] = agora
            self._evento(parede, "lento", "%s %s levou %s" % (metodo, nome, calc.ms_texto(ms)))

    def _esquentar(self, parede, ms) -> None:
        t = time.localtime(parede)
        chave = (date(t.tm_year, t.tm_mon, t.tm_mday).toordinal(), t.tm_hour)
        if chave not in self._calor:
            for velha in [k for k in self._calor if k[0] <= chave[0] - CALOR_DIAS]:
                del self._calor[velha]
            self._calor[chave] = [0.0, 0]
        self._calor[chave][0] += ms
        self._calor[chave][1] += 1

    def _acesso(self, parede, status, ip) -> None:
        if status not in ACESSOS:
            return
        contador, tipo, texto = ACESSOS[status]
        self._acessos[contador] += 1
        self._acesso_eventos.appendleft({"t": int(parede * 1000), "tipo": tipo, "ip": ip})
        self._evento(parede, "entrada", texto % (ip or "endereço desconhecido"))

    def _batimento(self, agora, parede, aba, ip, papel, ua) -> None:
        tela = self._telas.get(aba)
        if tela is None:
            self._limpar_telas(agora)
            if len(self._telas) >= MAX_TELAS:
                return
            self._numero += 1
            tela = self._telas[aba] = {"n": self._numero, "desde": int(parede * 1000), "ultimo": agora, "contado": agora,
                                       "acao": agora, "modulo": None, "batidas": deque([(agora, 0)])}
        else:
            intervalo = agora - tela["ultimo"]
            tela["ultimo"] = agora
            if intervalo >= EXTRA_S or agora - tela["contado"] >= EXTRA_S:
                tela["contado"] = agora
                tela["batidas"].append((agora, calc.faltas(intervalo)))
                while tela["batidas"][0][0] <= agora - SINAL_JANELA_S:
                    tela["batidas"].popleft()
        tela.update(ip=ip, papel=papel, ua=ua)

    def _acao(self, agora, metodo, caminho, ip, ua, aba) -> None:
        """Última ação e último módulo de cada tela. O GET não leva a aba: só vale se há uma única tela do aparelho."""
        tela = self._telas.get(aba) if aba else None
        if tela is not None:
            if metodo == "POST":
                tela["acao"] = agora
        elif aba:
            return
        if not caminho.startswith("/api/local/"):
            return
        if tela is None:
            iguais = [t for t in self._telas.values() if t["ip"] == ip and t["ua"] == ua]
            if len(iguais) != 1:
                return
            tela = iguais[0]
        tela["modulo"] = caminho[len("/api/local/"):].partition("/")[0][:20]

    def evento(self, tipo: str, texto: str) -> None:
        """Acontecimento que não é um pedido (motor, backup)."""
        with self._trava:
            parede = self.hora()
            self._virar_dia(parede)
            self._evento(parede, tipo, texto)

    def _evento(self, parede, tipo, texto) -> None:
        self._evento_id += 1
        self._eventos_hoje += 1
        self._eventos.appendleft({"id": self._evento_id, "t": int(parede * 1000), "tipo": tipo, "texto": texto})

    # ---------- saída ----------

    def _limpar_telas(self, agora) -> None:
        for aba in [a for a, t in self._telas.items() if agora - t["ultimo"] > SOME_S]:
            del self._telas[aba]

    def tirar_segundo(self) -> tuple:
        """({"n", "erros"} desde a chamada anterior, telas ativas agora). Guarda a curva de telas do dia."""
        with self._trava:
            agora, parede = self.relogio(), self.hora()
            self._virar_dia(parede)
            self._limpar_telas(agora)
            pedidos, self._segundo = self._segundo, [0, 0]
            telas = sum(1 for t in self._telas.values() if agora - t["ultimo"] <= ATIVA_S)
            hora = time.localtime(parede).tm_hour
            self._curva[hora] = max(telas, self._curva.get(hora, 0))
            return {"n": pedidos[0], "erros": pedidos[1]}, telas

    def colher(self) -> dict:
        """O que juntou desde a chamada anterior; "lento" = p95 da API acima do limite com pedidos suficientes."""
        with self._trava:
            junto, self._colheita = self._colheita, _nova_colheita()
        p95 = _p95(calc.hist_api(junto))
        return {"rotas": junto["rotas"], "api": [round(junto["api"][0], 1), junto["api"][1]],
                "lento": p95 is not None and p95 > self.limite_api, "store_lento": junto["store_lento"]}

    def para_gargalos(self) -> dict:
        with self._trava:
            agora = self.relogio()
            minuto = int(agora // 60)
            lados = []
            for lado, janela in ((0, JANELA_ROTAS_MIN), (1, JANELA_ERROS_MIN)):
                hist: dict = {}
                for quando, par in self._por_motor.items():
                    if quando > minuto - janela:
                        _junta(hist, par[lado])
                lados.append((_p95(hist), sum(hist.values())))
            store = self._por_rota(agora, JANELA_SAUDE_MIN).get(("POST", "/api/store"), [{}])[0]
            recentes = [(i, f) for i, f in self._gravacoes if f > agora - SINAL_JANELA_S]
            return {"p95_com": lados[0], "p95_sem": lados[1], "store_p95": _p95(store),
                    "store_juntos": _sobrepostos(recentes)}

    def semear_calor(self, linhas) -> None:
        """[(ms, soma dos tempos, pedidos)] gravados antes desta execução."""
        with self._trava:
            for quando, soma, n in linhas:
                if not n:
                    continue
                t = time.localtime(quando / 1000)
                celula = self._calor.setdefault((date(t.tm_year, t.tm_mon, t.tm_mday).toordinal(), t.tm_hour), [0.0, 0])
                celula[0] += soma
                celula[1] += n
                self.desde = min(self.desde, int(quando))

    def resumo(self, bloqueios, rede) -> dict:
        with self._trava:
            agora, parede = self.relogio(), self.hora()
            self._virar_dia(parede)
            self._limpar_telas(agora)
            lista = [self._tela(agora, t) for t in sorted(self._telas.values(), key=lambda t: t["n"])]
            ativas = [t for t in lista if t["sinal_s"] <= ATIVA_S]
            por_rota = self._por_rota(agora, JANELA_ROTAS_MIN)
            perdas = [t["perda"] for t in lista if t["perda"] is not None]
            return {
                "sessoes": self._sessoes(lista, ativas),
                "rotas": self._tabela(agora, por_rota),
                "caminho": self._caminho(agora, por_rota, ativas),
                "erros": self._lista_erros(parede),
                "seguranca": {"entradas": self._acessos["entradas"], "erradas": self._acessos["erradas"],
                              "bloqueadas_hoje": self._acessos["bloqueadas"],
                              "bloqueados": None if bloqueios is None else
                              [{"ip": b["ip"], "ate": int(b["ate"] * 1000)} for b in bloqueios],
                              "rede": None if rede is None else {k: rede[k] for k in ("on", "porta", "dominio")},
                              "eventos": list(self._acesso_eventos)},
                "eventos": list(self._eventos)[:9], "eventos_hoje": self._eventos_hoje,
                "calor": self._mapa(parede),
                "saude": self._saude(agora, perdas),
            }

    def _tela(self, agora, t) -> dict:
        recentes = [f for quando, f in t["batidas"] if agora - quando < SINAL_JANELA_S]
        faltaram, recebidos = sum(recentes), len(recentes)
        parada = agora - t["ultimo"]
        return {"n": t["n"], "aparelho": calc.aparelho(t["ua"]), "papel": t["papel"], "ip": t["ip"], "desde": t["desde"],
                "modulo": t["modulo"], "sinal_s": int(parada),
                "estado": "ativo" if parada <= SEM_SINAL_S else "sem_sinal" if parada <= ATIVA_S else "ausente",
                "perda": calc.perda(faltaram, recebidos) if faltaram + recebidos >= calc.BATIMENTOS_MIN else None,
                "faltaram": faltaram, "recebidos": recebidos, "ocioso": agora - t["acao"] >= OCIOSO_S}

    def _sessoes(self, lista, ativas) -> dict:
        curva = sorted([h, n] for h, n in self._curva.items())
        return {"agora": len(ativas), "pico_hoje": max((n for _, n in curva), default=0), "desde": self.desde,
                "maquina": sum(t["papel"] == "maquina" for t in ativas),
                "completo": sum(t["papel"] == "completo" for t in ativas),
                "chao": sum(t["papel"] == "operador" for t in ativas),
                "ociosos": sum(t["ocioso"] for t in ativas), "curva": curva,
                "lista": [{k: v for k, v in t.items() if k not in ("faltaram", "recebidos")} for t in lista]}

    def _por_rota(self, agora, minutos) -> dict:
        corte = int(agora // 60) - minutos
        out: dict = {}
        for minuto, linhas in self._minutos.items():
            if minuto > corte:
                for chave, (hist, n, erros) in linhas.items():
                    soma = out.setdefault(chave, [{}, 0, 0])
                    _junta(soma[0], hist)
                    soma[1] += n
                    soma[2] += erros
        return out

    def _tabela(self, agora, por_rota) -> list:
        erros = self._por_rota(agora, JANELA_ERROS_MIN)
        cobertos = max(1.0, min(float(JANELA_ROTAS_MIN), (agora - self._inicio) / 60))
        linhas = [{"metodo": metodo, "rota": nome, "p95": _p95(hist), "n": n, "por_min": round(n / cobertos, 1),
                   "erros": erros[(metodo, nome)][2]}
                  for (metodo, nome), (hist, n, _) in por_rota.items() if nome.startswith("/api/")]
        linhas.sort(key=lambda x: (x["p95"] is None, -(x["p95"] or 0), -x["n"], x["rota"]))
        return linhas[:ROTAS_NA_TELA]

    def _caminho(self, agora, por_rota, ativas) -> dict:
        maior = _sobrepostos([(i, f) for i, f in self._andamento if f > agora - 60])
        grupos = []
        for papel in ("maquina", "completo", "operador"):
            telas = [t for t in ativas if t["papel"] == papel]
            if telas:
                faltaram, recebidos = sum(t["faltaram"] for t in telas), sum(t["recebidos"] for t in telas)
                grupos.append({"papel": papel, "telas": len(telas),
                               "perda": calc.perda(faltaram, recebidos) if faltaram + recebidos >= calc.BATIMENTOS_MIN else None})
        etapas = []
        for ident, nome, caminho in ETAPAS:
            hist, n = por_rota.get(("POST", caminho), [{}, 0, 0])[:2]
            etapas.append({"id": ident, "nome": nome, "p95": _p95(hist), "n": n,
                           "ultimo_ms": self._ultimo.get(caminho) if n else None})
        return {"req_s": round(sum(f > agora - 10 for _, f in self._andamento) / 10, 1), "simultaneos": maior,
                "grupos": grupos, "etapas": etapas}

    def _lista_erros(self, parede) -> list:
        out = []
        for (metodo, nome, status), (ordem, horas) in list(self._erros.items()):
            recentes = [h for h in horas if parede - h <= 86400]
            if not recentes:
                del self._erros[(metodo, nome, status)]
                continue
            out.append((ordem, {"metodo": metodo, "rota": nome, "status": status, "vezes": len(recentes),
                                "ultimo": int(recentes[-1] * 1000)}))
        return [linha for _, linha in sorted(out, key=lambda x: -x[0])][:20]

    def _mapa(self, parede) -> dict:
        t = time.localtime(parede)
        hoje = date(t.tm_year, t.tm_mon, t.tm_mday).toordinal()
        linhas = [{"dia": d, "horas": [None] * 24} for d in DIAS]
        celulas = []
        for (dia, hora), (soma, n) in self._calor.items():
            if dia > hoje - CALOR_DIAS and n >= CALOR_MIN:
                semana = date.fromordinal(dia).weekday()
                media = round(soma / n, 1)
                linhas[semana]["horas"][hora] = media
                celulas.append((media, semana, hora))
        ponta = (lambda c: None if c is None else {"dia": DIAS[c[1]], "hora": c[2], "ms": c[0]})
        return {"desde": self.desde, "linhas": linhas, "pior": ponta(max(celulas, default=None)),
                "melhor": ponta(min(celulas, default=None))}

    def _saude(self, agora, perdas) -> dict:
        linhas = self._por_rota(agora, JANELA_SAUDE_MIN)
        api: dict = {}
        for (_, nome), (hist, _n, _e) in linhas.items():
            if calc.conta_na_api(nome):
                _junta(api, hist)
        store = linhas.get(("POST", "/api/store"), [{}])[0]
        return {"api": _p95(api), "store": _p95(store), "sinal": max(perdas, default=None)}
