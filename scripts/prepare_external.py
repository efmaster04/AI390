"""Prepare downloaded legislation for the external corpus importer."""
import argparse
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
import re
import unicodedata

from scripts.import_external import import_file
from src.rag.external import DEFAULT_EXTERNAL, validate_meta

LEGISLATION_LICENSE = "Official legislation text; reproduction permitted under Law No. 5846 art. 31."
PUBLIC_BODY_LICENSE = "Regulation published by a public body; reuse terms not stated on the source site."
PUBLISHERS = {"mevzuat": LEGISLATION_LICENSE, "ibb": PUBLIC_BODY_LICENSE, "iski": PUBLIC_BODY_LICENSE}
TURKISH_UPPER = str.maketrans("iı", "İI")
# I/İ ayrımının kaynaklarda kaybolabildiği başlıkları standart yazıma getir.
ORDINALS = ("BİRİNCİ İKİNCİ ÜÇÜNCÜ DÖRDÜNCÜ BEŞİNCİ ALTINCI YEDİNCİ "
            "SEKİZİNCİ DOKUZUNCU ONUNCU").split()
ORDINAL_BY_KEY = {word.replace("İ", "I"): word for word in ORDINALS}
HEADINGS = re.compile(
    r"(?<!\w)(?:(?P<article>(?:GEÇİCİ |EK )?MADDE \d+(?:/[A-Z])?)(?![\w/])"
    r"(?P<dash> *[-–—] *)?|"
    rf"(?P<ordinal>{'|'.join(ORDINALS)}|ON\w+) (?P<kind>BÖLÜM|KISIM)\b)",
    re.IGNORECASE,
)


def clean_text(raw):
    def replace_heading(match):
        if match["article"]:
            article = match["article"]
            if not match["dash"] and not article.isupper():
                return match[0]
            article = article.upper()
            if article.startswith("GEÇ"):
                article = "GEÇİCİ " + article.split(" ", 1)[1]
            dash = f" {match['dash'].strip()} " if match["dash"] else ""
            return f"\n{article}{dash}"
        ordinal = match["ordinal"].translate(TURKISH_UPPER).upper()
        ordinal = ORDINAL_BY_KEY.get(ordinal.replace("İ", "I"), ordinal)
        kind = "BÖLÜM" if match["kind"].upper() == "BÖLÜM" else "KISIM"
        return f"\n{ordinal} {kind}\n"

    flat = " ".join(unicodedata.normalize("NFC", raw).lstrip("\ufeff").split())
    return "\n".join(line.strip() for line in HEADINGS.sub(replace_heading, flat).splitlines()
                     if line.strip()) + "\n"


def gazette_date(value):
    try:
        if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", value):
            return datetime.strptime(value, "%d.%m.%Y").date().isoformat()
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def build_meta(row, publisher_slug, doc_id):
    retrieved_at = row["retrieved_at"]
    gazette = str(row.get("resmi_gazete_tarihi") or "").strip()
    issue = str(row.get("resmi_gazete_sayisi") or "").strip()
    return {
        "doc_id": doc_id,
        "title": row["title"],
        "title_en": "",
        "language": "tr",
        "version": f"RG {gazette}/{issue}" if gazette and issue else f"retrieved-{retrieved_at}",
        "updated_at": gazette_date(gazette) or retrieved_at,
        "source": row["url"],
        "publisher": row["publisher"],
        "jurisdiction": row["jurisdiction"],
        "license_note": PUBLISHERS[publisher_slug],
        "retrieved_at": retrieved_at,
        "access": ["public"],
        "synthetic": False,
        "review_status": "draft",
        "keywords": [row["doc_type"]],
    }


def write_row(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def prepare(raw_dir, out_dir, import_documents=False):
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    accepted = skipped = words = 0
    with (
        (raw_dir / "manifest.jsonl").open(encoding="utf-8-sig") as manifest,
        (out_dir / "import_manifest.jsonl").open("w", encoding="utf-8") as batch,
        (out_dir / "rejected.jsonl").open("w", encoding="utf-8") as rejected,
    ):
        for line_no, line in enumerate(manifest, 1):
            if not line.strip():
                continue
            doc_id = None
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("manifest row must be an object")
                source = Path(row["file"])
                publisher_slug = source.parent.name
                if publisher_slug not in PUBLISHERS or source.suffix.lower() != ".txt":
                    raise ValueError("expected a .txt file under mevzuat, ibb or iski")
                counts[publisher_slug] += 1
                doc_id = f"EX-{publisher_slug.upper()}-{counts[publisher_slug]:04d}"
                meta = build_meta(row, publisher_slug, doc_id)
                validate_meta(meta)
                # Manifestteki repo kökü yerine --raw ile verilen kopyayı oku.
                raw_text = (raw_dir / publisher_slug / source.name).read_text(encoding="utf-8-sig")
                cleaned = clean_text(raw_text)
                if not cleaned.strip():
                    raise ValueError("empty text")
                relative_input = Path(publisher_slug) / f"{doc_id}.txt"
                staged = out_dir / relative_input
                staged.parent.mkdir(exist_ok=True)
                staged.write_text(cleaned, encoding="utf-8")
                write_row(batch, {"input": relative_input.as_posix(),
                                  "publisher_slug": publisher_slug, "meta": meta})
                if import_documents:
                    import_file(staged, meta, DEFAULT_EXTERNAL, publisher_slug)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                write_row(rejected, {"line": line_no, "doc_id": doc_id, "reason": str(exc)})
                skipped += 1
                continue
            accepted += 1
            words += len(cleaned.split())
    return accepted, skipped, words


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--import", dest="import_documents", action="store_true")
    args = cli.parse_args(argv)
    accepted, skipped, words = prepare(args.raw, args.out, args.import_documents)
    print(f"Alınan belge: {accepted}, atlanan belge: {skipped}, toplam kelime: {words}")


if __name__ == "__main__":
    main()
