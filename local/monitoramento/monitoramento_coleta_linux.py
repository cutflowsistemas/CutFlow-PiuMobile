"""Leitor do Linux (/proc e /sys). Serve à integração contínua e aos testes; a raiz é injetável."""

from __future__ import annotations

import os
from pathlib import Path

from monitoramento_coleta import Leitor

SETOR = 512   # o /proc/diskstats conta setores de 512 bytes em qualquer disco


class LeitorLinux(Leitor):
    def __init__(self, raiz="/", hz=None, pagina=None):
        self.raiz = Path(raiz)
        conf = getattr(os, "sysconf", None)   # não existe no Windows, onde este leitor só roda em teste
        self.hz = hz or (conf("SC_CLK_TCK") if conf else 100)
        self.pagina = pagina or (conf("SC_PAGE_SIZE") if conf else 4096)

    def processos(self):
        out = []
        for pasta in (self.raiz / "proc").iterdir():
            if not pasta.name.isdigit():
                continue
            try:
                texto = (pasta / "stat").read_text(encoding="utf-8", errors="replace")
            except OSError:   # o processo terminou no meio
                continue
            nome = texto[texto.index("(") + 1:texto.rindex(")")]
            campos = texto[texto.rindex(")") + 2:].split()   # o primeiro é o campo 3 (estado)
            out.append({"pid": int(pasta.name), "nome": nome, "threads": int(campos[17]),
                        "cpu": (int(campos[11]) + int(campos[12])) * 10_000_000 // self.hz,
                        "memoria": int(campos[21]) * self.pagina})
        return out

    def _texto(self, caminho: str) -> str:
        return (self.raiz / caminho).read_text(encoding="utf-8")

    def _linhas_cpu(self) -> dict:
        """{"cpu": (ocioso, total), "cpu0": ...}. Espera de disco conta como ociosa; convidado já está no usuário."""
        out = {}
        for linha in self._texto("proc/stat").splitlines():
            if linha.startswith("cpu"):
                nome, *campos = linha.split()
                v = [int(x) for x in campos[:8]]
                out[nome] = (v[3] + v[4], sum(v))
        return out

    def cpu(self):
        return self._linhas_cpu()["cpu"]

    def nucleos(self):
        return [v for n, v in self._linhas_cpu().items() if n != "cpu"]

    def _meminfo(self) -> dict:
        pares = (linha.split(":", 1) for linha in self._texto("proc/meminfo").splitlines() if ":" in linha)
        return {k: int(v.split()[0]) * 1024 for k, v in pares}

    def memoria(self):
        m = self._meminfo()
        return {"usada": m["MemTotal"] - m["MemAvailable"], "total": m["MemTotal"]}

    def swap(self):
        m = self._meminfo()
        return {"usada": m["SwapTotal"] - m["SwapFree"], "total": m["SwapTotal"]}

    def _velocidade(self, placa: Path):
        try:
            mbps = int((placa / "speed").read_text(encoding="utf-8"))
        except (OSError, ValueError):   # Wi-Fi não informa
            return None
        return mbps if mbps > 0 else None

    def rede(self):
        """Só placas com dispositivo de verdade e ligadas: loopback e pontes virtuais ficam fora."""
        contadores, placas = {}, []
        for linha in self._texto("proc/net/dev").splitlines()[2:]:
            nome, _, resto = linha.partition(":")
            nome = nome.strip()
            placa = self.raiz / "sys/class/net" / nome
            if not (placa / "device").exists() or (placa / "operstate").read_text(encoding="utf-8").strip() != "up":
                continue
            campos = resto.split()
            contadores[nome] = (int(campos[0]), int(campos[8]))
            placas.append({"tipo": "wifi" if (placa / "wireless").exists() else "cabo", "mbps": self._velocidade(placa)})
        return {"contadores": contadores, "placas": placas}

    def disco(self):
        le = grava = fila = discos = 0
        for linha in self._texto("proc/diskstats").splitlines():
            campos = linha.split()
            if not (self.raiz / "sys/block" / campos[2] / "device").exists():   # partição, loop, ramdisk
                continue
            le += int(campos[5]) * SETOR
            grava += int(campos[9]) * SETOR
            fila += int(campos[11])
            discos += 1
        if not discos:
            raise OSError("nenhum disco encontrado")
        return {"le": le, "grava": grava, "fila": fila}

    def ligado_ms(self):
        return round(float(self._texto("proc/uptime").split()[0]) * 1000)
