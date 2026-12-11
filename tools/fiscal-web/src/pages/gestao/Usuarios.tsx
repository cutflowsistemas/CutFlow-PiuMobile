import { useState, type FormEvent } from 'react';
import type { AdminUserDTO } from '@nay/shared';
import { useAdminProfiles, useAdminUsers, useTeamActions } from '../../hooks/useAdmin';
import { ApiError, fmtDate } from '../../lib/api';
import { useSession } from '../../lib/session';
import { useToast } from '../../lib/ui';

const ROLE: Record<string, string> = { ADMIN: 'Administrador', OWNER: 'Dono', ANALISTA: 'Analista' };

/** Usuario do Piu Core mostrado no mockup: a parte do e-mail antes do @. */
const usuarioCutFlow = (email: string) => email.split('@')[0] ?? email;

type Editing = AdminUserDTO | null;

/** Usuarios do escritorio: lista e formulario ao lado. Os usuarios vem do login do Piu Core; aqui so mudam papel e perfil. */
export function Usuarios() {
  const { user: me } = useSession();
  const toast = useToast();
  const users = useAdminUsers();
  const profiles = useAdminProfiles();
  const { updateUser } = useTeamActions();
  const canEdit = me?.role !== 'ANALISTA';
  const [editing, setEditing] = useState<Editing>(null);

  const open = (e: Editing) => { updateUser.reset(); setEditing(e); };
  const busy = updateUser.isPending;
  const error = updateUser.error;

  return (
    <div className={editing ? 'two' : undefined} style={editing ? { marginTop: 0 } : undefined}>
      <div>
        <div className="table-wrap">
          <table className="table static">
            <thead><tr><th scope="col">Nome</th><th scope="col">Usuário Piu Core</th><th scope="col">Perfil</th><th scope="col">Situação</th><th scope="col" className="r">Desde</th>{canEdit && <th scope="col" aria-label="Ações" />}</tr></thead>
            <tbody>
              {users.isPending && <tr><td colSpan={6}><div className="skel" style={{ height: 18 }} /></td></tr>}
              {users.isError && <tr><td colSpan={6} className="hint">Não foi possível carregar os usuários.</td></tr>}
              {users.data?.map((u) => (
                <tr key={u.id}>
                  <td><b>{u.name}</b>{u.id === me?.id && <span className="hint"> · você</span>}</td>
                  <td className="mono">{usuarioCutFlow(u.email)}</td>
                  <td>{u.role === 'ANALISTA' ? u.profile ?? 'Sem perfil' : `${ROLE[u.role] ?? u.role} (acesso total)`}</td>
                  <td>
                    {u.active ? <span className="tag ok"><i className="ti ti-check" />Ativo</span> : <span className="tag neutro">Desativado</span>}
                  </td>
                  <td className="r">{fmtDate(u.createdAt)}</td>
                  {canEdit && <td className="r"><button className="btn" onClick={() => open(u)} aria-label={`Editar ${u.name}`}><i className="ti ti-pencil" />Editar</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!canEdit && <p className="hint" style={{ marginTop: 12 }}>Só administradores do escritório alteram usuários.</p>}
      </div>

      {editing && (
        <UserForm
          key={editing.id}
          target={editing}
          self={editing.id === me?.id}
          profiles={profiles.data ?? []}
          busy={busy}
          error={error instanceof ApiError ? error.message : error ? 'Não foi possível salvar. Tente de novo.' : ''}
          onCancel={() => open(null)}
          onSave={async (b) => {
            // a conta do dono nao muda de papel nem de perfil: a API recusa o campo
            await updateUser.mutateAsync({ id: editing.id, ...(editing.role === 'OWNER' ? {} : { role: b.role, profileId: b.role === 'ANALISTA' ? b.profileId : null }) });
            toast('Usuário atualizado', 'ti-user-check');
            open(null);
          }}
        />
      )}
    </div>
  );
}

interface FormValues { role: 'ADMIN' | 'ANALISTA'; profileId: string | null }

function UserForm({ target, self, profiles, busy, error, onSave, onCancel }: {
  target: AdminUserDTO; self: boolean; profiles: { id: string; name: string }[]; busy: boolean; error: string;
  onSave: (v: FormValues) => Promise<void>; onCancel: () => void;
}) {
  const owner = target.role === 'OWNER';
  const [v, setV] = useState<FormValues>(() => ({ role: target.role === 'ADMIN' || target.role === 'OWNER' ? 'ADMIN' : 'ANALISTA', profileId: target.profileId }));
  const set = <K extends keyof FormValues>(k: K, val: FormValues[K]) => setV((x) => ({ ...x, [k]: val }));
  const submit = (e: FormEvent) => { e.preventDefault(); onSave(v).catch(() => { /* o erro vem de `error` */ }); };

  return (
    <form className="panel" onSubmit={submit} aria-labelledby="h-user">
      <h2 id="h-user">{`Editar usuário: ${target.name}`}</h2>
      <div className="field"><label htmlFor="u-nome">Nome</label><div className="input"><input id="u-nome" value={target.name} readOnly disabled /></div></div>
      <div className="field">
        <label htmlFor="u-usuario">Usuário Piu Core</label>
        <div className="input"><input id="u-usuario" value={usuarioCutFlow(target.email)} readOnly disabled /></div>
        <p className="hint" style={{ marginTop: 6 }}>Nome, usuário e senha são alterados no módulo Usuários do Piu Core.</p>
      </div>
      <div className="field">
        <label htmlFor="u-papel">Papel</label>
        <select id="u-papel" className="select" value={v.role} onChange={(e) => set('role', e.target.value as FormValues['role'])} disabled={self || owner}>
          <option value="ANALISTA">Analista (acesso pelo perfil)</option>
          <option value="ADMIN">Administrador (acesso total)</option>
        </select>
        {(self || owner) && <p className="hint" style={{ marginTop: 6 }}>{owner ? 'A conta do dono não muda de papel.' : 'Você não pode mudar o papel da própria conta.'}</p>}
      </div>
      {v.role === 'ANALISTA' && !owner && (
        <div className="field">
          <label htmlFor="u-perfil">Perfil</label>
          <select id="u-perfil" className="select" value={v.profileId ?? ''} onChange={(e) => set('profileId', e.target.value || null)} required>
            <option value="" disabled>Escolha um perfil</option>
            {profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          {!profiles.length && <p className="hint" style={{ marginTop: 6 }}>Crie um perfil na aba Perfis antes de cadastrar analistas.</p>}
        </div>
      )}
      {error && <p className="err-box" role="alert" style={{ marginTop: 14 }}>{error}</p>}
      <p style={{ marginTop: 16, display: 'flex', gap: 8 }}>
        <button className="btn primary" type="submit" disabled={busy || (v.role === 'ANALISTA' && !v.profileId && !owner)}>{busy ? 'Salvando…' : 'Salvar'}</button>
        <button className="btn" type="button" onClick={onCancel} disabled={busy}>Cancelar</button>
      </p>
    </form>
  );
}
