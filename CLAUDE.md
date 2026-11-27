# CutFlow (NESTING-V2)

**Regra obrigatória de qualidade: [docs/QUALIDADE.md](docs/QUALIDADE.md).** Nenhuma tarefa está concluída sem
os testes pertinentes criados e executados, a cobertura medida, o teste de mutação do código alterado e o
relatório final de 10 itens (seção 14), com números da execução atual.

Comandos (Windows `py -3`, CI `python`):
- `py -3 qa.py all`: lint, checks de JS, unittest do núcleo e de todos os módulos em `local/`, cobertura.
- `py -3 qa.py mutate [arquivo]`: teste de mutação (escopo crítico por padrão).

Módulos independentes (`local/producao`, `local/custos`, `local/indicadores`, `local/fiscal`) estão no Git e entram em tudo.
Módulos fora do Git ficam só na máquina local; os alvos de mutação deles vão em `local/qa_local.json` (também fora do Git).
