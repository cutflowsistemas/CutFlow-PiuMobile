"""Faixa de alíquota do ISS (engine/iss-municipal.ts).

A LC 116/2003 fixa o teto em 5% (art. 8º, II) e a LC 157/2016 o piso em 2% (art. 8º-A), para todos os municípios.
Cada município define a própria alíquota por item da lista de serviços; essa tabela municipal (por código IBGE) não é
inventada aqui: entra pela tabela abaixo, com fonte e vigência, quando o escritório a tiver. Sem entrada para o
município, só o teto de 5% é certo; abaixo de 2% é "a verificar", porque há exceções legítimas (itens 7.02, 7.05 e
16.01 e Simples Nacional).
"""
from __future__ import annotations

# código IBGE do município (7 dígitos) -> {"min", "max", "fonte", "vigencia" (AAAA-MM-DD)}.
# Vazia até ser alimentada com fonte.
ISS_MUNICIPAL: dict = {}

ISS_PISO_LC116 = 2
ISS_TETO_LC116 = 5

# itens com alíquota abaixo de 2% permitida: construção civil (7.02, 7.05) e transporte coletivo (16.01)
_ITENS_SEM_PISO = ("0702", "0705", "1601")


def faixa_iss(city_code: str, service_code: str, simples_option: str, tabela=None) -> dict:
    """{"min", "max", "origem": "municipio"|"lc116", "semPiso": o piso de 2% não vale para o serviço ou prestador}."""
    m = (ISS_MUNICIPAL if tabela is None else tabela).get(city_code)
    if m is not None:   # nenhuma lei municipal passa do teto da LC 116
        return {"min": m["min"], "max": min(m["max"], ISS_TETO_LC116), "origem": "municipio", "semPiso": False}
    return {"min": ISS_PISO_LC116, "max": ISS_TETO_LC116, "origem": "lc116",
            "semPiso": service_code.startswith(_ITENS_SEM_PISO) or simples_option == "3"}


def julgar_aliquota(rate: float, faixa: dict) -> str:
    """Acima do máximo é sempre erro; abaixo do mínimo é erro só quando a faixa é a do município."""
    if rate > faixa["max"]:
        return "erro"
    if rate >= faixa["min"]:
        return "ok"
    if faixa["origem"] == "municipio":
        return "erro"
    return "ok" if faixa["semPiso"] else "a_verificar"
