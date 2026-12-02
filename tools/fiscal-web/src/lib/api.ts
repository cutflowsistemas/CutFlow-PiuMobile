/**
 * Fala com o módulo do servidor pelo api() do Piu Core, que já leva o login do Piu Core e os cabeçalhos
 * exigidos. Não há token nem senha própria do Fiscal.
 *
 * As telas continuam escrevendo chamadas no formato do app original ('/api/notes?clientId=1', método e
 * corpo); aqui elas viram POST /api/local/fiscal/notes com {m, q, b}. A resposta é {data}; erro é o
 * status HTTP com a mensagem em texto.
 */
import { cutflow } from '../host/cutflow';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

const PADRAO = 'Não foi possível concluir. Tente de novo.';

const emBase64 = (arquivo: Blob) => new Promise<string>((resolve, reject) => {
  const leitor = new FileReader();
  leitor.onload = () => resolve(String(leitor.result).replace(/^data:[^,]*,/, ''));
  leitor.onerror = () => reject(new Error('Não foi possível ler o arquivo.'));
  leitor.readAsDataURL(arquivo);
});

/** Envio de arquivos: o formulário vira JSON com o conteúdo em base64. */
async function envio(form: FormData) {
  const arquivos = form.getAll('file') as File[];
  return {
    clientId: String(form.get('clientId') ?? ''),
    files: await Promise.all(arquivos.map(async (f) => ({ name: f.name, b64: await emBase64(f) }))),
  };
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = new URL(path, 'http://cutflow');
  const m = (init.method ?? 'GET').toUpperCase();
  const q = Object.fromEntries(url.searchParams);
  const b = init.body instanceof FormData ? await envio(init.body) : typeof init.body === 'string' ? JSON.parse(init.body) : null;
  const chamar = cutflow().api;
  if (!chamar) throw new Error('O Piu Core não está disponível nesta página.');
  try {
    const r = (await chamar('/api/local/fiscal/' + url.pathname.replace(/^\/api\//, ''), { m, q, b })) as { data?: unknown };
    return r.data as T;
  } catch (e) {
    const status = (e as { status?: unknown }).status;
    // sem status é falha de rede: segue como veio, e a tela mostra o texto de conexão
    if (typeof status !== 'number') throw e;
    throw new ApiError(status, (e as Error).message.trim() || PADRAO);
  }
}

interface Arquivo { file: { name: string; mime: string; b64: string }; truncatedAt?: number | null }

/**
 * Baixa um arquivo. Devolve `truncatedAt` quando o servidor avisa que cortou o arquivo (o limite de linhas),
 * para a tela dizer que o relatorio esta incompleto.
 */
export async function download(path: string, filename: string): Promise<{ truncatedAt: number | null }> {
  const r = await api<Arquivo>(path);
  const bytes = Uint8Array.from(atob(r.file.b64), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: r.file.mime }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || r.file.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  const cut = Number(r.truncatedAt);
  return { truncatedAt: cut > 0 ? cut : null };
}

export const brl = (v: number) => v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
export const brl0 = (v: number) => 'R$ ' + Math.round(v).toLocaleString('pt-BR');
export const fmtDate = (s: string) => new Date(s).toLocaleDateString('pt-BR');
export const fmtCnpj = (c: string) =>
  c.length === 14 ? c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, '$1.$2.$3/$4-$5') : c;
export const initials = (s: string) => s.split(' ').filter((w) => w.length > 2).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
