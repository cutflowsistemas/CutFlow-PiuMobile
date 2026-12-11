"""Marca Piu Core: o símbolo PIÚ (do manual de marca da Piu Mobile) e a palavra CORE desenhada em traços.

Fonte única do desenho: gera os SVGs de docs/marca/svg e serve ao installer/icone.py.
Uso: python installer/marca_piu.py   (reescreve os SVGs da marca)
"""
from pathlib import Path

# símbolo PIÚ: 4 polígonos, no plano do manual (x 243..1274, y 137..729)
SIMBOLO = "M919.0 256.0 919.0 560.5 920.0 561.0 920.0 572.5 921.0 573.0 922.0 585.5 926.0 601.5 935.0 625.5 944.0 642.5 963.0 668.5 986.0 690.5 1010.0 706.5 1026.0 714.5 1045.0 721.5 1061.0 725.5 1081.5 727.5 1082.0 728.5 1119.5 727.5 1140.5 723.5 1156.5 718.5 1184.5 705.5 1212.5 685.5 1230.5 667.5 1230.5 666.0 1241.5 653.5 1249.5 639.0 1251.5 637.5 1261.5 616.5 1267.5 598.5 1271.5 580.5 1272.5 563.0 1273.5 562.5 1273.5 256.0 1168.0 256.0 1168.0 540.5 1167.0 541.0 1167.0 551.5 1164.0 563.5 1159.0 574.5 1153.0 583.5 1141.5 595.0 1122.5 606.0 1106.5 610.0 1083.0 609.0 1070.0 605.0 1059.0 599.0 1049.5 590.0 1048.0 590.0 1047.5 588.0 1041.5 582.5 1032.5 566.5 1028.5 553.5 1028.5 547.0 1027.5 546.5 1027.5 256.0ZM243.0 256.0 243.0 363.5 557.5 363.5 573.5 367.5 592.5 378.5 603.0 389.0 610.0 399.0 615.0 410.0 618.0 422.0 618.0 444.5 616.0 453.5 610.0 467.5 604.0 476.5 592.5 488.0 578.5 497.0 563.5 502.0 558.0 502.0 557.5 503.0 243.0 503.0 243.0 723.5 244.0 724.5 259.5 724.5 260.0 609.5 564.5 609.5 565.0 608.5 579.5 607.5 600.5 602.5 619.5 595.5 635.5 587.5 652.5 576.5 667.0 563.5 668.5 563.5 679.5 552.5 700.5 524.5 715.5 493.5 723.5 463.5 724.5 449.0 725.5 448.5 725.5 417.0 724.5 416.5 724.5 408.0 720.5 388.0 711.5 362.0 703.5 346.0 686.5 321.0 660.5 295.0 635.5 278.0 612.5 267.0 597.5 262.0 565.5 256.0ZM826.5 255.0 825.5 256.0 809.0 256.0 809.0 724.5 830.5 724.5 830.5 256.0ZM1085.0 137.0 1085.0 254.5 1106.5 254.5 1107.5 137.0Z"
SIM_X, SIM_Y, SIM_W, SIM_H = 243, 137, 1031, 592
# palavra CORE ao lado do símbolo: traços de 15 unidades, altura 118,5 (a da palavra MOBILE do manual)
CORE_X, CORE_FIM = 1622, 2215
CORE_TRACO = 15
CORE = ("M1726.95 419.39A54.5 51.75 0 1 0 1726.95 483.11"
        "M1813.5 451.25A54.5 51.75 0 1 0 1922.5 451.25A54.5 51.75 0 1 0 1813.5 451.25Z"
        "M1997.5 392V510.5M1990 399.5H2042.5A27.75 27.75 0 0 1 2042.5 455H1990M2030 455L2072.5 510.5"
        "M2145 392V510.5M2137.5 399.5H2215M2137.5 451.25H2205M2137.5 503H2215")
HORIZ_W = CORE_FIM + 4 - SIM_X          # largura do logo horizontal
PRETO, BRANCO, FOG = "#000000", "#FFFFFF", "#EBEBEB"


def svg_horizontal(fg: str, bg: str | None = None, largura: int = 792) -> str:
    alt = round(largura * SIM_H / HORIZ_W)
    fundo = f'<rect x="{SIM_X}" y="{SIM_Y}" width="{HORIZ_W}" height="{SIM_H}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{SIM_X} {SIM_Y} {HORIZ_W} {SIM_H}" width="{largura}" height="{alt}" role="img" aria-label="PIÚ CORE">'
            f'{fundo}<path fill="{fg}" d="{SIMBOLO}"/>'
            f'<path fill="none" stroke="{fg}" stroke-width="{CORE_TRACO}" d="{CORE}"/></svg>\n')


def svg_icone(fg: str = BRANCO, bg: str = PRETO, lado: int = 512) -> str:
    """Ícone do app: símbolo a 62% da largura, centrado em quadrado 1000 (sem cantos: o sistema aplica a máscara)."""
    esc = 0.6207
    tx, ty = 180, 316.5
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="{lado}" height="{lado}" role="img" aria-label="PIÚ CORE">'
            f'<rect width="1000" height="1000" fill="{bg}"/>'
            f'<path fill="{fg}" transform="translate({tx} {ty}) scale({esc}) translate({-SIM_X} {-SIM_Y})" d="{SIMBOLO}"/></svg>\n')


def poligonos() -> list[list[tuple[float, float]]]:
    """Os polígonos do símbolo como listas de pontos (para o rasterizador do ícone)."""
    saida = []
    for parte in SIMBOLO.split("M")[1:]:
        n = [float(v) for v in parte.replace("Z", " ").split()]
        saida.append(list(zip(n[0::2], n[1::2])))
    return saida


ARQUIVOS = {
    "piu-core.svg": lambda: svg_icone(),
    "piu-core-horizontal.svg": lambda: svg_horizontal(BRANCO, PRETO),
    "piu-core-horizontal-claro.svg": lambda: svg_horizontal(PRETO, FOG),
}

if __name__ == "__main__":
    destino = Path(__file__).resolve().parent.parent / "docs" / "marca" / "svg"
    for nome, gera in ARQUIVOS.items():
        (destino / nome).write_text(gera(), encoding="utf-8")
        print("escrito", nome)
