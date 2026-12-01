import json
from pathlib import Path

from scripts import prepare_external
from src.rag.external import FIELDS, load_external, validate_meta


def make_raw(raw):
    rows = [
        ("mevzuat", "https://example.org/a", "Madde\n1 – İlk hüküm.",
         {"resmi_gazete_tarihi": "1.7.2004", "resmi_gazete_sayisi": "25509 (Mükerrer)"}),
        ("ibb", "http://example.org/b", "MADDE 1 – Hüküm.", {}),
        ("iski", "https://example.org/c", "MADDE 1 – Belge 12345678901.", {}),
        ("ibb", "https://example.org/d", "Madde 2 – Son hüküm.", {}),
    ]
    with_manifest = []
    for i, (publisher_slug, url, text, gazette) in enumerate(rows):
        source = raw / publisher_slug / f"{i}.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(text, encoding="utf-8")
        with_manifest.append({
            "id": str(i), "file": f"data/corpus/external_raw/{publisher_slug}/{source.name}",
            "publisher": publisher_slug, "jurisdiction": "İstanbul", "title": f"Belge {i}",
            "url": url, "retrieved_at": "2026-12-01", "doc_type": "yonetmelik",
            **gazette,
        })
    (raw / "manifest.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in with_manifest), encoding="utf-8",
    )


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_clean_text():
    text = (
        "Kanun\nNumarası : 1608\nBirinci\nBölüm\nGenel hükümler\n"
        "Madde\n1 – (Değişik: örnek) 5393 sayılı Kanunun 15 inci maddesi ve Madde 3 uyarınca. "
        "geçici\nmadde 2/a—Geçiş. EK MADDE 3 Ek hüküm. "
        "ONBİRİNCİ KISIM Son hükümler. MADDE 4 Son madde."
    )
    assert prepare_external.clean_text(text).splitlines() == [
        "Kanun Numarası : 1608",
        "BİRİNCİ BÖLÜM",
        "Genel hükümler",
        "MADDE 1 – (Değişik: örnek) 5393 sayılı Kanunun 15 inci maddesi ve Madde 3 uyarınca.",
        "GEÇİCİ MADDE 2/A — Geçiş.",
        "EK MADDE 3 Ek hüküm.",
        "ONBİRİNCİ KISIM",
        "Son hükümler.",
        "MADDE 4 Son madde.",
    ]


def test_manifest_and_ids(tmp_path):
    raw = tmp_path / "raw"
    make_raw(raw)
    output, repeat = tmp_path / "out", tmp_path / "repeat"
    for out in (output, repeat):
        prepare_external.main(["--raw", str(raw), "--out", str(out)])
    rows = read_rows(output / "import_manifest.jsonl")
    assert rows == read_rows(repeat / "import_manifest.jsonl")
    assert [row["meta"]["doc_id"] for row in rows] == [
        "EX-MEVZUAT-0001", "EX-ISKI-0001", "EX-IBB-0002",
    ]
    for row in rows:
        meta = row["meta"]
        assert set(meta) == FIELDS
        validate_meta(meta)
        assert meta["title_en"] == "" and meta["language"] == "tr"
        assert meta["keywords"] == ["yonetmelik"] and meta["review_status"] == "draft"
        assert Path(row["input"]).parent.name == row["publisher_slug"]
        assert (output / row["input"]).is_file()
    assert rows[0]["meta"]["version"] == "RG 1.7.2004/25509 (Mükerrer)"
    assert rows[0]["meta"]["updated_at"] == "2004-07-01"
    assert rows[0]["meta"]["license_note"] == prepare_external.LEGISLATION_LICENSE
    assert rows[1]["meta"]["version"] == "retrieved-2026-12-01"
    assert rows[1]["meta"]["updated_at"] == "2026-12-01"
    assert rows[1]["meta"]["license_note"] == prepare_external.PUBLIC_BODY_LICENSE
    assert "HTTPS" in read_rows(output / "rejected.jsonl")[0]["reason"]


def test_import_continues_after_rejection(tmp_path, monkeypatch, capsys):
    raw, staged, external = (tmp_path / name for name in ("raw", "staged", "external"))
    make_raw(raw)
    monkeypatch.setattr(prepare_external, "DEFAULT_EXTERNAL", external)
    prepare_external.main(["--raw", str(raw), "--out", str(staged), "--import"])
    docs = load_external(external)
    assert [(doc.doc_id, doc.passages[0].text) for doc in docs] == [
        ("EX-IBB-0002", "Son hüküm."), ("EX-MEVZUAT-0001", "İlk hüküm."),
    ]
    rejected = read_rows(staged / "rejected.jsonl")
    assert [row["line"] for row in rejected] == [2, 3]
    assert rejected[1]["reason"] == "personal data pattern: 11-digit identity number"
    assert "Alınan belge: 2, atlanan belge: 2, toplam kelime: 10" in capsys.readouterr().out
