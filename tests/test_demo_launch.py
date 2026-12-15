from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import threading

import pytest

from tools.demo import launch, server


def test_env_and_private_save(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("BELDESK_EXISTING", "original")
    monkeypatch.delenv("IGNORE_ME", raising=False)
    env.write_text("# fixture\nGEMINI_API_KEY='fixture # marker' # comment\n"
                   "BELDESK_EXISTING=changed\nIGNORE_ME=value\n", encoding="utf-8")
    launch.load_env(env)
    assert os.environ["GEMINI_API_KEY"] == "fixture # marker"
    assert os.environ["BELDESK_EXISTING"] == "original" and "IGNORE_ME" not in os.environ
    launch.save_key(env, "updated # fixture")
    monkeypatch.delenv("GEMINI_API_KEY")
    launch.load_env(env)
    assert os.environ["GEMINI_API_KEY"] == "updated # fixture"
    assert "IGNORE_ME=value" in env.read_text()
    if os.name != "nt":
        assert env.stat().st_mode & 0o777 == 0o600
    assert "fixture" not in "".join(capsys.readouterr())


def test_noninteractive_fallback(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launch, "ENV_FILE", tmp_path / "absent")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(launch.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(launch.getpass, "getpass", lambda *_: pytest.fail("unexpected prompt"))

    def inspect(srv):
        assert srv.demo.info["provider"] == "scripted"
        assert srv.demo.info["notice"] == "no_key"

    monkeypatch.setattr(server.Server, "serve_forever", inspect)
    assert launch.main(["--port", "0", "--retrieval", "none", "--no-open"]) == 0
    assert "Beldesk ready http://localhost:" in capsys.readouterr().out


@pytest.mark.parametrize("beldesk", [True, False])
def test_occupied_port(beldesk, tmp_path, monkeypatch, capsys):
    class Foreign(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_error(404)

        def log_message(self, *args):
            pass

    monkeypatch.setattr(launch, "ENV_FILE", tmp_path / "absent")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-hidden-marker")
    opened = []
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    demo = server.Demo("scripted", "none", None, 30)
    with (server.Server(0, demo, "private-code") if beldesk else HTTPServer(("127.0.0.1", 0), Foreign)) as srv:
        thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            result = launch.main(["--port", str(srv.server_port), "--retrieval", "none", "--provider", "scripted"])
        finally:
            srv.shutdown()
            thread.join()
    output = "".join(capsys.readouterr())
    assert "fixture-hidden-marker" not in output
    if beldesk:
        assert result == 0 and "zaten çalışıyor" in output
        assert opened == [f"http://localhost:{srv.server_port}/"]
    else:
        assert result and "--port" in output and not opened


def test_lan_requires_code_and_launcher_generates_one(tmp_path, monkeypatch, capsys):
    with pytest.raises(ValueError, match="erişim kodu"):
        server.Server(0, lan=True)
    monkeypatch.setattr(launch, "ENV_FILE", tmp_path / "absent")
    monkeypatch.delenv("BELDESK_DEMO_CODE", raising=False)
    monkeypatch.setattr(launch, "local_ip", lambda: "192.0.2.1")
    urls = []

    def inspect(srv):
        assert srv.code and srv.server_address[0] == "0.0.0.0"
        urls.append(f"http://192.0.2.1:{srv.server_port}/#{srv.code}")

    monkeypatch.setattr(server.Server, "serve_forever", inspect)
    assert launch.main(["--lan", "--port", "0", "--provider", "scripted", "--retrieval", "none", "--no-open"]) == 0
    assert urls[0] in capsys.readouterr().out


@pytest.mark.parametrize("module", ["tools.demo", "tools.demo.server"])
def test_cli_ready_and_missing_dependencies(module):
    import subprocess
    import sys

    args = [sys.executable, "-B", "-m", module, "--provider", "scripted", "--retrieval", "none", "--no-open", "--port", "0"]
    env = {k: v for k, v in os.environ.items() if k not in {"GEMINI_API_KEY", "BELDESK_DEMO_CODE", "PYTHONPATH"}}
    env["PYTHONIOENCODING"] = "utf-8"
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", env=env) as child:
        try:
            assert "Belge araması" in child.stdout.readline()
            assert child.stdout.readline().startswith("Beldesk ready http://localhost:")
        finally:
            child.terminate()
    args.insert(1, "-S")
    result = subprocess.run(args, capture_output=True, encoding="utf-8", env=env, timeout=10)
    assert result.returncode and "python -m pip install -r requirements.txt" in result.stderr
    assert "Traceback" not in result.stderr


def test_hidden_prompt_and_optional_save(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(launch.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(launch.getpass, "getpass", lambda _: "fixture-hidden-marker")
    monkeypatch.setattr("builtins.input", lambda _: "e")
    path = tmp_path / ".env"
    assert launch.choose_provider("gemini", path) == ("gemini", None)
    assert os.environ["GEMINI_API_KEY"] == "fixture-hidden-marker"
    assert "GEMINI_API_KEY=fixture-hidden-marker" in path.read_text()
    assert "fixture-hidden-marker" not in "".join(capsys.readouterr())


def test_presentation_login_gates_demo():
    from urllib.parse import urlencode

    demo = server.Demo("scripted", "none", None, 30)
    with server.Server(0, demo, login=("beldesk", "fixture-password")) as srv:
        thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        conn = launch.http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=2)

        def request(method, path, body=None, headers=None):
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()

        form = {"Content-Type": "application/x-www-form-urlencoded"}
        try:
            status, _, page = request("GET", "/")
            assert status == 200 and b'type="password"' in page and b"fixture-password" not in page
            assert request("GET", "/info")[0] == 403
            assert request("POST", "/session", "{}", {"Content-Type": "application/json"})[0] == 403

            wrong = urlencode({"username": "beldesk", "password": "wrong"})
            status, headers, _ = request("POST", "/login", wrong, form)
            assert status == 401 and "Set-Cookie" not in headers

            correct = urlencode({"username": "beldesk", "password": "fixture-password"})
            status, headers, _ = request("POST", "/login", correct, form)
            assert status == 303 and headers["Location"] == "/"
            assert "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
            cookie = {"Cookie": headers["Set-Cookie"].split(";", 1)[0]}
            assert b'id="message"' in request("GET", "/", headers=cookie)[2]
            assert request("GET", "/info", headers=cookie)[0] == 200
        finally:
            conn.close()
            srv.shutdown()
            thread.join()


@pytest.mark.parametrize("user,password,flags", [
    ("", "x" * 8, []), ("   ", "x" * 8, []), ("x" * 101, "x" * 8, []),
    ("demo", "", []), ("demo", " " * 8, []), ("demo", "x" * 7, []), ("demo", "x" * 101, []),
    ("demo", "x" * 8, ["--lan"]), ("demo", "x" * 8, ["--code", "fixture-code"]),
])
def test_invalid_login(monkeypatch, tmp_path, user, password, flags):
    monkeypatch.setattr(launch, "ENV_FILE", tmp_path / "absent")
    monkeypatch.delenv("BELDESK_DEMO_CODE", raising=False)
    monkeypatch.setenv("BELDESK_DEMO_USERNAME", user)
    monkeypatch.setenv("BELDESK_DEMO_PASSWORD", password)
    monkeypatch.setattr(server, "Server", lambda *a, **kw: pytest.fail("unexpected server"))
    with pytest.raises(SystemExit) as exc:
        launch.main(["--login", "--port", "0", *flags])
    assert exc.value.code == 2


def test_login_form_boundaries(monkeypatch, tmp_path):
    monkeypatch.setattr(launch, "ENV_FILE", tmp_path / "absent")
    monkeypatch.delenv("BELDESK_DEMO_CODE", raising=False)
    monkeypatch.setenv("BELDESK_DEMO_USERNAME", "ü" * 100)
    monkeypatch.setenv("BELDESK_DEMO_PASSWORD", " " + "x" * 98 + " ")

    def inspect(srv):
        assert srv.login == ("ü" * 100, " " + "x" * 98 + " ")

    monkeypatch.setattr(server.Server, "serve_forever", inspect)
    assert launch.main(["--login", "--port", "0", "--provider", "scripted", "--retrieval", "none", "--no-open"]) == 0
