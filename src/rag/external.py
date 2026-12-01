"""Strict reader for locally supplied, public municipal documents."""
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .corpus import Document, Passage, ROOT, clean, digest

DEFAULT_EXTERNAL = ROOT / "data/corpus/external"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
FIELDS = set("doc_id title title_en language version updated_at source publisher jurisdiction "
             "license_note retrieved_at access synthetic review_status keywords".split())
MOBILE_OPERATOR = r"5[0-5]\d"
MOBILE_NUMBER = rf"(?:{MOBILE_OPERATOR}|\({MOBILE_OPERATOR}\))"
PERSONAL = {
    "email": r"[\w.+%-]+@[\w.-]+\.[^\W\d_]{2,}",
    # Öneksiz numarada operatör ile sonraki üç hane arasında ayraç gerekir.
    "mobile phone": (
        rf"(?<!\d)(?<!\d[.,-])(?:(?:\+90|0090|90|0)[ .-]?{MOBILE_NUMBER}[ .-]?|"
        rf"\(0{MOBILE_OPERATOR}\)[ .-]?|{MOBILE_NUMBER}[ .-])"
        r"\d{3}[ .-]?\d{2}[ .-]?\d{2}(?!(?:[.,-])?\d)"
    ),
    "11-digit identity number": r"(?<!\d)\d{11}(?!\d)",
}
PERSONAL_PATTERN = re.compile("|".join(f"(?:{pattern})" for pattern in PERSONAL.values()))


@dataclass(frozen=True)
class ExternalDocument(Document):
    publisher: str
    jurisdiction: str
    license_note: str
    retrieved_at: str


def screen_personal(text):
    for label, pattern in PERSONAL.items():
        if re.search(pattern, text):
            raise ValueError(f"personal data pattern: {label}")


def validate_meta(meta):
    if not isinstance(meta, dict) or set(meta) != FIELDS:
        raise ValueError("incorrect external metadata keys")
    for key in FIELDS - {"access", "synthetic", "keywords"}:
        if not isinstance(meta[key], str) or (key != "title_en" and not meta[key].strip()):
            raise ValueError(f"invalid {key}")
    if not re.fullmatch(r"EX-[A-Z0-9]{2,12}-[0-9]{4}", meta["doc_id"]):
        raise ValueError("invalid doc_id")
    if meta["language"] not in ("tr", "en") or meta["review_status"] not in ("draft", "approved"):
        raise ValueError("invalid language or review_status")
    if meta["access"] != ["public"] or meta["synthetic"] is not False:
        raise ValueError("require public access and synthetic=false")
    if not isinstance(meta["keywords"], list) or not all(isinstance(k, str) and k.strip() for k in meta["keywords"]):
        raise ValueError("invalid keywords")
    for key in ("updated_at", "retrieved_at"):
        if date.fromisoformat(meta[key]).isoformat() != meta[key]:
            raise ValueError(f"invalid {key}")
    url = urlsplit(meta["source"])
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or re.search(r"[\s\\]", meta["source"])):
        raise ValueError("source must be an HTTPS URL")
    _ = url.port  # Geçersiz port numaralarını da reddet.
    screen_personal(json.dumps(meta, ensure_ascii=False))


def parse_document(raw, path):
    raw = clean(raw)
    header = re.fullmatch(r"---\n(.*?)\n---\n(.*)", raw, re.S)
    if not header:
        raise ValueError("expected JSON front matter")
    meta, body = json.loads(header[1]), header[2]
    validate_meta(meta)
    if Path(path).stem != meta["doc_id"]:
        raise ValueError("filename must match doc_id")
    screen_personal(body)
    passages, seen = [], set()
    sections = list(re.finditer(r"^##[ \t].*$", body, re.M))
    intro = body[:sections[0].start()].strip() if sections else body.strip()
    if not sections or (intro and not re.fullmatch(r"# [^\n]+", intro)):
        raise ValueError("expected source sections with optional document title")
    for i, section in enumerate(sections):
        heading = re.fullmatch(r"## (\S.*?) \{#(" + SLUG + r")\}", section[0])
        end = sections[i+1].start() if i+1 < len(sections) else len(body)
        text = body[section.end():end].strip()
        if not heading or heading[2] in seen or not text:
            raise ValueError("malformed, duplicate or empty section")
        seen.add(heading[2])
        passages.append(Passage(f"{meta['doc_id']}#{heading[2]}", heading[1], text))
    meta.update(access=tuple(meta["access"]), keywords=tuple(meta["keywords"]))
    return ExternalDocument(**meta, passages=tuple(passages), path=str(path), sha256=digest(raw))


def load_external(path=DEFAULT_EXTERNAL):
    root = Path(path)
    files = [root] if root.is_file() else sorted(root.rglob("*.md"))
    docs, ids = [], set()
    for file in files:
        relative = file.relative_to(root) if file != root else Path(file.name)
        if file != root:
            if any(p.startswith("_") for p in relative.parts[:-1]) or relative == Path("README.md"):
                continue
            if len(relative.parts) != 2 or not re.fullmatch(SLUG, relative.parts[0]):
                raise ValueError(f"{relative}: expected publisher-slug/doc_id.md")
        try:
            doc = parse_document(file.read_text(encoding="utf-8-sig"), relative)
            if doc.doc_id in ids:
                raise ValueError("duplicate doc_id")
        except ValueError as exc:
            raise ValueError(f"{relative}: {exc}") from exc
        ids.add(doc.doc_id)
        docs.append(doc)
    return docs
