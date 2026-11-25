"""Acesso pela rede: de fora da máquina tudo exige o PIN; a própria máquina entra direto."""
import http.client, os, sys, tempfile, threading, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-rede-")
import server
from http.server import ThreadingHTTPServer

LAN = (server.lan_addresses() or [None])[0]


class PinTests(unittest.TestCase):
    def setUp(self):
        server.SESSIONS.clear()
        server.FAILS.clear()

    def test_ip_host(self):
        self.assertTrue(server.ip_host("192.168.0.10:8080", 8080))
        for h in ("192.168.0.10:1", "evil.example:8080", "localhost:8080", "[::1]:8080", "192.168.0.10"):
            self.assertFalse(server.ip_host(h, 8080), h)

    def test_wrong_pins_block_the_ip(self):
        pin = server.net_config()["pin"]
        for _ in range(5):
            self.assertIsNone(server.check_pin("10.0.0.9", "000000x", now=1000))
        self.assertIsNone(server.check_pin("10.0.0.9", pin, now=1100))   # bloqueado
        self.assertTrue(server.check_pin("10.0.0.8", pin, now=1100))     # outro IP segue
        self.assertTrue(server.check_pin("10.0.0.9", pin, now=1301))     # passou o bloqueio

    def test_new_pin_drops_sessions(self):
        tok = server.check_pin("10.0.0.7", server.net_config()["pin"])
        self.assertTrue(server.session_ok("a=1; %s=%s" % (server.COOKIE, tok)))
        server.net_save(new_pin=True)
        self.assertFalse(server.session_ok("%s=%s" % (server.COOKIE, tok)))
        self.assertFalse(server.session_ok("%s=inventado" % server.COOKIE))


@unittest.skipIf(LAN is None, "sem endereço de rede nesta máquina")
class RemoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer((LAN, 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        server.FAILS.clear()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection(LAN, self.port, timeout=10)
        try:
            h = {"Host": "%s:%d" % (LAN, self.port)}
            h.update(headers or {})
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def login(self, pin):
        return self.req("POST", "/api/login", {"Content-Type": "application/x-www-form-urlencoded",
                                               "Origin": "http://%s:%d" % (LAN, self.port)}, ("pin=" + pin).encode())

    def test_needs_pin(self):
        st, _, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b'name="pin"', body)                  # página de entrada, não o programa
        for p in ("/app.js", "/api/store", "/api/rede"):
            self.assertEqual(self.req("GET", p)[0], 401, p)
        self.assertEqual(self.req("POST", "/api/history", {"Content-Type": "application/json"}, b"{}")[0], 401)

    def test_login_opens_session(self):
        st, _, body = self.login("999999x")
        self.assertIn(b"PIN errado", body)
        st, h, _ = self.login(server.net_config()["pin"])
        self.assertEqual(st, 303)
        cookie = h["Set-Cookie"].split(";")[0]
        self.assertIn("HttpOnly", h["Set-Cookie"])
        self.assertIn("SameSite=Strict", h["Set-Cookie"])
        self.assertEqual(self.req("GET", "/api/store", {"Cookie": cookie})[0], 200)
        self.assertEqual(self.req("GET", "/api/rede", {"Cookie": cookie})[0], 403)   # PIN e chave: só no principal
        self.assertEqual(self.req("POST", "/api/rede", {"Cookie": cookie}, b'{"newpin":true}')[0], 403)

    def test_foreign_origin_and_host_still_rejected(self):
        self.assertEqual(self.req("GET", "/", {"Host": "evil.example:%d" % self.port})[0], 421)
        st = self.req("POST", "/api/login", {"Origin": "http://evil.example", "Content-Type": "application/x-www-form-urlencoded"},
                      ("pin=" + server.net_config()["pin"]).encode())[0]
        self.assertEqual(st, 403)

    def test_off_means_closed(self):
        server.NET_ON = False
        self.assertEqual(self.req("GET", "/", {"Host": "127.0.0.1:%d" % self.port})[0], 403)
        self.assertEqual(self.login(server.net_config()["pin"])[0], 421)



class TunnelTests(unittest.TestCase):
    """cloudflared chega de 127.0.0.1 com Cf-Connecting-Ip: é internet, então vale o PIN."""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        server.FAILS.clear()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
            h.update(headers or {})
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def test_tunnel_needs_pin_and_https_origin(self):
        st, _, body = self.req("GET", "/")
        self.assertIn(b'name="pin"', body)
        self.assertEqual(self.req("GET", "/api/store")[0], 401)
        self.assertEqual(self.req("GET", "/api/store", {"Host": "127.0.0.1:%d" % self.port})[0], 401)   # host local não fura
        form = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://abc-def.trycloudflare.com"}
        st, h, _ = self.req("POST", "/api/login", form, ("pin=" + server.net_config()["pin"]).encode())
        self.assertEqual(st, 303)
        self.assertIn("Secure", h["Set-Cookie"])
        cookie = h["Set-Cookie"].split(";")[0]
        self.assertEqual(self.req("GET", "/api/store", {"Cookie": cookie})[0], 200)
        self.assertEqual(self.req("GET", "/api/rede", {"Cookie": cookie})[0], 403)
        bad = dict(form, Origin="https://evil.example")
        self.assertEqual(self.req("POST", "/api/login", bad, b"pin=1")[0], 403)

    def headers_only(self, headers, length):
        """Só o cabeçalho com Content-Length grande: o servidor tem de responder sem esperar o corpo."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest("POST", "/api/history", skip_host=True)
            for k, v in dict(headers, **{"Content-Length": str(length)}).items():
                c.putheader(k, v)
            c.endheaders()
            return c.getresponse().status
        finally:
            c.close()

    def test_corpo_grande_sem_sessao_recusado_sem_ler(self):
        rede = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3", "Content-Type": "application/json"}
        self.assertEqual(self.headers_only(rede, server.MAX_BODY_ANON + 1), 413)
        self.assertEqual(self.headers_only(dict(rede, Cookie="cutflow=invalido"), server.MAX_BODY_ANON + 1), 413)
        corpo = b'{"kind": "import", "detail": {}}' + b" " * server.MAX_BODY_ANON   # no limite exato passa
        self.assertEqual(self.req("POST", "/api/history", {"Content-Type": "application/json"}, corpo[:server.MAX_BODY_ANON])[0], 401)
        form = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://abc-def.trycloudflare.com"}
        h = self.req("POST", "/api/login", form, ("pin=" + server.net_config()["pin"]).encode())[1]
        cookie = h["Set-Cookie"].split(";")[0]
        st = self.req("POST", "/api/history", {"Cookie": cookie, "Content-Type": "application/json",
                                                "Origin": "https://abc-def.trycloudflare.com"}, corpo)[0]
        self.assertEqual(st, 200)   # com sessão: limite normal
        local = {"Host": "127.0.0.1:%d" % self.port, "Content-Type": "application/json"}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:   # a própria máquina não tem sessão e segue com o limite normal
            c.request("POST", "/api/history", body=corpo, headers=local)
            self.assertEqual(c.getresponse().status, 200)
        finally:
            c.close()
        server.NET_ON = False   # rede desligada: de fora, nada grande entra
        self.assertEqual(self.headers_only(dict(rede, Cookie=cookie), server.MAX_BODY_ANON + 1), 413)

    def test_tunnel_closed_when_network_off(self):
        server.NET_ON = False
        self.assertEqual(self.req("GET", "/")[0], 421)
        self.assertEqual(self.req("GET", "/", {"Host": "127.0.0.1:%d" % self.port})[0], 403)

    def test_other_domains_rejected(self):
        self.assertEqual(self.req("GET", "/", {"Host": "evil.example"})[0], 421)
        self.assertEqual(self.req("GET", "/", {"Host": "x.trycloudflare.com.evil.example"})[0], 421)

DOM = "demandas.exemplo.com.br"


class HostedTests(unittest.TestCase):
    """NEST_HOSTS: domínio próprio no túnel, com o acesso pela rede (LAN) desligado e o bind em 127.0.0.1."""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("NEST_HOSTS", None)
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        os.environ["NEST_HOSTS"] = DOM   # fixa a variável: o teste não herda o ambiente de quem roda
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": DOM, "Cf-Connecting-Ip": "200.1.2.3"}
            h.update(headers or {})
            h = {k: v for k, v in h.items() if v is not None}
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def login(self, ip="200.1.2.3"):
        form = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://" + DOM, "Cf-Connecting-Ip": ip}
        return self.req("POST", "/api/login", form, ("pin=" + server.net_config()["pin"]).encode())

    def test_hosts_pub_normaliza(self):
        os.environ["NEST_HOSTS"] = " A.Exemplo.com.br, b.exemplo.com.br;;  x_y! "
        self.assertEqual(server.hosts_pub(), {"a.exemplo.com.br", "b.exemplo.com.br"})
        os.environ.pop("NEST_HOSTS")
        self.assertEqual(server.hosts_pub(), frozenset())

    def test_dominio_exige_pin_mesmo_com_rede_desligada(self):
        st, _, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b'name="pin"', body)   # página de PIN, nunca o app
        self.assertEqual(self.req("GET", "/api/store")[0], 401)
        st, h, _ = self.login()
        self.assertEqual(st, 303)
        self.assertIn("Secure", h["Set-Cookie"])
        cookie = h["Set-Cookie"].split(";")[0]
        self.assertEqual(self.req("GET", "/api/store", {"Cookie": cookie})[0], 200)

    def test_dominio_sem_cabecalho_do_tunel_e_recusado(self):
        # loopback + Host do domínio sem Cf-Connecting-Ip: nunca vira "maquina"
        self.assertEqual(self.req("GET", "/", {"Cf-Connecting-Ip": None})[0], 421)
        self.assertEqual(self.req("GET", "/api/store", {"Cf-Connecting-Ip": None})[0], 421)

    def test_dominio_fora_da_lista_e_recusado(self):
        for host in ("evil.example", DOM + ".evil.example", "x." + DOM):
            self.assertEqual(self.req("GET", "/", {"Host": host})[0], 421, host)
        os.environ.pop("NEST_HOSTS")
        self.assertEqual(self.req("GET", "/")[0], 421)   # sem a variável nada muda

    def test_admin_e_rede_barrados_pelo_dominio(self):
        cookie = self.login()[1]["Set-Cookie"].split(";")[0]
        form = {"Cookie": cookie, "Origin": "https://" + DOM, "Content-Type": "application/json"}
        self.assertEqual(self.req("GET", "/api/rede", {"Cookie": cookie})[0], 403)
        self.assertEqual(self.req("POST", "/api/rede", form, b"{}")[0], 403)
        for path in ("/api/backup", "/api/modulos", "/api/licenca"):
            self.assertEqual(self.req("GET", path, {"Cookie": cookie})[0], 403, path)
        self.assertEqual(self.req("POST", "/api/backup/agora", form, b"{}")[0], 403)

    def test_origin_do_dominio_vale_so_https_e_so_o_proprio(self):
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        pin = ("pin=" + server.net_config()["pin"]).encode()
        self.assertEqual(self.req("POST", "/api/login", dict(form, Origin="https://evil.example"), pin)[0], 403)
        self.assertEqual(self.req("POST", "/api/login", dict(form, Origin="https://"), pin)[0], 403)
        self.assertEqual(self.req("POST", "/api/login", dict(form, Origin="https://" + DOM + ".evil.example"), pin)[0], 403)
        self.assertEqual(self.req("POST", "/api/login", dict(form, Origin="http://" + DOM), pin)[0], 303)   # http:// + Host já era aceito

    def test_bloqueio_de_pin_conta_por_ip_real(self):
        for _ in range(5):
            form = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://" + DOM, "Cf-Connecting-Ip": "9.9.9.9"}
            self.req("POST", "/api/login", form, b"pin=000000x")
        self.assertEqual(self.login("9.9.9.9")[0], 200)   # bloqueado: volta a página de PIN
        self.assertEqual(self.login("8.8.8.8")[0], 303)   # outro visitante segue

    def test_ip_do_cabecalho_so_vale_vindo_do_loopback(self):
        class Fake(server.Handler):
            def __init__(self):   # sem socket: só o que _client_ip lê
                pass
        h = Fake()
        h.headers = {"Cf-Connecting-Ip": "7.7.7.7"}
        h.client_address = ("192.168.0.50", 1234)   # aparelho da LAN forjando o cabeçalho
        self.assertEqual(h._client_ip(), "192.168.0.50")
        h.client_address = ("127.0.0.1", 1234)
        self.assertEqual(h._client_ip(), "7.7.7.7")
        h.client_address = ("nao-e-ip", 1)
        self.assertFalse(h._peer_loopback())


if __name__ == "__main__":
    unittest.main()
