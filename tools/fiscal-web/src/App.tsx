import { StrictMode, type ReactNode } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { QueryClientProvider, type QueryClient } from '@tanstack/react-query';
import { SessionProvider, useSession } from './lib/session';
import { EmptyState, QueryError, ToastProvider } from './lib/ui';
import { NoteDrawerProvider } from './components/note-drawer';
import { Shell } from './components/Shell';
import { RotaFiscal, type Rota } from './host/rota';
import { Inicio } from './pages/Inicio';
import { Notas } from './pages/Notas';
import { Auditoria } from './pages/Auditoria';
import { Importar } from './pages/Importar';
import { Simulador } from './pages/Simulador';
import { IA } from './pages/IA';
import { Creditos } from './pages/Creditos';
import { Ajuda } from './pages/Ajuda';
import { Clientes } from './pages/Clientes';
import { Nfse } from './pages/Nfse';
import { Gestao } from './pages/Gestao';

function Guard({ perm, children }: { perm: string; children: ReactNode }) {
  const { can } = useSession();
  if (!can(perm)) return <section className="view on"><EmptyState icon="ti-lock" title="Sem acesso a esta área" text="Seu perfil não inclui esta tela. Fale com o administrador do escritório." /></section>;
  return children;
}

function Telas() {
  const { user, loading, error, retry } = useSession();
  if (loading) return <div className="center-load">Carregando…</div>;
  if (!user) return <QueryError error={error} onRetry={retry} what="o módulo Fiscal" />;
  return (
    <NoteDrawerProvider>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Guard perm="inicio"><Inicio /></Guard>} />
          <Route path="importar" element={<Guard perm="importar"><Importar /></Guard>} />
          <Route path="clientes" element={<Guard perm="clientes"><Clientes /></Guard>} />
          <Route path="notas" element={<Guard perm="notas"><Notas /></Guard>} />
          <Route path="auditoria" element={<Guard perm="auditoria"><Auditoria /></Guard>} />
          <Route path="simulador" element={<Guard perm="simulador"><Simulador /></Guard>} />
          <Route path="ia" element={<Guard perm="ia"><IA /></Guard>} />
          <Route path="nfse" element={<Guard perm="nfse"><Nfse /></Guard>} />
          <Route path="creditos" element={<Guard perm="creditos"><Creditos /></Guard>} />
          <Route path="ajuda" element={<Guard perm="ajuda"><Ajuda /></Guard>} />
          <Route path="gestao" element={<Guard perm="gestao"><Gestao /></Guard>} />
          <Route path="*" element={<section className="view on"><EmptyState icon="ti-map-off" title="Página não encontrada" text="O endereço não existe ou foi movido. Volte ao início e escolha a tela pelo menu." action={<Link className="btn primary" to="/">Voltar ao início</Link>} /></section>} />
        </Route>
      </Routes>
    </NoteDrawerProvider>
  );
}

export function App({ consultas, rota }: { consultas: QueryClient; rota: Rota }) {
  return (
    <StrictMode>
      <QueryClientProvider client={consultas}>
        <RotaFiscal rota={rota}>
          <ToastProvider>
            <SessionProvider>
              <Telas />
            </SessionProvider>
          </ToastProvider>
        </RotaFiscal>
      </QueryClientProvider>
    </StrictMode>
  );
}
