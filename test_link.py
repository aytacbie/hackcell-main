"""The kept-open connection: reuse, a dropped connection, and a payment that is never sent twice."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import link


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    connections, calls, drop = set(), [], False

    def reply(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        Handler.calls.append(self.command)
        Handler.connections.add(self.client_address)
        if Handler.drop:
            Handler.drop = False
            self.close_connection = True
            return
        data = json.dumps({"auth": self.headers.get("Authorization")}).encode()
        self.send_response(302 if self.path == "/moved" else 200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = reply

    def log_message(self, *_):
        pass


class Link(unittest.TestCase):
    def setUp(self):
        Handler.connections, Handler.calls, Handler.drop = set(), [], False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_one_connection_and_each_call_has_its_own_token(self):
        seen = [link.request(self.url + "/account", bearer=t) for t in ("a", "b")] + [link.request(self.url + "/activate", {}, "c")]
        self.assertEqual([b["auth"] for _, b in seen], ["Bearer a", "Bearer b", "Bearer c"])
        self.assertEqual(len(Handler.connections), 1)

    def test_dropped_read_is_repeated(self):
        link.request(self.url + "/account")
        Handler.drop = True
        self.assertEqual(link.request(self.url + "/account")[0], 200)
        self.assertEqual(len(Handler.calls), 3)

    def test_dropped_payment_is_not_repeated(self):
        link.request(self.url + "/account")
        Handler.drop = True
        self.assertEqual(link.request(self.url + "/activate", {"x": 1})[0], 0)
        self.assertEqual(Handler.calls, ["GET", "POST"])

    def test_redirect_is_not_followed_and_dead_server_is_zero(self):
        self.assertEqual(link.request(self.url + "/moved")[0], 302)
        self.assertEqual(link.request("http://127.0.0.1:9/account", timeout=1)[0], 0)


if __name__ == "__main__":
    unittest.main()
