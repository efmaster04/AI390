import json
from pathlib import Path

import pytest

from scripts import prepare_external
from scripts.import_external import split_sections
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
        "Kanun\nNumarası : 1608\nBİRİNCİ\nBölüm\nGenel hükümler\n"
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
        "EX-MEVZUAT-0001", "EX-ISKI-0001", "EX-IBB-0001",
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
        ("EX-IBB-0001", "Son hüküm."), ("EX-MEVZUAT-0001", "İlk hüküm."),
    ]
    rejected = read_rows(staged / "rejected.jsonl")
    assert [row["line"] for row in rejected] == [2, 3]
    assert rejected[1]["reason"] == "personal data pattern: 11-digit identity number"
    assert "Alınan belge: 2, atlanan belge: 2, toplam kelime: 10" in capsys.readouterr().out


@pytest.mark.parametrize("title", [
    "BEŞERİ TIBBİ ÜRÜNLER", "Homeopatik Tıbbi Ürünler", "İleri Tedavi Tıbbi Ürünleri",
    "TIBBİ CİHAZ", "Silah Yönetmeliği", "KORUCULAR", "Olağanüstü Hal", "KÖMÜR",
    "Rödövans", "Hayvan Deneyleri", "Deneysel ve Diğer Bilimsel Amaçlar İçin",
    "ISLAH", "Etik Kurullar",
])
def test_off_topic_title(tmp_path, title):
    make_raw(tmp_path)
    manifest = tmp_path / "manifest.jsonl"
    first = read_rows(manifest)[0]
    manifest.write_text(json.dumps({**first, "title": title}) + "\n")
    out = tmp_path / "staged"
    assert prepare_external.prepare(tmp_path, out) == (0, 1, 0)
    assert [row["reason"] for row in read_rows(out / "rejected.jsonl")] == ["off-topic title"]


def test_duplicate_keys_and_numbering(tmp_path):
    make_raw(tmp_path)
    manifest = tmp_path / "manifest.jsonl"
    sample = read_rows(manifest)[0]
    ordinances = {"mevzuat_no": "42", "tur": 7, "tertip": "5"}
    rows = [
        dict(sample, title="Kömür Yönetmeliği"),
        dict(sample, title="Tıbbi Atıkların Kontrolü", **ordinances),
        dict(sample, title="Başka başlık", **{**ordinances, "tur": "7"}),
        dict(sample, title=" TIBBİ   ATIKLARIN KONTROLÜ! "),
        dict(sample, title="Asansör Yönetmeliği"),
        dict(sample, title="Asansör Yönetmeliği", publisher="Başka yayıncı"),
    ]
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows))
    out = tmp_path / "staged"
    assert prepare_external.prepare(tmp_path, out)[:2] == (3, 3)
    assert [row["reason"] for row in read_rows(out / "rejected.jsonl")] == [
        "off-topic title", "duplicate", "duplicate",
    ]
    assert [(row["meta"]["doc_id"], row["meta"]["title"])
            for row in read_rows(out / "import_manifest.jsonl")] == [
        ("EX-MEVZUAT-0001", "Tıbbi Atıkların Kontrolü"),
        ("EX-MEVZUAT-0002", "Asansör Yönetmeliği"),
        ("EX-MEVZUAT-0003", "Asansör Yönetmeliği"),
    ]


def test_contents_and_page_fragments_are_removed_before_joining():
    raw = """Yönetmelik
İÇİNDEKİLER
MADDE 1 ..... 12
MADDE 2 13
Sarı başlık 3
1. Noktasız içindekiler girdisi
Dağınık girdi . . . . 3
Başka bir içindekiler satırı

DÖRDÜNCÜ BÖLÜM
Madde: 22 – Kanunun altıncı kısmının dördüncü bölümü uygulanır.
7
..... 12
. . . . 3
Ek hüküm burada devam eder.
MADDE 2/A – Yeni hüküm.
"""
    assert prepare_external.clean_text(raw).splitlines() == [
        "Yönetmelik",
        "DÖRDÜNCÜ BÖLÜM",
        "MADDE 22 – Kanunun altıncı kısmının dördüncü bölümü uygulanır. Ek hüküm burada devam eder.",
        "MADDE 2/A – Yeni hüküm.",
    ]


def test_article_number_on_its_own_raw_line_is_kept():
    assert prepare_external.clean_text("Madde\n22\n- Hüküm.") == "MADDE 22 - Hüküm.\n"


@pytest.mark.parametrize("separator", ["", "I\n", "1\n"])
def test_contents_followed_by_plan_without_article_headings(separator):
    raw = ("İÇİNDEKİLER\nMADDE NO SAYFA NO\nA. Amaç 2\nB. Kapsam 3-5\n"
           + separator + "HAVZA KORUMA PLANI\nA. AMAÇ\nPlan koruma bölgesini tanımlar.\n")
    assert prepare_external.clean_text(raw) == "HAVZA KORUMA PLANI A. AMAÇ Plan koruma bölgesini tanımlar.\n"


def test_article_subtitles_follow_their_article():
    raw = ("Amaç\nMadde 1- İlk hüküm.\nKapsam\nMadde 2- İkinci hüküm.\n"
           "Sınırların\ntespiti[5]\nMadde 3- Üçüncü hükümde\n"
           "devam eden\nbir cümle\nMadde 4- Son hüküm.")
    assert prepare_external.clean_text(raw).splitlines() == [
        "MADDE 1 - Amaç. İlk hüküm.", "MADDE 2 - Kapsam. İkinci hüküm.",
        "MADDE 3 - Sınırların tespiti[5]. Üçüncü hükümde devam eden bir cümle",
        "MADDE 4 - Son hüküm.",
    ]


@pytest.mark.parametrize("label", ["Gecici", "Geçiçi"])
def test_variant_provisional_article_keeps_anchor(label):
    raw = f"MADDE 5 – Asıl hüküm.\n{label} Madde 5 – Geçiş."
    assert split_sections(prepare_external.clean_text(raw)) == [
        "## MADDE 5 {#madde-5}\n\nAsıl hüküm.",
        "## GEÇİCİ MADDE 5 {#gecici-madde-5}\n\nGeçiş.",
    ]


def test_amendment_table_is_removed_before_splitting():
    raw = ("Ek Madde 2- Gerçek hüküm.\nMadde 87- Son hüküm.\nEkler için\ntıklayınız.\n"
           "5393\nSAYILI KANUNA EK VE DEĞİŞİKLİK GETİREN MEVZUATIN VEYA\n"
           "ANAYASA MAHKEMESİ KARARLARININ YÜRÜRLÜĞE GİRİŞ\nTARİHLERİNİ GÖSTERİR TABLO\n"
           "Ek Madde 2\n18/4/2007\n[1] Açıklama.")
    assert prepare_external.clean_text(raw).splitlines() == [
        "EK MADDE 2 - Gerçek hüküm.", "MADDE 87 - Son hüküm.",
    ]


def test_editorial_footnotes_only_removed_at_end():
    raw = ("MADDE 15 – Son hüküm.\n______________\n(1) 18/3/2010 tarihli ve "
           "27525 sayılı Resmi Gazete’de yayımlanmıştır.")
    assert prepare_external.clean_text(raw) == "MADDE 15 – Son hüküm.\n"
    for annex in ("EK–1", "EK- IV", "Ek"):
        assert "Tarifeler uygulanır." in prepare_external.clean_text(raw + f"\n{annex}\nTarifeler uygulanır.")


def test_pdf_header_spanning_contents_and_parenthesized_article():
    title = "İSKİ TARİFE YÖNETMELİĞİ"
    raw = (f"İÇİNDEKİLER\n13. Bir tarife 5\n2\n{title}\n14. Başka tarife 6\n"
           f"MADDE 13- Ücret alınır.\nMADDE (14)- Bu tarife\n3\n{title}\nuygulanır.")
    assert split_sections(prepare_external.clean_text(raw)) == [
        "## MADDE 13 {#madde-13}\n\nÜcret alınır.", "## MADDE 14 {#madde-14}\n\nBu tarife uygulanır.",
    ]


def test_chapter_context_precedes_the_titled_article():
    raw = "BİRİNCİ BÖLÜM\nGenel hükümler\nAmaç\nMadde 1- " + "Hüküm sürer. " * 155
    chapter, article = split_sections(prepare_external.clean_text(raw))
    assert "Genel hükümler" in chapter
    assert article.startswith("## MADDE 1 {#madde-1}\n\nAmaç. Hüküm sürer.")
