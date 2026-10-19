//! Avaliador de expressões sem eval: mesma gramática e mensagens do `evaluate()` do mockup
//! (docs/mockup/editor-pecas-parametrico.html).

use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};

#[derive(Clone, Debug)]
enum Tok {
    N(f64),
    Id(String, bool), // nome, entre aspas
    Op(String),
}

fn tokenize(src: &str) -> Result<Vec<Tok>, String> {
    let c: Vec<char> = src.chars().collect();
    let dig = |k: usize| k < c.len() && c[k].is_ascii_digit();
    let (mut t, mut st, mut i) = (Vec::new(), Vec::<char>::new(), 0);
    while i < c.len() {
        let ch = c[i];
        if ch.is_whitespace() {
            i += 1;
            continue;
        }
        if ch.is_ascii_digit() || (ch == '.' && dig(i + 1)) {
            let mut j = i;
            while dig(j) {
                j += 1;
            }
            // vírgula decimal só fora de chamada de função (lá ela separa argumentos)
            let in_fn = st.last() == Some(&'f');
            if j < c.len() && (c[j] == '.' || (c[j] == ',' && !in_fn)) && dig(j + 1) {
                j += 1;
                while dig(j) {
                    j += 1;
                }
            }
            let s: String = c[i..j].iter().map(|&x| if x == ',' { '.' } else { x }).collect();
            let s = if s.starts_with('.') { format!("0{s}") } else { s };
            t.push(Tok::N(s.parse().map_err(|_| "Número inválido".to_string())?));
            i = j;
            continue;
        }
        if ch == '"' {
            let j = (i + 1..c.len()).find(|&k| c[k] == '"').ok_or("Falta fechar as aspas")?;
            t.push(Tok::Id(c[i + 1..j].iter().collect(), true));
            i = j + 1;
            continue;
        }
        if ch.is_alphabetic() || ch == '_' {
            let mut j = i + 1;
            while j < c.len() && (c[j].is_alphanumeric() || c[j] == '_' || c[j] == '@') {
                j += 1;
            }
            t.push(Tok::Id(c[i..j].iter().collect(), false));
            i = j;
            continue;
        }
        if i + 1 < c.len() {
            let two: String = c[i..i + 2].iter().collect();
            if two == "<=" || two == ">=" || two == "<>" {
                t.push(Tok::Op(two));
                i += 2;
                continue;
            }
        }
        if ch == '(' {
            let f = matches!(t.last(), Some(Tok::Id(_, false)));
            st.push(if f { 'f' } else { 'p' });
        }
        if ch == ')' {
            st.pop();
        }
        t.push(Tok::Op(ch.to_string()));
        i += 1;
    }
    Ok(t)
}

#[derive(Debug)]
enum Ast {
    Num(f64),
    Var(String),
    Neg(Box<Ast>),
    Bin(char, Box<Ast>, Box<Ast>),
    Cmp(String, Box<Ast>, Box<Ast>),
    Call(String, Vec<Ast>),
}

const FNS: [&str; 13] = ["min", "max", "round", "floor", "ceil", "abs", "sqrt", "sin", "cos", "tan", "iif", "int", "sgn"];

struct Parser {
    t: Vec<Tok>,
    i: usize,
    depth: usize,
}

impl Parser {
    fn op(&mut self, c: &str) -> bool {
        if matches!(self.t.get(self.i), Some(Tok::Op(o)) if o == c) {
            self.i += 1;
            true
        } else {
            false
        }
    }
    fn cmp(&mut self) -> Result<Ast, String> {
        let v = self.ex()?;
        if let Some(Tok::Op(o)) = self.t.get(self.i) {
            if ["<", ">", "<=", ">=", "=", "<>"].contains(&o.as_str()) {
                let o = o.clone();
                self.i += 1;
                let w = self.ex()?;
                return Ok(Ast::Cmp(o, Box::new(v), Box::new(w)));
            }
        }
        Ok(v)
    }
    fn ex(&mut self) -> Result<Ast, String> {
        self.depth += 1;
        if self.depth > 60 {
            return Err("Aninhamento excessivo".into());
        }
        let mut v = self.te()?;
        loop {
            if self.op("+") {
                v = Ast::Bin('+', Box::new(v), Box::new(self.te()?));
            } else if self.op("-") {
                v = Ast::Bin('-', Box::new(v), Box::new(self.te()?));
            } else {
                break;
            }
        }
        self.depth -= 1;
        Ok(v)
    }
    fn te(&mut self) -> Result<Ast, String> {
        let mut v = self.un()?;
        loop {
            if self.op("*") {
                v = Ast::Bin('*', Box::new(v), Box::new(self.un()?));
            } else if self.op("/") {
                v = Ast::Bin('/', Box::new(v), Box::new(self.un()?));
            } else {
                break;
            }
        }
        Ok(v)
    }
    fn un(&mut self) -> Result<Ast, String> {
        if self.op("-") {
            Ok(Ast::Neg(Box::new(self.un()?)))
        } else if self.op("+") {
            self.un()
        } else {
            self.pw()
        }
    }
    fn pw(&mut self) -> Result<Ast, String> {
        let b = self.pr()?;
        if self.op("^") {
            Ok(Ast::Bin('^', Box::new(b), Box::new(self.un()?)))
        } else {
            Ok(b)
        }
    }
    fn pr(&mut self) -> Result<Ast, String> {
        let k = self.t.get(self.i).cloned().ok_or("Expressão incompleta")?;
        self.i += 1;
        match k {
            Tok::N(n) => Ok(Ast::Num(n)),
            Tok::Op(o) if o == "(" => {
                let v = self.cmp()?;
                if !self.op(")") {
                    return Err("Falta “)”".into());
                }
                Ok(v)
            }
            Tok::Id(id, q) => {
                if !q && self.op("(") {
                    let f = id.to_lowercase();
                    if !FNS.contains(&f.as_str()) {
                        return Err(format!("Função desconhecida “{id}”"));
                    }
                    let mut a = Vec::new();
                    if !self.op(")") {
                        loop {
                            a.push(self.cmp()?);
                            if !(self.op(";") || self.op(",")) {
                                break;
                            }
                        }
                        if !self.op(")") {
                            return Err("Falta “)” ou “;”".into());
                        }
                    }
                    if f == "iif" && a.len() != 3 {
                        return Err("iif precisa de 3 argumentos: iif(cond; a; b)".into());
                    }
                    return Ok(Ast::Call(f, a));
                }
                Ok(Ast::Var(id))
            }
            Tok::Op(o) => Err(format!("Símbolo inesperado “{o}”")),
        }
    }
}

fn tok_txt(t: &Tok) -> String {
    match t {
        Tok::N(n) => format!("{n}"),
        Tok::Id(s, _) | Tok::Op(s) => s.clone(),
    }
}

fn parse(src: &str) -> Result<(Ast, Vec<Tok>), String> {
    if src.chars().count() > 240 {
        return Err("Expressão longa demais (máx. 240)".into());
    }
    let t = tokenize(src)?;
    if t.is_empty() {
        return Err("Informe um valor".into());
    }
    let mut p = Parser { t, i: 0, depth: 0 };
    let a = p.cmp()?;
    if p.i < p.t.len() {
        return Err(format!("Símbolo inesperado “{}”", tok_txt(&p.t[p.i])));
    }
    Ok((a, p.t))
}

fn eval_ast(a: &Ast, rad: bool, look: &mut dyn FnMut(&str) -> Result<f64, String>) -> Result<f64, String> {
    macro_rules! e {
        ($x:expr) => {
            eval_ast($x, rad, look)
        };
    }
    Ok(match a {
        Ast::Num(n) => *n,
        Ast::Var(id) => return look(id),
        Ast::Neg(x) => -e!(x)?,
        Ast::Bin(o, x, y) => {
            let (u, v) = (e!(x)?, e!(y)?);
            match o {
                '+' => u + v,
                '-' => u - v,
                '*' => u * v,
                '/' => {
                    if v == 0.0 {
                        return Err("Divisão por zero".into());
                    }
                    u / v
                }
                _ => u.powf(v),
            }
        }
        Ast::Cmp(o, x, y) => {
            let (u, v) = (e!(x)?, e!(y)?);
            let r = match o.as_str() {
                "<" => u < v,
                ">" => u > v,
                "<=" => u <= v,
                ">=" => u >= v,
                "=" => (u - v).abs() < 1e-9,
                _ => (u - v).abs() >= 1e-9,
            };
            if r { 1.0 } else { 0.0 }
        }
        Ast::Call(f, args) => {
            // argumentos avaliados todos antes (mesma semântica do mockup, inclusive no iif)
            let mut v = Vec::with_capacity(args.len());
            for x in args {
                v.push(e!(x)?);
            }
            let a0 = v.first().copied().unwrap_or(f64::NAN);
            let ang = |x: f64| if rad { x } else { x.to_radians() };
            match f.as_str() {
                "min" => v.iter().fold(f64::INFINITY, |m, &x| if x.is_nan() || m.is_nan() { f64::NAN } else { m.min(x) }),
                "max" => v.iter().fold(f64::NEG_INFINITY, |m, &x| if x.is_nan() || m.is_nan() { f64::NAN } else { m.max(x) }),
                "round" => (a0 + 0.5).floor(),
                "floor" => a0.floor(),
                "ceil" => a0.ceil(),
                "abs" => a0.abs(),
                "sqrt" => {
                    if a0 < 0.0 {
                        return Err("sqrt de número negativo".into());
                    }
                    a0.sqrt()
                }
                "sin" => ang(a0).sin(),
                "cos" => ang(a0).cos(),
                "tan" => ang(a0).tan(),
                "iif" => {
                    if v[0] != 0.0 && !v[0].is_nan() { v[1] } else { v[2] }
                }
                "int" => a0.trunc(),
                _ => {
                    if a0 > 0.0 { 1.0 } else if a0 < 0.0 { -1.0 } else { a0 }
                }
            }
        }
    })
}

/// Avalia uma expressão isolada; `look` resolve nomes (sem diferenciar maiúsculas).
pub fn eval_str(src: &str, rad: bool, look: &mut dyn FnMut(&str) -> Result<f64, String>) -> Result<f64, String> {
    let (a, _) = parse(src)?;
    let v = eval_ast(&a, rad, look)?;
    if !v.is_finite() {
        return Err("Resultado não finito".into());
    }
    Ok(v)
}

/// `E.check_expr`: sintaxe + nomes usados (minúsculos, como `exprIds` do mockup).
pub fn check_expr(src: &str) -> Value {
    match parse(src) {
        Err(e) => json!({"ok": false, "err": e}),
        Ok((_, t)) => {
            let ids: Vec<String> = t
                .iter()
                .enumerate()
                .filter_map(|(j, x)| match x {
                    Tok::Id(s, q) => {
                        let call = !q && matches!(t.get(j + 1), Some(Tok::Op(o)) if o == "(");
                        (!call).then(|| s.to_lowercase())
                    }
                    _ => None,
                })
                .collect();
            json!({"ok": true, "ids": ids})
        }
    }
}

struct Ctx<'a> {
    params: &'a [Value],
    dims: &'a [Value],
    meas: &'a Map<String, Value>,
    rad: bool,
    gmap: HashMap<String, usize>,
    dmap: HashMap<String, usize>,
    gv: HashMap<String, f64>,
    gerr: HashMap<String, String>,
    dv: HashMap<String, f64>,
    derr: HashMap<String, String>,
    stack: HashSet<String>,
    order: Vec<String>,
}

fn s<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(Value::as_str).unwrap_or("")
}
fn expr_of(v: &Value) -> String {
    match v.get("expr") {
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::String(x)) => x.clone(),
        _ => String::new(),
    }
}

impl<'a> Ctx<'a> {
    fn look(&mut self, id: &str) -> Result<f64, String> {
        let k = id.to_lowercase();
        if let Some(&i) = self.gmap.get(&k) {
            return self.eval_g(i);
        }
        if let Some(&i) = self.dmap.get(&k) {
            return self.eval_d(i);
        }
        if k == "pi" {
            return Ok(std::f64::consts::PI);
        }
        Err(format!("Nome desconhecido “{id}”"))
    }
    fn run(&mut self, src: &str) -> Result<f64, String> {
        let rad = self.rad;
        eval_str(src, rad, &mut |id: &str| self.look(id))
    }
    fn eval_g(&mut self, i: usize) -> Result<f64, String> {
        let g = &self.params[i];
        let n = s(g, "name").to_string();
        if let Some(&v) = self.gv.get(&n) {
            return Ok(v);
        }
        if self.gerr.contains_key(&n) {
            return Err(format!("“{n}” tem erro"));
        }
        let key = format!("g{n}");
        if self.stack.contains(&key) {
            return Err("Referência circular".into());
        }
        self.stack.insert(key.clone());
        let r = self.run(&expr_of(g));
        self.stack.remove(&key);
        match r {
            Ok(v) => {
                self.gv.insert(n.clone(), v);
                self.order.push(n);
                Ok(v)
            }
            Err(e) => {
                self.gerr.entry(n.clone()).or_insert(e);
                Err(format!("“{n}” tem erro"))
            }
        }
    }
    fn eval_d(&mut self, i: usize) -> Result<f64, String> {
        let d = &self.dims[i];
        let k = d.get("key").map(|v| v.as_str().map(str::to_string).unwrap_or(v.to_string())).unwrap_or_default();
        let name = s(d, "name").to_string();
        if d.get("driven").and_then(Value::as_bool).unwrap_or(false) {
            return Ok(self.meas.get(&k).and_then(Value::as_f64).unwrap_or(0.0));
        }
        if let Some(&v) = self.dv.get(&k) {
            return Ok(v);
        }
        if self.derr.contains_key(&k) {
            return Err(format!("“{name}” tem erro"));
        }
        let key = format!("d{k}");
        if self.stack.contains(&key) {
            return Err("Referência circular".into());
        }
        self.stack.insert(key.clone());
        let unit = s(d, "unit").to_string();
        let r = self.run(&expr_of(d)).and_then(|v| {
            if unit == "un" {
                if !(1.0..=500.0).contains(&v) {
                    return Err("Quantidade fora de 1 – 500".to_string());
                }
                if (v - v.round()).abs() > 1e-9 {
                    return Err("A quantidade deve ser inteira (use floor ou round)".to_string());
                }
            } else if unit == "pos" || unit == "off" {
                if !(-20000.0..=20000.0).contains(&v) {
                    return Err("Fora do intervalo [-20 000 – 20 000 mm]".to_string());
                }
                if unit == "off" && v == 0.0 {
                    return Err("O deslocamento não pode ser zero".to_string());
                }
            } else if unit == "deg" || unit == "°" {
                if v <= 0.0 || v > 360.0 {
                    return Err("Fora do intervalo (0 – 360°]".to_string());
                }
            } else if v <= 0.0 || v > 20000.0 {
                return Err("Fora do intervalo (0 – 20 000 mm]".to_string());
            }
            Ok(v)
        });
        self.stack.remove(&key);
        match r {
            Ok(v) => {
                self.dv.insert(k, v);
                self.order.push(name);
                Ok(v)
            }
            Err(e) => {
                self.derr.entry(k).or_insert(e);
                Err(format!("“{name}” tem erro"))
            }
        }
    }
}

/// `E.evaluate`: parâmetros e cotas, com ciclo, nomes desconhecidos, domínio e intervalo.
pub fn evaluate(inp: &Value) -> Value {
    let empty = Vec::new();
    let emap = Map::new();
    let params = inp.get("params").and_then(Value::as_array).unwrap_or(&empty);
    let dims = inp.get("dims").and_then(Value::as_array).unwrap_or(&empty);
    let mut c = Ctx {
        params,
        dims,
        meas: inp.get("meas").and_then(Value::as_object).unwrap_or(&emap),
        rad: inp.get("ang").and_then(Value::as_str) == Some("rad"),
        gmap: params.iter().enumerate().map(|(i, g)| (s(g, "name").to_lowercase(), i)).collect(),
        dmap: dims.iter().enumerate().map(|(i, d)| (s(d, "name").to_lowercase(), i)).collect(),
        gv: HashMap::new(),
        gerr: HashMap::new(),
        dv: HashMap::new(),
        derr: HashMap::new(),
        stack: HashSet::new(),
        order: Vec::new(),
    };
    for i in 0..params.len() {
        let _ = c.eval_g(i);
    }
    for i in 0..dims.len() {
        let _ = c.eval_d(i);
    }
    let mut po = Map::new();
    for g in params {
        let n = s(g, "name");
        let v = match (c.gv.get(n), c.gerr.get(n)) {
            (Some(v), _) => json!({"v": v}),
            (_, Some(e)) => json!({"err": e}),
            _ => json!({"err": "Sem valor"}),
        };
        po.insert(n.to_string(), v);
    }
    let mut dout = Map::new();
    for (i, d) in dims.iter().enumerate() {
        let k = d.get("key").map(|v| v.as_str().map(str::to_string).unwrap_or(v.to_string())).unwrap_or_default();
        let v = if let Some(e) = c.derr.get(&k) {
            json!({"err": e})
        } else {
            match c.eval_d(i) {
                Ok(v) => json!({"v": v}),
                Err(e) => json!({"err": e}),
            }
        };
        dout.insert(k, v);
    }
    // nomes com erro (ciclos etc.) vão ao fim, na ordem da lista
    let mut order = c.order.clone();
    for n in params.iter().map(|g| s(g, "name")).chain(dims.iter().filter(|d| !d.get("driven").and_then(Value::as_bool).unwrap_or(false)).map(|d| s(d, "name"))) {
        if !order.iter().any(|o| o == n) {
            order.push(n.to_string());
        }
    }
    json!({"params": po, "dims": dout, "order": order})
}
