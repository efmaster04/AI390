"""Beldesk tarayıcı demosunun yerel başlatıcısı."""
import argparse
import errno
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import sys
import tempfile
from urllib.parse import quote
import warnings
import webbrowser

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
ENV_NAME = re.compile(r"GEMINI_API_KEY|BELDESK_[A-Za-z0-9_]+")
INSTALL = "Bağımlılık eksik. Repo klasöründe çalıştırın: python -m pip install -r requirements.txt"


def load_env(path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, raw = line.partition("=")
        name = name.strip()
        if sep and ENV_NAME.fullmatch(name) and name not in os.environ:
            try:
                values = shlex.split(raw, comments=True)
            except ValueError:
                continue
            if len(values) <= 1:
                os.environ[name] = values[0] if values else ""


def save_key(path, key):
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != "GEMINI_API_KEY"]
    lines.append("GEMINI_API_KEY=" + shlex.quote(key))
    out = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    temporary = Path(out.name)
    try:
        with out:
            if os.name != "nt":
                os.fchmod(out.fileno(), 0o600)
            out.write("\n".join(lines) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def choose_provider(provider, path):
    if provider == "scripted" or os.environ.get("GEMINI_API_KEY", "").strip():
        return provider, None
    key = ""
    if sys.stdin.isatty():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = getpass.getpass("Gemini anahtarını girin veya çevrimdışı demo için Enter'a basın: ").strip()
        except (EOFError, getpass.GetPassWarning):
            pass
    if not key:
        print("Gemini anahtarı bulunamadı. Çevrimdışı senaryo açılıyor.")
        return "scripted", "no_key"
    os.environ["GEMINI_API_KEY"] = key
    try:
        if input("Anahtar bu bilgisayarda .env dosyasına kaydedilsin mi? [e/H] ").strip().lower() in {"e", "evet"}:
            save_key(path, key)
    except (EOFError, OSError):
        print("Anahtar yalnızca bu oturumda kullanılacak.")
    return provider, None


def existing_demo(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/info")
        response = conn.getresponse()
        if response.status == 403 and response.getheader("X-Beldesk-Demo") == "1":
            return True
        if response.status != 200:
            return False
        info = json.loads(response.read(65536))
        return (isinstance(info, dict) and info.get("provider") in ("scripted", "gemini")
                and {"prompt_version", "limits", "mode_used", "examples"} <= info.keys())
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return False
    finally:
        conn.close()


def local_ip():
    # UDP connect yalnızca çıkış arayüzünü seçer, paket göndermez.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(("239.255.255.250", 1900))
        return sock.getsockname()[0]


def fits_login_field(value):
    # HTML maxlength UTF-16 birimlerini sayar. Tek satırlık alanlar satır sonlarını siler.
    return bool(value.strip()) and not re.search(r"[\r\n]", value) and len(value.encode("utf-16-le")) <= 200


def browser_url(address, code):
    return address + "/" + ("#" + quote(code, safe="") if code else "")


def main(argv=None, *, legacy=False):
    try:
        from tools.demo import server
    except ImportError:
        print(INSTALL, file=sys.stderr)
        return 1
    try:
        load_env(ENV_FILE)
    except (OSError, UnicodeError):
        print(".env okunamadı. Dosya iznini ve UTF-8 kodlamasını kontrol edin.", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8394)
    parser.add_argument("--open", action=argparse.BooleanOptionalAction, default=not legacy)
    parser.add_argument("--retrieval", choices=("auto", "bm25", "none"), default="auto")
    parser.add_argument("--db", type=Path, default=server.DEFAULT_DB)
    parser.add_argument("--max-calls", type=int, default=800)
    parser.add_argument("--call-interval", type=float, default=2.0)
    parser.add_argument("--code", default=os.getenv("BELDESK_DEMO_CODE", ""))
    parser.add_argument("--lan", action="store_true")
    parser.add_argument("--login", action="store_true", help="Yerel sunum için kullanıcı adı ve şifre ekranı aç")
    parser.add_argument("--provider", choices=("gemini", "scripted"), default="gemini")
    parser.add_argument("--model", default=server.MODEL)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535 or args.max_calls < 0:
        parser.error("Port 0–65535 arasında, çağrı sınırı sıfır veya daha büyük olmalı.")
    login = None
    if args.login:
        if args.lan or args.code:
            parser.error("--login yerel demo içindir. --lan veya erişim koduyla birlikte kullanılamaz.")
        username = os.getenv("BELDESK_DEMO_USERNAME", "beldesk")
        password = os.getenv("BELDESK_DEMO_PASSWORD", "")
        if not fits_login_field(username):
            parser.error("Kullanıcı adı tek satırda 1–100 karakter olmalı ve yalnızca boşluklardan oluşmamalı.")
        if "BELDESK_DEMO_PASSWORD" not in os.environ and sys.stdin.isatty():
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    password = getpass.getpass("Sunum için bir şifre belirleyin: ")
            except (EOFError, getpass.GetPassWarning):
                pass
        if not fits_login_field(password) or len(password) < 8:
            parser.error("Şifre tek satırda 8–100 karakter olmalı ve yalnızca boşluklardan oluşmamalı.")
        login = (username, password)
    code = args.code or (secrets.token_urlsafe(18) if args.lan else "")
    try:
        httpd = server.Server(args.port, code=code, lan=args.lan, login=login)
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        if (exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10013) and not args.login and existing_demo(args.port):
            address = f"http://localhost:{args.port}"
            print(f"Beldesk zaten çalışıyor. {address}")
            if args.open:
                webbrowser.open(browser_url(address, args.code))
            return 0
        print(f"{args.port} portu açılamadı. Başka bir port için --port 8395 kullanın.", file=sys.stderr)
        return 1
    try:
        with httpd:
            provider, notice = choose_provider(args.provider, ENV_FILE)
            demo = server.Demo(provider, args.retrieval, args.db, args.max_calls, args.model, args.call_interval)
            httpd.demo = demo
            demo.info["notice"] = notice
            if args.lan:
                try:
                    address = f"http://{local_ip()}:{httpd.server_port}"
                except OSError:
                    print("Yerel IP bulunamadı. Wi-Fi veya Ethernet bağlantısını kontrol edin.", file=sys.stderr)
                    return 1
                print("Aynı ağda paylaşın:", browser_url(address, code))
            url = browser_url(httpd.address, code)
            print(f"Beldesk ready {httpd.address}/", flush=True)
            if args.open:
                webbrowser.open(url)
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBeldesk kapatıldı.")
    except ImportError:
        print(INSTALL, file=sys.stderr)
        return 1
    return 0
