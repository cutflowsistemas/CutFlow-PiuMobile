use esboco::{autodim, dof, solve};
use serde_json::{json, Value};

fn sk(spline: Value, cons: Value) -> Value {
    json!({
        "ents": [
            {"id": "p1", "t": "pt", "x": 0, "y": 0},
            {"id": "p2", "t": "pt", "x": 30, "y": 20},
            {"id": "p3", "t": "pt", "x": 60, "y": -10},
            {"id": "p4", "t": "pt", "x": 90, "y": 5},
            {"id": "l1", "t": "line", "a": "p1", "b": "p4"},
            spline
        ],
        "cons": cons, "dims": []
    })
}
fn s1() -> Value {
    json!({"id": "s1", "t": "spline", "p": ["p1", "p2", "p3", "p4"], "closed": false})
}
fn err(r: &Value) -> String {
    assert_eq!(r["ok"], json!(false), "{r}");
    r["err"].as_str().unwrap().to_string()
}

#[test]
fn spline_valida_e_gl_dos_pontos() {
    let r = dof(&json!({"sketch": sk(s1(), json!([]))}));
    assert_eq!(r["ok"], json!(true), "{r}");
    assert_eq!(r["dof"], json!(8));
    assert!(r["free"].as_array().unwrap().contains(&json!("s1")));
    // pontos fixos: só os 2 livres contam
    let r = dof(&json!({"sketch": sk(s1(), json!([{"id": "k1", "t": "fix", "e": ["p1", "p4"]}]))}));
    assert_eq!(r["dof"], json!(4), "{r}");
    // restrições nos pontos funcionam normalmente
    let r = solve(&json!({"sketch": sk(s1(), json!([{"id": "k1", "t": "coincident", "e": ["p2", "p3"]}]))}));
    assert_eq!(r["ok"], json!(true), "{r}");
    let fechada = json!({"id": "s1", "t": "spline", "p": ["p1", "p2", "p3"], "closed": true});
    assert_eq!(dof(&json!({"sketch": sk(fechada, json!([]))}))["ok"], json!(true));
}

#[test]
fn spline_invalida() {
    let um = json!({"id": "s1", "t": "spline", "p": ["p1"]});
    assert!(err(&solve(&json!({"sketch": sk(um, json!([]))}))).contains("2 a 500"));
    let fechada2 = json!({"id": "s1", "t": "spline", "p": ["p1", "p2"], "closed": true});
    assert!(err(&solve(&json!({"sketch": sk(fechada2, json!([]))}))).contains("3 se fechada"));
    let linha = json!({"id": "s1", "t": "spline", "p": ["p1", "l1"]});
    assert!(err(&solve(&json!({"sketch": sk(linha, json!([]))}))).contains("não é ponto"));
    let rep = json!({"id": "s1", "t": "spline", "p": ["p1", "p2", "p1"]});
    assert!(err(&solve(&json!({"sketch": sk(rep, json!([]))}))).contains("repete"));
}

#[test]
fn restricao_ou_cota_na_spline_recusada() {
    let r = solve(&json!({"sketch": sk(s1(), json!([{"id": "k1", "t": "tangent", "e": ["l1", "s1"]}]))}));
    assert_eq!(err(&r), "“tangent” não se aplica a spline");
    let r = solve(&json!({"sketch": sk(s1(), json!([{"id": "k1", "t": "fix", "e": ["s1"]}]))}));
    assert_eq!(err(&r), "“fix” não se aplica a spline");
    let mut s = sk(s1(), json!([]));
    s["dims"] = json!([{"id": "d1", "t": "len", "e": ["s1"], "expr": "10"}]);
    assert_eq!(err(&solve(&json!({"sketch": s}))), "“len” não se aplica a spline");
}

#[test]
fn arrasto_translada_todos_os_pontos() {
    // média dos nós = (45, 3.75); alvo desloca +10, −5
    let r = solve(&json!({"sketch": sk(s1(), json!([])), "drag": {"id": "s1", "x": 55, "y": -1.25}}));
    assert_eq!(r["ok"], json!(true), "{r}");
    let pos = |id: &str| {
        let e = r["ents"].as_array().unwrap().iter().find(|e| e["id"] == id).unwrap();
        (e["x"].as_f64().unwrap(), e["y"].as_f64().unwrap())
    };
    for (id, x, y) in [("p1", 0.0, 0.0), ("p2", 30.0, 20.0), ("p3", 60.0, -10.0), ("p4", 90.0, 5.0)] {
        let p = pos(id);
        assert!((p.0 - x - 10.0).abs() < 1e-3 && (p.1 - y + 5.0).abs() < 1e-3, "{id} {p:?}");
    }
}

#[test]
fn autodim_com_spline() {
    let s = autodim(&json!({"sketch": sk(s1(), json!([]))}));
    let mut sk2 = sk(s1(), json!([]));
    sk2["cons"] = s["cons"].clone();
    sk2["dims"] = s["dims"].clone();
    let r = solve(&json!({"sketch": sk2}));
    assert_eq!(r["state"], json!("full"), "{s}\n{r}");
}
