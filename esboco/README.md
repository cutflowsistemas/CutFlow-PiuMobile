# esboco — solver de esboço 2D do Editor de Peças

```bash
cd esboco
cargo test                                                   # testes (inclui benchmark de arrasto)
cargo build --release --target wasm32-unknown-unknown
wasm-bindgen --target web --no-typescript --out-dir ../editor target/wasm32-unknown-unknown/release/esboco.wasm
# gera editor/esboco.js e editor/esboco_bg.wasm
```

Sem rede: acrescente `--offline` ao `cargo` (as dependências precisam estar no cache).
`wasm-bindgen` CLI tem de ser **0.2.129**, a mesma versão fixada no `Cargo.toml`.

API (contrato `docs/EDITOR-CONTRATO.md` §4): `evaluate`, `check_expr`, `solve`, `dof`, `autodim`,
`recognize`. Cada uma aceita objeto JS ou string JSON e devolve objeto JS. Decisão e funcionamento:
`docs/EDITOR_SOLVER_DECISION.md`.

Detalhes que o contrato deixa em aberto:
- `solve`/`dof` devolvem também `meas: {dimId: valor}`, a medida atual de cada cota (útil para
  cotas `driven`).
- `dof` não move nada: analisa a geometria recebida.
- `drag.id` pode ser ponto, ou linha/arco/círculo. Nesse caso a entidade é transladada e o alvo
  é o meio da linha ou o centro. Spline (§9.1): todos os pontos transladam e o alvo é a média
  dos seus nós.
- `slotlen` com dois arcos/círculos = distância entre centros + r1 + r2; com dois pontos = distância.
- `evaluate`: cota com `unit: "un"` vale inteiro em [1, 500]; `unit: "deg"` ou `"°"` vale (0, 360];
  `unit: "pos"` vale [-20 000, 20 000] (inclui 0); `unit: "off"` vale o mesmo intervalo, ≠ 0;
  o resto vale (0, 20 000] mm.
