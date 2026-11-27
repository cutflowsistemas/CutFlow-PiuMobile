# Tela do módulo Fiscal

Fonte da tela do módulo Fiscal do CutFlow: o React do aplicativo Nay Fiscal, adaptado para rodar dentro da página do
CutFlow. O servidor do módulo é Python e fica em [`local/fiscal`](../../local/fiscal/CONTRATO.md).

## Compilar

```bash
cd tools/fiscal-web
npm install
npm test          # vitest
npm run build     # tsc + vite; grava em ../../local/fiscal
```

O build grava `fiscal.js`, `fiscal-fontes.css` e as fontes `fiscal*.woff2` em `local/fiscal`. Esses arquivos vão no
Git e no pacote `.cfmod`: depois de mudar o fonte, compile e leve os dois juntos. Não edite o resultado à mão.
Arquivo novo na pasta do módulo só é servido depois de reiniciar o servidor do CutFlow.

## Pastas

| Pasta | O que tem |
|---|---|
| `src/host` | A ligação com o CutFlow: botão no menu, Shadow DOM, tema, rotas no `#fiscal` e o CSS que vale na página |
| `src/pages`, `src/components`, `src/hooks`, `src/lib` | As telas; `src/lib/api.ts` fala com `/api/local/fiscal` |
| `src/styles`, `src/tema-cutflow` | Os estilos do original e a identidade do CutFlow |
| `shared` | Tipos e constantes das respostas (os mesmos formatos do `contrato.json` do módulo) |
| `scripts` | O fechamento do build (`saida-cutflow.mjs`) e a geração do CSS dos ícones (`npm run estilos`) |
| `fontes` | As fontes e a licença OFL |

## Regras da página do CutFlow

- Um único `fiscal.js`, sem `eval` nem `new Function` (a política de segurança da página barra).
- Arquivos com nome simples e até 5 MB cada (limite do pacote de módulo).
- Nada de fonte, script ou imagem de outro endereço.
- CSS da tela vive no Shadow DOM; só o que está em `src/host/pagina.css` e `src/host/icones.css` vale na página.
- O CutFlow esconde telas por perfil com `[data-papel]` no `index.html`: o CSS do módulo não pode forçar `display`
  nesse caso.

O fluxo inteiro contra o servidor real é conferido por `tests/fiscal_check.js`, na raiz do projeto.
