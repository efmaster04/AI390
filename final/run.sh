#!/usr/bin/env bash
# BELDESK_SKIP_INSTALL=1 kurulum ve sanal ortam oluşturma adımlarını atlar.
# BELDESK_PYTHON bir Python çalıştırılabilir dosyası seçer. Kurulum atlanırsa doğrudan kullanılır.
set +x
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

check_python() {
    if ! "$1" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        printf 'Error: Python 3.11 or newer is required (could not use %s).\n' "$1" >&2
        exit 1
    fi
}

python=.venv/bin/python
skip_install=${BELDESK_SKIP_INSTALL:-0}
if [[ "$skip_install" == 1 || ! -d .venv ]]; then
    base_python=${BELDESK_PYTHON:-python3.13}
    if [[ -z ${BELDESK_PYTHON:-} ]] && ! command -v "$base_python" >/dev/null 2>&1; then
        base_python=python3
    fi
    if [[ "$skip_install" == 1 ]]; then
        if [[ -z ${BELDESK_PYTHON:-} && -x "$python" ]]; then
            base_python=$python
        fi
        python=$base_python
    else
        check_python "$base_python"
        "$base_python" -m venv .venv
    fi
fi
check_python "$python"
if [[ "$skip_install" != 1 ]]; then
    if ! "$python" -I -c 'from importlib.util import find_spec; import sys; sys.exit(not all(map(find_spec, ("requests", "pytest", "mcp"))))'; then
        "$python" -m pip install -r requirements.txt
    fi
fi

# .env satırlarını veri olarak oku. Kabuk genişletmesi veya komut çalıştırma yapma.
assignment='^[[:space:]]*(export[[:space:]]+)?([a-zA-Z_][a-zA-Z_0-9]*)[[:space:]]*=[[:space:]]*(.*)$'
single_quoted="^'([^']*)'[[:space:]]*(#.*)?$"
double_quoted='^"([^"]*)"[[:space:]]*(#.*)?$'
unquoted='^([^[:space:]#]*)([[:space:]]+#.*|[[:space:]]*)$'
if [[ -f .env ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
        line=${line%$'\r'}
        line=${line#$'\xef\xbb\xbf'}
        [[ $line =~ $assignment ]] || continue
        name=${BASH_REMATCH[2]}
        value=${BASH_REMATCH[3]}
        [[ -z ${!name+x} ]] || continue
        if [[ $value == \#* ]]; then
            export "$name="
        elif [[ $value =~ $single_quoted || $value =~ $double_quoted || $value =~ $unquoted ]]; then
            export "$name=${BASH_REMATCH[1]}"
        fi
    done < .env
fi

provider=gemini
if [[ ! ${GEMINI_API_KEY:-} =~ [^[:space:]] ]]; then
    printf 'Warning: GEMINI_API_KEY is unavailable. Running with the offline scripted provider.\n' >&2
    provider=scripted
fi

retrieval=(--retrieval auto)
if [[ ! -f data/index/beldesk.sqlite ]]; then
    retrieval=(--retrieval bm25)
fi
case_id=${1:-UC2}
if (( $# > 0 )); then
    shift
fi
exec "$python" -m scripts.run_usecase "$case_id" "$@" --provider "$provider" "${retrieval[@]}"
