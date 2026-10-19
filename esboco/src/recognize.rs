//! `E.recognize`: polilinhas (contornos tesselados) -> retas + arcos com restrições evidentes.
//! Ajuste de círculo por mínimos quadrados (Kåsa) em janelas crescentes, união de retas
//! colineares e de arcos de mesmo centro/raio; depois o próprio solver deixa tudo consistente.

use serde_json::{json, Value};
use std::f64::consts::{PI, TAU};

type P = (f64, f64);

fn turn(a: P, b: P, c: P) -> f64 {
    let (u, v) = ((b.0 - a.0, b.1 - a.1), (c.0 - b.0, c.1 - b.1));
    (u.0 * v.1 - u.1 * v.0).atan2(u.0 * v.0 + u.1 * v.1)
}

/// Kåsa: x²+y²+Dx+Ey+F = 0 por mínimos quadrados (coordenadas centradas).
fn kasa(p: &[P]) -> Option<(f64, f64, f64)> {
    let n = p.len() as f64;
    let (mx, my) = (p.iter().map(|q| q.0).sum::<f64>() / n, p.iter().map(|q| q.1).sum::<f64>() / n);
    let mut a = [[0.0f64; 3]; 3];
    let mut b = [0.0f64; 3];
    for q in p {
        let (x, y) = (q.0 - mx, q.1 - my);
        let row = [x, y, 1.0];
        let z = -(x * x + y * y);
        for i in 0..3 {
            for j in 0..3 {
                a[i][j] += row[i] * row[j];
            }
            b[i] += row[i] * z;
        }
    }
    // eliminação de Gauss com pivotamento parcial
    for c in 0..3 {
        let piv = (c..3).max_by(|&i, &j| a[i][c].abs().total_cmp(&a[j][c].abs()))?;
        a.swap(c, piv);
        b.swap(c, piv);
        if a[c][c].abs() < 1e-12 {
            return None;
        }
        for r in c + 1..3 {
            let f = a[r][c] / a[c][c];
            for k in c..3 {
                a[r][k] -= f * a[c][k];
            }
            b[r] -= f * b[c];
        }
    }
    let mut s = [0.0; 3];
    for c in (0..3).rev() {
        s[c] = (b[c] - (c + 1..3).map(|k| a[c][k] * s[k]).sum::<f64>()) / a[c][c];
    }
    let (cx, cy) = (-s[0] / 2.0, -s[1] / 2.0);
    let r2 = cx * cx + cy * cy - s[2];
    (r2 > 0.0).then(|| (cx + mx, cy + my, r2.sqrt()))
}

/// Arco ajustado: (cx, cy, r, varredura com sinal).
fn arc_fit(p: &[P], tol: f64, closed: bool) -> Option<(f64, f64, f64, f64)> {
    if p.len() < 4 {
        return None;
    }
    let mut sgn = 0.0;
    for w in p.windows(3) {
        let t = turn(w[0], w[1], w[2]);
        if t.abs() < 1e-7 || t.abs() > PI / 4.0 || sgn * t < 0.0 {
            return None;
        }
        sgn = t.signum();
    }
    let (cx, cy, r) = kasa(p)?;
    if r > 1e5 || p.iter().any(|q| ((q.0 - cx).hypot(q.1 - cy) - r).abs() > tol) {
        return None;
    }
    // a corda também precisa ficar perto do arco (flecha), senão é uma reta longa entre nós
    if p.windows(2).any(|w| {
        let h = (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1) / 2.0;
        h >= r || r - (r * r - h * h).sqrt() > tol + 1e-9
    }) {
        return None;
    }
    let sw: f64 = p.windows(2).map(|w| ang(cx, cy, w[0], w[1])).sum();
    if !closed && sw.abs() >= TAU - 1e-6 {
        return None;
    }
    Some((cx, cy, r, sw))
}

fn ang(cx: f64, cy: f64, a: P, b: P) -> f64 {
    let (u, v) = ((a.0 - cx, a.1 - cy), (b.0 - cx, b.1 - cy));
    (u.0 * v.1 - u.1 * v.0).atan2(u.0 * v.0 + u.1 * v.1)
}

fn line_ok(p: &[P], tol: f64) -> bool {
    let (a, b) = (p[0], p[p.len() - 1]);
    let d = (b.0 - a.0, b.1 - a.1);
    let l = d.0.hypot(d.1);
    if l < 1e-9 {
        return false;
    }
    p.iter().all(|q| {
        let w = (q.0 - a.0, q.1 - a.1);
        let t = (w.0 * d.0 + w.1 * d.1) / l;
        ((d.0 * w.1 - d.1 * w.0) / l).abs() <= tol && t >= -tol && t <= l + tol
    })
}

#[derive(Clone, Copy)]
enum Seg {
    L(usize, usize),
    A(usize, usize, f64, f64, f64, f64), // i0, i1, cx, cy, r, varredura
}
fn span(s: &Seg) -> (usize, usize) {
    match *s {
        Seg::L(a, b) | Seg::A(a, b, ..) => (a, b),
    }
}

pub fn recognize(inp: &Value) -> Value {
    let tol = inp.get("tol").and_then(Value::as_f64).filter(|t| *t > 0.0).unwrap_or(0.05);
    let atol = inp.get("angTol").and_then(Value::as_f64).filter(|t| *t > 0.0).unwrap_or(1.0).to_radians();
    let rings = inp.get("rings").and_then(Value::as_array).cloned().unwrap_or_default();
    let (mut ents, mut cons) = (vec![], vec![]);
    let (mut np, mut nl, mut na, mut nc, mut nk) = (0, 0, 0, 0, 0);

    for ring in &rings {
        let mut p: Vec<P> = vec![];
        for q in ring.as_array().into_iter().flatten() {
            let (x, y) = (q.get(0).and_then(Value::as_f64), q.get(1).and_then(Value::as_f64));
            if let (Some(x), Some(y)) = (x, y) {
                if p.last().map_or(true, |l: &P| (l.0 - x).hypot(l.1 - y) > 1e-9) {
                    p.push((x, y));
                }
            }
        }
        while p.len() > 1 && (p[0].0 - p[p.len() - 1].0).hypot(p[0].1 - p[p.len() - 1].1) <= 1e-9 {
            p.pop();
        }
        let n = p.len();
        if n < 3 {
            continue;
        }
        // círculo inteiro
        let mut cyc = p.clone();
        cyc.push(p[0]);
        cyc.push(p[1]);
        if n >= 6 {
            if let Some((cx, cy, r, _)) = arc_fit(&cyc, tol, true) {
                np += 1;
                nc += 1;
                let (pc, ci) = (format!("p{np}"), format!("c{nc}"));
                ents.push(json!({"id": pc, "t": "pt", "x": cx, "y": cy}));
                ents.push(json!({"id": ci, "t": "circle", "c": pc, "r": r}));
                continue;
            }
        }
        // começa no vértice de maior giro
        let s = (0..n).max_by(|&i, &j| turn(p[(i + n - 1) % n], p[i], p[(i + 1) % n]).abs().total_cmp(&turn(p[(j + n - 1) % n], p[j], p[(j + 1) % n]).abs())).unwrap();
        p.rotate_left(s);
        let at = |k: usize| p[k % n];
        let pts = |a: usize, b: usize| (a..=b).map(at).collect::<Vec<P>>();
        let mut segs: Vec<Seg> = vec![];
        let mut i = 0;
        while i < n {
            let mut jl = i + 1;
            while jl < n && line_ok(&pts(i, jl + 1), tol) {
                jl += 1;
            }
            let mut best = None;
            let mut ja = i + 3;
            while ja <= n {
                match arc_fit(&pts(i, ja), tol, false) {
                    Some(f) => {
                        best = Some((ja, f));
                        ja += 1;
                    }
                    None => break,
                }
            }
            match best {
                Some((ja, (cx, cy, r, sw))) if ja > jl => {
                    segs.push(Seg::A(i, ja, cx, cy, r, sw));
                    i = ja;
                }
                _ => {
                    segs.push(Seg::L(i, jl));
                    i = jl;
                }
            }
        }
        // união de vizinhos (inclui o par último–primeiro)
        let mut changed = true;
        while changed && segs.len() > 1 {
            changed = false;
            for k in 0..segs.len() {
                let k2 = (k + 1) % segs.len();
                let (a0, a1) = span(&segs[k]);
                let (b0, b1) = span(&segs[k2]);
                let (b0, b1) = if k2 == 0 { (b0 + n, b1 + n) } else { (b0, b1) };
                if a1 != b0 || b1 - a0 > n {
                    continue;
                }
                let m = match (segs[k], segs[k2]) {
                    (Seg::L(..), Seg::L(..)) if line_ok(&pts(a0, b1), tol) => {
                        let (u, v) = ((at(a1).0 - at(a0).0, at(a1).1 - at(a0).1), (at(b1).0 - at(b0).0, at(b1).1 - at(b0).1));
                        ((u.0 * v.1 - u.1 * v.0).atan2(u.0 * v.0 + u.1 * v.1).abs() <= atol).then(|| Seg::L(a0, b1))
                    }
                    (Seg::A(_, _, x1, y1, r1, _), Seg::A(_, _, x2, y2, r2, _)) if (x1 - x2).hypot(y1 - y2) <= tol && (r1 - r2).abs() <= tol => {
                        arc_fit(&pts(a0, b1), tol, false).map(|(cx, cy, r, sw)| Seg::A(a0, b1, cx, cy, r, sw))
                    }
                    // corda solta vizinha de arco (a janela começou no meio do arco)
                    (Seg::A(..), Seg::L(..)) if b1 - b0 == 1 => arc_fit(&pts(a0, b1), tol, false).map(|(cx, cy, r, sw)| Seg::A(a0, b1, cx, cy, r, sw)),
                    (Seg::L(..), Seg::A(..)) if a1 - a0 == 1 => arc_fit(&pts(a0, b1), tol, false).map(|(cx, cy, r, sw)| Seg::A(a0, b1, cx, cy, r, sw)),
                    _ => None,
                };
                if let Some(m) = m {
                    if k2 == 0 {
                        segs.remove(k);
                        segs[0] = m;
                    } else {
                        segs[k] = m;
                        segs.remove(k2);
                    }
                    changed = true;
                    break;
                }
            }
        }
        // índices normalizados: cada segmento começa onde o anterior termina (mod n)
        let first_pt = np;
        let pid = |k: usize, first: usize, starts: &Vec<usize>| -> String {
            let j = starts.iter().position(|&s| s % n == k % n).unwrap_or(0);
            format!("p{}", first + j + 1)
        };
        let starts: Vec<usize> = segs.iter().map(|s| span(s).0).collect();
        for &st in &starts {
            np += 1;
            let q = at(st);
            ents.push(json!({"id": format!("p{np}"), "t": "pt", "x": q.0, "y": q.1}));
        }
        let mut eids = vec![];
        for s in &segs {
            let (a, b) = span(s);
            let (pa, pb) = (pid(a, first_pt, &starts), pid(b, first_pt, &starts));
            match *s {
                Seg::L(..) => {
                    nl += 1;
                    let id = format!("l{nl}");
                    ents.push(json!({"id": id, "t": "line", "a": pa, "b": pb}));
                    let (d0, d1) = (at(b).0 - at(a).0, at(b).1 - at(a).1);
                    let t = d1.atan2(d0).abs();
                    if t <= atol || (PI - t) <= atol {
                        nk += 1;
                        cons.push(json!({"id": format!("k{nk}"), "t": "horizontal", "e": [id]}));
                    } else if (t - PI / 2.0).abs() <= atol {
                        nk += 1;
                        cons.push(json!({"id": format!("k{nk}"), "t": "vertical", "e": [id]}));
                    }
                    eids.push(id);
                }
                Seg::A(_, _, cx, cy, _, sw) => {
                    np += 1;
                    na += 1;
                    let (pc, id) = (format!("p{np}"), format!("a{na}"));
                    ents.push(json!({"id": pc, "t": "pt", "x": cx, "y": cy}));
                    // arco é sempre anti-horário de a para b
                    let (ea, eb) = if sw > 0.0 { (pa, pb) } else { (pb, pa) };
                    ents.push(json!({"id": id, "t": "arc", "c": pc, "a": ea, "b": eb}));
                    eids.push(id);
                }
            }
        }
        // tangência onde a direção não quebra
        let tan_at = |s: &Seg, end: bool| -> P {
            let (a, b) = span(s);
            match *s {
                Seg::L(..) => (at(b).0 - at(a).0, at(b).1 - at(a).1),
                Seg::A(_, _, cx, cy, _, sw) => {
                    let q = at(if end { b } else { a });
                    let (rx, ry) = (q.0 - cx, q.1 - cy);
                    if sw > 0.0 { (-ry, rx) } else { (ry, -rx) }
                }
            }
        };
        for k in 0..segs.len() {
            let k2 = (k + 1) % segs.len();
            if k2 == k || matches!((segs[k], segs[k2]), (Seg::L(..), Seg::L(..))) {
                continue;
            }
            let (u, v) = (tan_at(&segs[k], true), tan_at(&segs[k2], false));
            if (u.0 * v.1 - u.1 * v.0).atan2(u.0 * v.0 + u.1 * v.1).abs() <= atol {
                nk += 1;
                cons.push(json!({"id": format!("k{nk}"), "t": "tangent", "e": [eids[k], eids[k2]]}));
            }
        }
    }

    let mut sketch = json!({"v": 1, "name": "Esboço1", "ents": ents, "cons": cons, "dims": [], "feats": [], "groups": []});
    // o solver ajusta tudo para ficar consistente (raios de arco iguais nas duas pontas, tangências)
    let r = crate::solve(&json!({"sketch": sketch}));
    if r["ok"] == json!(true) {
        let sol: std::collections::HashMap<String, Value> = r["ents"].as_array().unwrap().iter().map(|e| (e["id"].as_str().unwrap().to_string(), e.clone())).collect();
        for e in sketch["ents"].as_array_mut().unwrap() {
            if let Some(s) = sol.get(e["id"].as_str().unwrap()) {
                for k in ["x", "y", "r"] {
                    if s.get(k).is_some() {
                        e[k] = s[k].clone();
                    }
                }
            }
        }
    } else {
        sketch["cons"] = json!([]);
    }
    let max_dev = deviation(&sketch, &rings);
    json!({"sketch": sketch, "maxDev": max_dev})
}

/// Maior distância de um ponto dos anéis à geometria reconhecida mais próxima.
fn deviation(sk: &Value, rings: &[Value]) -> f64 {
    let ents = sk["ents"].as_array().unwrap();
    let pt = |id: &Value| -> P {
        let e = ents.iter().find(|e| &e["id"] == id).unwrap();
        (e["x"].as_f64().unwrap(), e["y"].as_f64().unwrap())
    };
    let mut prims: Vec<Box<dyn Fn(P) -> f64>> = vec![];
    for e in ents {
        match e["t"].as_str().unwrap() {
            "line" => {
                let (a, b) = (pt(&e["a"]), pt(&e["b"]));
                prims.push(Box::new(move |q: P| {
                    let d = (b.0 - a.0, b.1 - a.1);
                    let l2 = (d.0 * d.0 + d.1 * d.1).max(1e-18);
                    let t = (((q.0 - a.0) * d.0 + (q.1 - a.1) * d.1) / l2).clamp(0.0, 1.0);
                    (q.0 - a.0 - t * d.0).hypot(q.1 - a.1 - t * d.1)
                }));
            }
            "arc" => {
                let (c, a, b) = (pt(&e["c"]), pt(&e["a"]), pt(&e["b"]));
                let r = (a.0 - c.0).hypot(a.1 - c.1);
                let mut swp = ang(c.0, c.1, a, b);
                if swp <= 0.0 {
                    swp += TAU;
                }
                prims.push(Box::new(move |q: P| {
                    let mut t = ang(c.0, c.1, a, q);
                    if t < 0.0 {
                        t += TAU;
                    }
                    if t <= swp + 1e-9 {
                        ((q.0 - c.0).hypot(q.1 - c.1) - r).abs()
                    } else {
                        (q.0 - a.0).hypot(q.1 - a.1).min((q.0 - b.0).hypot(q.1 - b.1))
                    }
                }));
            }
            "circle" => {
                let (c, r) = (pt(&e["c"]), e["r"].as_f64().unwrap());
                prims.push(Box::new(move |q: P| ((q.0 - c.0).hypot(q.1 - c.1) - r).abs()));
            }
            _ => {}
        }
    }
    let mut m: f64 = 0.0;
    for ring in rings {
        for q in ring.as_array().into_iter().flatten() {
            if let (Some(x), Some(y)) = (q.get(0).and_then(Value::as_f64), q.get(1).and_then(Value::as_f64)) {
                let d = prims.iter().map(|f| f((x, y))).fold(f64::INFINITY, f64::min);
                if d.is_finite() {
                    m = m.max(d);
                }
            }
        }
    }
    m
}
