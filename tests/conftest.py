"""Cross-platform pytest setup for Windows systems where default locale is not UTF-8 (e.g. cp1254)."""
import os
from pathlib import Path
import sys

os.environ.setdefault("PYTHONUTF8", "1")

if sys.platform == "win32" and not getattr(sys.flags, "utf8_mode", 0):
    _orig_open = Path.open
    _orig_read_text = Path.read_text
    _orig_write_text = Path.write_text

    def _utf8_open(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        if "b" not in mode:
            if encoding is None:
                encoding = "utf-8"
            if newline is None and ".jsonl" in self.name and any(m in mode for m in ("w", "a", "+")):
                newline = "\n"
        return _orig_open(self, mode=mode, buffering=buffering, encoding=encoding, errors=errors, newline=newline)

    def _utf8_read_text(self, encoding=None, errors=None, **kwargs):
        return _orig_read_text(self, encoding=encoding or "utf-8", errors=errors, **kwargs)

    def _utf8_write_text(self, data, encoding=None, errors=None, newline=None):
        if newline is None and ".jsonl" in self.name:
            newline = "\n"
        return _orig_write_text(self, data, encoding=encoding or "utf-8", errors=errors, newline=newline)

    Path.open = _utf8_open
    Path.read_text = _utf8_read_text
    Path.write_text = _utf8_write_text
