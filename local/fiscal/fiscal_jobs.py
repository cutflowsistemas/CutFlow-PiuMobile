"""Tarefas em segundo plano do Fiscal: a fila única de importação (um arquivo por vez no processo inteiro, para vários
ZIPs não descompactarem juntos), uma thread por rodada de auditoria e a recuperação do que ficou pela metade.

O estado fica neste módulo, que continua carregado quando o servidor recarrega a api.py.

Uma tarefa só mexe no banco dentro de session(): uma conexão curta, com store.LOCK segurado (a restauração de backup
troca o fiscal.db com ele) e conferindo que o arquivo ainda é o de quando a tarefa foi criada. Assim a tarefa nunca
grava num banco restaurado, e a restauração nunca encontra o arquivo preso por ela.
"""
from __future__ import annotations

import collections
import os
import threading
import time
from contextlib import contextmanager

import store

import fiscal_db

MAX_QUEUED_BYTES = 200 * 1024 * 1024   # arquivos esperando na fila (memória)
INTERRUPTED = "Interrompido: a API reiniciou durante a importação. Envie de novo."
_AVISO_A_CADA = 1.0   # segundos entre duas subidas da revisão durante uma tarefa
_RESPIRO = 0.001      # entre duas conexões: quem espera o store.LOCK passa na frente
_STATUS = {"Upload": "SELECT status FROM Upload WHERE id = ?", "AuditRun": "SELECT status FROM AuditRun WHERE id = ?"}

_ESTADO = threading.Condition()
_fila: collections.deque = collections.deque()   # (tarefa, bytes)
_operario = None                                 # a thread da fila; None quando não há o que fazer
_bytes = 0
_soltas = 0                                      # tarefas com thread própria ainda rodando
_avisado = 0.0


class Stale(BaseException):
    """O banco foi trocado, ou o envio (ou a rodada) já não está em andamento: a tarefa para sem gravar mais nada.
    É BaseException para o "só este arquivo falhou" não engolir."""


# ---------- banco ----------

def generation():
    """Identidade do arquivo do banco agora; None se não há banco."""
    caminho = fiscal_db.db_path()
    try:
        st = os.stat(caminho)
    except OSError:
        return None
    return str(caminho), st.st_dev, st.st_ino


@contextmanager
def session(gen, table: str, row_id: str, status: str):
    """Conexão de uma tarefa, só enquanto o banco é o mesmo e a linha dela continua com esse status; senão, Stale."""
    with store.LOCK:
        if gen is None or generation() != gen:
            raise Stale()
        db = fiscal_db.open_db()
        try:
            linha = db.execute(_STATUS[table], (row_id,)).fetchone()
            if linha is None or linha[0] != status:
                raise Stale()
            yield db
        finally:
            db.close()
    time.sleep(_RESPIRO)


def bump(force: bool = False) -> None:
    """Sobe a revisão depois de uma gravação visível; sem force, no máximo uma vez por segundo."""
    global _avisado
    agora = time.monotonic()
    if force or agora - _avisado >= _AVISO_A_CADA:
        _avisado = agora
        with store.LOCK:   # a restauração de backup troca os arquivos de data/, a revisão entre eles
            fiscal_db.bump_rev()


def recover(db) -> None:
    """O que estava em andamento quando o programa parou não volta sozinho: vira erro. Roda na primeira abertura de
    cada banco (inclusive um restaurado de backup)."""
    with fiscal_db.tx(db):
        envios = db.execute("UPDATE Upload SET status = 'ERRO', message = ?"
                            " WHERE status IN ('PENDENTE', 'PROCESSANDO')", (INTERRUPTED,)).rowcount
        rodadas = db.execute("UPDATE AuditRun SET status = 'ERRO', finishedAt = ? WHERE status = 'RODANDO'",
                             (fiscal_db.now_ms(),)).rowcount
    if envios or rodadas:
        fiscal_db.bump_rev()


# ---------- threads ----------

def _executar(tarefa) -> None:
    try:
        tarefa()
    except BaseException:   # a thread não pode morrer calada nem levar a fila junto
        fiscal_db.LOG.exception("fiscal: tarefa em segundo plano falhou")


def _esvaziar() -> None:
    global _operario, _bytes
    while True:
        with _ESTADO:
            if not _fila:
                _operario = None
                _ESTADO.notify_all()
                return
            tarefa, tamanho = _fila.popleft()
        _executar(tarefa)
        tarefa = None   # solta o arquivo antes de liberar o espaço dele
        with _ESTADO:
            _bytes -= tamanho


def enqueue(job, size: int) -> None:
    """Põe a tarefa na fila única; `size` conta em queued_bytes() até ela terminar."""
    global _operario, _bytes
    with _ESTADO:
        _fila.append((job, size))
        _bytes += size
        if _operario is None:
            _operario = threading.Thread(target=_esvaziar, name="fiscal-fila", daemon=True)
            _operario.start()


def queued_bytes() -> int:
    with _ESTADO:
        return _bytes


def start(tarefa) -> None:
    """Roda a tarefa numa thread própria."""
    global _soltas

    def rodar():
        global _soltas
        try:
            _executar(tarefa)
        finally:
            with _ESTADO:
                _soltas -= 1
                _ESTADO.notify_all()

    with _ESTADO:
        threading.Thread(target=rodar, name="fiscal-tarefa", daemon=True).start()
        _soltas += 1   # ainda com a trava: rodar() só desconta depois


def wait_idle(timeout: float = 30) -> bool:
    """Espera a fila e as tarefas soltas acabarem; False se o prazo passou. Para os testes."""
    with _ESTADO:
        return _ESTADO.wait_for(lambda: _operario is None and not _fila and not _soltas, timeout)
