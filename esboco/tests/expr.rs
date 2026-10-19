use esboco::{check_expr, evaluate};
use serde_json::{json, Value};

fn ev(expr: &str) -> Value {
    let r = evaluate(&json!({"params": [{"name": "x", "expr": expr}], "dims": [], "ang": "deg"}));
    r["params"]["x"].clone()
}
fn v(expr: &str) -> f64 {
    let r = ev(expr);
    r["v"].as_f64().unwrap_or_else(|| panic!("{expr}: {r}"))
}
fn err(expr: &str) -> String {
    let r = ev(expr);
    r["err"].as_str().unwrap_or_else(|| panic!("{expr}: esperava erro, veio {r}")).to_string()
}

#[test]
fn precedencia() {
    assert_eq!(v("2 + 3 * 4"), 14.0);
    assert_eq!(v("(2 + 3) * 4"), 20.0);
    assert_eq!(v("10 - 2 - 3"), 5.0);
    assert_eq!(v("8 / 2 / 2"), 2.0);
    assert_eq!(v("-2^2"), -4.0);
    assert_eq!(v("2^3^2"), 512.0);
    assert_eq!(v("2^-1"), 0.5);
    assert_eq!(v("1 + 2 < 4"), 1.0);
    assert_eq!(v("3 <> 3"), 0.0);
    assert_eq!(v("0.1 + 0.2 = 0.3"), 1.0);
    assert_eq!(v("1,5 * 2"), 3.0); // vírgula decimal fora de função
    assert_eq!(v(".5 + 1"), 1.5);
    assert_eq!(v("max(1,5; 2)"), 5.0); // dentro de função a vírgula separa argumentos
    assert_eq!(v("max((1,5); 2)"), 2.0);
}

#[test]
fn funcoes() {
    assert_eq!(v("floor((600 - 74) / 32) + 1"), 17.0);
    assert_eq!(v("iif(600 > 500; 1; 2)"), 1.0);
    assert_eq!(v("sqrt(16)"), 4.0);
    assert!((v("sin(30)") - 0.5).abs() < 1e-12);
    assert!((v("cos(60)") - 0.5).abs() < 1e-12);
    assert_eq!(v("round(2.5)"), 3.0);
    assert_eq!(v("int(-2.7)"), -2.0);
    assert_eq!(v("sgn(-3)"), -1.0);
    assert_eq!(v("abs(-3) + ceil(1.2) + min(4; 2; 8)"), 7.0);
    assert!((v("pi") - std::f64::consts::PI).abs() < 1e-15);
    let r = evaluate(&json!({"params": [{"name": "x", "expr": "sin(pi / 6)"}], "ang": "rad"}));
    assert!((r["params"]["x"]["v"].as_f64().unwrap() - 0.5).abs() < 1e-12);
    assert_eq!(err("iif(1; 2)"), "iif precisa de 3 argumentos: iif(cond; a; b)");
    assert_eq!(err("foo(1)"), "Função desconhecida “foo”");
}

#[test]
fn erros() {
    assert_eq!(err("1 / (2 - 2)"), "Divisão por zero");
    assert_eq!(err("sqrt(-1)"), "sqrt de número negativo");
    assert_eq!(err("y + 1"), "Nome desconhecido “y”");
    assert_eq!(err(""), "Informe um valor");
    assert_eq!(err("(1 + 2"), "Falta “)”");
    assert_eq!(err("2 3"), "Símbolo inesperado “3”");
    assert_eq!(err("\"abc"), "Falta fechar as aspas");
    assert_eq!(err("10^400"), "Resultado não finito");
    assert_eq!(err(&"1+".repeat(121)), "Expressão longa demais (máx. 240)");
    let deep = format!("{}1{}", "(".repeat(61), ")".repeat(61));
    assert_eq!(err(&deep), "Aninhamento excessivo");
    let ok = format!("{}1{}", "(".repeat(59), ")".repeat(59));
    assert_eq!(v(&ok), 1.0);
}

#[test]
fn ciclos_dependencias_e_limites() {
    let r = evaluate(&json!({
        "params": [
            {"name": "nFuros", "expr": "floor((L - 74) / 32) + 1"},
            {"name": "L", "expr": "600"},
            {"name": "x_teste", "expr": "x_teste * 2"},
            {"name": "a", "expr": "b + 1"},
            {"name": "b", "expr": "a + 1"},
            {"name": "usaErro", "expr": "a * 2"},
        ],
        "dims": [
            {"key": "cx", "name": "D4@Esboço1", "expr": "140"},
            {"key": "cy", "name": "D5@Esboço1", "expr": "\"D4@Esboço1\" - 20"},
            {"key": "z", "name": "D9@Esboço1", "expr": "L - 600"},
            {"key": "big", "name": "D10@Esboço1", "expr": "20001"},
            {"key": "max", "name": "D11@Esboço1", "expr": "20000"},
            {"key": "n", "name": "D1@Furação1", "expr": "nFuros", "unit": "un"},
            {"key": "n0", "name": "D2@Furação1", "expr": "nFuros / 2", "unit": "un"},
            {"key": "m", "name": "D3@Esboço1", "expr": "1", "driven": true},
            {"key": "useM", "name": "D6@Esboço1", "expr": "\"D3@Esboço1\" * 2"},
        ],
        "meas": {"m": 42.5}
    }));
    let p = &r["params"];
    assert_eq!(p["nFuros"]["v"], json!(17.0));
    assert_eq!(p["x_teste"]["err"], json!("Referência circular"));
    assert!(p["a"]["err"].is_string() && p["b"]["err"].is_string());
    assert_eq!(p["usaErro"]["err"], json!("“a” tem erro"));
    let d = &r["dims"];
    assert_eq!(d["cy"]["v"], json!(120.0));
    assert_eq!(d["z"]["err"], json!("Fora do intervalo (0 – 20 000 mm]"));
    assert_eq!(d["big"]["err"], json!("Fora do intervalo (0 – 20 000 mm]"));
    assert_eq!(d["max"]["v"], json!(20000.0));
    assert_eq!(d["n"]["v"], json!(17.0));
    assert_eq!(d["n0"]["err"], json!("A quantidade deve ser inteira (use floor ou round)"));
    assert_eq!(d["m"]["v"], json!(42.5));
    assert_eq!(d["useM"]["v"], json!(85.0));
    // ordem de dependência: L antes de nFuros, D4 antes de D5
    let order: Vec<&str> = r["order"].as_array().unwrap().iter().map(|x| x.as_str().unwrap()).collect();
    let pos = |n: &str| order.iter().position(|o| *o == n).unwrap();
    assert!(pos("L") < pos("nFuros"));
    assert!(pos("D4@Esboço1") < pos("D5@Esboço1"));
    assert!(pos("nFuros") < pos("D1@Furação1"));
}

#[test]
fn check_expr_ids() {
    assert_eq!(check_expr("floor((L - 74) / 32) + \"D1@Esboço1\""), json!({"ok": true, "ids": ["l", "d1@esboço1"]}));
    assert_eq!(check_expr("1 +"), json!({"ok": false, "err": "Expressão incompleta"}));
    assert_eq!(check_expr("bar(2)"), json!({"ok": false, "err": "Função desconhecida “bar”"}));
}

#[test]
fn unidades_pos_e_off() {
    let d = |unit: &str, expr: &str| {
        let r = evaluate(&json!({"dims": [{"key": "k", "name": "D1@Esboço1", "expr": expr, "unit": unit}]}));
        r["dims"]["k"].clone()
    };
    assert_eq!(d("pos", "0")["v"], json!(0.0));
    assert_eq!(d("pos", "-150")["v"], json!(-150.0));
    assert_eq!(d("pos", "-20000")["v"], json!(-20000.0));
    assert_eq!(d("pos", "20000")["v"], json!(20000.0));
    assert_eq!(d("pos", "20000.5")["err"], json!("Fora do intervalo [-20 000 – 20 000 mm]"));
    assert_eq!(d("pos", "-20001")["err"], json!("Fora do intervalo [-20 000 – 20 000 mm]"));
    assert_eq!(d("off", "-35")["v"], json!(-35.0));
    assert_eq!(d("off", "12.5")["v"], json!(12.5));
    assert_eq!(d("off", "5 - 5")["err"], json!("O deslocamento não pode ser zero"));
    assert_eq!(d("off", "-20001")["err"], json!("Fora do intervalo [-20 000 – 20 000 mm]"));
    assert_eq!(d("", "-1")["err"], json!("Fora do intervalo (0 – 20 000 mm]")); // comprimento continua positivo
}
