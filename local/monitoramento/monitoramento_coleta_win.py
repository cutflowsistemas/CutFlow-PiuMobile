"""Leitor do Windows, só com ctypes. As DLLs são carregadas dentro da classe: o arquivo importa em qualquer sistema
(as funções de bytes são testadas no Linux).
"""

from __future__ import annotations

import ctypes
import json
import mmap
import os
import struct
import subprocess

from monitoramento_coleta import Leitor

SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LIMITE_CONSULTA = 15      # segundos para o PowerShell responder
ENTRADA_PROCESSO = 256    # parte fixa de SYSTEM_PROCESS_INFORMATION (x64)
# sem administrador o Windows só informa nome, tipo, tamanho e estado; desgaste, horas e temperatura vêm vazios
CONSULTA_DISCOS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='SilentlyContinue'; "
    "$r = Get-PhysicalDisk -ErrorAction Stop | ForEach-Object { $c = $_ | Get-StorageReliabilityCounter; "
    "[pscustomobject]@{nome=$_.FriendlyName;tipo=\"$($_.MediaType)\";tamanho=$_.Size;estado=\"$($_.HealthStatus)\";"
    "desgaste=$c.Wear;horas=$c.PowerOnHours;temperatura=$c.Temperature;erros=$c.ReadErrorsUncorrected} }; "
    "ConvertTo-Json -Compress -InputObject @($r)")

U32, U64, I32, U8, U16 = ctypes.c_uint32, ctypes.c_uint64, ctypes.c_int32, ctypes.c_uint8, ctypes.c_uint16
LOOPBACK, WIFI, CABO = 24, 71, 6   # tipos de interface (IANA)
CONTADORES_DISCO = ("Disk Read Bytes/sec", "Disk Write Bytes/sec", "Current Disk Queue Length")


class LinhaPlaca(ctypes.Structure):
    """MIB_IF_ROW2 (netioapi.h), 1352 bytes."""
    _fields_ = [("luid", U64), ("indice", U32), ("guid", U8 * 16), ("apelido", U16 * 257), ("descricao", U16 * 257),
                ("tam_endereco", U32), ("endereco", U8 * 32), ("endereco_fixo", U8 * 32), ("mtu", U32), ("tipo", U32),
                ("tunel", I32), ("midia", I32), ("meio_fisico", I32), ("acesso", I32), ("direcao", I32), ("flags", U8),
                ("estado", I32), ("estado_adm", I32), ("conexao", I32), ("rede", U8 * 16), ("tipo_conexao", I32),
                ("velocidade_envio", U64), ("velocidade", U64)] + [(n, U64) for n in (
                    "entrada", "in_unicast", "in_outros", "in_descartes", "in_erros", "in_desconhecidos", "in_uni_bytes",
                    "in_multi_bytes", "in_broad_bytes", "saida", "out_unicast", "out_outros", "out_descartes",
                    "out_erros", "out_uni_bytes", "out_multi_bytes", "out_broad_bytes", "out_fila")]


class _Nucleo(ctypes.Structure):   # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION
    _fields_ = [("ocioso", ctypes.c_int64), ("kernel", ctypes.c_int64), ("usuario", ctypes.c_int64),
                ("dpc", ctypes.c_int64), ("interrupcao", ctypes.c_int64), ("interrupcoes", U32)]


class _Memoria(ctypes.Structure):   # MEMORYSTATUSEX
    _fields_ = [("tamanho", U32), ("carga", U32)] + [(n, U64) for n in (
        "total", "livre", "pag_total", "pag_livre", "virt_total", "virt_livre", "virt_ext")]


class _Bruto(ctypes.Structure):   # PDH_RAW_COUNTER
    _fields_ = [("status", U32), ("hora", U32 * 2), ("valor", ctypes.c_int64), ("segundo", ctypes.c_int64), ("n", U32)]


class _Energia(ctypes.Structure):   # SYSTEM_POWER_STATUS
    _fields_ = [("tomada", U8), ("bateria", U8), ("carga", U8), ("economia", U8), ("resta", U32), ("cheia", U32)]


def ler_paginacao(buf: bytes, pagina: int) -> dict:
    """Soma das entradas de SystemPagefileInformation (próximo, total, em uso, pico, em páginas; nome)."""
    total = uso = pos = 0
    while pos + 16 <= len(buf):
        proximo, t, u, _pico = struct.unpack_from("<4I", buf, pos)
        total, uso = total + t, uso + u
        if not proximo:
            break
        pos += proximo
    return {"usada": uso * pagina, "total": total * pagina}


def ler_processos(buf: bytes, endereco: int) -> list:
    """SystemProcessInformation: uma entrada por processo; o nome fica no mesmo bloco, apontado por endereço absoluto."""
    out, pos = [], 0
    while pos + ENTRADA_PROCESSO <= len(buf):
        proximo, threads = struct.unpack_from("<II", buf, pos)
        privada = struct.unpack_from("<q", buf, pos + 8)[0]
        usuario, nucleo = struct.unpack_from("<qq", buf, pos + 40)
        tamanho = struct.unpack_from("<H", buf, pos + 56)[0]
        ponteiro = struct.unpack_from("<Q", buf, pos + 64)[0]
        pid = struct.unpack_from("<Q", buf, pos + 80)[0]
        inicio = ponteiro - endereco
        nome = buf[inicio:inicio + tamanho].decode("utf-16-le", "replace") if 0 <= inicio <= len(buf) - tamanho else ""
        out.append({"pid": pid, "nome": nome, "threads": threads, "cpu": usuario + nucleo, "memoria": privada})
        if not proximo:
            break
        pos += proximo
    return out


def energia_de(tomada: int, bateria: int, carga: int, segundos: int) -> dict:
    """GetSystemPowerStatus. Um nobreak ligado por USB aparece como bateria; 128 = sem bateria, 255 = não se sabe."""
    tem = bateria not in (128, 255)
    return {"na_tomada": {0: False, 1: True}.get(tomada), "bateria_pct": carga if tem and carga <= 100 else None,
            "autonomia_min": segundos // 60 if tem and segundos != 0xFFFFFFFF else None, "nobreak": tem}


def ler_discos(texto: str) -> list:
    dados = json.loads(texto.lstrip("﻿"))
    out = []
    for d in dados if isinstance(dados, list) else [dados]:
        if not isinstance(d, dict):
            continue
        item = {k: d[k][:80] if isinstance(d.get(k), str) else "" for k in ("nome", "tipo", "estado")}
        item["nome"] = item["nome"] or "disco"
        for k in ("tamanho", "desgaste", "horas", "temperatura", "erros"):
            item[k] = d[k] if type(d.get(k)) is int else None
        out.append(item)
    if not out:
        raise ValueError("nenhum disco na resposta")
    return out


def placa_vale(flags: int, estado: int, tipo: int) -> bool:
    """Só placa física (bit 0), que não é filtro sobre outra (bit 1), ligada e que não é o loopback."""
    return bool(flags & 1) and not flags & 2 and estado == 1 and tipo != LOOPBACK


def tipo_placa(tipo: int) -> str:
    return {CABO: "cabo", WIFI: "wifi"}.get(tipo, "outra")


class LeitorWindows(Leitor):
    def __init__(self):
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.GetTickCount64.restype = U64
        self.nt = ctypes.WinDLL("ntdll")
        self.nt.NtQuerySystemInformation.restype = ctypes.c_long
        self.ip = ctypes.WinDLL("iphlpapi")
        self.ip.FreeMibTable.argtypes = [ctypes.c_void_p]
        self.pdh = ctypes.WinDLL("pdh")
        self._consulta = None

    def cpu(self):
        t = [U64(), U64(), U64()]   # ocioso, kernel (inclui o ocioso), usuário
        if not self.k.GetSystemTimes(*[ctypes.byref(x) for x in t]):
            raise ctypes.WinError(ctypes.get_last_error())
        return t[0].value, t[1].value + t[2].value

    def _nt(self, classe: int, buf) -> int:
        usado = U32()
        status = self.nt.NtQuerySystemInformation(classe, buf, ctypes.sizeof(buf), ctypes.byref(usado))
        if status:
            raise OSError("NtQuerySystemInformation(%d) = 0x%08X" % (classe, status & 0xFFFFFFFF))
        return usado.value

    def nucleos(self):
        arr = (_Nucleo * min(os.cpu_count() or 1, 64))()   # a consulta responde por um grupo de até 64
        n = self._nt(8, arr) // ctypes.sizeof(_Nucleo)
        return [(x.ocioso, x.kernel + x.usuario) for x in arr[:n]]

    def memoria(self):
        m = _Memoria(tamanho=ctypes.sizeof(_Memoria))
        if not self.k.GlobalMemoryStatusEx(ctypes.byref(m)):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"usada": m.total - m.livre, "total": m.total}

    def swap(self):
        buf = ctypes.create_string_buffer(4096)
        n = self._nt(18, buf)
        return ler_paginacao(buf.raw[:n], mmap.PAGESIZE)

    def rede(self):
        tabela = ctypes.c_void_p()
        if self.ip.GetIfTable2(ctypes.byref(tabela)):
            raise OSError("GetIfTable2 falhou")
        try:
            n = U32.from_address(tabela.value).value
            linhas = (LinhaPlaca * n).from_address(tabela.value + 8)
            contadores, placas = {}, []
            for x in linhas:
                if placa_vale(x.flags, x.estado, x.tipo):
                    contadores[x.luid] = (x.entrada, x.saida)
                    mbps = x.velocidade // 1_000_000 if x.velocidade < 2 ** 63 else 0
                    placas.append({"tipo": tipo_placa(x.tipo), "mbps": mbps or None})
            return {"contadores": contadores, "placas": placas}
        finally:
            self.ip.FreeMibTable(tabela)

    def _abrir_disco(self):
        consulta = ctypes.c_void_p()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(consulta)):
            raise OSError("PdhOpenQuery falhou")
        contadores = []
        for nome in CONTADORES_DISCO:
            c = ctypes.c_void_p()
            # nomes em inglês: no Windows em português os contadores são traduzidos
            if self.pdh.PdhAddEnglishCounterW(consulta, "\\PhysicalDisk(_Total)\\" + nome, None, ctypes.byref(c)):
                self.pdh.PdhCloseQuery(consulta)
                raise OSError("contador de disco indisponível")
            contadores.append(c)
        self._consulta = (consulta, contadores)

    def disco(self):
        """Bytes lidos e gravados desde que o Windows ligou, e a fila agora, somando todos os discos."""
        if self._consulta is None:
            self._abrir_disco()
        consulta, contadores = self._consulta
        if self.pdh.PdhCollectQueryData(consulta):
            raise OSError("PdhCollectQueryData falhou")
        valores = []
        for c in contadores:
            bruto = _Bruto()
            if self.pdh.PdhGetRawCounterValue(c, None, ctypes.byref(bruto)) or bruto.status > 1:   # 0 válido, 1 novo
                raise OSError("contador de disco sem dado")
            valores.append(bruto.valor)
        return {"le": valores[0], "grava": valores[1], "fila": valores[2]}

    def ligado_ms(self):
        return self.k.GetTickCount64()

    def processos(self):
        """Uma consulta só, sem abrir processo nenhum: enxerga também o antivírus, que recusa OpenProcess."""
        tamanho = getattr(self, "_tam_processos", 1 << 20)
        for _ in range(5):
            buf = ctypes.create_string_buffer(tamanho)
            usado = U32()
            status = self.nt.NtQuerySystemInformation(5, buf, tamanho, ctypes.byref(usado)) & 0xFFFFFFFF
            if status == 0xC0000004:   # não coube: a lista cresceu
                tamanho = usado.value + (1 << 16)
                continue
            if status:
                raise OSError("NtQuerySystemInformation(5) = 0x%08X" % status)
            self._tam_processos = tamanho
            return ler_processos(ctypes.string_at(buf, usado.value), ctypes.addressof(buf))
        raise OSError("a lista de processos não coube")

    def discos(self):
        feito = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", CONSULTA_DISCOS],
                               capture_output=True, timeout=LIMITE_CONSULTA, creationflags=SEM_JANELA)
        if feito.returncode:
            raise OSError("o Windows não respondeu sobre os discos")
        return ler_discos(feito.stdout.decode("utf-8", "replace"))

    def energia(self):
        e = _Energia()
        if not self.k.GetSystemPowerStatus(ctypes.byref(e)):
            raise ctypes.WinError(ctypes.get_last_error())
        return energia_de(e.tomada, e.bateria, e.carga, e.resta)

    def sono_ms(self):
        """O relógio de ligado conta a suspensão; o "sem interrupção" não. A diferença é o tempo suspenso."""
        acordado = U64()   # em unidades de 100 ns
        if not self.k.QueryUnbiasedInterruptTime(ctypes.byref(acordado)):
            raise ctypes.WinError(ctypes.get_last_error())
        return max(0, self.k.GetTickCount64() - acordado.value // 10_000)

    def ouvir_fechamento(self, ao_fechar):
        """Fechar a janela (2), sair da conta (5) e desligar (6). Devolve falso: o Windows segue como sempre."""
        def trata(evento):
            if evento in (2, 5, 6):
                try:
                    ao_fechar()
                except Exception:
                    pass   # o Windows está encerrando o programa: nada a fazer com o erro
            return 0

        rotina = ctypes.WINFUNCTYPE(ctypes.c_int, U32)(trata)
        self.k.SetConsoleCtrlHandler(rotina, 1)
        return lambda: self.k.SetConsoleCtrlHandler(rotina, 0)
