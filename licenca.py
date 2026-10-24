"""Licença (licenca.cflic): diz quais módulos personalizados rodam nesta máquina e até quando.

Formato: {"dados": {"cliente", "maquina", "modulos": [...], "validade": "AAAA-MM-DD"}, "assinatura": hex}.
A assinatura Ed25519 (assinatura.py) cobre os bytes canônicos de "dados" (canonico()).
"maquina" é o codigo_maquina() do PC do cliente: o mesmo arquivo copiado para outro PC não vale.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from pathlib import Path

import assinatura
from modpack import NAME_RE

DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_LICENCA = 64 * 1024


def canonico(dados: dict) -> bytes:
    return json.dumps(dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _guid() -> str:
    try:
        import winreg
    except ImportError:
        # fora do Windows (CI/testes): algo estável da máquina; o programa instalado só roda no Windows
        try:
            return Path("/etc/machine-id").read_text().strip()
        except OSError:
            import uuid
            return "%012x" % uuid.getnode()
    # KEY_WOW64_64KEY: Python 32 bits leria a visão redirecionada do registro, que não tem MachineGuid
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                        winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
        return str(winreg.QueryValueEx(k, "MachineGuid")[0])


def codigo_maquina() -> str:
    """SHA-256 do MachineGuid, 20 primeiros dígitos em grupos (XXXXX-XXXXX-XXXXX-XXXXX) para ditar."""
    h = hashlib.sha256(_guid().strip().lower().encode("utf-8")).hexdigest()[:20].upper()
    return "-".join(h[i:i + 5] for i in range(0, 20, 5))


def _norm(maquina: str) -> str:
    return maquina.replace("-", "").replace(" ", "").upper()


def emitir(dados: dict, chave_privada: bytes) -> str:
    """Texto do .cflic (usado só pela ferramenta do emissor e pelos testes)."""
    return json.dumps({"dados": dados, "assinatura": assinatura.assinar(canonico(dados), chave_privada).hex()},
                      ensure_ascii=False, indent=1)


def ler(caminho) -> dict:
    """Devolve "dados" de uma licença válida para esta máquina e dentro da validade; ValueError se não."""
    try:
        raw = Path(caminho).read_bytes()
    except OSError:
        raise ValueError("Licença não encontrada.") from None
    try:
        if len(raw) > MAX_LICENCA:
            raise ValueError
        doc = json.loads(raw.decode("utf-8"))
        dados, sig = doc["dados"], bytes.fromhex(doc["assinatura"])
        if not isinstance(dados, dict):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("Arquivo de licença ilegível.") from None
    if not assinatura.verificar(canonico(dados), sig):
        raise ValueError("Assinatura da licença inválida.")
    cliente, maquina, modulos, validade = (dados.get(k) for k in ("cliente", "maquina", "modulos", "validade"))
    if not isinstance(cliente, str) or not cliente.strip() or not isinstance(maquina, str):
        raise ValueError("Licença sem cliente ou máquina.")
    if not isinstance(modulos, list) or not all(isinstance(m, str) and NAME_RE.match(m) for m in modulos):
        raise ValueError("Lista de módulos inválida na licença.")
    if not isinstance(validade, str) or not DATA_RE.match(validade):
        raise ValueError("Validade inválida na licença.")
    try:
        fim = datetime.date.fromisoformat(validade)
    except ValueError:
        raise ValueError("Validade inválida na licença.") from None
    try:
        aqui = codigo_maquina()
    except OSError:
        raise ValueError("Não foi possível ler o código desta máquina.") from None
    if _norm(maquina) != _norm(aqui):
        raise ValueError("Licença emitida para outra máquina (esta é %s)." % aqui)
    if fim < datetime.date.today():
        raise ValueError("Licença vencida em %s." % validade)
    return dados


def modulo_liberado(lic: dict, nome: str) -> bool:
    """lic = retorno de ler(). Confere a validade de novo: o servidor pode ficar ligado além dela."""
    try:
        return nome in lic["modulos"] and datetime.date.fromisoformat(lic["validade"]) >= datetime.date.today()
    except (KeyError, TypeError, ValueError):
        return False
