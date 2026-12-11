"""Alertas e gargalos em funcionamento: o estado de cada regra, o reconhecer e o histórico. Não lê nem grava arquivo:
quem grava é o coletor, com o que colher() devolve.
"""

from __future__ import annotations

import threading
import time
from collections import deque

import monitoramento_calc as calc
from monitoramento_dados import ErroRegra
from monitoramento_gravador import VIDA

HISTORICO_NA_TELA = 10


class Avisos:
    def __init__(self, hora=time.time, vida=VIDA):
        self.hora, self.vida = hora, vida
        self._trava = threading.Lock()
        self._estados = {r["id"]: calc.estado_alerta() for r in calc.REGRAS}
        self._ativos: dict = {}                # regra -> alerta
        self._gargalos = {ident: calc.estado_alerta() for ident, _, _ in calc.DETECTORES}
        self._achados: dict = {}               # detector -> última evidência
        self._historico: deque = deque(maxlen=50)   # encerrados, o mais novo primeiro
        self._pendentes: list = []             # linhas a gravar
        self._numero = 0

    def carregar(self, linhas) -> None:
        """O histórico gravado. O que ficou aberto numa execução anterior é encerrado agora."""
        abertos: dict = {}
        with self._trava:
            for x in linhas:
                if x.get("evento") == "abriu":
                    abertos[x.get("id")] = x
                elif x.get("evento") == "fechou" and x.get("id") in abertos:
                    self._encerrado(abertos.pop(x["id"]), x["t"], x["motivo"])
            for ident, x in abertos.items():
                proprio = str(ident).startswith(self.vida + "-")
                motivo = "monitoramento recarregado" if proprio else "servidor reiniciado"
                self._fechar_linha(x, motivo)
                if proprio:   # não repetir o número de um alerta desta execução
                    self._numero = max(self._numero, int(str(ident).rsplit("-", 1)[1]))

    def _encerrado(self, aberto, fim, motivo) -> None:
        self._historico.appendleft({"regra": aberto["regra"], "titulo": aberto["titulo"], "de": aberto["t"], "ate": fim,
                                    "motivo": motivo})

    def _fechar_linha(self, aberto, motivo) -> None:
        agora = int(self.hora() * 1000)
        self._pendentes.append({"evento": "fechou", "id": aberto["id"], "t": agora, "motivo": motivo})
        self._encerrado(aberto, agora, motivo)

    def passo(self, valores: dict, regras: dict) -> None:
        """Uma leitura de cada regra. valores: {id: número, 1/0 para sim ou não, ou None sem leitura}."""
        with self._trava:
            agora = self.hora()
            for base in calc.REGRAS:
                ident = base["id"]
                regra = regras[ident]
                if not regra["ligada"]:
                    self._estados[ident] = calc.estado_alerta()
                    if ident in self._ativos:
                        self._fechar_linha(self._ativos.pop(ident)["linha"], "regra desligada")
                    continue
                simples = regra["limite"] is None
                limite = 0.5 if simples else regra["limite"]
                valor = valores.get(ident)
                estado, evento = calc.passo_alerta(self._estados[ident], valor, agora, limite,
                                                   calc.saida_do_limite(base, regra["limite"]), regra["duracao_s"],
                                                   0 if simples else calc.SAIDA_S)
                self._estados[ident] = estado
                if evento == "disparou":
                    self._numero += 1
                    linha = {"evento": "abriu", "id": "%s-%d" % (self.vida, self._numero), "regra": ident,
                             "titulo": base["titulo"], "t": int(agora * 1000)}
                    self._pendentes.append(linha)
                    self._ativos[ident] = {"linha": linha, "reconhecido": False, "texto": ""}
                elif evento == "encerrou":
                    self._fechar_linha(self._ativos.pop(ident)["linha"], "voltou ao normal")
                alerta = self._ativos.get(ident)
                if alerta is not None:
                    alerta["texto"] = calc.texto_alerta(ident, valor, regra["limite"], regra["duracao_s"])

    def reconhecer(self, ident, rev, regras: dict) -> None:
        with self._trava:
            regra, alerta = next(((r, a) for r, a in self._ativos.items() if a["linha"]["id"] == ident), (None, None))
            if alerta is None:
                raise ErroRegra(404, "Esse alerta já não está ativo.")
            if type(rev) is not int or regras[regra]["_rv"] > rev:
                raise ErroRegra(409, "A regra deste alerta mudou. Confira de novo.")
            alerta["reconhecido"] = True

    def vista(self, rev: int, regras: dict, aviso: str) -> dict:
        with self._trava:
            niveis = {r["id"]: r["nivel"] for r in calc.REGRAS}
            ativos = [{"id": a["linha"]["id"], "regra": ident, "nivel": niveis[ident], "titulo": a["linha"]["titulo"],
                       "texto": a["texto"], "desde": a["linha"]["t"], "reconhecido": a["reconhecido"],
                       "sem_leitura": self._estados[ident]["sem_leitura"]} for ident, a in self._ativos.items()]
            ativos.sort(key=lambda x: (x["reconhecido"], -x["desde"]))
            return {"rev": rev, "ativos": ativos, "aviso": aviso,
                    "regras": [{"id": r["id"], "nome": r["nome"], "min": r["min"], "max": r["max"], "som": r["som"],
                                **{k: regras[r["id"]][k] for k in ("ligada", "limite", "duracao_s")}} for r in calc.REGRAS],
                    "historico": list(self._historico)[:HISTORICO_NA_TELA]}

    def gargalos(self, achados: dict) -> list:
        """Os que estão acontecendo, o de maior impacto primeiro. achados vem de calc.detectar()."""
        with self._trava:
            agora, out = self.hora(), []
            for ident, _, duracao in calc.DETECTORES:
                achado = achados.get(ident)
                valor = None if achado is None else 0 if achado is False else 1
                estado, _ = calc.passo_alerta(self._gargalos[ident], valor, agora, 0.5, 0.5, duracao)
                self._gargalos[ident] = estado
                if valor == 1:
                    self._achados[ident] = achado
                if estado["ativo"]:
                    out.append(dict(self._achados[ident], id=ident, desde=int(estado["desde"] * 1000)))
            return sorted(out, key=lambda x: -x["impacto"])

    def colher(self) -> list:
        with self._trava:
            linhas, self._pendentes = self._pendentes, []
            return linhas
