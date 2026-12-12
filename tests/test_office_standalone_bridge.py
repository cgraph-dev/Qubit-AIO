import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from voicebridge import office_bridge, office_launcher
from voicebridge.config import Config


def test_private_office_bridge_binds_connection_to_listener_profile(tmp_path, monkeypatch):
    cfg = Config(data={"logging": {"jsonl": False}})
    home = tmp_path / "profiles" / "office-audit"
    home.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    monkeypatch.delenv("QUBIT_OFFICE_BRIDGE_TOKEN", raising=False)
    token = "office-fixture-token-not-a-credential"
    request = {
        "peer": "127.0.0.1",
        "origin": "",
        "token": token,
        "path": "/api/office/v1/status",
        "query": "profile=office-audit",
    }

    def get(**changes):
        return office_bridge.read(cfg, **{**request, **changes})

    assert get()[0] == 503
    monkeypatch.setenv("QUBIT_OFFICE_BRIDGE_TOKEN", token)
    assert get(token="wrong")[0] == 401
    assert get(peer="192.0.2.3")[0] == 403
    assert get(origin="http://localhost:4747")[0] == 403
    assert get(query="profile=other")[0] == 403
    assert get(query="profile=office-audit&profile=other")[0] == 403
    assert get() == (200, {"ok": True, "schema": "qubit-office/1", "profile": "office-audit"})
    assert get(path="/api/office/v1/unknown")[0] == 404


def test_office_launcher_uses_configured_port_and_checks_service_identity():
    class Health(BaseHTTPRequestHandler):
        name = "Qubit Office"

        def do_GET(self):
            assert self.path == "/health"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "name": self.name}).encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Health) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            cfg = Config(data={"office": {"url": url}})
            assert office_launcher.status(cfg) == {"state": "running", "url": url}
            Health.name = "Unrelated service"
            assert office_launcher.status(cfg) == {"state": "stopped", "url": url}
            assert office_launcher.status(Config(data={"office": {"url": "http://example.test/"}})) == {
                "state": "invalid", "url": None,
            }
        finally:
            server.shutdown()
            thread.join()
