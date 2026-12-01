"""Prepare downloaded legislation for the external corpus importer."""
import argparse
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
import re
import unicodedata

from scripts.import_external import ARTICLE, ARTICLE_LABEL, PART, SUBTITLE, article_heading, import_file
from src.rag.external import DEFAULT_EXTERNAL, validate_meta

LEGISLATION_LICENSE = "Official legislation text; reproduction permitted under Law No. 5846 art. 31."
PUBLIC_BODY_LICENSE = "Regulation published by a public body; reuse terms not stated on the source site."
PUBLISHERS = {"mevzuat": LEGISLATION_LICENSE, "ibb": PUBLIC_BODY_LICENSE, "iski": PUBLIC_BODY_LICENSE}
HEADINGS = re.compile(
    rf"(?<!\w)(?:(?P<article>{ARTICLE})(?:\s*(?P<dash>[-–—‒]))?|(?P<part>{PART}))"
)
OFF_TOPIC = (
    "beşeri tıbbi ürün", "homeopatik", "ileri tedavi tıbbi ürün", "tıbbi cihaz", "silah",
    "korucu", "olağanüstü hal", "kömür", "rödövans", "hayvan deney",
    "deneysel ve diğer bilimsel", "ıslah", "etik kurul",
)
DOT_LEADER = re.compile(r"(?:\.[ \t]*){3,}\d+(?:[ \t]*[-–][ \t]*\d+)?\b")
PAGE_NUMBER = re.compile(r"(?:\d+|[IVXLCDM]+|(?i:sayfa)\s+\d+\s*/\s*\d+)")
CONTENTS_LABEL = re.compile(r"İÇİNDEKİLER\s*:?", re.I)
PAGE_RANGE = r"\d+(?:[-–]\d+)?"
CONTENTS_PAGE_REF = re.compile(rf".+\s+{PAGE_RANGE}")
CONTENTS_NUMBERED = re.compile(r"\d+[.)]\s+.+")
MISSING_ARTICLE_NUMBER = re.compile(rf"{ARTICLE_LABEL}\s*:?")


def normalized_title(text):
    folded = unicodedata.normalize("NFC", text).casefold().replace("i\u0307", "i").replace("ı", "i")
    return " ".join(re.findall(r"[^\W_]+", folded))


OFF_TOPIC_KEYS = tuple(map(normalized_title, OFF_TOPIC))


# Match captions across PDF line wraps while the original boundaries still exist.
TAIL_CAPTION = re.compile(
    r"^[ \t]*(?:(?:\d+\s+SAYILI\s+)?KANUN(?:A|DA)\s+EK\s+VE\s+DEĞİŞİKLİK\s+"
    r"(?:GETİREN|YAPAN)\s+MEVZUATIN\s+(?:VEYA\s+ANAYASA\s+MAHKEMESİ\s+"
    r"(?:(?:İPTAL\s+)?KARARLARININ|TARAFINDAN\s+İPTAL\s+EDİLEN\s+HÜKÜMLERİN)\s+)?"
    r"(?:YÜRÜRLÜĞE\s+GİRİŞ\s+TARİH(?:LER)?İNİ|YÜRÜRLÜKTEN\s+KALDIRDIĞI\s+KANUN\s+VE\s+HÜKÜMLERİ)"
    r"\s+GÖSTERİR\s+(?:LİSTE|TABLO)|"
    r"(?:Yönetmeliğin|Tebliğin)\s+Yayımlandığı\s+Resm[îi]\s+Gazete[’']nin\s+Tarihi\s+Sayısı|"
    r"[_—-]{5,}[ \t]*\n\s*(?:\(1\)|1)\s+\d{1,2}/\d{1,2}/\d{4}\s+tarihli|\[1\](?=\s))", re.M | re.I,
)
ANNEX_LINK = re.compile(
    r"^[ \t]*(?:Yönetmeliğin\s+)?Ek(?:i|ler|leri|ini|lerini)?\s+(?:görmek\s+)?için\s+tıklayınız\.?[ \t]*$",
    re.M | re.I,
)
LATER_PROVISION = re.compile(
    rf"^[ \t]*(?:{ARTICLE}\s*(?:[-–—‒]|\(1\))|MADDE\s+\d+[ \t]*\n[ \t]*[^\W\d_]|{PART}|"
    r"EK(?!\s+madde\b)(?:[ \t]*$|\s*[-–—:]|\s+(?:\d+|[IVXLCDM]+)\b))", re.M | re.I,
)


def strip_editorial_tail(raw):
    raw = ANNEX_LINK.sub("", raw)
    for match in TAIL_CAPTION.finditer(raw):
        # A bracket can also be an inline footnote call wrapped onto its own line.
        if match[0].strip() == "[1]" and not (
            "[1]" in raw[:match.start()] and re.match(r"\s*\d{1,2}/\d{1,2}/\d{4}\s+tarihli", raw[match.end():], re.I)
        ):
            continue
        if not LATER_PROVISION.search(raw, match.end()):
            return raw[:match.start()]
    return raw


def running_headers(lines):
    pages = {}
    for page, title in zip(lines, lines[1:]):
        if (PAGE_NUMBER.fullmatch(page) and title.isupper()
                and title.endswith(("YÖNETMELİĞİ", "KANUNU", "KORUMA PLANI"))):
            pages.setdefault(title, set()).add(page)
    return {title for title, numbers in pages.items() if len(numbers) >= 2}


def detach_subtitle(fragment):
    """Move a standalone title only at a recognisable article boundary."""
    lines = fragment.rstrip().splitlines()
    if not lines:
        return fragment, ""
    common = {"Amaç", "Amaç ve kapsam", "Kapsam", "Dayanak", "Tanımlar", "Kuruluş", "Yürürlük", "Yürütme"}
    for start in range(len(lines) - 1, max(-1, len(lines) - 5), -1):
        title = " ".join(lines[start:]).strip().removesuffix(":")
        if any(line[:1].isupper() for line in lines[start + 1:]):
            continue
        if (len(title.split()) > 16 or not re.fullmatch(SUBTITLE, title)
                or not any(c.islower() for c in title)):
            continue
        if title in common or (start and re.search(r"[.!?](?:[)”]|\[\d+\])*$", lines[start - 1])):
            return "\n".join(lines[:start]), title + ". "
    return fragment, ""


def clean_text(raw):
    lines = []
    in_contents = contents_gap = found_entry = False
    raw = unicodedata.normalize("NFC", raw).lstrip("\ufeff").replace("\r\n", "\n")
    source_lines = [line.strip() for line in strip_editorial_tail(raw).splitlines()]
    headers = running_headers(source_lines)
    for i, line in enumerate(source_lines):
        if line in headers and i and PAGE_NUMBER.fullmatch(source_lines[i - 1]):
            continue
        if CONTENTS_LABEL.fullmatch(line):
            in_contents, contents_gap, found_entry = True, False, False
            continue
        leader = DOT_LEADER.search(line)
        page_number = PAGE_NUMBER.fullmatch(line)
        article_number = lines and MISSING_ARTICLE_NUMBER.fullmatch(lines[-1]) and line.isdecimal()
        if leader and not line[leader.end():].strip():
            found_entry = found_entry or in_contents
            continue
        if page_number and not article_number:
            if line.casefold().startswith("sayfa"):
                in_contents = False
            elif in_contents and found_entry:
                contents_gap = True
            continue
        if in_contents:
            if not line:
                contents_gap = True
                continue
            heading = HEADINGS.match(line)
            page_ref = (re.fullmatch(PAGE_RANGE, line[heading.end():].strip()) if heading
                        else CONTENTS_PAGE_REF.fullmatch(line))
            if leader or page_ref:
                found_entry, contents_gap = True, False
                continue
            if not contents_gap and CONTENTS_NUMBERED.fullmatch(line):
                found_entry = True
                continue
            # Planlarda ilk bölümden önce bazen yalnızca büyük harfli belge başlığı gelir.
            if not (contents_gap or heading or (found_entry and line.isupper())):
                continue
            in_contents = False
        if line:
            lines.append(DOT_LEADER.sub(" ", line))

    body = "\n".join(lines)
    pieces, end = [], 0
    for match in HEADINGS.finditer(body):
        article = match["article"]
        if article and not (match["dash"] or ":" in article or article.isupper()
                            or match.start() == 0 or body[match.start() - 1] == "\n"):
            continue
        fragment = body[end:match.start()]
        subtitle = ""
        if article and fragment.endswith("\n"):
            before_title, title = detach_subtitle(fragment)
            # A previous heading on this same physical line may own the entire fragment.
            if before_title.strip() or not end or body[end - 1] == "\n":
                fragment, subtitle = before_title, title
        pieces.append(" ".join(fragment.split()))
        if article:
            heading = article_heading(article.upper())
            if match["dash"]:
                heading += f" {match['dash']}"
            pieces.append("\n" + heading + " " + subtitle)
        else:
            pieces.append("\n" + " ".join(match["part"].upper().split()) + "\n")
        end = match.end()
    pieces.append(" ".join(body[end:].split()))
    return "\n".join(line.strip() for line in "".join(pieces).splitlines() if line.strip()) + "\n"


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
    seen_laws, seen_titles = set(), set()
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
                title = normalized_title(row["title"])
                if any(pattern in title for pattern in OFF_TOPIC_KEYS):
                    raise ValueError("off-topic title")
                title_key = (title, normalized_title(row["publisher"]))
                law_key = tuple(str(row.get(key) or "").strip() for key in ("mevzuat_no", "tur", "tertip"))
                if title_key in seen_titles or (all(law_key) and law_key in seen_laws):
                    raise ValueError("duplicate")
                source = Path(row["file"])
                publisher_slug = source.parent.name
                if publisher_slug not in PUBLISHERS or source.suffix.lower() != ".txt":
                    raise ValueError("expected a .txt file under mevzuat, ibb or iski")
                doc_id = f"EX-{publisher_slug.upper()}-{counts[publisher_slug] + 1:04d}"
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
                if import_documents:
                    import_file(staged, meta, DEFAULT_EXTERNAL, publisher_slug)
                write_row(batch, {"input": relative_input.as_posix(),
                                  "publisher_slug": publisher_slug, "meta": meta})
            except (OSError, ValueError, TypeError, KeyError) as exc:
                write_row(rejected, {"line": line_no, "doc_id": doc_id, "reason": str(exc)})
                skipped += 1
                continue
            counts[publisher_slug] += 1
            seen_titles.add(title_key)
            if all(law_key):
                seen_laws.add(law_key)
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
