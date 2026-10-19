use esboco::{autodim, dof, solve};
use serde_json::{json, Value};

fn rect(extra_cons: Value, dims: Value) -> Value {
    let mut cons = json!([
        {"id": "k1", "t": "fix", "e": ["p1"]},
        {"id": "k2", "t": "horizontal", "e": ["l1"]},
        {"id": "k3", "t": "horizontal", "e": ["l3"]},
        {"id": "k4", "t": "vertical", "e": ["l2"]},
        {"id": "k5", "t": "vertical", "e": ["l4"]}
    ]);
    cons.as_array_mut().unwrap().extend(extra_cons.as_array().unwrap().iter().cloned());
    json!({
        "v": 1, "name": "Esboço1",
        "ents": [
            {"id": "p1", "t": "pt", "x": 0, "y": 0},
            {"id": "p2", "t": "pt", "x": 101, "y": 2},
            {"id": "p3", "t": "pt", "x": 99, "y": 48},
            {"id": "p4", "t": "pt", "x": -1, "y": 51},
            {"id": "l1", "t": "line", "a": "p1", "b": "p2"},
            {"id": "l2", "t": "line", "a": "p2", "b": "p3"},
            {"id": "l3", "t": "line", "a": "p3", "b": "p4"},
            {"id": "l4", "t": "line", "a": "p4", "b": "p1"}
        ],
        "cons": cons, "dims": dims
    })
}

fn pt(r: &Value, id: &str) -> (f64, f64) {
    let e = r["ents"].as_array().unwrap().iter().find(|e| e["id"] == id).unwrap();
    (e["x"].as_f64().unwrap(), e["y"].as_f64().unwrap())
}
fn close(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).abs() < 1e-6 && (a.1 - b.1).abs() < 1e-6
}
fn ids(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|x| x.as_str().unwrap().to_string()).collect()
}

#[test]
fn retangulo_totalmente_definido() {
    let sk = rect(json!([]), json!([
        {"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "L", "driven": false},
        {"id": "d2", "name": "D2", "t": "len", "e": ["l2"], "expr": "P", "driven": false}
    ]));
    let r = solve(&json!({"sketch": sk, "values": {"d1": 120, "d2": 60}}));
    assert_eq!(r["ok"], json!(true), "{r}");
    assert_eq!(r["state"], json!("full"));
    assert_eq!(r["dof"], json!(0));
    assert!(ids(&r["free"]).is_empty());
    assert!(close(pt(&r, "p3"), (120.0, 60.0)), "{:?}", pt(&r, "p3"));
    assert!(close(pt(&r, "p1"), (0.0, 0.0)));
    assert!((r["meas"]["d1"].as_f64().unwrap() - 120.0).abs() < 1e-6);
}

#[test]
fn retangulo_subdefinido() {
    let sk = rect(json!([]), json!([{"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "120"}]));
    let r = solve(&json!({"sketch": sk, "values": {"d1": 120}}));
    assert_eq!(r["ok"], json!(true));
    assert_eq!(r["state"], json!("under"));
    assert_eq!(r["dof"], json!(1));
    let free = ids(&r["free"]);
    for id in ["p3", "p4", "l2", "l3", "l4"] {
        assert!(free.contains(&id.to_string()), "{id} deveria estar livre: {free:?}");
    }
    for id in ["p1", "p2", "l1"] {
        assert!(!free.contains(&id.to_string()), "{id} não deveria estar livre: {free:?}");
    }
    // a altura livre não pula: fica perto da inicial
    assert!((pt(&r, "p3").1 - 49.5).abs() < 3.0, "{:?}", pt(&r, "p3"));
}

#[test]
fn retangulo_redundante() {
    let sk = rect(json!([{"id": "k6", "t": "parallel", "e": ["l1", "l3"]}]), json!([
        {"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "120"},
        {"id": "d2", "name": "D2", "t": "len", "e": ["l2"], "expr": "60"}
    ]));
    let r = solve(&json!({"sketch": sk, "values": {"d1": 120, "d2": 60}}));
    assert_eq!(r["ok"], json!(true), "{r}");
    assert_eq!(r["state"], json!("over"));
    assert_eq!(ids(&r["redundant"]["cons"]), vec!["k6"]);
    assert!(ids(&r["conflict"]["cons"]).is_empty());
}

#[test]
fn retangulo_conflitante() {
    let sk = rect(json!([]), json!([
        {"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "120"},
        {"id": "d2", "name": "D2", "t": "len", "e": ["l2"], "expr": "60"},
        {"id": "d3", "name": "D3", "t": "len", "e": ["l3"], "expr": "100"}
    ]));
    let r = solve(&json!({"sketch": sk, "values": {"d1": 120, "d2": 60, "d3": 100}}));
    assert_eq!(r["ok"], json!(false));
    assert!(r.get("ents").is_none());
    assert_eq!(r["state"], json!("over"));
    let (c, d) = (ids(&r["conflict"]["cons"]), ids(&r["conflict"]["dims"]));
    assert_eq!(d, vec!["d1", "d3"], "{r}");
    assert_eq!(c, vec!["k2", "k4", "k5"], "{r}"); // sem a horizontal de l3 continua impossível (100 < 120); fix e D2 também ficam fora
}

#[test]
fn tangencia_linha_arco() {
    let sk = json!({
        "ents": [
            {"id": "p1", "t": "pt", "x": 0, "y": 0},
            {"id": "p2", "t": "pt", "x": 100, "y": 0},
            {"id": "p5", "t": "pt", "x": 104, "y": 22},
            {"id": "p6", "t": "pt", "x": 125, "y": 24},
            {"id": "l1", "t": "line", "a": "p1", "b": "p2"},
            {"id": "a1", "t": "arc", "c": "p5", "a": "p2", "b": "p6"}
        ],
        "cons": [
            {"id": "k1", "t": "fix", "e": ["l1"]},
            {"id": "k2", "t": "tangent", "e": ["l1", "a1"]}
        ],
        "dims": [{"id": "d1", "name": "D1", "t": "radius", "e": ["a1"], "expr": "30"}]
    });
    let r = solve(&json!({"sketch": sk, "values": {"d1": 30}}));
    assert_eq!(r["ok"], json!(true), "{r}");
    let c = pt(&r, "p5");
    assert!(close(c, (100.0, 30.0)), "centro {c:?}");
    let b = pt(&r, "p6");
    assert!(((b.0 - c.0).hypot(b.1 - c.1) - 30.0).abs() < 1e-6);
    assert_eq!(r["state"], json!("under")); // fim do arco ainda desliza
}

#[test]
fn arrasto() {
    let sk = rect(json!([]), json!([{"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "120"}]));
    let r0 = solve(&json!({"sketch": sk, "values": {"d1": 120}}));
    // parte da solução atual
    let mut sk2 = sk.clone();
    for e in sk2["ents"].as_array_mut().unwrap() {
        if let Some(s) = r0["ents"].as_array().unwrap().iter().find(|s| s["id"] == e["id"]) {
            e["x"] = s["x"].clone();
            e["y"] = s["y"].clone();
        }
    }
    let r = solve(&json!({"sketch": sk2, "values": {"d1": 120}, "drag": {"id": "p3", "x": 130, "y": 80}}));
    assert_eq!(r["ok"], json!(true), "{r}");
    assert!(close(pt(&r, "p3"), (120.0, 80.0)), "{:?}", pt(&r, "p3"));
    assert!(close(pt(&r, "p4"), (0.0, 80.0)), "{:?}", pt(&r, "p4"));
    assert!(close(pt(&r, "p2"), (120.0, 0.0)));
    // ponto totalmente preso não sai do lugar
    let r = solve(&json!({"sketch": sk2, "values": {"d1": 120}, "drag": {"id": "p2", "x": 200, "y": 50}}));
    assert_eq!(r["ok"], json!(true));
    assert!(close(pt(&r, "p2"), (120.0, 0.0)), "{:?}", pt(&r, "p2"));
}

#[test]
fn dof_nao_move() {
    let sk = rect(json!([]), json!([{"id": "d1", "name": "D1", "t": "len", "e": ["l1"], "expr": "120"}]));
    let r = dof(&json!({"sketch": sk, "values": {"d1": 120}}));
    assert_eq!(r["ok"], json!(true));
    assert!(close(pt(&r, "p2"), (101.0, 2.0)));
    assert_eq!(r["dof"], json!(1));
}

#[test]
fn autodim_define_totalmente() {
    let sk = json!({
        "ents": [
            {"id": "p1", "t": "pt", "x": 10, "y": 5},
            {"id": "p2", "t": "pt", "x": 110, "y": 5},
            {"id": "p3", "t": "pt", "x": 110, "y": 60},
            {"id": "p4", "t": "pt", "x": 30, "y": 60},
            {"id": "p5", "t": "pt", "x": 60, "y": 30},
            {"id": "l1", "t": "line", "a": "p1", "b": "p2"},
            {"id": "l2", "t": "line", "a": "p2", "b": "p3"},
            {"id": "l3", "t": "line", "a": "p3", "b": "p4"},
            {"id": "l4", "t": "line", "a": "p4", "b": "p1"},
            {"id": "c1", "t": "circle", "c": "p5", "r": 8}
        ],
        "cons": [{"id": "k1", "t": "horizontal", "e": ["l1"]}], "dims": []
    });
    let s = autodim(&json!({"sketch": sk}));
    let mut sk2 = sk.clone();
    sk2["cons"].as_array_mut().unwrap().extend(s["cons"].as_array().unwrap().iter().cloned());
    sk2["dims"] = s["dims"].clone();
    let r = solve(&json!({"sketch": sk2}));
    assert_eq!(r["ok"], json!(true), "{s}\n{r}");
    assert_eq!(r["state"], json!("full"), "{s}\n{r}");
    // não repete a horizontal existente
    assert!(!s["cons"].as_array().unwrap().iter().any(|c| c["t"] == "horizontal" && c["e"] == json!(["l1"])));
}

#[test]
fn entrada_invalida() {
    let r = solve(&json!({"sketch": {"ents": [{"id": "l1", "t": "line", "a": "x", "b": "y"}]}}));
    assert_eq!(r["ok"], json!(false));
    assert!(r["err"].as_str().unwrap().contains("desconhecida"));
}
