import { createContext, useContext, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { ClientDTO, UserDTO } from '@nay/shared';
import { api, ApiError } from './api';

/** Quem entrou é o usuário do Piu Core; o login e a saída são do Piu Core. */
interface Session {
  user: UserDTO | null;
  loading: boolean;
  /** por que a pessoa não foi carregada (sem acesso ao módulo, servidor fora) */
  error: unknown;
  retry: () => void;
  clients: ClientDTO[];
  client: ClientDTO | null;
  setClientId: (id: string) => void;
  can: (perm: string) => boolean;
}

const Ctx = createContext<Session>(null!);
export const useSession = () => useContext(Ctx);

const CLIENT_KEY = 'cf-fiscal-client';

// falha de rede ou do servidor tenta de novo; recusa (4xx, como quem nao tem acesso) nao muda sozinha
const tentar = (n: number, e: unknown) => !(e instanceof ApiError && e.status < 500) && n < 5;

export function SessionProvider({ children }: { children: ReactNode }) {
  const [clientId, setClientIdState] = useState<string | null>(() => {
    try { return localStorage.getItem(CLIENT_KEY); } catch { return null; }
  });

  const me = useQuery({ queryKey: ['me'], queryFn: () => api<UserDTO>('/api/me'), retry: tentar, retryDelay: 800 });
  const clients = useQuery({ queryKey: ['clients'], queryFn: () => api<ClientDTO[]>('/api/clients'), enabled: !!me.data, retry: tentar, retryDelay: 800 });

  const list = clients.data ?? [];
  const client = list.find((c) => c.id === clientId) ?? list[0] ?? null;
  const setClientId = (id: string) => {
    setClientIdState(id);
    try { localStorage.setItem(CLIENT_KEY, id); } catch { /* ignora */ }
  };

  const user = me.data ?? null;
  return (
    <Ctx.Provider
      value={{
        user,
        loading: me.isPending || (!!me.data && clients.isLoading),
        error: me.error,
        retry: () => void me.refetch(),
        clients: list,
        client,
        setClientId,
        can: (p) => !!user?.permissions.includes(p),
      }}
    >
      {children}
    </Ctx.Provider>
  );
}
