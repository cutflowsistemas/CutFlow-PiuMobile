import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api, download } from '../src/lib/api';

// api() do Piu Core simulado: anota o pedido e devolve a resposta preparada (ou o erro com status, como o app faz)
type Reply = { data?: unknown; erro?: { status?: number; message: string } };
let fila: Reply[] = [];
let chamadas: { path: string; body: { m: string; q: Record<string, string>; b: unknown } }[] = [];

beforeEach(() => {
  fila = [];
  chamadas = [];
  vi.stubGlobal('api', async (path: string, body: never) => {
    chamadas.push({ path, body });
    const r = fila.shift();
    if (!r) throw new Error('api sem resposta preparada: ' + path);
    if (r.erro) throw Object.assign(new Error(r.erro.message), { status: r.erro.status });
    return { data: r.data };
  });
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe('api()', () => {
  it('leva o caminho ao módulo do servidor com método, consulta e corpo, e devolve o campo data', async () => {
    fila = [{ data: { ok: 1 } }, { data: { id: 'c1' } }];
    expect(await api('/api/notes?clientId=c%201&q=a%26b&page=0')).toEqual({ ok: 1 });
    await api('/api/clients/c1', { method: 'PATCH', body: JSON.stringify({ name: 'Nova' }) });
    expect(chamadas).toEqual([
      { path: '/api/local/fiscal/notes', body: { m: 'GET', q: { clientId: 'c 1', q: 'a&b', page: '0' }, b: null } },
      { path: '/api/local/fiscal/clients/c1', body: { m: 'PATCH', q: {}, b: { name: 'Nova' } } },
    ]);
  });

  it('DELETE com corpo e sem corpo', async () => {
    fila = [{ data: null }, { data: null }];
    await api('/api/data/documents', { method: 'DELETE', body: JSON.stringify({ confirm: 'APAGAR' }) });
    await api('/api/notes/n1', { method: 'DELETE' });
    expect(chamadas.map((c) => c.body)).toEqual([{ m: 'DELETE', q: {}, b: { confirm: 'APAGAR' } }, { m: 'DELETE', q: {}, b: null }]);
  });

  it('envio de arquivos vira JSON com o conteúdo em base64', async () => {
    fila = [{ data: {} }];
    const fd = new FormData();
    fd.append('clientId', 'auto');
    fd.append('file', new File(['<a/>'], 'nota.xml'));
    fd.append('file', new File([new Uint8Array([0, 255, 10])], 'lote.zip'));
    await api('/api/uploads', { method: 'POST', body: fd });
    expect(chamadas[0]).toEqual({
      path: '/api/local/fiscal/uploads',
      body: { m: 'POST', q: {}, b: { clientId: 'auto', files: [{ name: 'nota.xml', b64: 'PGEvPg==' }, { name: 'lote.zip', b64: 'AP8K' }] } },
    });
  });

  it('erro do servidor vira ApiError com a mensagem dele; sem mensagem, usa a padrão em português', async () => {
    fila = [{ erro: { status: 400, message: 'Data inválida.' } }, { erro: { status: 500, message: ' ' } }];
    await expect(api('/api/x')).rejects.toMatchObject({ status: 400, message: 'Data inválida.' });
    const e = (await api('/api/y').catch((x) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.message).toContain('Tente de novo');
  });

  it('falha de rede (sem status) não vira ApiError, para a tela mostrar o texto de conexão', async () => {
    fila = [{ erro: { message: 'O servidor local está desligado.' } }];
    const e = await api('/api/x').catch((x) => x);
    expect(e).not.toBeInstanceOf(ApiError);
    expect(chamadas).toHaveLength(1);
  });

  it('fora do Piu Core (sem api() na página), avisa em vez de quebrar sem explicação', async () => {
    vi.stubGlobal('api', undefined);
    await expect(api('/api/x')).rejects.toThrow(/Piu Core/);
  });
});

describe('download()', () => {
  let baixado: { nome: string; blob: Blob }[] = [];
  beforeEach(() => {
    baixado = [];
    let blob: Blob;
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: (b: Blob) => { blob = b; return 'blob:x'; }, revokeObjectURL: () => {} }));
    // o clique no link de download e simulado: jsdom nao baixa arquivos
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { baixado.push({ nome: this.download, blob }); });
  });
  const arquivo = (extra: object = {}) => ({ data: { file: { name: 'servidor.csv', mime: 'text/csv', b64: 'YTti' }, truncatedAt: null, ...extra } });
  const texto = (b: Blob) => new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.readAsText(b); });

  it('arquivo completo: grava o conteúdo com o nome pedido pela tela e não informa corte', async () => {
    fila = [arquivo()];
    expect(await download('/api/audit/export?clientId=1&format=csv', 'a.csv')).toEqual({ truncatedAt: null });
    expect(chamadas[0]?.body).toEqual({ m: 'GET', q: { clientId: '1', format: 'csv' }, b: null });
    expect(baixado.map((x) => x.nome)).toEqual(['a.csv']);
    expect(baixado[0]!.blob.type).toBe('text/csv');
    expect(await texto(baixado[0]!.blob)).toBe('a;b');
  });

  it('sem nome na tela, vale o nome do servidor', async () => {
    fila = [arquivo()];
    await download('/api/audit/export', '');
    expect(baixado[0]!.nome).toBe('servidor.csv');
  });

  it('arquivo cortado pelo servidor: devolve o limite de linhas', async () => {
    fila = [arquivo({ truncatedAt: 50000 })];
    expect(await download('/api/audit/export?clientId=1', 'a.csv')).toEqual({ truncatedAt: 50000 });
  });

  it('limite inválido não vira aviso', async () => {
    fila = [arquivo({ truncatedAt: 'abc' })];
    expect(await download('/api/audit/export?clientId=1', 'a.csv')).toEqual({ truncatedAt: null });
  });

  it('falha do servidor propaga como ApiError, sem baixar nada', async () => {
    fila = [{ erro: { status: 403, message: 'Sem acesso.' } }];
    await expect(download('/api/audit/export?clientId=1', 'a.csv')).rejects.toMatchObject({ status: 403 });
    expect(baixado).toEqual([]);
  });
});
