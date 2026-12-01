"""Convert local text or Markdown files into validated external documents."""
import argparse
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import unicodedata

from src.rag.corpus import clean
from src.rag.external import DEFAULT_EXTERNAL, SLUG, parse_document, screen_personal, validate_meta

ARTICLE_LABEL = r"(?i:(?:(?:GE[CÇ][İI][CÇ][İI]|EK)\s+)?MADDE)"
ARTICLE_NUMBER = r"\d+(?i:/?[A-Z])?"
ARTICLE = rf"{ARTICLE_LABEL}(?:\s*:\s*|\s+)(?:{ARTICLE_NUMBER}(?![\w/])|\({ARTICLE_NUMBER}\))"
ORDINAL = (r"(?-i:(?:ON\s*)?(?:B[İI]R[İI]NC[İI]|[İI]K[İI]NC[İI]|ÜÇÜNCÜ|"
           r"DÖRDÜNCÜ|BEŞ[İI]NC[İI]|ALTINCI|YED[İI]NC[İI]|SEK[İI]Z[İI]NC[İI]|"
           r"DOKUZUNCU)|ONUNCU)")
PART = rf"{ORDINAL}\s+(?i:BÖLÜM|KISIM)\b"
HEADING = re.compile(
    rf"^(?:#{{1,6}}\s+(.+)|({ARTICLE})\s*[-–—‒.:)]?\s*(.*)|"
    rf"({PART}.*)|((?:\d+\.)+\d*\s+.+|\d+\)\s+.+|\d+(?:\.\d+)+\s+.+))$")


SUBTITLE = r"[A-ZÇĞİÖŞÜ][^\W\d_]*(?:[ ,’'-]+[^\W\d_]+)*(?:\[\d+\])*"
TITLED_BODY = re.compile(rf"^{SUBTITLE}\.\s+")
MIN_SECTION_WORDS = 15
MERGE_FROM_WORDS = 300  # short notes and test fixtures keep their sections


def slug(text):
    text = text.casefold().replace("ı", "i")
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


def article_heading(label):
    label = " ".join(re.sub(r"[:()]", " ", label).split())
    return re.sub(r"^GE[CÇ]İ[CÇ]İ\b", "GEÇİCİ", label, flags=re.I)


def split_sections(raw):
    sections, lines, heading = [], [], "Introduction"
    found = False
    for line in clean(raw).splitlines():
        match = HEADING.fullmatch(line.strip())
        if match:
            found = True
            sections.append((heading, "\n".join(lines).strip()))
            heading = next(s for s in (match[1], match[2], match[4], match[5]) if s)
            if match[2]:
                heading = article_heading(heading)
            lines = [match[3]] if match[3] else []
        else:
            lines.append(line)
    sections.append((heading, "\n".join(lines).strip()))
    if not found:
        words = raw.split()
        sections = [(f"Section {i//400+1}", " ".join(words[i:i+400])) for i in range(0, len(words), 400)]
    # A part or chapter heading fragment under 15 words is not a passage. Carry it into the
    # following section instead of emitting a tiny passage.
    merged, carry = [], ""
    if len(raw.split()) >= MERGE_FROM_WORDS:
        for index, (heading, body) in enumerate(sections):
            # A numbered article keeps its own heading however short it is; merging it into the
            # next article would file its text under the wrong article number.
            is_article = bool(re.match(ARTICLE, heading))
            if not is_article and len((carry + " " + body).split()) < MIN_SECTION_WORDS:
                # Keep chapter context before an article whose text starts with a caption.
                # Folding it into that article would displace the caption from its start.
                if body and index + 1 < len(sections):
                    next_heading, next_body = sections[index + 1]
                    if re.fullmatch(ARTICLE, next_heading) and TITLED_BODY.match(next_body):
                        merged.append((heading, (carry + " " + body).strip()))
                        carry = ""
                        continue
                piece = body if heading == "Introduction" or not found else f"{heading}. {body}".strip()
                carry = (carry + " " + piece).strip()
                continue
            merged.append((heading, (carry + " " + body).strip()))
            carry = ""
        if carry and merged:
            merged[-1] = (merged[-1][0], merged[-1][1] + " " + carry)
        elif carry:
            merged.append(("Introduction", carry))
    else:
        merged = sections
    sections = merged
    seen, slugs, output = set(), set(), []
    for heading, body in sections:
        identity = (heading, body)
        if not body or (not re.match(ARTICLE, heading) and identity in seen):
            continue
        base = slug(heading) or "section"
        anchor, suffix = base, 1
        while anchor in slugs:
            suffix += 1
            anchor = f"{base}-{suffix}"
        seen.add(identity)
        slugs.add(anchor)
        output.append(f"## {heading} {{#{anchor}}}\n\n{body}")
    if not output:
        raise ValueError("no nonempty sections")
    return output


def import_file(source, meta, output_dir=DEFAULT_EXTERNAL, publisher_slug=None):
    validate_meta(meta)
    directory = slug(meta["publisher"]) if publisher_slug is None else publisher_slug
    if not re.fullmatch(SLUG, directory):
        raise ValueError("invalid publisher slug")
    source = Path(source)
    if source.suffix.lower() not in (".txt", ".md"):
        raise ValueError("input must be .txt or .md")
    raw = source.read_text(encoding="utf-8-sig")
    screen_personal(raw)
    body = "\n\n".join(split_sections(raw))
    document = f"---\n{json.dumps(meta, ensure_ascii=False)}\n---\n\n{body}\n"
    path = Path(output_dir) / directory / (meta["doc_id"] + ".md")
    parse_document(document, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
    try:
        temporary.write_text(document, encoding="utf-8")
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path)
    group.add_argument("--manifest", type=Path)
    cli.add_argument("--output-dir", type=Path, default=DEFAULT_EXTERNAL)
    cli.add_argument("--publisher-slug")
    for key in ("doc_id", "title", "title_en", "language", "version", "updated_at", "source",
                "publisher", "jurisdiction", "license_note", "retrieved_at", "review_status"):
        cli.add_argument("--" + key.replace("_", "-"))
    cli.add_argument("--keyword", action="append", default=[])
    args = cli.parse_args(argv)
    try:
        if args.manifest:
            for line_no, line in enumerate(args.manifest.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    print(import_file(args.manifest.parent / row["input"], row["meta"], args.output_dir,
                                      row.get("publisher_slug")))
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    raise ValueError(f"manifest line {line_no}: {exc}") from exc
        else:
            meta = {k: v for k, v in vars(args).items() if k not in
                    {"input", "manifest", "output_dir", "publisher_slug", "keyword"}}
            meta.update(access=["public"], synthetic=False, keywords=args.keyword)
            meta["title_en"] = meta["title_en"] or ""
            meta["review_status"] = meta["review_status"] or "draft"
            print(import_file(args.input, meta, args.output_dir, args.publisher_slug))
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
