use esboco::recognize;
use serde_json::{json, Value};
use std::f64::consts::PI;

/// arco tesselado com erro de corda <= 0,05 mm (como o tessellate do editor)
fn arc_pts(out: &mut Vec<[f64; 2]>, c: (f64, f64), r: f64, a0: f64, a1: f64) {
    let step = 2.0 * (1.0 - 0.05 / r).acos();
    let n = ((a1 - a0).abs() / step).ceil().max(2.0) as usize;
    for i in 0..=n {
        let t = a0 + (a1 - a0) * i as f64 / n as f64;
        out.push([c.0 + r * t.cos(), c.1 + r * t.sin()]);
    }
}

fn ents_of<'a>(sk: &'a Value, t: &str) -> Vec<&'a Value> {
    sk["ents"].as_array().unwrap().iter().filter(|e| e["t"] == t).collect()
}

#[test]
fn retangulo_arredondado_com_furo() {
    // 300 x 160, cantos R25, anti-horário; furo Ø30 em (80, 80) no sentido horário
    let (w, h, r) = (300.0, 160.0, 25.0);
    let mut outer = vec![];
    for (cx, cy, a0) in [(w - r, r, -PI / 2.0), (w - r, h - r, 0.0), (r, h - r, PI / 2.0), (r, r, PI)] {
        arc_pts(&mut outer, (cx, cy), r, a0, a0 + PI / 2.0);
    }
    let mut hole = vec![];
    arc_pts(&mut hole, (80.0, 80.0), 15.0, 2.0 * PI, 0.0);
    hole.pop(); // anel fechado: o último repetiria o primeiro
    let res = recognize(&json!({"rings": [outer, hole], "tol": 0.05, "angTol": 1}));
    let sk = &res["sketch"];
    assert_eq!(ents_of(sk, "line").len(), 4, "{sk}");
    assert_eq!(ents_of(sk, "arc").len(), 4, "{sk}");
    let circles = ents_of(sk, "circle");
    assert_eq!(circles.len(), 1);
    let pt = |id: &Value| {
        let e = sk["ents"].as_array().unwrap().iter().find(|e| &e["id"] == id).unwrap();
        (e["x"].as_f64().unwrap(), e["y"].as_f64().unwrap())
    };
    let c = pt(&circles[0]["c"]);
    assert!((c.0 - 80.0).abs() <= 0.05 && (c.1 - 80.0).abs() <= 0.05, "{c:?}");
    assert!((circles[0]["r"].as_f64().unwrap() - 15.0).abs() <= 0.05);
    let centers = [(w - r, r), (w - r, h - r), (r, h - r), (r, r)];
    for a in ents_of(sk, "arc") {
        let (c, p) = (pt(&a["c"]), pt(&a["a"]));
        assert!(centers.iter().any(|k| (k.0 - c.0).abs() <= 0.05 && (k.1 - c.1).abs() <= 0.05), "centro {c:?}");
        assert!(((p.0 - c.0).hypot(p.1 - c.1) - r).abs() <= 0.05);
    }
    let cons = sk["cons"].as_array().unwrap();
    assert_eq!(cons.iter().filter(|k| k["t"] == "tangent").count(), 8, "{sk}");
    assert_eq!(cons.iter().filter(|k| k["t"] == "horizontal" || k["t"] == "vertical").count(), 4);
    let dev = res["maxDev"].as_f64().unwrap();
    assert!(dev <= 0.05, "maxDev {dev}");
}

#[test]
fn poligono_com_pontos_colineares() {
    // quadrado com nós intermediários nas arestas: vira 4 linhas
    let ring = json!([[0, 0], [50, 0], [100, 0], [100, 30], [100, 100], [40, 100], [0, 100], [0, 60]]);
    let res = recognize(&json!({"rings": [ring]}));
    let sk = &res["sketch"];
    assert_eq!(ents_of(sk, "line").len(), 4, "{sk}");
    assert_eq!(ents_of(sk, "arc").len(), 0);
    assert!(res["maxDev"].as_f64().unwrap() < 1e-6);
}
