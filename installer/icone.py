"""Gera installer/icone.ico (símbolo PIÚ branco sobre preto, o ícone do Piu Core) só com a biblioteca padrão.

Mesmo desenho de docs/marca/svg/piu-core.svg (installer/marca_piu.py), em grade de 1000 unidades.
Uso: python installer/icone.py
"""
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marca_piu  # noqa: E402

PRETO, BRANCO = (0, 0, 0), (255, 255, 255)
ESC, TX0, TY0 = 0.6207, 180.0, 316.5
POLIGONOS = [[(TX0 + (x - marca_piu.SIM_X) * ESC, TY0 + (y - marca_piu.SIM_Y) * ESC) for x, y in pol] for pol in marca_piu.poligonos()]
CAIXAS = [((min(x for x, _ in pol), min(y for _, y in pol), max(x for x, _ in pol), max(y for _, y in pol)), pol) for pol in POLIGONOS]
SS = 4  # amostras por eixo (antisserrilhado)


def _dentro(x, y, pol):
    """Número de enrolamento (regra não-zero do SVG) do ponto no polígono."""
    w = 0
    for (ax, ay), (bx, by) in zip(pol, pol[1:] + pol[:1]):
        lado = (bx - ax) * (y - ay) - (x - ax) * (by - ay)
        if ay <= y < by and lado > 0:
            w += 1
        elif by <= y < ay and lado < 0:
            w -= 1
    return w != 0


def sample(x, y):
    """Cor RGB do ícone no ponto (x, y), em unidades 0..1000."""
    for (x0, y0, x1, y1), pol in CAIXAS:      # fora da caixa do polígono não há o que testar
        if x0 <= x <= x1 and y0 <= y <= y1 and _dentro(x, y, pol):
            return BRANCO
    return PRETO


def png(size: int) -> bytes:
    rows = []
    k = 1000 / size / SS
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            r = g = b = n = 0
            for sy in range(SS):
                for sx in range(SS):
                    c = sample((px * SS + sx + 0.5) * k, (py * SS + sy + 0.5) * k)
                    if c:
                        r += c[0]; g += c[1]; b += c[2]; n += 1
            row += bytes((r // n, g // n, b // n, 255 * n // (SS * SS))) if n else bytes(4)
        rows.append(bytes(row))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


def ico(sizes=(16, 32, 48, 256)) -> bytes:
    images = [png(s) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for s, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    return out + b"".join(images)


if __name__ == "__main__":
    data = ico()
    assert data[:4] == b"\x00\x00\x01\x00" and data.count(b"IEND") == 4
    target = Path(__file__).with_name("icone.ico")
    target.write_bytes(data)
    print(target, len(data), "bytes")
