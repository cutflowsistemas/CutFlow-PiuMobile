/**
 * Reescreve os seletores de documento para os elementos que fazem o papel de <html> e <body> dentro do
 * Shadow DOM: `html` vira `fx-html`, `body` vira `fx-body` e `:root` vira `.fx-root`. Um elemento continua
 * elemento e uma pseudo-classe vira classe, então a especificidade não muda e a cascata fica igual.
 */
const seletor = (s: string) =>
  s.replace(/:root(?![\w-])/g, '.fx-root').replace(/(^|[\s,>+~(}])(html|body)(?![\w-])/g, '$1fx-$2');

export function paraSombra(css: string) {
  let saida = '';
  let trecho = '';
  for (let i = 0; i < css.length; i++) {
    const c = css[i]!;
    if (c === '/' && css[i + 1] === '*') {
      const fim = css.indexOf('*/', i + 2);
      i = fim < 0 ? css.length : fim + 1;
    } else if (c === '"' || c === "'") {
      let j = i + 1;
      while (j < css.length && css[j] !== c) j += css[j] === '\\' ? 2 : 1;
      trecho += css.slice(i, j + 1);
      i = j;
    } else if (c === '{') {
      // so o que vem antes de { e seletor; as regras @ (media, supports, keyframes) ficam como estao
      saida += (trecho.trimStart().startsWith('@') ? trecho : seletor(trecho)) + c;
      trecho = '';
    } else if (c === '}' || c === ';') {
      saida += trecho + c;
      trecho = '';
    } else {
      trecho += c;
    }
  }
  return saida + trecho;
}
