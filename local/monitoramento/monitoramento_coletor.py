"""Coletor: amostra a máquina a cada segundo numa thread, guarda 15 minutos em memória e monta o estado que a tela
recebe. O que é caro (disco, backup, motor) roda em outra thread, para nunca atrasar o segundo. Só lê.
"""

from __future__ import annotations

import logging
import os
import platform
import secrets
import socket
import threading
import time
from collections import deque

import engine
import store

import monitoramento_calc as calc
import monitoramento_dados as md
import monitoramento_integridade as integridade
from monitoramento_avisos import Avisos
from monitoramento_gravador import VIDA, Gravador

LOG = logging.getLogger("nest.server")
CAPACIDADE = 900          # amostras de 1 s: 15 minutos
INTERVALO = 1.0
INTERVALO_LENTO = 30.0
INTERVALO_MOTOR = 600.0   # find_motor avisa no console quando o motor está velho: não procurar toda hora
INTERVALO_RARO = 600.0    # estado dos discos e conferência do store.json
INTERVALO_MINUTO = 60.0
SEM_GRAVACAO = "O histórico não está sendo gravado."
ESPERA_TRAVA = 0.05
INICIO = time.monotonic()   # o módulo é importado uma vez por processo: vale como a partida do servidor

DA_GRAVACAO = ("gargalos", "alertas", "capacidade", "disponibilidade")
# motivo de cada bloco quando falta a leitura
MOTIVOS = {"processos": "Sem leitura dos processos nesta máquina agora.",
           "hardware": "O sistema não informou discos nem energia.", "integridade": "Aguardando a primeira conferência."}
DOS_PEDIDOS = ("sessoes", "rotas", "caminho", "erros", "seguranca", "eventos", "eventos_hoje", "calor")
FIXOS = {
    "temperatura_cpu": "O Windows não informa a temperatura da CPU sem um driver.",
    "versao": "O servidor não tem número de versão.",
    "latencia": "A latência de cada aparelho só poderia ser medida pelo navegador dele.",
    "rede_local": "O servidor não tem como saber a latência da rede, nem se o aparelho está no cabo ou no Wi-Fi.",
    "disco_detalhe": "Desgaste, horas e temperatura só aparecem com o Piu Core rodando como administrador.",
    "restauracao": "Nenhum teste de restauração foi registrado.",
}
SEM_MEDIDOR = "Os pedidos não estão sendo medidos."
DURACOES = 50             # encaixes terminados guardados para o tempo do motor
FALTA = {
    "cpu": "Sem leitura do processador nesta máquina agora.",
    "memoria": "Sem leitura da memória nesta máquina agora.",
    "swap": "Sem leitura do arquivo de paginação nesta máquina agora.",
    "rede": "Sem leitura das placas de rede nesta máquina agora.",
    "disco": "Sem leitura de gravação e leitura dos discos nesta máquina agora.",
}


def ler_motor(disponivel):
    """Estado do engine no mesmo processo, só leitura. None se a fila estiver ocupada: não espera."""
    if not engine.JOBS_LOCK.acquire(timeout=ESPERA_TRAVA):
        return None
    try:
        rodando = [j for j in engine.JOBS.values() if j.started and j.ended is None]
        fila = len(engine.QUEUE)
    finally:
        engine.JOBS_LOCK.release()
    agora = time.time()
    return {"disponivel": disponivel, "fila": fila, "max_rodando": engine.MAX_RUNNING, "max_fila": engine.MAX_QUEUED,
            "rodando": [_tarefa(j, agora) for j in sorted(rodando, key=lambda j: j.started)]}


def ler_tarefas():
    """{id: (começo, fim, deu erro, peças)} dos encaixes que já começaram; None se a fila estiver ocupada."""
    if not engine.JOBS_LOCK.acquire(timeout=ESPERA_TRAVA):
        return None
    try:
        tarefas = [(k, j) for k, j in engine.JOBS.items() if j.started]
    finally:
        engine.JOBS_LOCK.release()
    return {k: (j.started, j.ended, bool(j.ended and j.error),
                sum(len(g.get("items") or []) for g in (j.args[0].get("groups") or {}).values() if isinstance(g, dict)))
            for k, j in tarefas}


def _tarefa(j, agora) -> dict:
    chapas = {}
    if j.lock.acquire(timeout=ESPERA_TRAVA):   # só conta as chapas da prévia; nunca copia a solução
        try:
            chapas = {k: len(v.get("sheets") or []) for k, v in j.best.items() if isinstance(v, dict)}
        finally:
            j.lock.release()
    grupos = []
    pedido = j.args[0]
    for nome, g in (pedido.get("groups") or {}).items():
        if isinstance(g, dict):
            grupos.append({"nome": str(nome)[:80], "pecas": len(g.get("items") or []), "largura": g.get("w"),
                           "altura": g.get("h"), "chapas": chapas.get(nome)})
    return {"segundos": round(agora - j.started, 1), "limite_s": j.seconds, "parando": bool(j.stopping), "grupos": grupos}


class Coletor:
    def __init__(self, leitor, nucleo, relogio=time.monotonic, hora=time.time, pasta=store.data_dir,
                 intervalo=INTERVALO, intervalo_lento=INTERVALO_LENTO, medidor=None, dados=None, vida=VIDA):
        self.leitor, self.nucleo, self.medidor, self.dados = leitor, nucleo, medidor, dados
        self.vida_processo = vida
        self.gravador = None if dados is None else Gravador(dados, leitor, hora, vida)
        self.avisos = None if dados is None else Avisos(hora, vida)
        self._rev, self._regras, self._aviso_regras = 0, md.regras_padrao(), ""
        self._processos = self._processos_antes = self._servidor_mem = self._antivirus = None
        self._historia = {"memoria_servidor": [], "disco": [], "disco_total": None, "memoria_pico": [], "carga": [],
                          "antivirus": (0, 0)}
        self._disponibilidade = None
        self._minuto_em = self._raro_em = None
        self._gravado_ate = 0
        self._encaixes = None      # id -> já terminou; None até a primeira olhada
        self._duracoes: deque = deque(maxlen=DURACOES)   # ms dos encaixes que deram certo
        self._encaixes_certos = 0
        self._backup_visto = False
        self.relogio, self.hora, self.pasta = relogio, hora, pasta
        self.intervalo, self.intervalo_lento = intervalo, intervalo_lento
        self.vida = secrets.token_hex(6)
        self._trava = threading.Lock()
        self._amostras: deque = deque(maxlen=CAPACIDADE)
        self._seq = 0
        self._antes = None
        self._proxima = None
        self._lento = {"espaco": [], "backup": None, "rede": None, "dwgconv": None, "pastas": None, "motor_ok": None,
                       "discos": None, "energia": None, "integridade": None}
        self._motor_em = None
        self._parar = threading.Event()
        self._threads: list = []
        self._avisados: set = set()
        self._estado = self._montar(None, [])

    # ---------- passos ----------

    def passo(self) -> None:
        """Uma leitura rápida. A primeira só serve de base para as taxas."""
        agora = self.relogio()
        bruto = self.leitor.ler_rapido()
        antes, self._antes = self._antes, (agora, bruto)
        self._tenta("encaixes", self._acompanhar_motor)
        novas = list(self._amostras)
        amostra = None
        if antes is not None:
            amostra = self._amostra(antes[1], bruto, agora - antes[0])
            if self.medidor is not None:   # antes de montar o estado: a curva de telas é marcada aqui
                amostra["req"], amostra["telas"] = self.medidor.tirar_segundo()
            novas.append(amostra)
        estado = self._montar(bruto, novas)
        with self._trava:
            if amostra is not None:
                self._seq += 1
                self._amostras.append(amostra)
            self._estado = estado

    def _amostra(self, a, b, dt) -> dict:
        confiavel = calc.DT_MIN <= dt <= calc.DT_MAX

        def redondo(d):
            return None if d is None else {k: round(v, 1) if isinstance(v, float) else v for k, v in d.items()}

        rede_a, rede_b = (x["rede"] and x["rede"]["contadores"] for x in (a, b))
        return {"s": self._seq + 1, "t": int(self.hora() * 1000), "dt": round(dt * 1000),
                "cpu": calc.cpu_pct(a["cpu"], b["cpu"]) if confiavel else None,
                "nucleos": calc.nucleos_pct(a["nucleos"], b["nucleos"]) if confiavel else None,
                "mem": b["memoria"], "swap": b["swap"],
                "rede": redondo(calc.taxa_rede(rede_a, rede_b, dt)),
                "disco": redondo(calc.taxa_disco(a["disco"], b["disco"], dt)),
                "req": None, "telas": None}

    def _acompanhar_motor(self) -> None:
        """Começo e fim dos encaixes. O que já estava lá na primeira olhada não vira acontecimento."""
        tarefas = ler_tarefas()
        if tarefas is None:
            return
        antes = self._encaixes
        self._encaixes = {k: fim is not None for k, (_, fim, _, _) in tarefas.items()}
        if antes is None:
            return
        for chave, (comeco, fim, erro, pecas) in tarefas.items():
            terminado = antes.get(chave)
            if terminado is None and fim is None:
                self._anotar("Encaixe iniciado · %d peças" % pecas)
            if fim is None or terminado:
                continue
            if erro:
                self._anotar("Encaixe terminou com erro")
            else:
                self._duracoes.append((fim - comeco) * 1000)
                self._encaixes_certos += 1
                self._anotar("Encaixe terminado em " + calc.ms_texto((fim - comeco) * 1000))

    def _anotar(self, texto: str, tipo: str = "motor") -> None:
        if self.medidor is not None:
            self.medidor.evento(tipo, texto)

    def _tenta(self, nome, funcao, padrao=None):
        try:
            return funcao()
        except Exception as exc:
            self._avisa(nome, exc)
            return padrao

    def _avisa(self, nome, exc) -> None:
        chave = (nome, type(exc).__name__)
        if chave not in self._avisados:   # uma vez só: roda a cada segundo
            self._avisados.add(chave)
            LOG.exception("monitoramento: falha em %s", nome)

    def passo_lento(self) -> None:
        """Disco, backup, rede e motor. Cada um com a sua falha."""
        novo = dict(self._lento)
        dados = self.pasta()
        sistema = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
        novo["espaco"] = self._tenta("espaço", lambda: self.leitor.ler_espaco({"sistema": sistema, "dados": dados}), [])
        novo["backup"] = self._tenta("backup", self.nucleo["backup"])
        self._tenta("aviso de backup", lambda: self._acompanhar_backup(novo["backup"]))
        novo["rede"] = self._tenta("endereço", self.nucleo["rede"])
        novo["dwgconv"] = self._tenta("dwgconv", self.nucleo["dwgconv"])
        agora = self.relogio()
        raro = self._raro_em is None or agora - self._raro_em >= INTERVALO_RARO
        if raro:
            self._raro_em = agora
            novo["discos"] = self._tenta("estado dos discos", self.leitor.discos)
        novo["energia"] = self._tenta("energia", self.leitor.energia)
        contagem = self._tenta("arquivos", lambda: integridade.contar(dados, "backups"))
        copias = self._tenta("cópias diárias", lambda: integridade.contar(os.path.join(dados, "backups")))
        novo["pastas"] = None if contagem is None or copias is None else {"dados_bytes": contagem[1], "backups_bytes": copias[1]}
        antes = (novo["integridade"] or {}).get("store")
        store_agora = self._tenta("store.json", lambda: integridade.store_info(dados, raro))
        if store_agora and not raro:
            store_agora["valido"] = antes["valido"] if antes else None
        novo["integridade"] = None if contagem is None else {
            "store": store_agora, "dados": {"arquivos": contagem[0], "bytes": contagem[1]},
            "logs": integridade.logs(dados)}
        self._ler_regras()
        if self._motor_em is None or agora - self._motor_em >= INTERVALO_MOTOR:
            self._motor_em = agora
            novo["motor_ok"] = self._tenta("motor", lambda: engine.find_motor() is not None)
        self._lento = novo

    def _acompanhar_backup(self, resumo) -> None:
        """Um acontecimento a cada nova tentativa do backup automático (a primeira leitura só serve de base)."""
        if resumo is None:
            return
        ultimo = resumo["ultimo"]
        quando = ultimo["quando"] if ultimo else None
        if ultimo and self._backup_visto is not False and quando != self._backup_visto:
            self._anotar("Backup automático " + ("feito" if ultimo["ok"] else "falhou"), "backup")
        self._backup_visto = quando

    # ---------- processos, regras e registros ----------

    def passo_processos(self) -> None:
        agora = self.relogio()
        lista = self._tenta("processos", self.leitor.processos)
        if lista is None:
            self._processos = self._processos_antes = None
            return
        antes = self._processos_antes
        self._processos_antes = (agora, lista)
        resumo = calc.processos_resumo(antes and antes[1], lista, agora - antes[0] if antes else 0.0,
                                       os.cpu_count() or 1, os.getpid())
        self._processos = resumo
        por = {p["id"]: p for p in resumo}
        self._servidor_mem = por["servidor"]["memoria"] if "servidor" in por else None
        if resumo and resumo[0]["cpu"] is not None:
            uso = por["antivirus"]["cpu"] if "antivirus" in por else 0.0
            self._antivirus = uso if self._antivirus is None else max(self._antivirus, uso)

    def _ler_regras(self) -> None:
        if self.dados is None:
            return
        try:
            self._rev, self._regras = md.ler_regras()
            self._aviso_regras = ""
        except md.ErroRegra as exc:   # valem as últimas lidas
            self._aviso_regras = str(exc)
        if self.medidor is not None:
            self.medidor.limite_api = self._regras["api"]["limite"]

    def abrir_registros(self) -> None:
        """Marca a partida e traz de volta o que já estava gravado."""
        if self.dados is None:
            return
        self.gravador.abrir()
        self.gravador.carregar()
        self.avisos.carregar(self.dados.registro("alertas").iterar())
        if self.medidor is not None:
            self.medidor.semear_calor([(r["t"], r["api"][0], r["api"][1])
                                       for r in self.gravador.para_historico("7d", int(self.hora() * 1000)) if r.get("api")])
        self._ler_regras()
        self._resumir_historia()

    def passo_gravar(self) -> None:
        """Grava o histórico dos alertas na hora e, a cada minuto, o registro do minuto."""
        if self.dados is None:
            return
        linhas = self.avisos.colher()
        if linhas:
            self.dados.registro("alertas").acrescentar(*linhas)
            for x in linhas:
                if x["evento"] == "abriu":
                    self._anotar("Alerta: " + x["titulo"], "alerta")
        agora = self.relogio()
        if self._minuto_em is None:
            self._minuto_em = agora
        if agora - self._minuto_em < INTERVALO_MINUTO:
            return
        self._minuto_em = agora
        with self._trava:
            amostras = [a for a in self._amostras if a["s"] > self._gravado_ate]
            self._gravado_ate = self._seq
        colheita = self.medidor.colher() if self.medidor is not None else {
            "rotas": {}, "api": [0.0, 0], "lento": False, "store_lento": False}
        disco = self._disco_cheio(self._lento["espaco"])
        antivirus, self._antivirus = self._antivirus, None
        self.gravador.fechar_minuto(amostras, colheita, {
            "srv": self._servidor_mem, "av": antivirus,
            "disco": [disco["total"] - disco["livre"], disco["total"]] if disco else None})
        self._resumir_historia()

    @staticmethod
    def _disco_cheio(espaco):
        """O disco mais cheio entre o dos dados e o do sistema."""
        return max((e for e in espaco if e["total"]), key=lambda e: (e["total"] - e["livre"]) / e["total"], default=None)

    def _resumir_historia(self) -> None:
        """As séries que as projeções usam, e a disponibilidade. Só aqui os arquivos são relidos."""
        agora = int(self.hora() * 1000)
        horas = self.gravador.horas()
        picos: dict = {}
        for h in horas:
            if h.get("mem"):
                dia = calc.dia_de(h["t"])
                if dia not in picos or h["mem"][1] > picos[dia][1]:
                    picos[dia] = (h["t"] / 1000, h["mem"][1])
        carga = []
        for h in horas:
            hist = calc.hist_api(h)
            if h.get("telas") and sum(hist.values()) >= calc.PEDIDOS_MIN:
                carga.append((h["telas"], calc.percentil(hist, 95)))
        com_disco = [h for h in horas if h.get("disco")]
        ultimos = [r for r in self.gravador.ultimos(10) if r.get("av") is not None]
        self._historia = {
            "memoria_servidor": [(h["t"] / 1000, h["srv"]) for h in horas if h.get("srv") and h.get("vida") == self.vida_processo],
            "disco": [(h["t"] / 1000, h["disco"][0]) for h in com_disco],
            "disco_total": com_disco[-1]["disco"][1] if com_disco else None,
            "memoria_pico": [picos[d] for d in sorted(picos)], "carga": carga,
            "antivirus": (sum(r["av"] >= 10 and bool(r.get("store_lento")) for r in ultimos), len(ultimos))}
        batimentos = (r for r in self.dados.registro("batimentos").iterar()
                      if type(r.get("t")) is int and isinstance(r.get("tipo"), str) and isinstance(r.get("vida"), str))
        self._disponibilidade = calc.disponibilidade(batimentos, agora)

    def regra(self, corpo: dict) -> dict:
        self._exigir_gravacao()
        self._rev, self._regras = md.salvar_regra(corpo)
        self._aviso_regras = ""
        if self.medidor is not None:
            self.medidor.limite_api = self._regras["api"]["limite"]
        return self.avisos.vista(self._rev, self._regras, "")

    def reconhecer(self, corpo: dict) -> dict:
        self._exigir_gravacao()
        self.avisos.reconhecer(corpo.get("id"), corpo.get("rev"), self._regras)
        return self.avisos.vista(self._rev, self._regras, self._aviso_regras)

    def historico(self, periodo: str) -> dict:
        self._exigir_gravacao()
        agora = int(self.hora() * 1000)
        return calc.historico(periodo, self.gravador.iterar_historico(periodo, agora), agora)

    def _exigir_gravacao(self) -> None:
        if self.dados is None:
            raise md.ErroRegra(503, SEM_GRAVACAO)

    # ---------- estado ----------

    def _montar(self, bruto, amostras) -> dict:
        lento = self._lento
        bruto = bruto or {}
        agora_s = self.hora()
        memoria = bruto.get("memoria")
        discos = [{"nome": e["nome"], "pct": calc.pct(e["total"] - e["livre"], e["total"])}
                  for e in lento["espaco"] if e["total"]]
        resumo = lento["backup"]
        backup = self._tenta("estado do backup", lambda: calc.estado_backup(resumo, agora_s))
        motor = self._tenta("fila do motor", lambda: ler_motor(lento["motor_ok"]))
        if self.medidor is not None:
            self.medidor.motor_rodando = bool(motor and motor["rodando"])
        pedidos = self._pedidos(lento["rede"])
        medido = pedidos.pop("saude", None) or {}
        disco = max(discos, key=lambda d: d["pct"]) if discos else None
        estado_disco = calc.pior_disco(lento["discos"])
        cpu = calc.media_cpu(amostras, int(agora_s * 1000))
        mem = calc.pct(memoria["usada"], memoria["total"]) if memoria else None
        limites = dict(calc.LIMITES, **{i: self._regras[i]["limite"] for i in calc.LIMITES})
        saude = calc.saude({"cpu": cpu, "memoria": mem, "disco": disco, "backup": backup, "api": medido.get("api"),
                            "sinal": medido.get("sinal"), "estado_disco": estado_disco}, limites)
        gargalos = alertas = None
        if self.avisos is not None and bruto:
            gargalos = self._tenta("gargalos", lambda: self.avisos.gargalos(calc.detectar(
                self._para_detectar(motor, cpu, medido.get("sinal")))))
            self._tenta("alertas", lambda: self.avisos.passo({
                "cpu": cpu, "memoria": mem, "api": medido.get("api"), "sinal": medido.get("sinal"),
                "disco": disco["pct"] if disco else None,
                "estado_disco": None if estado_disco is None else int(estado_disco != "Healthy"),
                "backup": None if backup is None else int(backup in ("falhou", "atrasado"))}, self._regras))
        if self.avisos is not None:
            alertas = self.avisos.vista(self._rev, self._regras, self._aviso_regras)
            gargalos = [] if gargalos is None else gargalos
        espaco = list(lento["espaco"])
        if resumo and resumo["espaco"]:   # o disco do backup aparece, mas não entra na nota
            e = resumo["espaco"]
            espaco.append({"id": "backup", "nome": e["unidade"], "total": e["total"], "livre": e["livre"]})
        maquina = self._maquina(bruto, resumo, backup)
        hardware = None
        if lento["discos"] is not None or lento["energia"] is not None:
            hardware = {"discos": lento["discos"] or [], "energia": lento["energia"]}
        inteireza = lento["integridade"]
        if inteireza is not None:
            inteireza = dict(inteireza, backup=maquina["backup"], restauracao=None,
                             linhas_ruins=0 if self.dados is None else self.dados.linhas_ruins())
        blocos = {"processos": self._com_tendencia(motor), "hardware": hardware, "integridade": inteireza,
                  "gargalos": gargalos, "alertas": alertas,
                  "capacidade": None if self.dados is None else self._tenta(
                      "capacidade", lambda: self._capacidade(motor, mem, pedidos.get("sessoes"), lento["espaco"])),
                  "disponibilidade": self._disponibilidade}
        indisponivel = dict(FIXOS)
        if bruto:
            indisponivel.update({k: v for k, v in FALTA.items() if bruto.get(k) is None})
        if motor is None:
            indisponivel["motor"] = "A fila do motor estava ocupada nesta leitura."
        indisponivel.update({k: v for k, v in MOTIVOS.items() if blocos[k] is None})
        indisponivel.update({k: SEM_GRAVACAO for k in DA_GRAVACAO if blocos[k] is None})
        if self.medidor is None:
            indisponivel.update(dict.fromkeys(("req", "telas") + DOS_PEDIDOS, SEM_MEDIDOR))
        estado = {"saude": saude,
                  "pecas": calc.pecas(motor, lento["dwgconv"], backup, medido.get("api"), medido.get("store"), limites["api"]),
                  "maquina": maquina, "motor": motor, "espaco": espaco,
                  "pastas": lento["pastas"], "placas": (bruto.get("rede") or {}).get("placas", []),
                  "indisponivel": indisponivel, **blocos}
        estado.update({k: None for k in DOS_PEDIDOS})
        estado.update(pedidos)
        return estado

    def _para_detectar(self, motor, cpu, sinal) -> dict:
        medido = self.medidor.para_gargalos() if self.medidor is not None else {
            "p95_com": (None, 0), "p95_sem": (None, 0), "store_p95": None, "store_juntos": 0}
        h = self._historia
        return dict(medido, motor_rodando=None if motor is None else bool(motor["rodando"]), cpu=cpu, sinal=sinal,
                    antivirus=h["antivirus"], memoria_servidor=h["memoria_servidor"], disco=h["disco"],
                    disco_total=h["disco_total"])

    def _com_tendencia(self, motor):
        if self._processos is None:
            return None
        pontos = self._historia["memoria_servidor"]
        servidor = "coletando dados"
        if pontos and pontos[-1][0] - pontos[0][0] >= 2 * calc.DIA_S:
            por_dia = calc.regressao(pontos)[0] * calc.DIA_S
            servidor = "+%s por dia" % calc.tamanho_texto(por_dia) if por_dia >= calc.MIB else "estável"
        textos = {"servidor": servidor, "motor": "encaixando" if motor and motor["rodando"] else "parado"}
        return [dict(p, tendencia=textos.get(p["id"], "—")) for p in self._processos]

    def _capacidade(self, motor, mem, sessoes, espaco) -> dict:
        disco, h = self._disco_cheio(espaco), self._historia
        return calc.capacidade({
            "disco": h["disco"], "disco_total": disco["total"] if disco else None,
            "disco_usado": disco["total"] - disco["livre"] if disco else None, "memoria_pico": h["memoria_pico"],
            "memoria_pct": mem, "rodando": len(motor["rodando"]) if motor else None, "fila": motor["fila"] if motor else None,
            "telas": sessoes["agora"] if sessoes else None, "pico": sessoes["pico_hoje"] if sessoes else None,
            "carga": h["carga"]})

    def _pedidos(self, rede) -> dict:
        """Os blocos que vêm do medidor, com o tempo do motor junto das etapas do caminho."""
        if self.medidor is None:
            return {}
        bloqueios = self._tenta("bloqueios", self.nucleo["bloqueios"])
        resumo = self._tenta("pedidos", lambda: self.medidor.resumo(bloqueios, rede))
        if resumo is None:
            return {}
        duracoes = list(self._duracoes)
        resumo["caminho"]["etapas"].append({
            "id": "motor", "nome": "encaixe", "n": self._encaixes_certos,
            "p95": calc.percentil_dos(duracoes, 95) if len(duracoes) >= calc.PEDIDOS_MIN else None,
            "ultimo_ms": duracoes[-1] if duracoes else None})
        return resumo

    def _maquina(self, bruto, resumo, backup) -> dict:
        rede = self._lento["rede"]
        endereco = so_local = None
        if rede:
            so_local = not (rede["on"] and rede["enderecos"])
            endereco = "%s:%d" % ("127.0.0.1" if so_local else rede["enderecos"][0], rede["porta"])
        ligado = bruto.get("ligado_ms")
        recente = (resumo or {}).get("recente") or {}
        return {"nome": socket.gethostname(), "endereco": endereco, "so_local": so_local, "threads": os.cpu_count() or 1,
                "python": platform.python_version(),
                "ligado_pc_s": None if ligado is None else ligado // 1000,
                "ligado_servidor_s": int(self.relogio() - INICIO),
                "backup": None if resumo is None else {"estado": backup, "data": recente.get("data"),
                                                       "bytes": recente.get("bytes"), "copias": resumo["copias"]}}

    # ---------- entrega ----------

    def ao_vivo(self, pedido: int) -> dict:
        """Só memória: as amostras depois de `pedido` e o estado já montado."""
        with self._trava:
            seq, estado = self._seq, self._estado
            if pedido > seq:
                pedido = 0
            novas = []
            for a in reversed(self._amostras):
                if a["s"] <= pedido:
                    break
                novas.append(a)
            primeira = self._amostras[0]["s"] if self._amostras else None
        novas.reverse()
        espera = 1000 if self._proxima is None else int((self._proxima - self.relogio()) * 1000) + 50
        return {"v": 1, "vida": self.vida, "seq": seq, "agora": int(self.hora() * 1000),
                "prox_ms": max(250, min(1100, espera)),
                "parcial": pedido > 0 and primeira is not None and primeira > pedido + 1,
                "amostras": novas, "estado": estado}

    # ---------- threads ----------

    def iniciar(self) -> None:
        if self._threads:
            return
        self._parar.clear()
        self._tenta("abrir registros", self.abrir_registros)
        self._tenta("primeira leitura", self.passo)
        lacos = [("rapido", self.passo, self.intervalo, False), ("lento", self.passo_lento, self.intervalo_lento, True),
                 ("processos", self.passo_processos, self.intervalo, True)]
        if self.dados is not None:
            lacos.append(("gravador", self.passo_gravar, self.intervalo, False))
        for nome, passo, intervalo, ja in lacos:
            t = threading.Thread(target=self._laco, args=(passo, intervalo, ja), name="monitoramento-" + nome, daemon=True)
            self._threads.append(t)
            t.start()

    def _laco(self, passo, intervalo, ja) -> None:
        """Marca a próxima volta pelo relógio monotônico, sem acumular atraso."""
        proxima = time.monotonic() + (0 if ja else intervalo)
        while True:
            if passo == self.passo:
                self._proxima = self.relogio() + max(0.0, proxima - time.monotonic())
            if self._parar.wait(max(0.0, proxima - time.monotonic())):
                return
            self._tenta(passo.__name__, passo)
            proxima = max(proxima + intervalo, time.monotonic())

    def parar(self, final: bool = False) -> None:
        """final: o servidor está saindo (marca a parada limpa); senão o módulo foi recarregado."""
        self._parar.set()
        for t in self._threads:
            t.join(2)
        self._threads = []
        self._proxima = None
        if self.dados is None:
            return

        def fechar():
            linhas = self.avisos.colher()
            if linhas:
                self.dados.registro("alertas").acrescentar(*linhas)

        if final:   # o marcador primeiro: se o resto falhar, a parada já está registrada
            self._tenta("marcar a parada", self.gravador.parada)
        self._tenta("fechar os alertas", fechar)
        self._tenta("fechar os registros", lambda: self.gravador.fechar(final))
