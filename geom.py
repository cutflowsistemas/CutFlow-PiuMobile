"""Geometria das peças, compartilhada por quem precisa conferir ou preparar o encaixe.

O encaixe em si é feito pelo motor compilado (pasta `motor/`, em Rust). Este módulo tem só a
geometria em volta dele, que roda em Python:

- `transform`: gira e espelha os contornos de uma peça e leva o resultado para a origem;
- `hull_angles`: ângulos que deitam um lado do casco convexo sobre o eixo X (peça curva com a
  corda do arco na borda) e os que dão o menor retângulo envolvente;
- `Body`, `slide`, `sweep_pts`, `body_dist`: distância real entre contornos e quanto uma peça
  desliza até encostar na folga pedida.

Quem usa: `engine.py` (canto e sentido do encaixe, peças paralelas, corte comum, desespelhar a
saída do motor), o módulo de Produção (desenhar o encaixe gravado) e os testes, que usam estas
contas como conferência independente da saída do motor — nenhuma peça pode invadir a folga da
vizinha.
"""

from __future__ import annotations

import math

BAND = 4.0   # mm: faixas do índice de segmentos (peça com arcos tem centenas de lados)


def transform(rings, ang, mir):
    a = math.radians(ang)
    c, s = math.cos(a), math.sin(a)
    out = []
    for r in rings:
        pts = []
        for x, y in r:
            if mir:
                x = -x
            pts.append((x * c - y * s, x * s + y * c))
        out.append(pts)
    x0 = min(p[0] for r in out for p in r)
    y0 = min(p[1] for r in out for p in r)
    x1 = max(p[0] for r in out for p in r)
    y1 = max(p[1] for r in out for p in r)
    out = [[(x - x0, y - y0) for x, y in r] for r in out]
    return out, x1 - x0, y1 - y0


def _hull(pts):
    pts = sorted({(float(p[0]), float(p[1])) for p in pts})
    if len(pts) < 3:
        return pts

    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h

    lo, up = half(pts), half(reversed(pts))
    return lo[:-1] + up[:-1]


def hull_angles(rings, n_long=3, n_area=3):
    """Ângulos que deitam um lado do casco convexo sobre o eixo X: bons para peças
    curvas (corda do arco encostada na borda) e para achar o retângulo mínimo."""
    h = _hull([p for p in rings[0]])
    if len(h) < 3:
        return []
    edges = []
    for i in range(len(h)):
        a, b = h[i], h[(i + 1) % len(h)]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L > 1e-6:
            edges.append((L, (-math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))) % 360))
    edges.sort(reverse=True)
    out = [e[1] for e in edges[:n_long]]
    scored = []
    for _, ang in edges[: max(n_long, 24)]:
        c, s_ = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        xs = [p[0] * c - p[1] * s_ for p in h]
        ys = [p[0] * s_ + p[1] * c for p in h]
        scored.append(((max(xs) - min(xs)) * (max(ys) - min(ys)), ang))
    scored.sort()
    out += [a for _, a in scored[:n_area]]
    out += [(a + 180) % 360 for a in list(out)]
    return out


class Body:
    """Contorno de uma peça já posicionado na chapa, com índice de segmentos por faixa."""

    __slots__ = ("pts", "segs", "bb", "gap", "mar", "dx", "dy", "band", "base")

    def __init__(self, rings, x, y, gap, mar):
        self.pts, self.segs = [], []
        for r in rings:
            n = len(r)
            for i in range(n):
                a = (r[i][0] + x, r[i][1] + y)
                b = (r[(i + 1) % n][0] + x, r[(i + 1) % n][1] + y)
                self.pts.append(a)
                self.segs.append((a, b))
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        self.bb = [min(xs), min(ys), max(xs), max(ys)]
        self.gap, self.mar, self.dx, self.dy = gap, mar, 0.0, 0.0
        # segmentos por faixa de BAND mm em x (0) e em y (1), na posição em que o corpo foi feito
        self.base = (self.bb[0], self.bb[1])
        self.band = []
        for k in (0, 1):
            n = min(int((self.bb[k + 2] - self.bb[k]) // BAND) + 1, 1 << 16)
            v = [[] for _ in range(n)]
            for i, (a, b) in enumerate(self.segs):
                lo = min(n - 1, max(0, int((min(a[k], b[k]) - self.bb[k]) // BAND)))
                hi = min(n - 1, max(0, int((max(a[k], b[k]) - self.bb[k]) // BAND)))
                for j in range(lo, hi + 1):
                    v[j].append(i)
            self.band.append(v)

    def near(self, k, lo, hi):
        """Índices dos segmentos que podem cruzar a faixa [lo, hi] no eixo k, na posição atual."""
        off = self.base[k] + (self.dx if k == 0 else self.dy)
        v = self.band[k]
        if hi < off or not v:
            return
        a = min(len(v), max(0, int((lo - off) // BAND)))
        b = min(len(v), max(0, int((hi - off) // BAND)) + 1)
        for j in range(a, b):
            yield from v[j]

    def shift(self, dx, dy):
        self.pts = [(p[0] + dx, p[1] + dy) for p in self.pts]
        self.segs = [((a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy)) for a, b in self.segs]
        self.bb = [self.bb[0] + dx, self.bb[1] + dy, self.bb[2] + dx, self.bb[3] + dy]
        self.dx += dx
        self.dy += dy

    def inside(self, q):
        """Par ou ímpar: o ponto está dentro do contorno (furos contam como fora)."""
        c = False
        for a, b in self.segs:
            if (a[1] > q[1]) != (b[1] > q[1]) and q[0] < a[0] + (q[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]):
                c = not c
        return c


def _seg_point(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) if l2 > 0 else 0.0
    return (a[0] + t * dx, a[1] + t * dy)


def _ray_seg(p, u, a, b, g, o):
    """Quanto o ponto p anda na direção u (unitária) até chegar a g mm do segmento ab de `o`."""
    c = _seg_point(p, a, b)
    ex, ey = p[0] - c[0], p[1] - c[1]
    dist = math.hypot(ex, ey)
    if dist < g + 1e-7:
        if dist > 1e-7:
            # na folga: só para se estiver se aproximando (a distância a um segmento,
            # ao longo de uma reta, é convexa: afastando, não volta a diminuir)
            return 0.0 if u[0] * ex + u[1] * ey < -1e-9 else math.inf
        # encostado (espaço 0): para se o passo seguinte entra na outra peça
        return 0.0 if o.inside((p[0] + 1e-3 * u[0], p[1] + 1e-3 * u[1])) else math.inf
    # fora da cápsula (segmento engordado por g): primeira entrada pelos semicírculos
    # das pontas ou pelas duas retas paralelas ao segmento
    t = math.inf
    for q in (a, b):
        dx, dy = p[0] - q[0], p[1] - q[1]
        bq = u[0] * dx + u[1] * dy
        disc = bq * bq - (dx * dx + dy * dy - g * g)
        if disc >= 0:
            r = -bq - math.sqrt(disc)
            if r >= 0:
                t = min(t, r)
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 > 1e-18:
        ln = math.sqrt(l2)
        n = (-dy / ln, dx / ln)
        den = u[0] * n[0] + u[1] * n[1]
        if abs(den) > 1e-12:
            for s in (g, -g):
                r = ((a[0] - p[0]) * n[0] + (a[1] - p[1]) * n[1] + s) / den
                if r >= 0:
                    lam = ((p[0] + r * u[0] - a[0]) * dx + (p[1] + r * u[1] - a[1]) * dy) / l2
                    if 0 <= lam <= 1:
                        t = min(t, r)
    return t


def sweep_pts(a, o, u, g, t):
    """Quanto os vértices de `a` andam em u até chegar a g mm do contorno de `o`, até t."""
    k = 1 if u[1] == 0 else 0   # movimento em x: só os lados na faixa de y do ponto (e vice-versa)
    for p in a.pts:
        x0, x1 = min(p[0], p[0] + u[0] * t) - g, max(p[0], p[0] + u[0] * t) + g
        y0, y1 = min(p[1], p[1] + u[1] * t) - g, max(p[1], p[1] + u[1] * t) + g
        for i in o.near(k, *((y0, y1) if k == 1 else (x0, x1))):
            s0, s1 = o.segs[i]
            # espaço 0 não engorda a caixa: 1 ulp do giro deixa a aresta encostada de fora e o deslize atravessa
            if max(s0[0], s1[0]) < x0 - 1e-4 or min(s0[0], s1[0]) > x1 + 1e-4 or max(s0[1], s1[1]) < y0 - 1e-4 or min(s0[1], s1[1]) > y1 + 1e-4:
                continue
            t = min(t, _ray_seg(p, u, s0, s1, g, o))
            if t <= 0:
                return 0.0
    return t


def slide(bodies, i, axis, fixed=()):
    """Quanto a peça i pode deslizar para trás no eixo (0 = x, 1 = y)."""
    a = bodies[i]
    u = (-1.0, 0.0) if axis == 0 else (0.0, -1.0)
    t = a.bb[axis] - a.mar
    for j, o in list(enumerate(bodies)) + [(-1, f) for f in fixed]:
        if t <= 1e-6:
            return 0.0
        if j == i:
            continue
        g = a.mar if o.gap < 0 else max(a.gap, o.gap)   # área bloqueada: a margem da peça
        # só quem está no caminho: na faixa da peça (com a folga) e à frente dela
        if o.bb[1 - axis] - g >= a.bb[3 - axis] or o.bb[3 - axis] + g <= a.bb[1 - axis]:
            continue
        if o.bb[axis] - g >= a.bb[axis + 2] or o.bb[axis + 2] + g <= a.bb[axis] - t:
            continue
        t = sweep_pts(a, o, u, g, t)
        t = sweep_pts(o, a, (-u[0], -u[1]), g, t)
    return max(0.0, t - 1e-6)


def body_dist(a, o, r=math.inf):
    """Menor distância entre os contornos, olhando só até `r` mm (mais longe: infinito)."""
    d = math.inf
    for p, q in ((a, o), (o, a)):
        for v in p.pts:
            if q.inside(v):
                # no miolo a distância sem sinal parecia folga; 1 ulp na aresta não conta (tolerância 0,01)
                pen = math.inf
                for i in q.near(1, v[1] - 0.05, v[1] + 0.05):
                    s0, s1 = q.segs[i]
                    c = _seg_point(v, s0, s1)
                    pen = min(pen, math.hypot(v[0] - c[0], v[1] - c[1]))
                if pen > 0.01:
                    return -1.0
            for i in (q.near(1, v[1] - r, v[1] + r) if math.isfinite(r) else range(len(q.segs))):
                s0, s1 = q.segs[i]
                if max(s0[0], s1[0]) < v[0] - r or min(s0[0], s1[0]) > v[0] + r:
                    continue
                c = _seg_point(v, s0, s1)
                d = min(d, math.hypot(v[0] - c[0], v[1] - c[1]))
    return d
