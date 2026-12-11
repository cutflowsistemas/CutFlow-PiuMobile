import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { dataBR, REFORMA, SCREENS } from '@nay/shared';
import { initials } from '../lib/api';
import { useSession } from '../lib/session';
import { useToast } from '../lib/ui';
import { useDashboard } from '../hooks/useDashboard';
import { useMarkNotificationsRead, useNotifications } from '../hooks/useNotifications';
import { CommandPalette } from './CommandPalette';
import { ErrorBoundary } from './ErrorBoundary';
import { Menu } from '../lib/widgets';
import { MarcaCutflow } from '../cutflow/Marca';
import { moduloAtivo, origemDoEvento, rolarAoTopo } from '../host/dom';
import { alternarTema, useTemaClaro } from '../host/tema';

const BELL_ICON: Record<string, string> = { DADOS_APAGADOS: 'ti-trash', CLIENT_DELETED: 'ti-building-store', NOTAS_ALTERADAS: 'ti-file-alert' };

export function Shell() {
  const { user, client, clients, setClientId, can } = useSession();
  const [menuOpen, setMenuOpen] = useState(false);
  const [sideOpen, setSideOpen] = useState(false);
  const [userOpen, setUserOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const claro = useTemaClaro();
  const toast = useToast();
  const loc = useLocation();
  const nav = useNavigate();
  const menuRef = useRef<HTMLDivElement>(null);
  const bellRef = useRef<HTMLDivElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const [bellOpen, setBellOpen] = useState(false);

  const dash = useDashboard(client?.id, { enabled: can('inicio') });
  const notifs = useNotifications();
  const markRead = useMarkNotificationsRead();

  useEffect(() => { setSideOpen(false); if (moduloAtivo()) rolarAoTopo(); }, [loc.pathname]);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      const alvo = origemDoEvento(e);
      if (!menuRef.current?.contains(alvo)) { setMenuOpen(false); setUserOpen(false); }
      if (!bellRef.current?.contains(alvo)) setBellOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (!moduloAtivo()) return; // nas outras telas do Piu Core o atalho nao e do Fiscal
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setCmdOpen(true); }
      if (e.key === 'Escape') setBellOpen(false);
    };
    document.addEventListener('click', close);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('click', close); document.removeEventListener('keydown', key); };
  }, []);

  const screens = useMemo(() => SCREENS.filter((s) => can(s.key)), [can]);
  const errCount = dash.data?.totals.erro ?? 0;
  const unread = (notifs.data ?? []).filter((n) => !n.readAt);

  return (
    <div className="app">
      <a className="skip" href="#conteudo" onClick={(e) => { e.preventDefault(); mainRef.current?.focus(); }}>Pular para o conteúdo</a>
      <nav className={'side' + (sideOpen ? ' open' : '')} aria-label="Menu principal">
        <div className="brand"><div className="brand-mark"><MarcaCutflow /></div><b>Piu <em>Core</em> Fiscal</b></div>
        {screens.filter((s) => s.group === 'main').map((s) => (
          <NavLink key={s.key} to={s.path} end={s.path === '/'} className="nav-btn">
            <i className={'ti ti-' + s.icon} />{s.label}
            {s.key === 'auditoria' && errCount > 0 && <span className="pill">{errCount}</span>}
          </NavLink>
        ))}
        <div className="sep" />
        {screens.filter((s) => s.group === 'support').map((s) => (
          <NavLink key={s.key} to={s.path} className="nav-btn"><i className={'ti ti-' + s.icon} />{s.label}</NavLink>
        ))}
        <div className="side-foot"><b>Fase de teste da Reforma</b>Grupo IBS/CBS obrigatório nas NF-e emitidas desde {dataBR(REFORMA.grupoObrigatorioDesde)}.</div>
      </nav>

      <main className="main" id="conteudo" tabIndex={-1} ref={mainRef}>
        <header className="top" ref={menuRef}>
          <button className="icon-btn burger" aria-label="Abrir menu" onClick={(e) => { e.stopPropagation(); setSideOpen((x) => !x); }}><i className="ti ti-menu-2" /></button>
          <div style={{ position: 'relative' }}>
            <button className="client" aria-haspopup="true" aria-expanded={menuOpen} onClick={() => setMenuOpen((x) => !x)}>
              <span className="av">{client ? initials(client.name) : '—'}</span>
              <span><small>Cliente</small><strong>{client?.name ?? 'Nenhum cliente'}</strong></span>
              <i className="ti ti-selector" style={{ color: 'var(--muted)' }} />
            </button>
            <Menu open={menuOpen} onClose={() => setMenuOpen(false)} label="Clientes">
              {clients.map((c) => (
                <button key={c.id} role="menuitem" onClick={() => { setClientId(c.id); setMenuOpen(false); toast('Trabalhando agora com ' + c.name, 'ti-building-store'); }}>
                  <span>{c.name}</span><span>{c.conformity === null ? 'sem notas' : `${c.conformity}% conforme`}</span>
                </button>
              ))}
            </Menu>
          </div>
          <button className="search" onClick={() => setCmdOpen(true)}><i className="ti ti-search" /><span>Buscar nota, regra ou tela</span><kbd>Ctrl K</kbd></button>
          <button className="icon-btn" aria-label="Alternar tema" onClick={alternarTema}><i className={'ti ' + (claro ? 'ti-moon' : 'ti-sun')} /></button>
          <div className="bell-wrap" ref={bellRef}>
            <button className="icon-btn" id="bellBtn" aria-label={unread.length ? `Avisos, ${unread.length} não lidos` : 'Avisos'} aria-haspopup="true" aria-expanded={bellOpen} onClick={() => setBellOpen((x) => !x)}>
              <i className="ti ti-bell" />{unread.length > 0 && <span className="dot" />}
            </button>
            {bellOpen && (
              <div className="bell-panel" role="dialog" aria-label="Avisos">
                <header>
                  <b>Avisos</b>
                  <button type="button" className="btn" style={{ padding: '6px 12px' }} disabled={!unread.length || markRead.isPending} onClick={() => markRead.mutate(undefined)}>
                    <i className="ti ti-checks" />Marcar todos como lidos
                  </button>
                </header>
                <div className="bell-list">
                  {notifs.isError && <div className="bell-empty">Não foi possível carregar os avisos.</div>}
                  {!notifs.isError && !(notifs.data ?? []).length && <div className="bell-empty">Nenhum aviso por enquanto.</div>}
                  {(notifs.data ?? []).map((n) => (
                    <div key={n.id} className={'bell-item' + (n.readAt ? '' : ' unread')}>
                      <i className={'ti ' + (BELL_ICON[n.type] ?? (n.severity === 'WARN' ? 'ti-alert-triangle' : 'ti-bell'))} aria-hidden="true" />
                      <div><b>{n.title}</b><span>{n.message}</span></div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
          <div style={{ position: 'relative' }}>
            <button className="me" style={{ border: 0, cursor: 'pointer' }} aria-label={user?.name} onClick={() => setUserOpen((x) => !x)}>{user ? initials(user.name) || user.name.slice(0, 2).toUpperCase() : ''}</button>
            <Menu open={userOpen} onClose={() => setUserOpen(false)} label="Sua conta" style={{ left: 'auto', right: 0 }}>
              <button role="menuitem" disabled style={{ cursor: 'default' }}><span>{user?.name}</span><span>{user?.role === 'ANALISTA' ? 'Analista' : 'Administrador'}</span></button>
              <button role="menuitem" onClick={() => nav('/ajuda')}><span>Ajuda</span><span /></button>
            </Menu>
          </div>
        </header>
        <ErrorBoundary key={loc.pathname}><Suspense fallback={<section className="view on"><div className="skel" style={{ height: 320 }} /></section>}><Outlet /></Suspense></ErrorBoundary>
      </main>
      <nav className="tabbar" aria-label="Navegação">
        {screens.filter((x) => ['inicio', 'notas', 'importar', 'auditoria'].includes(x.key)).map((x) => (
          <NavLink key={x.key} to={x.path} end={x.path === '/'} className="tab">
            <i className={'ti ti-' + x.icon} />{x.label}
            {x.key === 'auditoria' && errCount > 0 && <span className="pill">{errCount}</span>}
          </NavLink>
        ))}
        <button type="button" className="tab" onClick={(e) => { e.stopPropagation(); setSideOpen(true); }}><i className="ti ti-menu-2" />Mais</button>
      </nav>
      <CommandPalette open={cmdOpen} onClose={() => setCmdOpen(false)} />
    </div>
  );
}
