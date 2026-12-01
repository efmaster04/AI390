import json
from pathlib import Path
import re
import shutil

import pytest

from scripts.import_external import import_file, main, split_sections
from src.rag.external import DEFAULT_EXTERNAL, FIELDS, PERSONAL, load_external

EXAMPLE = DEFAULT_EXTERNAL / "_sample/sample/EX-SA-0001.md"
RAW = EXAMPLE.read_text()
META = json.loads(RAW.split("---")[1])
BODY = RAW.split("---")[2]


def document(tmp_path, meta, body=BODY):
    path = tmp_path / "sample" / EXAMPLE.name
    path.parent.mkdir(exist_ok=True)
    path.write_text("---\n" + json.dumps(meta) + "\n---\n" + body)
    return path


def test_valid_and_underscore(tmp_path):
    shutil.copytree(DEFAULT_EXTERNAL / "_sample", tmp_path / "_sample")
    assert load_external(tmp_path) == []
    document(tmp_path, META)
    doc, = load_external(tmp_path)
    assert (doc.publisher, doc.jurisdiction, doc.synthetic) == ("Sample", "Example Town", False)
    assert doc.passages[0].passage_id == "EX-SA-0001#notice"


@pytest.mark.parametrize("key", sorted(FIELDS))
def test_missing_field(tmp_path, key):
    document(tmp_path, {k: v for k, v in META.items() if k != key})
    with pytest.raises(ValueError):
        load_external(tmp_path)


@pytest.mark.parametrize("key,value", [
    ("doc_id", "EX-X-001"), ("doc_id", "EX-SA-9999"), ("title", " "), ("title_en", None),
    ("language", "de"), ("version", 1), ("updated_at", "2026-02-29"), ("source", "http://example.org"),
    ("source", "https:///guide"), ("publisher", ""), ("jurisdiction", None), ("license_note", ""),
    ("retrieved_at", "20261201"), ("access", ["public", "staff"]), ("synthetic", 0),
    ("review_status", "active"), ("keywords", "library"), ("keywords", [1]), ("extra", "no"),
])
def test_invalid_field(tmp_path, key, value):
    document(tmp_path, {**META, key: value})
    with pytest.raises(ValueError):
        load_external(tmp_path)


@pytest.mark.parametrize("text,label", [("12345678901", "identity"), ("example@example.org", "email"),
                                        ("+90 (555) 123 45 67", "mobile phone")])
def test_personal_data(tmp_path, text, label):
    document(tmp_path, META, BODY + text)
    with pytest.raises(ValueError, match=label) as err:
        load_external(tmp_path)
    assert text not in str(err.value)
    document(tmp_path, {**META, "title": text})
    with pytest.raises(ValueError, match=label):
        load_external(tmp_path)


@pytest.mark.parametrize("body", ["## No anchor\nText", "## Empty {#empty}\n",
                                  BODY + "\n## Again {#notice}\nOther", "ignored intro\n" + BODY])
def test_invalid_sections(tmp_path, body):
    document(tmp_path, META, body)
    with pytest.raises(ValueError):
        load_external(tmp_path)


def test_import_sections_and_manifest(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("BİRİNCİ BÖLÜM\nGiriş.\nMADDE 5 – İlk kural.\n"
                      "MADDE 6 – İlk kural.\n2. Hizmetler\nSon kural.\n# Boş")
    manifest = tmp_path / "batch.jsonl"
    row = dict(input=source.name, meta=META)
    manifest.write_text(json.dumps(row) + "\n" + json.dumps({**row, "meta": {**META, "doc_id": "EX-SA-0002"}}))
    root = tmp_path / "external"
    main(["--manifest", str(manifest), "--output-dir", str(root)])
    docs = load_external(root)
    assert len(docs) == 2
    assert [p.text for p in docs[0].passages] == ["Giriş.", "İlk kural.", "İlk kural.", "Son kural."]
    assert [p.passage_id.split("#")[1] for p in docs[1].passages] == [
        "birinci-bolum", "madde-5", "madde-6", "2-hizmetler",
    ]
    with pytest.raises(FileExistsError):
        import_file(source, META, root)
    windows = split_sections(" ".join(f"word{i}" for i in range(811)))
    assert len(windows) == 2 and windows[-1].endswith("word810")  # the 11-word tail joins the previous window
    assert len(split_sections("# Çay\none\n# Cay\ntwo")) == 2
    with pytest.raises(ValueError):
        split_sections(" ")


def test_article_and_uppercase_ordinal_headings():
    sections = split_sections(
        "DÖRDÜNCÜ BÖLÜM\nGenel hükümler.\nEK MADDE 1 – Ek hüküm.\n"
        "GEÇİCİ MADDE 2 – Geçici hüküm.\nMadde: 22 – Uygulama.\n"
        "MADDE 2/A – Mevzuatın\naltıncı kısmının dördüncü bölümü uygulanır."
    )
    assert [section.splitlines()[0] for section in sections] == [
        "## DÖRDÜNCÜ BÖLÜM {#dorduncu-bolum}",
        "## EK MADDE 1 {#ek-madde-1}",
        "## GEÇİCİ MADDE 2 {#gecici-madde-2}",
        "## Madde 22 {#madde-22}",
        "## MADDE 2/A {#madde-2-a}",
    ]
    assert sections[-1].endswith("Mevzuatın\naltıncı kısmının dördüncü bölümü uygulanır.")


@pytest.mark.parametrize("text", [
    "0532 123 45 67", "+90 532 123 45 67", "+90-532-123-45-67", "0-532-1234567",
    "(0532) 123 45 67", "05321234567", "532 123 45 67", "532 123 4567",
    "532.123.45.67", "90 532 123 45 67",
])
def test_mobile_phone_formats(text):
    assert re.search(PERSONAL["mobile phone"], f"Telefon: {text}.").group() == text


@pytest.mark.parametrize("text", [
    "5.000.000.000", "50 100 150 200 250", "5393 5216 12", "0212 321 00 00",
    "053212345678", "5 1 2 3 4 5 6 7 8 9", "1.532.123.45", "0562 123 45 67",
])
def test_mobile_phone_nonmatches(text):
    assert not re.search(PERSONAL["mobile phone"], text)


def test_short_article_keeps_its_own_heading():
    filler = " ".join(f"kelime{i}" for i in range(320))
    raw = f"BİRİNCİ BÖLÜM\nGenel Hükümler\nMADDE 1 – Kısa hüküm.\nMADDE 2 – {filler}\nMADDE 3 – Yürürlük."
    sections = split_sections(raw)
    assert sections[0].startswith("## MADDE 1") and "BİRİNCİ BÖLÜM" in sections[0] and "Kısa hüküm." in sections[0]
    assert sections[1].startswith("## MADDE 2") and "Kısa hüküm." not in sections[1]
    assert sections[2].startswith("## MADDE 3") and sections[2].rstrip().endswith("Yürürlük.")


def test_repealed_articles_and_exact_nonarticle_duplicates():
    sections = split_sections(
        "Madde 4 – Mülga.\nMadde 5 – Mülga.\nMadde 5 – Mülga.\n"
        "# Bir\nAynı.\n# İki\nAynı.\n# Bir\nAynı."
    )
    assert [s.splitlines()[0].split("{#")[1][:-1] for s in sections] == [
        "madde-4", "madde-5", "madde-5-2", "bir", "iki",
    ]
