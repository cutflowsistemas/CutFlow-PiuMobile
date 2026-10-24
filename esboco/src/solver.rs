//! Solver de restrições 2D: variáveis = coordenadas dos pontos e raios dos círculos; restrições e
//! cotas viram resíduos em mm; Levenberg–Marquardt (passo de norma mínima) a partir da solução
//! atual; GL = nº de variáveis − posto do Jacobiano; conflito = resíduo que não zera (conjunto
//! mínimo por remoção de uma restrição por vez); redundante = zera mas o posto não cresce.

use crate::sky::{rcm, Sky};
use serde_json::{json, Map, Value};
use std::collections::HashMap;

pub type F = Box<dyn Fn(&[f64]) -> f64>;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Own {
    Base,
    Con(usize),
    Dim(usize),
    Drag,
}

pub struct Eq {
    pub own: Own,
    pub vs: Vec<usize>,
    pub f: F,
}

/// Índices de variável: ponto = índice de x (y = x+1); círculo = (centro, raio).
#[derive(Clone, Copy, Debug)]
pub enum Ent {
    Pt(usize),
    Line(usize, usize),
    Arc(usize, usize, usize),
    Circle(usize, usize),
    /// índice em `Model::spl` (a lista de pontos fica fora porque `Ent` é `Copy`)
    Spline(usize),
}

pub struct Model<'a> {
    pub ids: Vec<String>,
    pub ents: Vec<Ent>,
    pub idx: HashMap<String, usize>,
    pub x: Vec<f64>,
    pub spl: Vec<Vec<usize>>,
    pub cons: &'a [Value],
    pub dims: &'a [Value],
}

pub const TOL: f64 = 1e-6; // mm: resíduo aceito como "zerou"

fn arr<'a>(v: &'a Value, k: &str) -> &'a [Value] {
    v.get(k).and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[])
}
pub fn sid(v: &Value, k: &str) -> String {
    match v.get(k) {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        _ => String::new(),
    }
}
fn num(v: &Value, k: &str) -> Result<f64, String> {
    v.get(k).and_then(Value::as_f64).filter(|x| x.is_finite()).ok_or_else(|| format!("Valor numérico inválido em “{}”", sid(v, "id")))
}
pub fn elist(v: &Value) -> Vec<String> {
    v.get("e").and_then(Value::as_array).map(|a| a.iter().map(|x| x.as_str().unwrap_or("").to_string()).collect()).unwrap_or_default()
}

// ---------- geometria em variáveis locais ----------
#[inline]
fn pp(x: &[f64], k: usize) -> (f64, f64) {
    (x[k], x[k + 1])
}
#[inline]
fn sub(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    (a.0 - b.0, a.1 - b.1)
}
#[inline]
fn cross(a: (f64, f64), b: (f64, f64)) -> f64 {
    a.0 * b.1 - a.1 * b.0
}
#[inline]
fn dot(a: (f64, f64), b: (f64, f64)) -> f64 {
    a.0 * b.0 + a.1 * b.1
}
#[inline]
fn norm(a: (f64, f64)) -> f64 {
    a.0.hypot(a.1).max(1e-12)
}
fn wrap180(a: f64) -> f64 {
    let mut a = a % 360.0;
    if a > 180.0 {
        a -= 360.0
    }
    if a <= -180.0 {
        a += 360.0
    }
    a
}
fn sweep(c: (f64, f64), a: (f64, f64), b: (f64, f64)) -> f64 {
    let (u, v) = (sub(a, c), sub(b, c));
    let mut t = cross(u, v).atan2(dot(u, v));
    if t <= 0.0 {
        t += std::f64::consts::TAU
    }
    t
}

#[derive(Clone, Copy)]
enum R {
    V(usize),
    P(usize),
}
#[derive(Clone, Copy)]
struct Cv {
    c: usize,
    r: R,
}
fn rad(x: &[f64], cv: Cv) -> f64 {
    match cv.r {
        R::V(k) => x[k],
        R::P(k) => norm(sub(pp(x, k), pp(x, cv.c))),
    }
}

#[derive(Default)]
struct Lb {
    vs: Vec<usize>,
}
impl Lb {
    fn p(&mut self, xv: usize) -> usize {
        let k = self.vs.len();
        self.vs.extend([xv, xv + 1]);
        k
    }
    fn v(&mut self, i: usize) -> usize {
        self.vs.push(i);
        self.vs.len() - 1
    }
}

impl<'a> Model<'a> {
    pub fn parse(sk: &'a Value) -> Result<Model<'a>, String> {
        let ents = arr(sk, "ents");
        let (cons, dims) = (arr(sk, "cons"), arr(sk, "dims"));
        if ents.len() > 2000 || cons.len() > 4000 || dims.len() > 1000 {
            return Err("Esboço acima dos limites (2000 entidades, 4000 restrições, 1000 cotas)".into());
        }
        let mut m = Model { ids: vec![], ents: vec![], idx: HashMap::new(), x: vec![], spl: vec![], cons, dims };
        for pass in 0..2 {
            for e in ents {
                let (id, t) = (sid(e, "id"), sid(e, "t"));
                if (t == "pt") != (pass == 0) {
                    continue;
                }
                if id.is_empty() || m.idx.contains_key(&id) {
                    return Err(format!("Id de entidade vazio ou repetido “{id}”"));
                }
                let ent = match t.as_str() {
                    "pt" => {
                        m.x.extend([num(e, "x")?, num(e, "y")?]);
                        Ent::Pt(m.x.len() - 2)
                    }
                    "line" => Ent::Line(m.ptv(&sid(e, "a"))?, m.ptv(&sid(e, "b"))?),
                    "arc" => Ent::Arc(m.ptv(&sid(e, "c"))?, m.ptv(&sid(e, "a"))?, m.ptv(&sid(e, "b"))?),
                    "circle" => {
                        let c = m.ptv(&sid(e, "c"))?;
                        m.x.push(num(e, "r")?);
                        Ent::Circle(c, m.x.len() - 1)
                    }
                    "spline" => {
                        let ps = arr(e, "p");
                        let closed = e.get("closed").and_then(Value::as_bool).unwrap_or(false);
                        if ps.len() < 2 || ps.len() > 500 || closed && ps.len() < 3 {
                            return Err(format!("Spline “{id}” precisa de 2 a 500 pontos (3 se fechada)"));
                        }
                        let mut vs = Vec::with_capacity(ps.len());
                        for q in ps {
                            let q = q.as_str().unwrap_or("");
                            let v = m.ptv(q)?;
                            if vs.contains(&v) {
                                return Err(format!("Spline “{id}” repete o ponto “{q}”"));
                            }
                            vs.push(v);
                        }
                        m.spl.push(vs);
                        Ent::Spline(m.spl.len() - 1)
                    }
                    _ => return Err(format!("Tipo de entidade desconhecido “{t}”")),
                };
                m.idx.insert(id.clone(), m.ids.len());
                m.ids.push(id);
                m.ents.push(ent);
            }
        }
        Ok(m)
    }
    fn ent(&self, id: &str) -> Result<Ent, String> {
        self.idx.get(id).map(|&i| self.ents[i]).ok_or_else(|| format!("Entidade desconhecida “{id}”"))
    }
    fn ptv(&self, id: &str) -> Result<usize, String> {
        match self.ent(id)? {
            Ent::Pt(v) => Ok(v),
            _ => Err(format!("“{id}” não é ponto")),
        }
    }
    /// 'p' ponto, 'l' linha, 'c' círculo, 'a' arco
    fn kind(&self, id: &str) -> Result<char, String> {
        Ok(match self.ent(id)? {
            Ent::Pt(_) => 'p',
            Ent::Line(..) => 'l',
            Ent::Arc(..) => 'a',
            Ent::Circle(..) => 'c',
            Ent::Spline(_) => 's',
        })
    }
    /// ponto, ou centro de arco/círculo
    fn lp(&self, b: &mut Lb, id: &str) -> Result<usize, String> {
        match self.ent(id)? {
            Ent::Pt(v) | Ent::Arc(v, ..) | Ent::Circle(v, _) => Ok(b.p(v)),
            Ent::Line(..) | Ent::Spline(_) => Err(format!("“{id}”: esperado ponto")),
        }
    }
    fn ll(&self, b: &mut Lb, id: &str) -> Result<(usize, usize), String> {
        match self.ent(id)? {
            Ent::Line(p, q) => Ok((b.p(p), b.p(q))),
            _ => Err(format!("“{id}”: esperada linha")),
        }
    }
    fn lc(&self, b: &mut Lb, id: &str) -> Result<Cv, String> {
        match self.ent(id)? {
            Ent::Arc(c, a, _) => Ok(Cv { c: b.p(c), r: R::P(b.p(a)) }),
            Ent::Circle(c, r) => Ok(Cv { c: b.p(c), r: R::V(b.v(r)) }),
            _ => Err(format!("“{id}”: esperado arco ou círculo")),
        }
    }
    fn la(&self, b: &mut Lb, id: &str) -> Result<(usize, usize, usize), String> {
        match self.ent(id)? {
            Ent::Arc(c, a, q) => Ok((b.p(c), b.p(a), b.p(q))),
            _ => Err(format!("“{id}”: esperado arco")),
        }
    }
    fn loc(&self, vs: &[usize]) -> Vec<f64> {
        vs.iter().map(|&v| self.x[v]).collect()
    }
    /// variáveis da entidade
    pub fn ent_vars(&self, e: Ent) -> Vec<usize> {
        match e {
            Ent::Pt(p) => vec![p, p + 1],
            Ent::Line(a, b) => vec![a, a + 1, b, b + 1],
            Ent::Arc(c, a, b) => vec![c, c + 1, a, a + 1, b, b + 1],
            Ent::Circle(c, r) => vec![c, c + 1, r],
            Ent::Spline(s) => self.spl[s].iter().flat_map(|&p| [p, p + 1]).collect(),
        }
    }

    /// resíduos de uma restrição
    pub fn con_eqs(&self, c: &Value) -> Result<Vec<(Vec<usize>, F)>, String> {
        let t = sid(c, "t");
        let e = elist(c);
        let need = |n: usize| if e.len() < n { Err(format!("Restrição “{}” ({t}) precisa de {n} entidades", sid(c, "id"))) } else { Ok(()) };
        let mut out: Vec<(Vec<usize>, F)> = vec![];
        macro_rules! push {
            ($b:expr, $f:expr) => {
                out.push(($b.vs, Box::new($f)))
            };
        }
        let k: Vec<char> = e.iter().map(|i| self.kind(i)).collect::<Result<_, _>>()?;
        if k.contains(&'s') {
            return Err(format!("“{t}” não se aplica a spline"));
        }
        let isc =|ch: char| ch == 'a' || ch == 'c';
        match t.as_str() {
            "coincident" | "concentric" => {
                need(2)?;
                if k[0] != 'l' && k[1] != 'l' && (t == "concentric" || k[0] == 'p' && k[1] == 'p' || isc(k[0]) && isc(k[1])) {
                    for ax in 0..2 {
                        let mut b = Lb::default();
                        let (p, q) = (self.lp(&mut b, &e[0])?, self.lp(&mut b, &e[1])?);
                        push!(b, move |x: &[f64]| x[p + ax] - x[q + ax]);
                    }
                } else {
                    let (pi, oi) = if k[0] == 'p' { (0, 1) } else { (1, 0) };
                    out.extend(self.point_on(&e[pi], &e[oi])?);
                }
            }
            "pointOn" => {
                need(2)?;
                let (pi, oi) = if k[0] == 'p' { (0, 1) } else { (1, 0) };
                if k[oi] == 'p' {
                    return self.con_eqs(&json!({"id": sid(c, "id"), "t": "coincident", "e": e}));
                }
                out.extend(self.point_on(&e[pi], &e[oi])?);
            }
            "horizontal" | "vertical" => {
                need(1)?;
                let ax = if t == "horizontal" { 1 } else { 0 };
                if k.iter().all(|&ch| ch == 'l') {
                    for id in &e {
                        let mut b = Lb::default();
                        let (p, q) = self.ll(&mut b, id)?;
                        push!(b, move |x: &[f64]| x[p + ax] - x[q + ax]);
                    }
                } else {
                    need(2)?;
                    let mut b = Lb::default();
                    let (p, q) = (self.lp(&mut b, &e[0])?, self.lp(&mut b, &e[1])?);
                    push!(b, move |x: &[f64]| x[p + ax] - x[q + ax]);
                }
            }
            "parallel" | "perpendicular" => {
                need(2)?;
                let par = t == "parallel";
                for id in &e[1..] {
                    let mut b = Lb::default();
                    let (a1, b1) = self.ll(&mut b, &e[0])?;
                    let (a2, b2) = self.ll(&mut b, id)?;
                    push!(b, move |x: &[f64]| {
                        let (d1, d2) = (sub(pp(x, b1), pp(x, a1)), sub(pp(x, b2), pp(x, a2)));
                        let s = (norm(d1) * norm(d2)).sqrt();
                        (if par { cross(d1, d2) } else { dot(d1, d2) }) / s
                    });
                }
            }
            "tangent" => {
                need(2)?;
                let mut b = Lb::default();
                // ponta compartilhada: condição de direção (a de distância é degenerada nesse ponto)
                let ends = |id: &str| match self.ent(id) {
                    Ok(Ent::Line(p, q)) | Ok(Ent::Arc(_, p, q)) => vec![p, q],
                    _ => vec![],
                };
                let shared = ends(&e[0]).into_iter().find(|p| ends(&e[1]).contains(p));
                if let Some(sp) = shared {
                    let p = b.p(sp);
                    if k[0] == 'l' || k[1] == 'l' {
                        let (li, ci) = if k[0] == 'l' { (0, 1) } else { (1, 0) };
                        let (a, q) = self.ll(&mut b, &e[li])?;
                        let cv = self.lc(&mut b, &e[ci])?;
                        push!(b, move |x: &[f64]| {
                            let d = sub(pp(x, q), pp(x, a));
                            dot(d, sub(pp(x, p), pp(x, cv.c))) / norm(d)
                        });
                    } else {
                        let (c1, c2) = (self.lc(&mut b, &e[0])?, self.lc(&mut b, &e[1])?);
                        push!(b, move |x: &[f64]| {
                            let u = sub(pp(x, c1.c), pp(x, p));
                            cross(u, sub(pp(x, c2.c), pp(x, p))) / norm(u)
                        });
                    }
                } else if k[0] == 'l' || k[1] == 'l' {
                    let (li, ci) = if k[0] == 'l' { (0, 1) } else { (1, 0) };
                    let (a, q) = self.ll(&mut b, &e[li])?;
                    let cv = self.lc(&mut b, &e[ci])?;
                    let sd = move |x: &[f64]| {
                        let d = sub(pp(x, q), pp(x, a));
                        cross(d, sub(pp(x, cv.c), pp(x, a))) / norm(d)
                    };
                    let s = if sd(&self.loc(&b.vs)) < 0.0 { -1.0 } else { 1.0 };
                    push!(b, move |x: &[f64]| sd(x) - s * rad(x, cv));
                } else {
                    let (c1, c2) = (self.lc(&mut b, &e[0])?, self.lc(&mut b, &e[1])?);
                    let x0 = self.loc(&b.vs);
                    let (d0, r1, r2) = (norm(sub(pp(&x0, c1.c), pp(&x0, c2.c))), rad(&x0, c1), rad(&x0, c2));
                    let ext = (d0 - (r1 + r2)).abs() <= (d0 - (r1 - r2).abs()).abs();
                    push!(b, move |x: &[f64]| {
                        let d = norm(sub(pp(x, c1.c), pp(x, c2.c)));
                        let (r1, r2) = (rad(x, c1), rad(x, c2));
                        if ext { d - (r1 + r2) } else { d - (r1 - r2).abs() }
                    });
                }
            }
            "equal" => {
                need(2)?;
                for id in &e[1..] {
                    let mut b = Lb::default();
                    if k[0] == 'l' {
                        let (a1, b1) = self.ll(&mut b, &e[0])?;
                        let (a2, b2) = self.ll(&mut b, id)?;
                        push!(b, move |x: &[f64]| norm(sub(pp(x, b2), pp(x, a2))) - norm(sub(pp(x, b1), pp(x, a1))));
                    } else {
                        let (c1, c2) = (self.lc(&mut b, &e[0])?, self.lc(&mut b, id)?);
                        push!(b, move |x: &[f64]| rad(x, c2) - rad(x, c1));
                    }
                }
            }
            "symmetric" => {
                need(3)?;
                for j in 0..2 {
                    let mut b = Lb::default();
                    let (p, q) = (self.lp(&mut b, &e[0])?, self.lp(&mut b, &e[1])?);
                    let (a, z) = self.ll(&mut b, &e[2])?;
                    push!(b, move |x: &[f64]| {
                        let d = sub(pp(x, z), pp(x, a));
                        let (pv, qv) = (pp(x, p), pp(x, q));
                        if j == 0 {
                            cross(d, sub(((pv.0 + qv.0) / 2.0, (pv.1 + qv.1) / 2.0), pp(x, a))) / norm(d)
                        } else {
                            dot(d, sub(qv, pv)) / norm(d)
                        }
                    });
                }
            }
            "midpoint" => {
                need(2)?;
                let (pi, li) = if k[0] == 'l' { (1, 0) } else { (0, 1) };
                for ax in 0..2 {
                    let mut b = Lb::default();
                    let p = self.lp(&mut b, &e[pi])?;
                    let (a, z) = self.ll(&mut b, &e[li])?;
                    push!(b, move |x: &[f64]| x[p + ax] - (x[a + ax] + x[z + ax]) / 2.0);
                }
            }
            "collinear" => {
                need(2)?;
                for j in 0..2 {
                    let mut b = Lb::default();
                    let (a1, b1) = self.ll(&mut b, &e[0])?;
                    let (a2, b2) = self.ll(&mut b, &e[1])?;
                    push!(b, move |x: &[f64]| {
                        let d = sub(pp(x, b1), pp(x, a1));
                        cross(d, sub(pp(x, if j == 0 { a2 } else { b2 }), pp(x, a1))) / norm(d)
                    });
                }
            }
            "fix" => {
                need(1)?;
                for id in &e {
                    for v in self.ent_vars(self.ent(id)?) {
                        let v0 = self.x[v];
                        out.push((vec![v], Box::new(move |x: &[f64]| x[0] - v0)));
                    }
                }
            }
            _ => return Err(format!("Tipo de restrição desconhecido “{t}”")),
        }
        Ok(out)
    }

    fn point_on(&self, pt: &str, on: &str) -> Result<Vec<(Vec<usize>, F)>, String> {
        let mut b = Lb::default();
        let p = self.lp(&mut b, pt)?;
        let f: F = if self.kind(on)? == 'l' {
            let (a, z) = self.ll(&mut b, on)?;
            Box::new(move |x: &[f64]| {
                let d = sub(pp(x, z), pp(x, a));
                cross(d, sub(pp(x, p), pp(x, a))) / norm(d)
            })
        } else {
            let cv = self.lc(&mut b, on)?;
            Box::new(move |x: &[f64]| norm(sub(pp(x, p), pp(x, cv.c))) - rad(x, cv))
        };
        Ok(vec![(b.vs, f)])
    }

    /// Medida com sinal da cota, em unidades do usuário (mm ou graus).
    /// Devolve (vars, medida, é ângulo com volta, escala do resíduo para mm).
    pub fn dim_meas(&self, d: &Value) -> Result<(Vec<usize>, F, bool, f64), String> {
        let t = sid(d, "t");
        let e = elist(d);
        if e.is_empty() {
            return Err(format!("Cota “{}” sem entidades", sid(d, "id")));
        }
        let k: Vec<char> = e.iter().map(|i| self.kind(i)).collect::<Result<_, _>>()?;
        if k.contains(&'s') {
            return Err(format!("“{t}” não se aplica a spline"));
        }
        let mut b = Lb::default();
        let deg = std::f64::consts::PI / 180.0;
        let (f, ang, sc): (F, bool, f64) = match t.as_str() {
            "len" | "dist" | "hdist" | "vdist" if k.len() == 1 || k[0] == 'l' && k[1] == 'l' && t != "dist" => {
                let (a, z) = self.ll(&mut b, &e[0])?;
                match t.as_str() {
                    "hdist" => (Box::new(move |x: &[f64]| x[z] - x[a]), false, 1.0),
                    "vdist" => (Box::new(move |x: &[f64]| x[z + 1] - x[a + 1]), false, 1.0),
                    _ => (Box::new(move |x: &[f64]| norm(sub(pp(x, z), pp(x, a)))), false, 1.0),
                }
            }
            "hdist" | "vdist" => {
                let ax = if t == "hdist" { 0 } else { 1 };
                let (p, q) = (self.lp(&mut b, &e[0])?, self.lp(&mut b, &e[1])?);
                (Box::new(move |x: &[f64]| x[q + ax] - x[p + ax]), false, 1.0)
            }
            "dist" | "slotlen" if k.len() >= 2 => {
                if k[0] == 'l' || k[1] == 'l' {
                    // ponto–linha ou linha–linha (distância do 1º ponto da 2ª à 1ª)
                    let (li, oi) = if k[0] == 'l' { (0, 1) } else { (1, 0) };
                    let (a, z) = self.ll(&mut b, &e[li])?;
                    let p = if k[oi] == 'l' { self.ll(&mut b, &e[oi])?.0 } else { self.lp(&mut b, &e[oi])? };
                    (
                        Box::new(move |x: &[f64]| {
                            let d = sub(pp(x, z), pp(x, a));
                            cross(d, sub(pp(x, p), pp(x, a))) / norm(d)
                        }),
                        false,
                        1.0,
                    )
                } else if t == "slotlen" && isc2(k[0], k[1]) {
                    let (c1, c2) = (self.lc(&mut b, &e[0])?, self.lc(&mut b, &e[1])?);
                    (Box::new(move |x: &[f64]| norm(sub(pp(x, c1.c), pp(x, c2.c))) + rad(x, c1) + rad(x, c2)), false, 1.0)
                } else {
                    let (p, q) = (self.lp(&mut b, &e[0])?, self.lp(&mut b, &e[1])?);
                    (Box::new(move |x: &[f64]| norm(sub(pp(x, q), pp(x, p)))), false, 1.0)
                }
            }
            "radius" | "diameter" => {
                let cv = self.lc(&mut b, &e[0])?;
                let m = if t == "radius" { 1.0 } else { 2.0 };
                (Box::new(move |x: &[f64]| m * rad(x, cv)), false, 1.0)
            }
            "angle" if k.len() >= 2 => {
                let (a1, b1) = self.ll(&mut b, &e[0])?;
                let (a2, b2) = self.ll(&mut b, &e[1])?;
                let x0 = self.loc(&b.vs);
                let lc = ((norm(sub(pp(&x0, b1), pp(&x0, a1))) + norm(sub(pp(&x0, b2), pp(&x0, a2)))) / 2.0).max(1.0);
                (
                    Box::new(move |x: &[f64]| {
                        let (d1, d2) = (sub(pp(x, b1), pp(x, a1)), sub(pp(x, b2), pp(x, a2)));
                        cross(d1, d2).atan2(dot(d1, d2)).to_degrees()
                    }),
                    true,
                    lc * deg,
                )
            }
            "arclen" | "arcangle" => {
                let (c, a, z) = self.la(&mut b, &e[0])?;
                let x0 = self.loc(&b.vs);
                let r0 = norm(sub(pp(&x0, a), pp(&x0, c))).max(1.0);
                if t == "arclen" {
                    (Box::new(move |x: &[f64]| norm(sub(pp(x, a), pp(x, c))) * sweep(pp(x, c), pp(x, a), pp(x, z))), false, 1.0)
                } else {
                    (Box::new(move |x: &[f64]| sweep(pp(x, c), pp(x, a), pp(x, z)).to_degrees()), false, r0 * deg)
                }
            }
            _ => return Err(format!("Cota “{}”: tipo “{t}” inválido para as entidades", sid(d, "id"))),
        };
        Ok((b.vs, f, ang, sc))
    }

    /// Valor medido (sem sinal) de cada cota na geometria `x`.
    pub fn measure_all(&self, x: &[f64]) -> Map<String, Value> {
        let mut out = Map::new();
        for d in self.dims {
            if let Ok((vs, f, _, _)) = self.dim_meas(d) {
                let l: Vec<f64> = vs.iter().map(|&v| x[v]).collect();
                out.insert(sid(d, "id"), json!(f(&l).abs()));
            }
        }
        out
    }

    pub fn dim_eq(&self, d: &Value, val: Option<f64>) -> Result<(Vec<usize>, F), String> {
        let (vs, m, ang, sc) = self.dim_meas(d)?;
        let m0 = m(&self.loc(&vs));
        let s = if m0 < 0.0 { -1.0 } else { 1.0 };
        let target = s * val.unwrap_or(m0.abs());
        Ok((vs, Box::new(move |x: &[f64]| {
            let r = m(x) - target;
            (if ang { wrap180(r) } else { r }) * sc
        })))
    }

    /// Todas as equações: implícitas dos arcos, restrições, cotas que dirigem.
    pub fn build(&self, vals: &Map<String, Value>) -> Result<Vec<Eq>, String> {
        let mut eqs = vec![];
        for e in &self.ents {
            if let Ent::Arc(c, a, b) = *e {
                eqs.push(Eq {
                    own: Own::Base,
                    vs: vec![c, c + 1, a, a + 1, b, b + 1],
                    f: Box::new(|x: &[f64]| norm(sub(pp(x, 2), pp(x, 0))) - norm(sub(pp(x, 4), pp(x, 0)))),
                });
            }
        }
        for (i, c) in self.cons.iter().enumerate() {
            for (vs, f) in self.con_eqs(c)? {
                eqs.push(Eq { own: Own::Con(i), vs, f });
            }
        }
        for (i, d) in self.dims.iter().enumerate() {
            if d.get("driven").and_then(Value::as_bool).unwrap_or(false) {
                continue;
            }
            let v = vals.get(&sid(d, "id")).and_then(Value::as_f64).filter(|v| v.is_finite());
            let (vs, f) = self.dim_eq(d, v)?;
            eqs.push(Eq { own: Own::Dim(i), vs, f });
        }
        Ok(eqs)
    }
}

fn isc2(a: char, b: char) -> bool {
    (a == 'a' || a == 'c') && (b == 'a' || b == 'c')
}

// ---------- numérico ----------
pub fn residuals(x: &[f64], eqs: &[&Eq]) -> Vec<f64> {
    let mut buf = Vec::with_capacity(8);
    eqs.iter()
        .map(|e| {
            buf.clear();
            buf.extend(e.vs.iter().map(|&v| x[v]));
            (e.f)(&buf)
        })
        .collect()
}

fn maxabs(r: &[f64]) -> f64 {
    r.iter().fold(0.0, |m, v| m.max(v.abs()))
}

/// Jacobiano esparso por diferenças centrais (linhas com variáveis repetidas somadas).
pub fn jacobian(x: &[f64], eqs: &[&Eq]) -> Vec<Vec<(usize, f64)>> {
    let mut buf = Vec::with_capacity(8);
    eqs.iter()
        .map(|e| {
            buf.clear();
            buf.extend(e.vs.iter().map(|&v| x[v]));
            let mut row: Vec<(usize, f64)> = Vec::with_capacity(e.vs.len());
            for k in 0..buf.len() {
                let x0 = buf[k];
                let h = 1e-6 * x0.abs().max(1.0);
                buf[k] = x0 + h;
                let fp = (e.f)(&buf);
                buf[k] = x0 - h;
                let fm = (e.f)(&buf);
                buf[k] = x0;
                let d = (fp - fm) / (2.0 * h);
                match row.iter_mut().find(|r| r.0 == e.vs[k]) {
                    Some(r) => r.1 += d,
                    None => row.push((e.vs[k], d)),
                }
            }
            row
        })
        .collect()
}

/// Ordenação RCM das variáveis e perfil de JᵀJ.
pub struct Pattern {
    pos: Vec<usize>,
    first: Vec<usize>,
}
pub fn pattern(n: usize, eqs: &[&Eq]) -> Pattern {
    let mut adj = vec![vec![]; n];
    for e in eqs {
        for &a in &e.vs {
            for &b in &e.vs {
                if a != b {
                    adj[a].push(b);
                }
            }
        }
    }
    for a in adj.iter_mut() {
        a.sort_unstable();
        a.dedup();
    }
    let pos = rcm(&adj);
    let mut first: Vec<usize> = (0..n).collect();
    for e in eqs {
        let mn = e.vs.iter().map(|&v| pos[v]).min().unwrap_or(0);
        for &v in &e.vs {
            let p = pos[v];
            first[p] = first[p].min(mn);
        }
    }
    Pattern { pos, first }
}

fn normal_eq(pt: &Pattern, jac: &[Vec<(usize, f64)>], r: Option<&[f64]>) -> (Sky, Vec<f64>) {
    let mut a = Sky::new(pt.first.clone());
    let mut g = vec![0.0; pt.pos.len()];
    for (i, row) in jac.iter().enumerate() {
        for &(u, vu) in row {
            let pu = pt.pos[u];
            if let Some(r) = r {
                g[pu] += vu * r[i];
            }
            for &(w, vw) in row {
                let pw = pt.pos[w];
                if pu >= pw {
                    a.add(pu, pw, vu * vw);
                }
            }
        }
    }
    (a, g)
}

/// Levenberg–Marquardt com amortecimento λI (passo de norma mínima: o que é livre não se mexe).
/// `zero`: para quando os resíduos zeram; senão para quando o custo estaciona (fase de arrasto).
pub fn lm(x: &mut [f64], eqs: &[&Eq], pt: &Pattern, it_max: usize, zero: bool) -> f64 {
    let n = x.len();
    let mut r = residuals(x, eqs);
    let mut cost: f64 = r.iter().map(|v| v * v).sum();
    let mut lam = 0.0;
    for it in 0..it_max {
        if maxabs(&r) < 1e-10 {
            break;
        }
        let jac = jacobian(x, eqs);
        let (a, g) = normal_eq(pt, &jac, Some(&r));
        if it == 0 {
            let md = (0..n).map(|i| a.diag(i)).fold(0.0, f64::max).max(1e-12);
            lam = 1e-9 * md;
        }
        let mut accepted = false;
        let mut xn = x.to_vec();
        while lam < 1e12 {
            let mut f = a.clone();
            f.add_diag(lam);
            f.chol(0.0);
            let mut d = g.clone();
            f.solve(&mut d);
            for v in 0..n {
                xn[v] = x[v] - d[pt.pos[v]];
            }
            let rn = residuals(&xn, eqs);
            let cn: f64 = rn.iter().map(|v| v * v).sum();
            if cn < cost {
                let gain = cost - cn;
                x.copy_from_slice(&xn);
                r = rn;
                let old = cost;
                cost = cn;
                lam = (lam / 4.0).max(1e-15);
                accepted = true;
                let step = d.iter().fold(0.0f64, |m, v| m.max(v.abs()));
                if !zero && (gain <= 1e-12 * old || step < 1e-9) {
                    return maxabs(&r);
                }
                break;
            }
            lam = (lam * 8.0).max(1e-12);
        }
        if !accepted {
            break;
        }
    }
    maxabs(&r)
}

pub struct Analysis {
    pub dof: usize,
    pub free_var: Vec<bool>,
    pub red_row: Vec<bool>,
    pub null: Vec<Vec<(usize, f64)>>, // base do espaço nulo, índices de variável
}

/// Posto e espaço nulo por Cholesky de JᵀJ com pivôs pulados; redundância por JJᵀ na ordem das linhas.
pub fn analyze(x: &[f64], eqs: &[&Eq], pt: &Pattern) -> Analysis {
    let n = x.len();
    let jac = jacobian(x, eqs);
    let (mut a, _) = normal_eq(pt, &jac, None);
    a.chol(1e-10);
    let mut inv = vec![0; n];
    for v in 0..n {
        inv[pt.pos[v]] = v;
    }
    let mut free_var = vec![false; n];
    let mut null = vec![];
    for s in 0..n {
        if a.skip[s] {
            let z: Vec<(usize, f64)> = a.null_vec(s).into_iter().map(|(i, v)| (inv[i], v)).collect();
            for &(v, c) in &z {
                if c.abs() > 1e-6 {
                    free_var[v] = true;
                }
            }
            null.push(z);
        }
    }
    let dof = a.skip.iter().filter(|&&s| s).count();
    // JJᵀ na ordem natural das linhas: linha dependente das anteriores = redundante.
    // Sem linhas sobrando (m = posto) não há redundância e a fatoração é dispensada.
    let m = jac.len();
    if m <= n - dof {
        return Analysis { dof, free_var, red_row: vec![false; m], null };
    }
    let mut rows_of: Vec<Vec<(usize, f64)>> = vec![vec![]; n];
    for (i, row) in jac.iter().enumerate() {
        for &(v, d) in row {
            if d != 0.0 {
                rows_of[v].push((i, d));
            }
        }
    }
    let mut first: Vec<usize> = (0..m).collect();
    for rs in &rows_of {
        if let Some(mn) = rs.iter().map(|r| r.0).min() {
            for &(i, _) in rs {
                first[i] = first[i].min(mn);
            }
        }
    }
    let mut g = Sky::new(first);
    for rs in &rows_of {
        for &(i, di) in rs {
            for &(j, dj) in rs {
                if i >= j {
                    g.add(i, j, di * dj);
                }
            }
        }
    }
    g.chol(1e-10);
    Analysis { dof, free_var, red_row: g.skip, null }
}

fn uf_find(p: &mut [usize], mut i: usize) -> usize {
    while p[i] != i {
        p[i] = p[p[i]];
        i = p[i];
    }
    i
}

/// Conjunto mínimo de restrições/cotas em conflito (filtro por remoção, uma por vez).
fn isolate(x0: &[f64], eqs: &[&Eq], bad: &[bool]) -> Vec<Own> {
    let n = x0.len();
    let mut p: Vec<usize> = (0..n).collect();
    for e in eqs {
        for w in e.vs.windows(2) {
            let (a, b) = (uf_find(&mut p, w[0]), uf_find(&mut p, w[1]));
            p[a] = b;
        }
    }
    let mut roots = std::collections::HashSet::new();
    for (e, &b) in eqs.iter().zip(bad) {
        if b {
            if let Some(&v) = e.vs.first() {
                roots.insert(uf_find(&mut p, v));
            }
        }
    }
    let sub: Vec<&Eq> = eqs.iter().copied().filter(|e| e.vs.first().map_or(false, |&v| roots.contains(&uf_find(&mut p, v)))).collect();
    let mut groups: Vec<Own> = vec![];
    for e in &sub {
        if e.own != Own::Base && !groups.contains(&e.own) {
            groups.push(e.own);
        }
    }
    if groups.len() > 120 {
        return groups; // shortcut: esboço grande demais para isolar; devolve o componente inteiro
    }
    let mut off: Vec<Own> = vec![];
    let mut keep = vec![];
    for g in groups {
        let test: Vec<&Eq> = sub.iter().copied().filter(|e| e.own != g && !off.contains(&e.own)).collect();
        let mut x = x0.to_vec();
        let pt = pattern(n, &test);
        if lm(&mut x, &test, &pt, 60, true) > TOL {
            off.push(g); // continua conflitante sem ela: não faz parte do conjunto mínimo
        } else {
            keep.push(g);
        }
    }
    keep
}

fn ids_of(m: &Model, owns: &[Own]) -> Value {
    let (mut c, mut d) = (vec![], vec![]);
    for o in owns {
        match *o {
            Own::Con(i) => c.push(sid(&m.cons[i], "id")),
            Own::Dim(i) => d.push(sid(&m.dims[i], "id")),
            _ => {}
        }
    }
    c.dedup();
    d.dedup();
    json!({"cons": c, "dims": d})
}

/// `E.solve` (move = true) e `E.dof` (move = false).
pub fn solve(inp: &Value, move_: bool) -> Value {
    match solve_inner(inp, move_) {
        Ok(v) => v,
        Err(e) => json!({"ok": false, "err": e, "conflict": {"cons": [], "dims": []}, "redundant": {"cons": [], "dims": []}}),
    }
}

fn drag_eqs(m: &Model, d: &Value) -> Result<Vec<Eq>, String> {
    let (tx, ty) = (num(d, "x")?, num(d, "y")?);
    let id = sid(d, "id");
    let e = m.ent(&id)?;
    let (pts, refp): (Vec<usize>, usize) = match e {
        Ent::Pt(p) => (vec![p], p),
        Ent::Line(a, b) => (vec![a, b], usize::MAX),
        Ent::Arc(c, a, b) => (vec![c, a, b], c),
        Ent::Circle(c, _) => (vec![c], c),
        Ent::Spline(s) => (m.spl[s].clone(), usize::MAX),
    };
    // alvo é o novo lugar do ponto de referência (meio da linha, média dos nós da spline; centro do arco/círculo)
    let (rx, ry) = if refp == usize::MAX {
        let k = pts.len() as f64;
        (pts.iter().map(|&p| m.x[p]).sum::<f64>() / k, pts.iter().map(|&p| m.x[p + 1]).sum::<f64>() / k)
    } else {
        (m.x[refp], m.x[refp + 1])
    };
    const W: f64 = 0.01;
    let mut out = vec![];
    for p in pts {
        for (ax, t) in [(0, m.x[p] + tx - rx), (1, m.x[p + 1] + ty - ry)] {
            out.push(Eq { own: Own::Drag, vs: vec![p + ax], f: Box::new(move |x: &[f64]| W * (x[0] - t)) });
        }
    }
    Ok(out)
}

fn solve_inner(inp: &Value, move_: bool) -> Result<Value, String> {
    let sk = inp.get("sketch").ok_or("Falta “sketch”")?;
    let m = Model::parse(sk)?;
    let empty = Map::new();
    let vals = inp.get("values").and_then(Value::as_object).unwrap_or(&empty);
    let eqs = m.build(vals)?;
    let er: Vec<&Eq> = eqs.iter().collect();
    let n = m.x.len();
    let pt = pattern(n, &er);
    let mut x = m.x.clone();
    let mut conflict = vec![];
    let mut ok = true;
    if move_ {
        if let Some(d) = inp.get("drag").filter(|d| !d.is_null()) {
            let de = drag_eqs(&m, d)?;
            let mut all = er.clone();
            all.extend(de.iter());
            let pd = pattern(n, &all);
            lm(&mut x, &all, &pd, 40, false);
        }
        let r = lm(&mut x, &er, &pt, 100, true);
        if r > TOL {
            ok = false;
            let bad: Vec<bool> = residuals(&x, &er).iter().map(|v| v.abs() > TOL).collect();
            conflict = isolate(&m.x, &er, &bad);
        }
    }
    let an = analyze(&x, &er, &pt);
    let mut free = vec![];
    for (i, e) in m.ents.iter().enumerate() {
        if m.ent_vars(*e).iter().any(|&v| an.free_var[v]) {
            free.push(m.ids[i].clone());
        }
    }
    let red: Vec<Own> = if ok { er.iter().zip(&an.red_row).filter(|(_, &r)| r).map(|(e, _)| e.own).filter(|o| *o != Own::Base).collect() } else { vec![] };
    let state = if !ok || !red.is_empty() {
        "over"
    } else if an.dof > 0 {
        "under"
    } else {
        "full"
    };
    let mut out = json!({
        "ok": ok, "state": state, "dof": an.dof, "free": free,
        "conflict": ids_of(&m, &conflict), "redundant": ids_of(&m, &red),
        "meas": m.measure_all(&x),
    });
    if ok {
        let mut ents = vec![];
        for (i, e) in m.ents.iter().enumerate() {
            match *e {
                Ent::Pt(p) => ents.push(json!({"id": m.ids[i], "x": x[p], "y": x[p + 1]})),
                Ent::Circle(_, r) => ents.push(json!({"id": m.ids[i], "r": x[r]})),
                _ => {}
            }
        }
        out["ents"] = json!(ents);
    } else {
        out["err"] = json!("Restrições ou cotas em conflito");
    }
    Ok(out)
}
