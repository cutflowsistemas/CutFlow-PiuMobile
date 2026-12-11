"""Defesas do servidor local: estáticos por allowlist, Host/Origin, Content-Length, cabeçalhos.

NEST_SRC aponta para outra cópia do código (ex.: a versão antiga, para provar que estes
testes falham nela); sem a variável, usa o repositório.
"""
import http.client, json, os, re, socket, sys, tempfile, threading, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-sec-")
import server
from http.server import ThreadingHTTPServer


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, method, path, headers=None, body=None, host=None):
        """Pedido cru: caminho e cabeçalhos vão exatamente como escritos. Devolve (status, headers)."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            c.putheader("Host", host or "127.0.0.1:%d" % self.port)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            r.read()
            return r.status, r.headers
        except (ConnectionError, http.client.HTTPException, socket.timeout) as exc:
            return "erro: %r" % exc, {}
        finally:
            c.close()

    def post(self, path, obj=None, raw=None, **kw):
        body = raw if raw is not None else json.dumps(obj).encode()
        h = {"Content-Type": "application/json", "Content-Length": str(len(body))}
        h.update(kw.pop("headers", {}))
        return self.req("POST", path, h, body, **kw)[0]

    def test_page_is_served(self):
        for p in ("/", "/index.html", "/app.js", "/tema.js", "/geomopt.js", "/geomopt.worker.js"):
            self.assertEqual(self.req("GET", p)[0], 200, p)
        self.assertEqual(self.req("GET", "/app.js/../server.py")[0], 404)
        self.assertEqual(self.req("GET", "/geomopt.js/../server.py")[0], 404)
        self.assertEqual(self.req("GET", "/geomopt.test.js")[0], 404)

    def test_montserrat_do_tema_piu_core_e_servida_com_tipo_de_fonte(self):
        status, cab = self.req("GET", "/piu-montserrat.woff")
        self.assertEqual(status, 200)
        self.assertEqual(cab["Content-Type"], "font/woff")
        self.assertEqual(self.req("HEAD", "/piu-montserrat.woff")[0], 200)
        self.assertEqual(self.req("GET", "/piu-montserrat.woff/../server.py")[0], 404)
        self.assertEqual(self.req("GET", "/piu-montserrat.woff2")[0], 404)

    def _body(self, path):
        """Corpo de um GET (o req() comum descarta e só devolve status/cabeçalhos)."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("GET", path)
            r = c.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            c.close()

    def test_no_inline_script_blocked_by_csp(self):
        # index.html não pode voltar a carregar o tema por <script> inline: a CSP (script-src 'self',
        # sem 'unsafe-inline') bloqueia a execução e o tema salvo não aplica antes do 1º paint.
        st, body = self._body("/")
        self.assertEqual(st, 200)
        for tag in re.findall(r"<script\b[^>]*>(.*?)</script>", body, re.S):
            self.assertEqual(tag.strip(), "", "script inline em index.html seria bloqueado pela CSP")
        st, tema = self._body("/tema.js")
        self.assertEqual(st, 200)
        self.assertIn("cf-tema", tema)

    def test_only_page_is_static(self):
        for p in ("/%64ata/store.json", "/DATA/x", "/server.p%79", "/server.py.", "/.git/HEAD",
                  "/server.py", "/engine.py", "/%73erver.py"):
            for m in ("GET", "HEAD"):
                self.assertEqual(self.req(m, p)[0], 404, "%s %s" % (m, p))

    def test_foreign_host_rejected(self):
        for h in ("evil.example:%d" % self.port, "127.0.0.1:1", "localhost"):
            self.assertEqual(self.req("GET", "/", host=h)[0], 421, h)
            self.assertEqual(self.req("GET", "/api/store", host=h)[0], 421, h)
        self.assertEqual(self.req("GET", "/", host="localhost:%d" % self.port)[0], 200)

    def test_foreign_origin_post_rejected(self):
        body = {"kind": "nota", "detail": "x"}
        for o in ("http://evil.example", "null", "http://127.0.0.1:1"):
            self.assertEqual(self.post("/api/history", body, headers={"Origin": o}), 403, o)
        for o in ("http://127.0.0.1:%d" % self.port, "http://localhost:%d" % self.port):
            self.assertEqual(self.post("/api/history", body, headers={"Origin": o}), 200, o)
        self.assertEqual(self.post("/api/history", body), 200)  # sem Origin (curl, testes): aceito

    def test_bad_content_length(self):
        def send(cl):
            h = {"Content-Type": "application/json"}
            if cl is not None:
                h["Content-Length"] = cl
            return self.req("POST", "/api/history", h)[0]
        for cl in (None, "abc", "-5", "1.5"):
            self.assertEqual(send(cl), 400, cl)
        self.assertEqual(send(str(100 * 1024 * 1024 + 1)), 413)

    def test_security_headers(self):
        for p in ("/", "/api/store"):
            st, h = self.req("GET", p)
            self.assertEqual(st, 200, p)
            self.assertEqual(h.get("X-Content-Type-Options"), "nosniff", p)
            self.assertEqual(h.get("X-Frame-Options"), "DENY", p)
            self.assertTrue(h.get("Referrer-Policy"), p)
            csp = h.get("Content-Security-Policy") or ""
            self.assertIn("default-src", csp, p)
            self.assertIn("script-src 'self'", csp, p)
            self.assertNotIn("script-src 'self' 'unsafe-inline'", csp, p)
            self.assertIn("frame-ancestors 'none'", csp, p)
        self.assertEqual(self.req("GET", "/api/store")[1].get("Cache-Control"), "no-store")   # dado nunca fica guardado
        self.assertEqual(self.req("GET", "/missing.js")[1].get("Cache-Control"), "no-store")

    def test_static_revalidates_with_304(self):
        extra = sorted(server.EDITOR_FILES)[:1] if server.editor_available() else []
        for p in ["/", "/app.js"] + extra:
            st, h = self.req("GET", p)
            self.assertEqual(h.get("Cache-Control"), "private, no-cache", p)   # guarda, mas sempre confere
            lm = h.get("Last-Modified")
            self.assertTrue(lm, p)
            self.assertEqual(self.req("GET", p, {"If-Modified-Since": lm})[0], 304, p)
            self.assertEqual(self.req("GET", p, {"If-Modified-Since": "Thu, 01 Jan 1998 00:00:00 GMT"})[0], 200, p)

    def test_log_file_has_request_line_not_poll(self):
        self.req("GET", "/api/nest/poll/none")
        self.post("/api/presence", {})
        self.req("GET", "/api/store")
        text = (Path(os.environ["NEST_DATA"]) / "logs" / "server.log").read_text(encoding="utf-8")
        self.assertIn("GET /api/store", text)
        self.assertNotIn("/api/nest/poll/", text)
        self.assertNotIn("/api/presence", text)   # batida a cada 5 s por aba

    def test_nest_sincrono_removido(self):
        self.assertEqual(self.post("/api/nest", {"groups": {}}), 404)   # só /api/nest/start (fila de encaixes)

    def test_nest_start_bad_seconds_400(self):
        for s in ("Infinity", "NaN", "-Infinity", "0", "-1", "7201", "\"x\""):
            raw = ('{"seconds": %s, "groups": {}}' % s).encode()
            self.assertEqual(self.post("/api/nest/start", raw=raw), 400, s)


if __name__ == "__main__":
    unittest.main()
