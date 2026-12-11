# Mockup do módulo Fiscal

É o frontend do `GustavoGT-01/nay-fiscal` (commit `843e5c5`) rodando de verdade, com a identidade do CutFlow por cima.
Layout, textos, tamanhos e animações são os originais.

- `cutflow-tema.css`, `tema-*.css`: a camada de identidade (cores dos temas do CutFlow e ajustes por tela).
- `fontes/`: Bricolage Grotesque e Inter (licença OFL).
- `mudancas-sobre-o-original.patch`: o que muda no código de `apps/web` (menu do CutFlow, logo, entrada sem
  tela de login, Gestão > Usuários sem senha, nome do produto). `SENHA_DO_SEED` é a senha de demonstração
  definida em `apps/api/prisma/seed.ts`.
- `capturas/`: imagens das telas.

## Como abrir

Com a cópia temporária montada, as duas versões sobem pelo `.claude/launch.json`:

| Versão | Configuração | Endereço |
|---|---|---|
| Original | `fiscal-mockup` (API e web) | http://localhost:5777 |
| CutFlow | `fiscal-mockup-cutflow` (precisa da API acima) | http://localhost:5779 |

Temas: `?tema=claro`, `violeta`, `esmeralda`, `ambar`, `rubi` ou `lima`.

A cópia fica no diretório temporário e pode sumir numa limpeza do Windows. Para remontar: copiar o nay-fiscal,
duplicar `apps/web` como `apps/web-cutflow`, aplicar o patch (trocando `SENHA_DO_SEED`), apontar o alias `@tema` do
Vite para esta pasta e rodar `npm run db:setup -w @nay/api`.

## Fora do mockup

Tela de login (o módulo usa o login do CutFlow) e o PDF da nota, que ainda sai com a marca original porque é gerado
pelo servidor.
