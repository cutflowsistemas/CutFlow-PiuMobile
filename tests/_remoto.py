"""Apoio dos testes que precisam de uma sessão de fora da máquina: cria um usuário no NEST_DATA atual e entra com ele."""
import server
import usuarios

SENHA = "senha-de-teste-1"


def usuario(login="tester", modulos=None, chao=False, ativo=True, admin=False):
    """Cria (ou recria) o usuário no cadastro do NEST_DATA atual. modulos None = todos os conhecidos."""
    conhecidos = usuarios.modulos_conhecidos()
    usuarios.excluir(login)
    usuarios.criar({"login": login, "senha": SENHA, "modulos": sorted(conhecidos) if modulos is None else modulos,
                    "chao": chao, "ativo": ativo, "admin": admin}, conhecidos | frozenset(modulos or ()))
    return login


def token(ip, login="tester", modulos=None, chao=False):
    """Token de sessão de um usuário com acesso completo (ou o que for pedido), vindo do IP dado."""
    usuario(login, modulos, chao)
    t, st = server.login_usuario(ip, login, SENHA)
    assert t, st
    return t


def cookie(ip, **kw):
    return "%s=%s" % (server.COOKIE, token(ip, **kw))
