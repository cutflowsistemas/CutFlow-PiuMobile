# 08 · Pendências e limitações

## Situação em 20/10/2026, depois do lote 10

Todas as telas da tabela original foram vistas no servidor de teste, menos:

| Tela/estado | Motivo |
|---|---|
| Modelos (`data-view="pecas"`) | fora do escopo: o usuário confirmou em 21/10/2026 que não usa |
| Acesso pela rede com PIN | o usuário testa (decisão de 21/10/2026); túnel Cloudflare no ar para isso |

Falhas de teste que já existiam antes desta sessão (fora do escopo visual):

| Teste | Falha |
|---|---|
| `editor_e2e` | "importação no produto grava src no servidor" (sempre) |
| `e2e_jsdom` | "página carrega e conecta ao servidor: gravando…" (depende de tempo) |

axe e contraste: executados em 21/10/2026 (ver `07`), 0 violações depois da correção.

## Histórico (antes do lote 10)

## Telas e estados não auditados visualmente

| Tela/estado | Motivo | O que falta |
|---|---|---|
| Planejamento aberto | o clique no card não abriu durante a captura automática (`planejamento-aberto-1440.png` mostra a lista) | refazer a captura abrindo pelo botão do card |
| Encaixar: calculando e com resultado | calcular grava o estado do projeto (autosave) | servidor `nesting-teste` com produtos de exemplo |
| Exportar liberado | depende de um encaixe | idem |
| Usinagem CNC com caminhos e Simulação 2D/3D | depende de encaixe e G-code | idem |
| Importar e Revisar importação (`#impModal`) | importar é escrita | idem, com os arquivos de exemplo de `tests/` |
| Prévia do relatório (`#modal`) | depende de encaixe | idem |
| Editor: fechar com alteração não salva | exige alterar a peça | idem |
| Modelos (`data-view="pecas"`) | sem entrada no menu | confirmar se ainda é usada |
| Acesso pela rede com PIN | exige ligar a rede | teste manual do usuário |

## Limitações

- As capturas usam os dados reais do usuário, só para leitura. Nenhum dado foi alterado.
- `jsdom` não está instalado, então 3 testes de interface não rodam. Instalar é dependência nova de desenvolvimento e precisa de aprovação.
- A pasta de dados de teste (`NEST_DATA` temporário do `nesting-teste`) está vazia. Para testar escrita é preciso semear com dados de exemplo.

## Pendências depois da implementação (20/10/2026)

| Item | Situação | O que destrava |
|---|---|---|
| EDT-003 · cores escuras próprias no editor | bloqueado | aprovar `jsdom` (para `editor_ui_check`) e a troca das ~100 cores fixas |
| CNC-002 · legenda com caminhos | conferida só oculta sem encaixe | encaixe de teste no `nesting-teste` |
| Telas que dependem de encaixe ou importação (tabela acima) | sem captura `depois/` | idem |
| axe e medição de contraste por ferramenta | não executados | aprovar a dependência |
| `e2e_jsdom`, `editor_e2e`, `editor_ui_check` | não executados em nenhum lote | instalar `jsdom` |
