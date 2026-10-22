"""Gera installer/icone.ico (simbolo CutFlow: capitone sobre a chapa) so com a biblioteca padrao.

Mesmo desenho de docs/marca/svg/cutflow.svg, em grade de 48 unidades.
Uso: python installer/icone.py
"""
import struct
import zlib
from pathlib import Path

SHEET, AC, TX = (27, 38, 51), (56, 189, 248), (241, 245, 249)
SEGS = [((24, 8), (40, 24)), ((40, 24), (24, 40)), ((24, 40), (8, 24)), ((8, 24), (24, 8)),
        ((16, 16), (32, 32)), ((32, 16), (16, 32))]
DOTS = [(16, 16), (32, 16), (16, 32), (32, 32), (24, 24)]
SS = 4  # amostras por eixo (antisserrilhado)


def _seg_d2(x, y, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2


def sample(x, y):
    """Cor RGBA do simbolo no ponto (x, y) em unidades 0..48, ou None fora do tile."""
    cx, cy = min(max(x, 12), 36), min(max(y, 12), 36)
    if (x - cx) ** 2 + (y - cy) ** 2 > 144:
        return None
    if any((x - a) ** 2 + (y - b) ** 2 <= 2.4 ** 2 for a, b in DOTS):
        return TX
    if any(_seg_d2(x, y, a, b) <= 1.25 ** 2 for a, b in SEGS):
        return TX
    if abs(x - 32) + abs(y - 24) <= 8:
        return AC
    return SHEET


def png(size: int) -> bytes:
    rows = []
    k = 48 / size / SS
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
