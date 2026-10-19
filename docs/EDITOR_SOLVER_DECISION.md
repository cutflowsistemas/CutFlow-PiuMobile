# Decisão do solver do Editor de Peças (Fase 0)

Data: 18/10/2026. Avaliado por leitura do código-fonte (clone raso do `main`), sem compilar código
de terceiros nesta máquina (a política de permissões da sessão bloqueou o `cargo check` de código
externo; isso já é um custo de adoção).

## Matriz

| Critério | CADCraft (`storytold/cadcraft`) | SolidCraft (`tangency-labs/solidcraft`) | Solver próprio (`esboco/`) |
|---|---|---|---|
| Commit avaliado | `0cc66ad3066e71f2c3d4cacb7de905e79ba1c95b` (18/10/2026) | `66108a6b995b786294a4b861086f214f8886451a` (18/10/2026) | — |
| Licença | MIT OR Apache-2.0 (LICENSE-MIT, LICENSE-APACHE) | MIT OR Apache-2.0 (LICENSE-MIT, LICENSE-APACHE) | do projeto |
| Crate do solver | `cadcraft-constraints` (~3,8 mil linhas): Gauss-Newton amortecido próprio, GL por posto + espaço nulo por objeto (`dof.rs`), expressões (`expr.rs`) | `solidcraft-sketch`: `solver.rs` (2,4 mil linhas) LM denso por componente, diferenças centrais, posto → GL, `redundancy.rs` | ~2,3 mil linhas (solver, avaliador, reconhecimento, autodim) |
| Dependências do solver | `cadcraft-geom`, `cadcraft-doc` (que puxa `cadcraft-color`, `serde_json`), `serde`, `thiserror` | `solidcraft-geom`, `serde`, `thiserror`, `ttf-parser` (texto em esboço) | `wasm-bindgen =0.2.129`, `serde_json` |
| Modelo de dados | Preso ao `Drawing`/`Constraint`/`Handle` do `cadcraft-doc` | Preso ao `Sketch`/`ConstraintKind`/`CurveKind` do próprio crate | O JSON do contrato §3, direto |
| Estabilidade da API | Crates internos de workspace (`version.workspace`, 0.9.0), commits diários | Crates internos de workspace (0.16.2, ~1,5 mil commits), commits diários | Nossa |
| WASM | O app tem build web (`trunk`); o crate isolado não foi compilado aqui | Idem (`trunk build`); não compilado aqui | Compilado e testado: `wasm32-unknown-unknown` offline (crates já no cache) |
| Saídas do contrato §4 (conflito mínimo por id, redundante por id, `free`, arrasto, `autodim`, `recognize`) | Parcial: GL e conflitos no modelo deles; o resto teria de ser escrito em cima | Parcial: GL/redundância no modelo deles; mínimo de conflito, `recognize` e o avaliador do mockup ainda faltariam | Tudo, nos formatos do contrato |
| Avaliador com a semântica do mockup (`;`, vírgula decimal, mensagens em português) | Não (gramática própria) | Não | Sim |

## Decisão

**Solver próprio**, sem código de terceiros além de `wasm-bindgen` (fixado em 0.2.129, igual ao CLI)
e `serde_json`.

Motivos:
1. Os dois solvers são bons e com licença compatível, mas cada um está acoplado ao modelo de documento do
   próprio app. O adaptador teria de traduzir o nosso JSON para o modelo deles e de volta a cada quadro,
   e ainda faltariam o conjunto mínimo de conflito, o `recognize`, o `autodim` e o avaliador do mockup.
2. Os dois são crates internos de workspace em 0.x, com commits diários: fixar um commit funciona, mas
   cada atualização vira trabalho de adaptador.
3. Não deu para provar o build WASM isolado sem compilar código externo; o nosso compila e passa nos testes.

Ideias aproveitadas (só ideias, nenhum código copiado): resíduos em mm, diferenças centrais locais,
LM a partir da posição atual, GL = variáveis − posto do Jacobiano.

## Como o solver próprio funciona (resumo)

- Variáveis: x, y de cada ponto e raio de cada círculo (o raio do arco vem de |a − c|, com a
  equação implícita |a − c| = |b − c|).
- Restrições e cotas viram resíduos em mm. As que têm sinal (hdist/vdist, ângulo, lado da tangência,
  distância ponto–reta) guardam o sinal da geometria inicial, então não há salto de configuração.
- LM com amortecimento λI (passo de norma mínima: o que é livre não se mexe) sobre JᵀJ esparsa em
  perfil (ordem RCM), resolvida por Cholesky de perfil.
- GL: Cholesky de JᵀJ com pivôs nulos pulados. Cada pivô pulado dá um vetor do espaço nulo, e uma
  entidade está livre se algum desses vetores mexe nela.
- Redundância: Cholesky de JJᵀ na ordem das linhas. Uma linha dependente das anteriores é redundante.
  Isso só roda quando há mais linhas que posto.
- Conflito: o resíduo não zera. O conjunto mínimo sai de um filtro por remoção, restrito ao componente
  conexo com resíduo, uma restrição por vez.
- Arrasto: fase 1 com resíduos de alvo de peso 0,01; fase 2 zera as restrições partindo dali.
