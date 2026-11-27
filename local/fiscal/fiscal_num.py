"""Números, dinheiro e datas com o comportamento do JavaScript do app original.

Dinheiro: centavos inteiros no banco, reais (float) no resto, como em lib/money.ts. Datas: milissegundos desde 1970;
o fuso é o de Brasília fixo em -03:00 (sem o horário de verão de antes de 2019).
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext

NAN = float("nan")
TZ_MS = -3 * 3_600_000
DIA_MS = 86_400_000

# campos em centavos no banco; qty, unitValue e alíquotas seguem REAL
DOC_MONEY = ("vProd", "vFrete", "vSeg", "vDesc", "vOutro", "vIpi", "total", "vBc", "vIcms", "vPis", "vCofins", "vIbs", "vCbs")
ITEM_MONEY = ("total", "vIcms", "vPis", "vCofins", "vIbs", "vCbs")

# o que String.prototype.trim e Number() tratam como espaço (difere do str.strip do Python)
_JS_ESPACOS = ("\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
               "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
_DECIMAL_RE = re.compile(r"[+-]?(Infinity|([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?)")
_BASE_RE = re.compile(r"0([xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)")
_ISO_RE = re.compile(r"([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?"
                     r"(?:[Tt ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?([Zz]|[+-][0-9]{2}:?[0-9]{2})?)?")


def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def to_number(v) -> float:
    """Number(v) do JavaScript: texto inválido vira NaN, texto vazio e None (null) viram 0."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return NAN
    s = v.strip(_JS_ESPACOS)
    if not s:
        return 0.0
    if _BASE_RE.fullmatch(s):
        try:
            return float(int(s, 0))
        except OverflowError:
            return math.inf
    return float(s) if _DECIMAL_RE.fullmatch(s) else NAN


def js_round(x):
    """Math.round: empate vai para +infinito (2.5 -> 3, -2.5 -> -2). NaN e infinito passam como estão."""
    if not math.isfinite(x):
        return x
    base = math.floor(x)
    return base + 1 if x - base >= 0.5 else base


def to_cents(reais) -> int:
    """Reais para centavos inteiros (toCents): o que não é número finito vale 0."""
    if not _numero(reais) or not math.isfinite(reais):
        return 0
    cents = js_round(reais * 100)
    return cents if isinstance(cents, int) else 0


def from_cents(cents) -> float:
    return float(cents or 0) / 100


def to_db(obj: dict, fields) -> dict:
    """Cópia com os campos listados (quando numéricos) convertidos de reais para centavos."""
    out = dict(obj)
    for f in fields:
        if _numero(out.get(f)):
            out[f] = to_cents(out[f])
    return out


def from_db(row, fields) -> dict:
    """Cópia (dict) da linha com os campos listados convertidos de centavos para reais; NULL continua None."""
    out = dict(row)
    for f in fields:
        if out.get(f) is not None:
            out[f] = from_cents(out[f])
    return out


def json_dumps(obj) -> str:
    """JSON.stringify: NaN e infinito viram null; sem espaços e com acentos."""
    return json.dumps(json_safe(obj), ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def json_safe(obj):
    """Cópia com NaN e infinito trocados por None."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return obj


def to_fixed(x, digits: int = 0) -> str:
    """Number.prototype.toFixed: arredonda o valor binário exato; empate afasta do zero."""
    x = float(x)
    if math.isnan(x):
        return "NaN"
    if abs(x) >= 1e21:
        return ("-Infinity" if x < 0 else "Infinity") if math.isinf(x) else repr(x)
    with localcontext() as ctx:
        ctx.prec = 200
        txt = format(Decimal(abs(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP), "f")
    return ("-" if x < 0 else "") + txt


def fmt_number(v, min_digits: int = 0, max_digits: int = 3) -> str:
    """v.toLocaleString('pt-BR', {minimumFractionDigits, maximumFractionDigits}).
    Como o Intl, arredonda a menor escrita decimal do número (1.005 -> "1,01"), diferente do toFixed."""
    v = float(v)
    if math.isnan(v):
        return "NaN"
    sinal = "-" if math.copysign(1.0, v) < 0 else ""   # o Intl mantém o sinal do zero: "-0,00"
    if math.isinf(v):
        return sinal + "∞"
    with localcontext() as ctx:
        ctx.prec = 400
        txt = format(Decimal(repr(abs(v))).quantize(Decimal(1).scaleb(-max_digits), rounding=ROUND_HALF_UP), "f")
    inteiro, _, fracao = txt.partition(".")
    fracao = fracao.rstrip("0").ljust(min_digits, "0")
    grupos = format(int(inteiro), ",").replace(",", ".")
    return sinal + grupos + ("," + fracao if fracao else "")


def fmt_brl(v) -> str:
    """Moeda pt-BR do Intl: "R$" + espaço não separável (U+00A0). Os textos que escrevem "R$ " com espaço comum
    usam "R$ " + fmt_number(v, 2, 2)."""
    txt = fmt_number(v, 2, 2)
    sinal = "-" if txt.startswith("-") else ""
    return sinal + "R$\u00a0" + txt[len(sinal):]


def fmt_pct(v, max_digits: int = 2) -> str:
    return fmt_number(v, 0, max_digits) + "%"


def parse_date(text):
    """new Date(texto).getTime() para datas ISO; None quando o JavaScript daria data inválida.
    Só a data = meia-noite UTC; data e hora sem fuso = -03:00. Dia 29 a 31 num mês curto avança para o mês seguinte,
    como no V8. Formatos fora do ISO ("2026-1-2", "20/10/2026") são recusados."""
    if not isinstance(text, str):
        return None
    m = _ISO_RE.fullmatch(text)
    if not m:
        return None
    ano, mes, dia, h, mi, s, frac, fuso = m.groups()
    ano, mes, dia = int(ano), int(mes or 1), int(dia or 1)
    if ano < 1 or not 1 <= mes <= 12 or not 1 <= dia <= 31:
        return None
    ms = (date(ano, mes, 1).toordinal() - date(1970, 1, 1).toordinal() + dia - 1) * DIA_MS
    if h is None:
        return ms
    h, mi, s = int(h), int(mi), int(s or 0)
    milis = int((frac or "")[:3].ljust(3, "0"))
    if h > 24 or mi > 59 or s > 59 or (h == 24 and (mi or s or milis)):
        return None
    ms += h * 3_600_000 + mi * 60_000 + s * 1000 + milis
    if fuso is None:
        return ms - TZ_MS
    if fuso in "Zz":
        return ms
    oh, om = int(fuso[1:3]), int(fuso[-2:])
    if oh > 23 or om > 59:
        return None
    desvio = (oh * 60 + om) * 60_000
    return ms - desvio if fuso[0] == "+" else ms + desvio


def day_start(day: str):
    """Meia-noite de Brasília de uma data AAAA-MM-DD (inicioDoDia)."""
    return parse_date(day + "T00:00:00-03:00")


def _quando(ms: int) -> datetime:
    return datetime(1970, 1, 1) + timedelta(milliseconds=ms)


def iso(ms):
    """date.toISOString(); None continua None."""
    if ms is None:
        return None
    d = _quando(ms)
    return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond // 1000)


def date_br(ms) -> str:
    """toLocaleDateString('pt-BR') no fuso de Brasília; vazio sem data."""
    if ms is None:
        return ""
    d = _quando(ms + TZ_MS)
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


def time_br(ms) -> str:
    """Hora HH:MM:SS no fuso de Brasília; vazio sem data."""
    if ms is None:
        return ""
    d = _quando(ms + TZ_MS)
    return "%02d:%02d:%02d" % (d.hour, d.minute, d.second)
