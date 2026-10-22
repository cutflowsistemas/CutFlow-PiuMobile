# 04 · Riscos e critérios de aceitação

## Matriz de riscos

| Risco | Onde aparece | Probabilidade | Impacto | Como evitar |
|---|---|---|---|---|
| Mudar o estilo de um controle e mudar o evento que ele dispara | PRO-001 (switch), CNC-001 | Baixa | Alto: edição ou G-code deixam de responder | Manter o mesmo elemento (`<input type="checkbox">`, mesmo `id`), só CSS e atributos ARIA; conferir `PR.edit` e `#cGroup.value` antes/depois |
| Trap de foco prender o usuário | GLB-004 | Baixa | Alto: modal sem saída pelo teclado | Escape e botões de fechar continuam funcionando; teste com teclado em cada modal |
| `inert` deixar a página travada se o modal fechar por outro caminho | GLB-004 | Média | Alto | Tirar `inert` nos dois pontos de fechamento: `hideModal` (`app.js:523`, usado por `#modal`, `#ask`, `#impModal`) e `close()` da simulação (`sim.js:325`, `#simModal`) |
| Hábito com o botão Encaixar do topo | GLB-001 | Média | Médio | Mesmo lugar, mesmo texto, mesma ação; só muda o peso visual fora de Encaixar/Exportar |
| Reordenar áreas no celular esconder uma ação | GLB-008, PRE-001 | Média | Médio | Lista de ações por tela antes e depois; nenhuma ação some |
| Painel recolhido por padrão nas listas | GLB-003 | Média | Baixo | Preferir conteúdo útil no painel; recolher só se não houver o que mostrar |
| Trocar cores fixas do editor por tokens | EDT-003 | Média | Médio: cores de estado do esboço (azul/preto/vermelho) têm significado | Mapear cada cor de estado para um token e conferir os 3 estados no navegador |
| Regressão sem teste automático de interface | todos | Alta | Médio | `e2e_jsdom`, `editor_e2e` e `editor_ui_check` dependem de `jsdom`, ausente; instalar só com aprovação, ou cobrir com capturas Playwright antes/depois |
| Escrita em dados reais durante testes | Encaixar, Importar, Presets | Média | Alto | Testes de escrita só no servidor `nesting-teste` (`NEST_DATA` temporário), com dados de exemplo dos testes |

## Critérios gerais de aceitação (todo lote)

1. Nenhuma ação removida: lista de botões por tela igual antes e depois (mesmos textos ou `aria-label`).
2. Nenhuma rota de API, payload ou validação alterada (`git diff` sem mudança em `server.py`, `store.py`, `engine.py`, `nest.py`).
3. `py -m unittest discover -s tests -p "test_*.py"` com 133 testes OK; `sketch_check`, `qr_check`, `sim_check` OK.
4. Sem erro novo de console nas telas do lote (linha de base: nenhum erro).
5. Capturas `depois/` nas mesmas larguras do `antes/`, comparadas uma a uma.
6. Foco visível em todo controle novo ou alterado; nada abaixo de 40 px de área clicável no celular.
7. `prefers-reduced-motion: reduce` desliga as animações novas.

Os critérios específicos de cada item estão na coluna "Aceitação" do `03-plano-de-melhorias.md`.
