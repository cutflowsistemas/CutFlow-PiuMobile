//! Benchmark: contorno em "pente" com 100 pontos + 100 linhas (200 entidades) num único
//! componente; arrasto quadro a quadro partindo da solução anterior. Meta: < 8 ms por solve.

use esboco::solve;
use serde_json::{json, Value};
use std::time::Instant;

fn comb() -> (Value, Value) {
    // dentes de 20 x 40: 25 dentes = 100 pontos
    let mut pts = vec![];
    for t in 0..25 {
        let x = t as f64 * 40.0;
        pts.extend([(x, 0.0), (x, 40.0), (x + 20.0, 40.0), (x + 20.0, 0.0)]);
    }
    let n = pts.len();
    let mut ents = vec![];
    for (i, p) in pts.iter().enumerate() {
        ents.push(json!({"id": format!("p{i}"), "t": "pt", "x": p.0 + (i % 3) as f64 * 0.3, "y": p.1 - (i % 2) as f64 * 0.2}));
    }
    let (mut cons, mut dims, mut vals) = (vec![json!({"id": "fix", "t": "fix", "e": ["p0"]})], vec![], serde_json::Map::new());
    for i in 0..n {
        let j = (i + 1) % n;
        let (a, b) = (pts[i], pts[j]);
        ents.push(json!({"id": format!("l{i}"), "t": "line", "a": format!("p{i}"), "b": format!("p{j}")}));
        let t = if (a.0 - b.0).abs() < 1e-9 { "vertical" } else { "horizontal" };
        if i != n - 1 {
            cons.push(json!({"id": format!("k{i}"), "t": t, "e": [format!("l{i}")]}));
        }
        // cota em 3 de cada 4 linhas; o resto fica livre (arrasto mexe nelas)
        if i % 4 != 3 && i != n - 1 {
            let len = (a.0 - b.0).hypot(a.1 - b.1);
            dims.push(json!({"id": format!("d{i}"), "name": format!("D{i}"), "t": "len", "e": [format!("l{i}")], "expr": len.to_string()}));
            vals.insert(format!("d{i}"), json!(len));
        }
    }
    (json!({"ents": ents, "cons": cons, "dims": dims}), Value::Object(vals))
}

#[test]
fn arrasto_200_entidades() {
    let (mut sk, vals) = comb();
    assert_eq!(sk["ents"].as_array().unwrap().len(), 200);
    let r = solve(&json!({"sketch": sk, "values": vals}));
    assert_eq!(r["ok"], json!(true), "{}", r["err"]);
    let apply = |sk: &mut Value, r: &Value| {
        let sol: std::collections::HashMap<&str, &Value> = r["ents"].as_array().unwrap().iter().map(|e| (e["id"].as_str().unwrap(), e)).collect();
        for e in sk["ents"].as_array_mut().unwrap() {
            if let Some(s) = sol.get(e["id"].as_str().unwrap()) {
                e["x"] = s["x"].clone();
                e["y"] = s["y"].clone();
            }
        }
    };
    apply(&mut sk, &r);
    println!("estado inicial: {} GL={}", r["state"], r["dof"]);
    let frames = 30;
    let t0 = Instant::now();
    let mut worst = 0.0f64;
    for f in 0..frames {
        let t = Instant::now();
        let r = solve(&json!({"sketch": sk, "values": vals, "drag": {"id": "p50", "x": 500.0 + f as f64, "y": 40.0 + f as f64 * 2.0}}));
        worst = worst.max(t.elapsed().as_secs_f64() * 1e3);
        assert_eq!(r["ok"], json!(true));
        apply(&mut sk, &r);
    }
    let avg_total = t0.elapsed().as_secs_f64() * 1e3 / frames as f64;
    let t1 = Instant::now();
    for _ in 0..frames {
        assert_eq!(esboco::dof(&json!({"sketch": sk, "values": vals}))["ok"], json!(true));
    }
    let an = t1.elapsed().as_secs_f64() * 1e3 / frames as f64;
    let t2 = Instant::now();
    for _ in 0..frames {
        assert_eq!(solve(&json!({"sketch": sk, "values": vals}))["ok"], json!(true));
    }
    let still = t2.elapsed().as_secs_f64() * 1e3 / frames as f64;
    println!("só análise (E.dof): {an:.2} ms; solve sem arrasto: {still:.2} ms");
    let avg = avg_total;
    println!("arrasto 200 entidades: média {avg:.2} ms, pior {worst:.2} ms por solve");
    assert!(avg < 8.0, "média {avg:.2} ms >= 8 ms");
}
