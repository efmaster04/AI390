#!/bin/sh
# Yalnız bu betiğin başlattığı süreçleri kapat.
set -eu
cd "$(dirname "$0")/../.."
command -v cloudflared >/dev/null || { echo "Önce cloudflared kurun."; exit 1; }
python_cmd=${PYTHON:-python}
command -v "$python_cmd" >/dev/null || python_cmd=python3
tmp=$(mktemp -d)
server_pid=
tunnel_pid=
cleanup() {
    [ -z "$tunnel_pid" ] || kill "$tunnel_pid" 2>/dev/null || :
    [ -z "$server_pid" ] || kill "$server_pid" 2>/dev/null || :
    rm -rf "$tmp"
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP
BELDESK_DEMO_CODE=$("$python_cmd" -c 'import secrets; print(secrets.token_urlsafe(18))')
export BELDESK_DEMO_CODE
"$python_cmd" -m tools.demo.server "$@" --port 0 >"$tmp/server" 2>&1 &
server_pid=$!
while kill -0 "$server_pid" 2>/dev/null; do
    local_url=$(sed -n 's/^Beldesk ready //p' "$tmp/server" | head -1)
    [ -z "$local_url" ] || break
    sleep 1
done
[ -n "${local_url:-}" ] || { echo "Sunucu başlatılamadı. Python ortamını ve sağlayıcı ayarını kontrol edin."; exit 1; }
(unset GEMINI_API_KEY BELDESK_DEMO_CODE; exec cloudflared tunnel --no-autoupdate --url "$local_url") >"$tmp/tunnel" 2>&1 &
tunnel_pid=$!
for i in $(seq 1 60); do
    url=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$tmp/tunnel" | grep -v '//api\.' | head -1)
    [ -z "$url" ] || break
    kill -0 "$tunnel_pid" 2>/dev/null || break
    sleep 1
done
[ -n "$url" ] || { echo "Tünel açılamadı."; exit 1; }
echo "Paylaşım bağlantısı: $url/#$BELDESK_DEMO_CODE"
wait "$tunnel_pid"
