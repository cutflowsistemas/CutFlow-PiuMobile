/* QR code da etiqueta (código do cadastro ou o link que o abre). Só o que a etiqueta precisa: versão 3 (29x29),
   correção M, modo byte (até 42 bytes), conforme a ISO/IEC 18004. window.InventarioQR(texto) devolve a matriz
   29x29 (true = escuro). */
(function(){
  const N = 29, DADOS = 44, CORRECAO = 26;
  const EXP = [], LOG = [];
  for(let i = 0, v = 1; i < 255; i++){EXP[i] = v; LOG[v] = i; v <<= 1; if(v & 256) v ^= 0x11d}
  const mul = (a, b) => a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0;

  // Reed-Solomon em GF(256): resto da divisão dos dados pelo polinômio gerador de grau n
  function correcao(dados, n){
    let ger = [1];
    for(let i = 0; i < n; i++){
      const novo = [...ger, 0];
      ger.forEach((c, j) => {novo[j + 1] ^= mul(c, EXP[i])});
      ger = novo;
    }
    const resto = new Array(n).fill(0);
    for(const d of dados){
      const f = d ^ resto.shift();
      resto.push(0);
      for(let j = 0; j < n; j++) resto[j] ^= mul(ger[j + 1], f);
    }
    return resto;
  }

  const MASCARAS = [(x, y) => (x + y) % 2 === 0, (x, y) => y % 2 === 0, x => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
    (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => x * y % 2 + x * y % 3 === 0,
    (x, y) => (x * y % 2 + x * y % 3) % 2 === 0, (x, y) => ((x + y) % 2 + x * y % 3) % 2 === 0];

  function palavras(texto){
    const bytes = Array.from(unescape(encodeURIComponent(texto)), c => c.charCodeAt(0));
    if(bytes.length > DADOS - 2) throw new Error('Texto grande demais para a etiqueta.');
    let bits = '0100' + bytes.length.toString(2).padStart(8, '0') + bytes.map(b => b.toString(2).padStart(8, '0')).join('') + '0000';
    bits = bits.padEnd(Math.ceil(bits.length / 8) * 8, '0');
    const dados = bits.match(/.{8}/g).map(s => parseInt(s, 2));
    for(let i = 0; dados.length < DADOS; i++) dados.push(i % 2 ? 0x11 : 0xec);
    return [...dados, ...correcao(dados, CORRECAO)];
  }

  // regra de escolha da máscara: quanto menor, mais fácil de a câmera ler
  function penalidade(m){
    let total = 0, escuros = 0;
    const linhas = [...m, ...m.map((_, x) => m.map(l => l[x]))];
    for(const l of linhas){
      const s = l.map(v => v ? '1' : '0').join('');
      for(const corrida of s.match(/0{5,}|1{5,}/g) || []) total += corrida.length - 2;
      for(let i = 0; i + 11 <= N; i++) if(['10111010000', '00001011101'].includes(s.substr(i, 11))) total += 40;
    }
    for(let y = 0; y < N; y++) for(let x = 0; x < N; x++){
      if(m[y][x]) escuros++;
      if(x && y && m[y][x] === m[y - 1][x] && m[y][x] === m[y][x - 1] && m[y][x] === m[y - 1][x - 1]) total += 3;
    }
    return total + 10 * Math.floor(Math.abs(escuros * 20 / (N * N) - 10));
  }

  function gerar(texto){
    const cheio = palavras(String(texto));
    const base = Array.from({length: N}, () => new Array(N).fill(false));
    const fixo = Array.from({length: N}, () => new Array(N).fill(false));
    const por = (x, y, v) => {base[y][x] = !!v; fixo[y][x] = true};
    for(let i = 0; i < N; i++){por(6, i, i % 2 === 0); por(i, 6, i % 2 === 0)}
    for(const [cx, cy] of [[3, 3], [N - 4, 3], [3, N - 4]])
      for(let dy = -4; dy <= 4; dy++) for(let dx = -4; dx <= 4; dx++){
        const x = cx + dx, y = cy + dy, r = Math.max(Math.abs(dx), Math.abs(dy));
        if(x >= 0 && x < N && y >= 0 && y < N) por(x, y, r !== 2 && r !== 4);
      }
    for(let dy = -2; dy <= 2; dy++) for(let dx = -2; dx <= 2; dx++) por(22 + dx, 22 + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);

    function formato(m, mascara){
      const dado = mascara;   // nível M = 00
      let resto = dado;
      for(let i = 0; i < 10; i++) resto = (resto << 1) ^ ((resto >>> 9) * 0x537);
      const bits = ((dado << 10) | resto) ^ 0x5412;
      const bit = i => (bits >>> i) & 1;
      const por2 = (x, y, v) => {m[y][x] = !!v; fixo[y][x] = true};
      for(let i = 0; i <= 5; i++) por2(8, i, bit(i));
      por2(8, 7, bit(6)); por2(8, 8, bit(7)); por2(7, 8, bit(8));
      for(let i = 9; i < 15; i++) por2(14 - i, 8, bit(i));
      for(let i = 0; i < 8; i++) por2(N - 1 - i, 8, bit(i));
      for(let i = 8; i < 15; i++) por2(8, N - 15 + i, bit(i));
      por2(8, N - 8, 1);   // módulo sempre escuro
    }
    formato(base, 0);   // reserva o lugar antes de pôr os dados

    let i = 0;
    for(let direita = N - 1; direita >= 1; direita -= 2){
      if(direita === 6) direita = 5;
      for(let v = 0; v < N; v++) for(let j = 0; j < 2; j++){
        const x = direita - j, y = ((direita + 1) & 2) === 0 ? N - 1 - v : v;
        if(!fixo[y][x] && i < cheio.length * 8){base[y][x] = !!((cheio[i >>> 3] >>> (7 - (i & 7))) & 1); i++}
      }
    }

    let melhor = null, nota = Infinity;
    MASCARAS.forEach((regra, n) => {
      const m = base.map((l, y) => l.map((v, x) => fixo[y][x] ? v : v !== regra(x, y)));
      formato(m, n);
      const p = penalidade(m);
      if(p < nota){melhor = m; nota = p}
    });
    return melhor;
  }
  gerar.correcao = correcao;
  window.InventarioQR = gerar;
})();
