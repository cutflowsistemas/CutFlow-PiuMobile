"""Assinatura Ed25519 dos pacotes de módulo (.cfmod) e das licenças (.cflic).

Só a chave pública vai no programa. A privada fica fora do repositório (pen drive) e só é usada
pela ferramenta do emissor para empacotar módulos e emitir licenças.
"""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# Chave pública (32 bytes em hex) do par gerado pela ferramenta do emissor. Ela só confere; quem
# assina é a chave privada, que nunca entra no repositório.
CHAVE_PUBLICA = "bc3637795f44725a210ee3d9fec2c373bab1d829269d773fb37d34bbbcc45af7"
ENV_TESTE = "NEST_PUBKEY_TEST"   # só para os testes; ignorada no executável compilado


def compilado() -> bool:
    """True no executável do Nuitka (ele põe __compiled__ nos globais de cada módulo compilado)."""
    return "__compiled__" in globals()


def chave_em_uso() -> bytes:
    raw = os.environ.get(ENV_TESTE)
    if raw and not compilado():   # no compilado a variável não pode trocar a chave de quem confere
        return bytes.fromhex(raw)
    return bytes.fromhex(CHAVE_PUBLICA)


def verificar(dados: bytes, assinatura: bytes, chave_publica: bytes | None = None) -> bool:
    """Nunca levanta erro: assinatura, chave ou formato inválidos dão False."""
    try:
        raw = chave_publica if chave_publica is not None else chave_em_uso()
        if len(raw) == 32 and raw[0] in (0, 1) and not any(raw[1:]):   # chave provisória/identidade: aceitaria assinatura forjada
            return False
        chave = Ed25519PublicKey.from_public_bytes(raw)
        chave.verify(assinatura, dados)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def assinar(dados: bytes, chave_privada: bytes) -> bytes:
    """chave_privada = 32 bytes crus (o que keygen grava em hex)."""
    return Ed25519PrivateKey.from_private_bytes(chave_privada).sign(dados)


def publica_de(chave_privada: bytes) -> bytes:
    return Ed25519PrivateKey.from_private_bytes(chave_privada).public_key().public_bytes_raw()
