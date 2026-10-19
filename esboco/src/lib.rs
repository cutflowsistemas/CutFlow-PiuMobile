//! esboco: solver de esboço 2D do Editor de Peças (contrato: docs/EDITOR-CONTRATO.md §4).
//! As funções Rust recebem e devolvem `serde_json::Value`; o módulo `wasm` expõe a API `E.*`.

pub mod autodim;
pub mod expr;
pub mod recognize;
pub mod sky;
pub mod solver;

pub use autodim::autodim;
pub use expr::{check_expr, evaluate};
pub use recognize::recognize;

pub fn solve(v: &serde_json::Value) -> serde_json::Value {
    solver::solve(v, true)
}
pub fn dof(v: &serde_json::Value) -> serde_json::Value {
    solver::solve(v, false)
}

mod wasm {
    use serde_json::{json, Value};
    use wasm_bindgen::prelude::*;

    #[wasm_bindgen]
    extern "C" {
        #[wasm_bindgen(js_namespace = JSON, js_name = stringify)]
        fn js_stringify(v: &JsValue) -> JsValue;
        #[wasm_bindgen(js_namespace = JSON, js_name = parse)]
        fn js_parse(s: &str) -> JsValue;
    }

    /// Aceita objeto JS ou string JSON; devolve objeto JS.
    fn call(v: JsValue, f: fn(&Value) -> Value) -> JsValue {
        let s = v.as_string().or_else(|| js_stringify(&v).as_string()).unwrap_or_default();
        if s.len() > 4 << 20 {
            return js_parse(&json!({"ok": false, "err": "Entrada grande demais"}).to_string());
        }
        let out = match serde_json::from_str::<Value>(&s) {
            Ok(inp) => f(&inp),
            Err(e) => json!({"ok": false, "err": format!("JSON inválido: {e}")}),
        };
        js_parse(&out.to_string())
    }

    #[wasm_bindgen]
    pub fn evaluate(v: JsValue) -> JsValue {
        call(v, crate::evaluate)
    }
    #[wasm_bindgen]
    pub fn check_expr(expr: &str) -> JsValue {
        js_parse(&crate::check_expr(expr).to_string())
    }
    #[wasm_bindgen]
    pub fn solve(v: JsValue) -> JsValue {
        call(v, crate::solve)
    }
    #[wasm_bindgen]
    pub fn dof(v: JsValue) -> JsValue {
        call(v, crate::dof)
    }
    #[wasm_bindgen]
    pub fn autodim(v: JsValue) -> JsValue {
        call(v, crate::autodim)
    }
    #[wasm_bindgen]
    pub fn recognize(v: JsValue) -> JsValue {
        call(v, crate::recognize)
    }
}
