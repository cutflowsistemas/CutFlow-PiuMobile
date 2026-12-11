"""Leitura do sistema operacional: a interface comum e a escolha do leitor.

Cada métrica é um método que devolve o contador bruto ou levanta; ler_rapido() isola as falhas, então uma métrica
quebrada vira None sem derrubar as outras. As taxas ficam no monitoramento_calc.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


class Leitor:
    METRICAS = ("cpu", "nucleos", "memoria", "swap", "rede", "disco", "ligado_ms")

    def ler_rapido(self) -> dict:
        out = {}
        for nome in self.METRICAS:
            try:
                out[nome] = getattr(self, nome)()
            except Exception:
                out[nome] = None
        return out

    def processos(self) -> list:
        """[{"pid", "nome", "threads", "cpu" (100 ns acumulados), "memoria"}]."""
        raise OSError("lista de processos indisponível neste sistema")

    def discos(self) -> list:
        raise OSError("estado dos discos indisponível neste sistema")

    def energia(self) -> dict:
        raise OSError("energia indisponível neste sistema")

    def sono_ms(self):
        """Tempo que o computador passou suspenso desde que ligou; None se o sistema não informa."""
        return None

    def ouvir_fechamento(self, ao_fechar):
        """Chama ao_fechar() quando o sistema encerra o programa; devolve a função que desfaz. Fora do Windows o
        servidor só sai pelo Ctrl+C, que o gancho já trata."""
        return lambda: None

    def ler_espaco(self, pastas: dict) -> list:
        """Espaço do disco de cada pasta ({id: caminho}); só a unidade sai, nunca o caminho."""
        out = []
        for ident, pasta in pastas.items():
            try:
                uso = shutil.disk_usage(pasta)
            except OSError:
                continue
            out.append({"id": ident, "nome": Path(pasta).resolve().drive or "/", "total": uso.total, "livre": uso.free})
        return out


def leitor() -> Leitor:
    if os.name == "nt":
        import monitoramento_coleta_win
        return monitoramento_coleta_win.LeitorWindows()
    import monitoramento_coleta_linux
    return monitoramento_coleta_linux.LeitorLinux()
