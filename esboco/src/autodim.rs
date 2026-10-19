//! `E.autodim`: sugere restrições e cotas que deixam o esboço totalmente definido.
//! Guloso sobre o espaço nulo do Jacobiano: cada candidata entra só se todas as suas linhas
//! reduzem os graus de liberdade (nunca cria redundância).

use crate::solver::{analyze, elist, jacobian, pattern, sid, Ent, Eq, Model, Own};
use serde_json::{json, Map, Value};
use std::collections::HashSet;

pub fn fmt_num(v: f64) -> String {
    let s = format!("{:.6}", v);
    let s = s.trim_end_matches('0').trim_end_matches('.');
    if s == "-0" { "0".into() } else { s.into() }
}

pub fn autodim(inp: &Value) -> Value {
    match inner(inp) {
        Ok(v) => v,
        Err(e) => json!({"cons": [], "dims": [], "err": e}),
    }
}

fn inner(inp: &Value) -> Result<Value, String> {
    let sk = inp.get("sketch").ok_or("Falta “sketch”")?;
    let m = Model::parse(sk)?;
    let empty = Map::new();
    let vals = inp.get("values").and_then(Value::as_object).unwrap_or(&empty);
    let eqs = m.build(vals)?;
    let er: Vec<&Eq> = eqs.iter().collect();
    let n = m.x.len();
    let an = analyze(&m.x, &er, &pattern(n, &er));
    let mut null: Vec<Vec<f64>> = an
        .null
        .iter()
        .map(|z| {
            let mut v = vec![0.0; n];
            for &(i, c) in z {
                v[i] = c;
            }
            let s = v.iter().map(|a| a * a).sum::<f64>().sqrt();
            v.iter().map(|a| a / s).collect()
        })
        .collect();

    // ids e nomes livres
    let mut used: HashSet<String> = m.ids.iter().cloned().collect();
    used.extend(m.cons.iter().map(|c| sid(c, "id")));
    used.extend(m.dims.iter().map(|d| sid(d, "id")));
    let mut names: HashSet<String> = m.dims.iter().map(|d| sid(d, "name").to_lowercase()).collect();
    let fresh = |p: &str, set: &mut HashSet<String>, lower: bool| {
        (1..).map(|k| format!("{p}{k}")).find(|s| !set.contains(&if lower { s.to_lowercase() } else { s.clone() })).map(|s| {
            set.insert(if lower { s.to_lowercase() } else { s.clone() });
            s
        })
    };

    let pts: Vec<(String, usize)> = m.ids.iter().zip(&m.ents).filter_map(|(id, e)| if let Ent::Pt(p) = e { Some((id.clone(), *p)) } else { None }).collect();
    let fixed = m.cons.iter().filter(|c| sid(c, "t") == "fix").flat_map(elist).find(|id| pts.iter().any(|p| &p.0 == id));
    let anchor = match fixed.or_else(|| pts.first().map(|p| p.0.clone())) {
        Some(a) => a,
        None => return Ok(json!({"cons": [], "dims": []})),
    };
    let av = pts.iter().find(|p| p.0 == anchor).map(|p| p.1).unwrap();
    let x = &m.x;

    // candidatas: (é cota, tipo, entidades)
    let mut cand: Vec<(bool, &str, Vec<String>)> = vec![(false, "fix", vec![anchor.clone()])];
    for (id, e) in m.ids.iter().zip(&m.ents) {
        if let Ent::Line(a, b) = *e {
            let (dx, dy) = (x[b] - x[a], x[b + 1] - x[a + 1]);
            let t1 = 1f64.to_radians().tan();
            if dy.abs() <= t1 * dx.abs() {
                cand.push((false, "horizontal", vec![id.clone()]));
            } else if dx.abs() <= t1 * dy.abs() {
                cand.push((false, "vertical", vec![id.clone()]));
            }
        }
    }
    for (id, e) in m.ids.iter().zip(&m.ents) {
        match *e {
            Ent::Line(a, b) if (x[b] - x[a]).hypot(x[b + 1] - x[a + 1]) > 1e-6 => cand.push((true, "len", vec![id.clone()])),
            Ent::Arc(..) => cand.push((true, "radius", vec![id.clone()])),
            Ent::Circle(..) => cand.push((true, "diameter", vec![id.clone()])),
            _ => {}
        }
    }
    for (id, p) in &pts {
        if *id == anchor {
            continue;
        }
        let e = vec![anchor.clone(), id.clone()];
        let (dx, dy) = (x[*p] - x[av], x[p + 1] - x[av + 1]);
        cand.push(if dx.abs() < 1e-6 { (false, "vertical", e.clone()) } else { (true, "hdist", e.clone()) });
        cand.push(if dy.abs() < 1e-6 { (false, "horizontal", e) } else { (true, "vdist", e) });
    }

    let (mut oc, mut od) = (vec![], vec![]);
    for (is_dim, t, e) in cand {
        if null.is_empty() {
            break;
        }
        let obj = json!({"id": "_", "t": t, "e": e});
        let built: Vec<Eq> = if is_dim {
            match m.dim_eq(&obj, None) {
                Ok((vs, f)) => vec![Eq { own: Own::Dim(0), vs, f }],
                Err(_) => continue,
            }
        } else {
            match m.con_eqs(&obj) {
                Ok(v) => v.into_iter().map(|(vs, f)| Eq { own: Own::Con(0), vs, f }).collect(),
                Err(_) => continue,
            }
        };
        let br: Vec<&Eq> = built.iter().collect();
        let rows = jacobian(&m.x, &br);
        let mut nn = null.clone();
        let mut ok = true;
        for row in &rows {
            let rn = row.iter().map(|r| r.1 * r.1).sum::<f64>().sqrt();
            let c: Vec<f64> = nn.iter().map(|z| row.iter().map(|&(v, d)| d * z[v]).sum()).collect();
            let (js, cs) = c.iter().enumerate().fold((0, 0.0f64), |b, (j, &v)| if v.abs() > b.1.abs() { (j, v) } else { b });
            if rn == 0.0 || cs.abs() < 1e-6 * rn {
                ok = false;
                break;
            }
            let zs = nn.swap_remove(js);
            let cl = c[nn.len()]; // swap_remove trouxe o último para js
            for (j, z) in nn.iter_mut().enumerate() {
                let cj = if j == js { cl } else { c[j] };
                if cj != 0.0 {
                    for v in 0..n {
                        z[v] -= cj / cs * zs[v];
                    }
                }
            }
        }
        if !ok {
            continue;
        }
        null = nn;
        if is_dim {
            let (vs, f, _, _) = m.dim_meas(&obj)?;
            let l: Vec<f64> = vs.iter().map(|&v| x[v]).collect();
            let val = f(&l).abs();
            let at = {
                let ps: Vec<usize> = e.iter().filter_map(|id| m.idx.get(id)).flat_map(|&i| m.ent_vars(m.ents[i])).collect();
                let (sx, sy, k) = ps.chunks(2).filter(|c| c.len() == 2 && c[1] == c[0] + 1).fold((0.0, 0.0, 0.0), |a, c| (a.0 + x[c[0]], a.1 + x[c[1]], a.2 + 1.0));
                if k > 0.0 { json!([sx / k, sy / k]) } else { json!([0, 0]) }
            };
            let id = fresh("d", &mut used, false).unwrap();
            let name = fresh("D", &mut names, true).unwrap();
            od.push(json!({"id": id, "name": name, "t": t, "e": e, "expr": fmt_num(val), "driven": false, "at": at}));
        } else {
            let id = fresh("k", &mut used, false).unwrap();
            oc.push(json!({"id": id, "t": t, "e": e}));
        }
    }
    Ok(json!({"cons": oc, "dims": od}))
}
