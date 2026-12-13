#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
    python_cmd=.venv/bin/python
elif command -v python3 >/dev/null; then
    python_cmd=python3
else
    python_cmd=python
fi
if ! "$python_cmd" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "Python 3.11 veya üstünü kurup yeniden açın."
else
    "$python_cmd" -m tools.demo "$@" && exit 0
fi
printf "Pencereyi kapatmak için Enter'a basın. "
read -r reply
exit 1
