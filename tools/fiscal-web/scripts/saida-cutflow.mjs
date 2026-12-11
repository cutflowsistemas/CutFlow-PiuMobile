/**
 * Fecha a compilação do módulo em local/fiscal/: junta fiscal-fontes.css, copia as fontes e confere o que o
 * CutFlow exige (um único fiscal.js, nomes simples, até 5 MB por arquivo, sem eval). Só mexe em arquivos
 * fiscal*.{js,css,woff2}; o resto da pasta (o servidor do módulo) fica como está.
 */
import { copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';

const NOME = /^[A-Za-z0-9_-]{1,60}\.(js|css|woff2)$/;
const MAXIMO = 5 * 1024 * 1024;

/**
 * @param {{ web: string, destino: string }} pastas
 * @returns {import('vite').Plugin}
 */
export function saidaCutflow({ web, destino }) {
  const tabler = () => dirname(createRequire(join(web, 'package.json')).resolve('@tabler/icons-webfont/dist/tabler-icons.min.css'));

  const origem = (nome) => {
    if (nome === 'fiscal-bricolage.woff2') return join(web, 'fontes', 'bricolage-grotesque-latin.woff2');
    if (nome === 'fiscal-inter.woff2') return join(web, 'fontes', 'inter-latin.woff2');
    const icone = /^fiscal-ti-([a-z0-9-]+)\.woff2$/.exec(nome)?.[1];
    if (icone) return join(tabler(), 'fonts', `tabler-icons.${icone}.woff2`);
    throw new Error(`fiscal-fontes.css cita uma fonte sem origem: ${nome}`);
  };

  return {
    name: 'saida-cutflow',
    apply: 'build',
    generateBundle(_, bundle) {
      const saidas = Object.keys(bundle);
      if (saidas.length !== 1 || saidas[0] !== 'fiscal.js') this.error(`A saída deve ser só fiscal.js; veio: ${saidas.join(', ')}`);
      const proibido = /\beval\(|\bnew Function\(|process\.env/.exec(bundle['fiscal.js'].code)?.[0];
      if (proibido) this.error(`fiscal.js contém "${proibido}", que a política de segurança da página barra ou que não existe no navegador.`);
    },
    closeBundle() {
      mkdirSync(destino, { recursive: true });
      const ler = (...p) => readFileSync(join(web, ...p), 'utf8').replace(/\r\n/g, '\n');
      const licencas = `/* Fontes Bricolage Grotesque e Inter sob a SIL Open Font License 1.1:\n\n${ler('fontes', 'LICENSE-OFL.txt').replace(/\*\//g, '* /')}\n*/\n/* Icones Tabler (licenca MIT), Copyright (c) 2020-2026 Pawel Kuna:\n\n${readFileSync(join(tabler(), '..', 'LICENSE'), 'utf8').replace(/\*\//g, '* /')}\n*/\n`;
      const css = `/* GERADO por tools/fiscal-web (npm run build). Nao edite aqui. */\n${ler('src', 'host', 'pagina.css')}\n${ler('src', 'host', 'icones.css')}\n${licencas}`;
      writeFileSync(join(destino, 'fiscal-fontes.css'), css);

      const fontes = [...new Set([...css.matchAll(/url\(\/local\/fiscal\/([^)]+)\)/g)].map((m) => m[1]))];
      for (const nome of fontes) copyFileSync(origem(nome), join(destino, nome));
      for (const velho of readdirSync(destino)) {
        if (/^fiscal.*\.woff2$/.test(velho) && !fontes.includes(velho)) rmSync(join(destino, velho));
      }
      for (const nome of ['fiscal.js', 'fiscal-fontes.css', ...fontes]) {
        if (!NOME.test(nome)) throw new Error(`Nome de arquivo que o CutFlow não serve: ${nome}`);
        const tamanho = statSync(join(destino, nome)).size;
        if (tamanho > MAXIMO) throw new Error(`${nome} passou de 5 MB (${tamanho} bytes).`);
      }
    },
  };
}
