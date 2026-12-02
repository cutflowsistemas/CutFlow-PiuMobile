"""Grava o que precisa sobreviver ao servidor: o batimento de cada minuto, os marcadores de partida e de parada limpa
e os registros por minuto (24 h) e por hora (30 dias). A "vida" é a do processo: recarregar o módulo não vira uma
partida nova.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import deque

import monitoramento_calc as calc

HORA_MS, DIA_MS = 3_600_000, 86_400_000
GUARDA_HORAS_MS = 30 * DIA_MS
LOG = logging.getLogger("nest.server")
VIDA = secrets.token_hex(6)   # este módulo é importado uma vez por processo
_VIDAS: dict = {}             # vida -> {"aberta", "parada"}


class Gravador:
    def __init__(self, dados, leitor, hora=time.time, vida=VIDA):
        self.dados, self.leitor, self.hora, self.vida = dados, leitor, hora, vida
        self._trava = threading.RLock()
        self._desfaz = None
        self._horas: list = []                  # registros por hora dos últimos 30 dias
        self._hora: list = []                   # os minutos da hora em andamento
        self._ultimos: deque = deque(maxlen=60)

    def _marcas(self) -> dict:
        return _VIDAS.setdefault(self.vida, {"aberta": False, "parada": False})

    def _gravar(self, tipo: str, **extra) -> None:
        # zero e "não" ficam de fora: é a linha que se repete 1440 vezes por dia, e quem lê já trata a ausência
        self.dados.registro("batimentos").acrescentar(
            {"t": int(self.hora() * 1000), "tipo": tipo, "vida": self.vida, **{k: v for k, v in extra.items() if v}})

    def _sono(self) -> int:
        try:
            return self.leitor.sono_ms() or 0
        except Exception:
            return 0

    def abrir(self) -> None:
        """Marca a partida (uma vez por processo) e passa a ouvir o fechamento da janela."""
        with self._trava:
            if not self._marcas()["aberta"]:
                self._marcas()["aberta"] = True
                self._gravar("inicio", sono=self._sono())
            self._desfaz = self.leitor.ouvir_fechamento(self.parada)

    def batimento(self, lento: bool) -> None:
        with self._trava:
            if not self._marcas()["parada"]:
                self._gravar("batimento", sono=self._sono(), lento=bool(lento))

    def parada(self) -> None:
        """Parada limpa. Chamada também pela thread do Windows quando a janela fecha: sem esperar por trava ocupada."""
        tem = self._trava.acquire(timeout=0.5)
        try:
            if not self._marcas()["parada"]:
                self._marcas()["parada"] = True
                self._gravar("parada")
        finally:
            if tem:
                self._trava.release()

    def fechar(self, final: bool) -> None:
        if final:
            self.parada()
        desfaz, self._desfaz = self._desfaz, None
        if desfaz:
            try:
                desfaz()
            except Exception:
                LOG.exception("monitoramento: falha ao deixar de ouvir o fechamento")

    # ---------- registros por minuto e por hora ----------

    def _iterar_validos(self, nome: str, desde: float):
        return (r for r in self.dados.registro(nome).iterar()
                if type(r.get("t")) is int and type(r.get("n")) is int and r["t"] >= desde)

    def _validos(self, nome: str, desde: float) -> list:
        return list(self._iterar_validos(nome, desde))

    def carregar(self) -> None:
        """Lê o que já está gravado e fecha as horas que ficaram sem registro."""
        with self._trava:
            agora = int(self.hora() * 1000)
            self._horas = self._validos("horas", agora - GUARDA_HORAS_MS)
            feitas, atual = {h["t"] for h in self._horas}, agora - agora % HORA_MS
            ultimos: deque = deque(maxlen=60)
            grupos: dict = {}   # só os minutos da hora em andamento e das horas que ficaram sem registro
            for r in self._iterar_validos("minutos", agora - DIA_MS):
                ultimos.append(r)
                hora = r["t"] - r["t"] % HORA_MS
                if hora == atual or hora not in feitas:
                    grupos.setdefault(hora, []).append(r)
            self._hora = grupos.pop(atual, [])
            for hora, lista in sorted(grupos.items()):
                self._consolidar(hora, lista)
            self._horas.sort(key=lambda h: h["t"])
            self._ultimos = ultimos

    def _consolidar(self, hora: int, lista: list) -> None:
        registro = calc.juntar(lista, hora)
        self.dados.registro("horas").acrescentar(registro)
        self._horas.append(registro)

    def fechar_minuto(self, amostras: list, colheita: dict, extras: dict) -> None:
        """Um registro com as amostras do minuto, o que o medidor juntou e o que veio do sistema; e o batimento."""
        with self._trava:
            agora = int(self.hora() * 1000)
            registro = dict(calc.agregar_amostras(amostras), t=agora - agora % 60_000, vida=self.vida,
                            req=sum(a["req"]["n"] for a in amostras if a.get("req")),
                            erros=sum(a["req"]["erros"] for a in amostras if a.get("req")),
                            rotas=colheita["rotas"], api=colheita["api"], store_lento=colheita["store_lento"], **extras)
            hora = registro["t"] - registro["t"] % HORA_MS
            if self._hora and self._hora[0]["t"] - self._hora[0]["t"] % HORA_MS != hora:
                anterior = self._hora[0]["t"] - self._hora[0]["t"] % HORA_MS
                self._consolidar(anterior, self._hora)
                self._hora = []
            self._hora.append(registro)
            self._ultimos.append(registro)
            self.dados.registro("minutos").acrescentar(registro)
            self.batimento(colheita["lento"])

    def horas(self) -> list:
        with self._trava:
            corte = self.hora() * 1000 - GUARDA_HORAS_MS
            self._horas = [h for h in self._horas if h["t"] >= corte]
            return list(self._horas)

    def ultimos(self, n: int) -> list:
        with self._trava:
            return list(self._ultimos)[-n:]

    def iterar_historico(self, periodo: str, agora_ms: int):
        """Os registros que respondem o período, um de cada vez: minutos até 24 h; em 7 dias, as horas e os minutos da
        hora atual."""
        desde = agora_ms - calc.PERIODOS[periodo][0] * 1000
        if periodo != "7d":
            return self._iterar_validos("minutos", desde)
        with self._trava:
            return iter([r for r in self._horas + self._hora if r["t"] >= desde])

    def para_historico(self, periodo: str, agora_ms: int) -> list:
        return list(self.iterar_historico(periodo, agora_ms))
