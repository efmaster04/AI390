from contextlib import contextmanager
from http.client import HTTPConnection
import json
import threading
from urllib.parse import urlencode

import pytest

from tools.demo import server

USER = "fixture-presenter"
PASSWORD = " disposable-demo-only "
FORM = "application/x-www-form-urlencoded"
TURN = '{"message":"hello"}'


@contextmanager
def running(**options):
    demo = server.Demo("scripted", "none", None, 30)
    with server.Server(0, demo, **options) as srv:
        thread = threading.Thread(target=srv.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            thread.join()


@pytest.fixture
def srv():
    with running(login=(USER, PASSWORD), clock=lambda: 0) as instance:
        yield instance


def call(srv, path, cookie="", body=None, sid="", **headers):
    conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
    try:
        fields = {"Cookie": cookie, server.SESSION_HEADER: sid, "Content-Type": "application/json", **headers}
        conn.request("GET" if body is None else "POST", path, body, fields)
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


def login(srv, password=PASSWORD, **headers):
    return call(srv, "/login", body=urlencode(dict(username=USER, password=password)),
                **{"Content-Type": FORM, **headers})


def sign_in(srv):
    status, headers, _ = login(srv)
    assert status == 303 and headers["Location"] == "/"
    return headers["Set-Cookie"].split(";", 1)[0]


def conversation(srv, cookie):
    status, headers, _ = call(srv, "/session", cookie, "{}")
    assert status == 201
    return headers[server.SESSION_HEADER]


def assert_blocked(srv, cookie, sid):
    for path, body, extra in [("/state", None, {}), ("/turn", TURN, {}),
                              ("/reset", "{}", {}), ("/turn", TURN, {"X-Demo-Stream": "1"})]:
        assert call(srv, path, cookie, body, sid, **extra)[0] == 403
    assert srv.demo.counted.calls == 0


def test_isolation_logout_and_bad_cookies(srv):
    first, second = sign_in(srv), sign_in(srv)
    assert first != second
    sid = conversation(srv, first)
    assert_blocked(srv, "", sid)
    assert_blocked(srv, second, sid)
    tampered = first[:-1] + ("a" if first[-1] != "a" else "b")
    for cookie in (tampered, 'bad="', srv.login_cookie + "=é", "invalid@name=x"):
        assert call(srv, "/info", cookie)[0] == 403
    assert call(srv, "/state", first, sid=sid)[0] == 200
    status, headers, _ = call(srv, "/logout", first, "")
    assert status == 303 and headers["Location"] == "/" and "Max-Age=0" in headers["Set-Cookie"]
    assert call(srv, "/info", first)[0] == 403
    assert call(srv, "/info", second)[0] == 200
    assert call(srv, "/state", second, sid=sid)[0] in (403, 404)


def test_source_checks(srv):
    cookie = sign_in(srv)
    for host in ("localhost:1", f"foreign.invalid:{srv.server_port}"):
        for path in ("/", "/info", "/assets/maskot.png", "/unknown"):
            assert call(srv, path, cookie, Host=host)[0] == 403
        assert login(srv, Host=host)[0] == 403
    for origin in ("null", "https://foreign.invalid", f"http://localhost:{srv.server_port}"):
        assert login(srv, Origin=origin)[0] == 403
        for path in ("/session", "/turn", "/reset", "/logout"):
            assert call(srv, path, cookie, TURN, Origin=origin)[0] == 403
    host = f"localhost:{srv.server_port}"
    assert call(srv, "/session", cookie, "{}", Host=host, Origin="http://" + host)[0] == 201


def test_limits_and_expiry(srv):
    first = sign_in(srv)
    sid = conversation(srv, first)
    active = sign_in(srv)
    for now in range(1800, 28800, 1800):
        srv.clock = lambda: now
        assert call(srv, "/info", active)[0] == 200
        if now == 3600:
            assert call(srv, "/info", first)[0] == 403
            assert call(srv, "/state", active, sid=sid)[0] in (403, 404)
    srv.clock = lambda: 28800
    assert call(srv, "/info", active)[0] == 403
    sign_in(srv)
    srv.clock = lambda: 32400
    srv.service_actions()
    assert not srv.logins


def test_oldest_evicted(srv, monkeypatch):
    monkeypatch.setattr(server, "MAX_LOGINS", 2)
    a, b, c = sign_in(srv), sign_in(srv), sign_in(srv)
    assert [call(srv, "/info", cookie)[0] for cookie in (a, b, c)] == [403, 200, 200]


def test_failure_window(srv):
    marker = "<private-input>"
    for i in range(5):
        if i == 3:
            sign_in(srv)
        status, _, body = login(srv, marker)
        assert status == 401 and marker.encode() not in body and USER.encode() not in body
    for password in (marker, PASSWORD):
        status, headers, body = login(srv, password)
        assert status == 429 and headers["Retry-After"] == "60"
        assert b'role="alert"' in body and marker.encode() not in body
    srv.clock = lambda: 60
    sign_in(srv)


def test_bad_forms(srv):
    for body in ("username=x", "password=y", "username=x&username=y&password=z",
                 "username=x&password=y&password=z", "username=x&password=" + "z" * 2048):
        assert call(srv, "/login", body=body, **{"Content-Type": FORM})[0] == 400
    assert call(srv, "/login", body="{}")[0] == 415


def test_headers_assets_and_privacy(srv, capfd):
    page = call(srv, "/")
    cookie = sign_in(srv)
    app = call(srv, "/", cookie)
    info = call(srv, "/info", cookie)
    assert json.loads(info[2])["login"] is True
    assert b'action="/logout"' in app[2]
    for status, headers, _ in (page, app, info):
        assert status == 200 and headers["X-Frame-Options"] == "DENY"
        assert headers["Content-Security-Policy"] == "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    for asset in ("../index.html", "../maskot.png", "%2e%2e/maskot.png", "maskot.svg"):
        assert call(srv, "/assets/" + asset)[0] == 404
    conversation(srv, cookie)
    output = "".join(capfd.readouterr()) + info[2].decode()
    for value in (USER, PASSWORD.strip(), cookie.split("=", 1)[1]):
        assert value not in output


def test_lan_code():
    with running(lan=True, code="fixture-code") as srv:
        for code, status in (("wrong", 403), ("fixture-code", 200)):
            assert call(srv, "/info", Host="demo.invalid", **{"X-Demo-Code": code})[0] == status
