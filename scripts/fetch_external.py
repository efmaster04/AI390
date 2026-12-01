#!/usr/bin/env python3
"""Fetch public Turkish municipal legislation as plain text for the Beldesk RAG corpus.

Sources (the only ones allowed): mevzuat.gov.tr, ibb.istanbul (+ its file host
uploads.ibb.istanbul), iski.istanbul (+ its CMS API iskiapi.iski.istanbul).

Usage: python3 scripts/fetch_external.py [mevzuat|ibb|iski|all] [--max-words N]
Stdlib + requests only. Single-threaded, 1 request / 2 s / site, UA corpus-fetch/1.0.
Existing output files are never re-downloaded. Raw HTML/PDF only goes to a scratch dir.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from contextlib import nullcontext
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urljoin, urlparse

import requests

UA = "corpus-fetch/1.0"
TODAY = "2026-12-01"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "corpus", "external_raw")
MIN_WORDS = 300
TARGET_WORDS = 1_400_000
MIN_INTERVAL = 2.0
ALLOWED_HOSTS = ("mevzuat.gov.tr", "ibb.istanbul", "iski.istanbul")
MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 25 * 1024 * 1024
PUBLISHERS = {
    "mevzuat": ("T.C. Cumhurbaşkanlığı Mevzuat Bilgi Sistemi", "Türkiye"),
    "ibb": ("İstanbul Büyükşehir Belediyesi", "İstanbul"),
    "iski": ("İSKİ", "İstanbul"),
}

MANIFEST = os.path.join(OUT, "manifest.jsonl")
SKIPPED = os.path.join(OUT, "skipped.jsonl")


# ---------------------------------------------------------------- http layer
class Blocked(Exception):
    pass


def allowed_site(host):
    if host is not None:
        for site in ALLOWED_HOSTS:
            if host == site or host.endswith("." + site):
                return site
    return None


def _reject_unsafe_url_characters(url):
    if "\\" in url or any(char.isspace() for char in url):
        raise ValueError("URL contains whitespace or a backslash")


class ManualRedirectSession(requests.Session):
    def resolve_redirects(self, *args, **kwargs):
        # Requests, allow_redirects=False iken bile sonraki isteği hazırlamak için gövdeyi okur.
        return iter(())


class Fetcher:
    def __init__(self):
        self.s = ManualRedirectSession()
        self.s.trust_env = False
        self.s.headers["User-Agent"] = UA
        self.last = {}
        self.bad = {}
        self.blocked = set()

    def _wait(self, site):
        dt = time.time() - self.last.get(site, 0)
        if dt < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - dt)
        self.last[site] = time.time()

    def _request_once(self, method, url, site, **kw):
        if site in self.blocked:
            raise Blocked(site)
        err = None
        for attempt in range(3):
            self._wait(site)
            try:
                with self.s.request(method, url, timeout=30, **kw) as r:
                    content = bytearray()
                    for chunk in r.iter_content(chunk_size=64 * 1024):
                        if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise ValueError("response exceeds %d bytes" % MAX_RESPONSE_BYTES)
                        content.extend(chunk)
                    r._content = bytes(content)
            except requests.RequestException as e:
                err = e
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code in (403, 429):
                self.bad[site] = self.bad.get(site, 0) + 1
                if self.bad[site] >= 3:
                    self.blocked.add(site)
                    raise Blocked(site)
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code >= 500:
                time.sleep(3 * (attempt + 1))
                err = RuntimeError("HTTP %s" % r.status_code)
                continue
            if not r.is_redirect and r.status_code != 200 and "captcha" in r.text[:5000].lower():
                self.blocked.add(site)
                raise Blocked(site)
            return r
        raise RuntimeError("request failed: %s" % err)

    def request(self, method, url, **kw):
        method = method.upper()
        kw.update(allow_redirects=False, stream=True)
        for redirects in range(MAX_REDIRECTS + 1):
            _reject_unsafe_url_characters(url)
            parsed = urlparse(url)
            if parsed.scheme != "https":
                raise ValueError("only https URLs are allowed")
            site = allowed_site(parsed.hostname)
            if site is None or parsed.username is not None:
                raise ValueError("off-allowlist host")
            if parsed.port not in (None, 443):
                raise ValueError("only the default HTTPS port 443 is allowed")
            response = self._request_once(method, url, site, **kw)
            if not response.is_redirect:
                return response
            if redirects == MAX_REDIRECTS:
                raise ValueError("too many redirects")
            location = response.headers["Location"]
            _reject_unsafe_url_characters(location)
            url = urljoin(response.url, location)
            kw.pop("params", None)
            if response.status_code not in (307, 308):
                if method != "HEAD" and (response.status_code in (302, 303) or method == "POST"):
                    method = "GET"
                for key in ("data", "json", "files"):
                    kw.pop(key, None)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)


F = Fetcher()


# ---------------------------------------------------------------- bookkeeping
def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def append_jsonl(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


manifest = read_jsonl(MANIFEST)
skipped = read_jsonl(SKIPPED)
seen_ids = {m["id"] for m in manifest}
seen_sha = {m["sha256"] for m in manifest}
seen_urls = {m["url"] for m in manifest}
seen_skip = {s["url"] for s in skipped}
seen_keys = {(m.get("mevzuat_no"), m.get("tur"), m.get("tertip")) for m in manifest if m.get("mevzuat_no")}
total_words = sum(m["words"] for m in manifest)


def skip(url, reason):
    if url in seen_skip:
        return
    seen_skip.add(url)
    append_jsonl(SKIPPED, {"url": url, "reason": reason})
    print("  SKIP", reason, url[:110])


# ---------------------------------------------------------------- text tools
BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table",
         "section", "article", "ul", "ol", "dd", "dt", "blockquote", "pre", "main"}
DROP = {"script", "style", "noscript", "svg", "head", "nav", "header", "footer", "form",
        "button", "select", "iframe"}


class TextExtractor(HTMLParser):
    def __init__(self, only_main=False):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0
        self.only_main = only_main
        self.in_main = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP:
            self.skip += 1
            return
        if tag == "main":
            self.in_main += 1
        if tag in BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")

    def handle_endtag(self, tag):
        if tag in DROP:
            self.skip = max(0, self.skip - 1)
            return
        if tag == "main":
            self.in_main = max(0, self.in_main - 1)
        if tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.only_main and not self.in_main:
            return
        self.out.append(data)


def normalise(text):
    text = unicodedata.normalize("NFC", text.replace("\xa0", " ").replace("​", ""))
    lines = []
    for ln in text.split("\n"):
        ln = re.sub(r"[ \t\r\f\v]+", " ", ln).strip()
        if ln:
            lines.append(ln)
    return "\n".join(lines)


def html_to_text(raw, only_main=False):
    p = TextExtractor(only_main=only_main)
    p.feed(raw)
    return normalise("".join(p.out))


def pdf_to_text(data, tag):
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None:
        raise FileNotFoundError("pdftotext not found on PATH")
    path = os.path.join(SCRATCH, "tmp_%s.pdf" % tag)
    with open(path, "wb") as f:
        f.write(data)
    try:
        r = subprocess.run([pdftotext, "-layout", path, "-"], capture_output=True, timeout=120)
        txt = r.stdout.decode("utf-8", "replace")
        pages = txt.count("\f") or 1
    finally:
        os.remove(path)
    # undo hard layout wraps lightly: keep line structure, normalise spaces
    chars = len(re.sub(r"\s", "", txt))
    return normalise(txt.replace("\f", "\n")), chars / pages


RE_ID11 = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
RE_MAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
RE_MOBILE = re.compile(r"(?<!\d)(?:\+?90[ -]?)?0?5\d{2}[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}(?!\d)")


def pii_reason(text):
    if RE_MAIL.search(text):
        return "personal-data pattern: e-mail address"
    if RE_ID11.search(text):
        return "personal-data pattern: 11-digit number"
    if RE_MOBILE.search(text):
        return "personal-data pattern: mobile phone number"
    return None


NOT_LEGISLATION = re.compile(
    r"\b(ihale|duyuru|haber|meclis kararı|meclis tutanağı|tutanak|personel listesi|kesinleşen|"
    r"sonuç listesi|atama|sınav|ilanen|haciz|aykome|genel kurul|kararları|kararı)", re.I)


def save(source, doc_id, text, meta):
    """Validate and store one document. Returns True when saved."""
    global total_words
    url = meta["url"]
    words = len(text.split())
    if doc_id in seen_ids:
        skip(url, "duplicate id")
        return False
    if words < MIN_WORDS:
        skip(url, "shorter than %d words (%d)" % (MIN_WORDS, words))
        return False
    why = pii_reason(text)
    if why:
        skip(url, why)
        return False
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if sha in seen_sha:
        skip(url, "duplicate sha256")
        return False
    rel = "data/corpus/external_raw/%s/%s.txt" % (source, doc_id)
    with open(os.path.join(ROOT, rel), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    pub, jur = PUBLISHERS[source]
    rec = {"id": doc_id, "publisher": pub, "jurisdiction": jur}
    rec.update(meta)
    rec.update({"retrieved_at": TODAY, "words": words, "sha256": sha, "file": rel})
    append_jsonl(MANIFEST, rec)
    manifest.append(rec)
    seen_ids.add(doc_id)
    seen_sha.add(sha)
    seen_urls.add(url)
    total_words += words
    print("  OK  %-9s %7d words (total %d)  %s" % (source, words, total_words, meta.get("title", "")[:60]))
    return True


def tr_title(t):
    """Turkish-aware title case (str.title() breaks dotted/dotless i)."""
    t = re.sub(r"\s+", " ", t)
    return " ".join(w[:1].replace("i", "İ").upper() + w[1:].replace("I", "ı").replace("İ", "i").lower()
                    for w in t.split(" "))


def slug(s, n=70):
    s = unicodedata.normalize("NFKD", s.lower().replace("ı", "i"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:n]


# ---------------------------------------------------------------- mevzuat.gov.tr
MEV = "https://www.mevzuat.gov.tr"
TUR_TYPE = {1: "kanun", 2: "tuzuk", 3: "yonetmelik", 7: "yonetmelik", 8: "yonetmelik",
            9: "teblig", 10: "yonetmelik", 21: "yonetmelik"}

CORE_LAWS = ["5393", "5216", "2464", "5326", "3194", "2872", "5199", "6360", "775", "1608",
             "4982", "5302", "6306", "634"]  # 5018 skipped: public finance, not clearly municipal
CORE_REG_TERMS = [
    "İşyeri Açma ve Çalışma Ruhsatlarına", "Belediye Zabıta Yönetmeliği", "Planlı Alanlar İmar",
    "Belediye İtfaiye", "Otopark", "Atık Yönetimi", "Sıfır Atık", "Çevresel Gürültü",
    "Hayvanların Korunmasına", "Evlendirme", "Mezarlık Yerlerinin", "Su Kirliliği Kontrolü",
    "İçme Suyu", "Kentsel Atıksu", "Asansör", "Binaların Yangından Korunması",
]
# broader municipal topics (title search on yönetmelik / tebliğ / kanun forms)
TOPIC_TERMS = [
    "Belediyesi", "Belediye", "Büyükşehir", "Su ve Kanalizasyon", "İSKİ", "ASKİ", "İZSU", "Zabıta",
    "Temizlik", "Atık", "İmar", "Ruhsat", "Abone", "Tarife", "Park", "Bahçe", "Hayvan", "Gürültü",
    "Çevre", "Evlendirme", "Sosyal Yardım", "Mezarlık", "Cenaze", "Ulaşım", "Toplu Taşıma",
    "Otopark", "İlan", "Reklam", "Pazar", "İtfaiye", "Yapı", "Kentsel Dönüşüm", "Taşınmaz",
    "Kanalizasyon", "Arıtma", "Yangın", "Asansör", "Otogar", "Hal ", "Kuruma", "Sokak", "Mahalle",
    "İl Özel İdare", "Yerel Yönetim", "Su Ürünleri", "Mera", "Kamulaştırma", "Katı Atık",
]
TITLE_OK = re.compile(
    r"belediye|büyükşehir|su ve kanalizasyon|\biski\b|\baski\b|izsu|zabıta|itfaiye|otopark|atık|"
    r"gürültü|hayvan|mezarlık|cenaze|kanalizasyon|toplu taşıma|ilan ve reklam|reklam|pazar yer|"
    r"temizlik|sosyal yardım|il özel idare|yangın|asansör|\bimar\b|ruhsat|\bevlendirme|kentsel|"
    r"kat mülkiyet|içme su|su kirli|abone|gecekondu|kabahat|kamulaştırma|çevre kanunu", re.I)
TITLE_BAD = re.compile(
    r"üniversite|hastane|fakülte|enstitü|yüksekokul|döner sermaye|sınav|lisansüstü|akademik|öğrenci|"
    r"görevlendirme|ithalat|mahkeme|bilirkişi|avukat|patent|yapı malzeme|sigorta|bankacılık|kontenjan|"
    r"belgelendirme|muhakeme|tahkim|konkordato|iflas|hava ulaşım|havaalan|havalimanı|radyoaktif|"
    r"veteriner|hayvancılık|hayvansal|hayvan hastal|ihracat|gümrük|tohum|gübre|su ürünleri|balık|"
    r"orman|maden|petrol|tarım|bitki|arıcılık|gıda|yem\b|kümes|sulama|silahlı|jandarma|polis|ordu\b|"
    r"tıp|diş|eczane|ilaç|vakıf|sermaye piyasa|haberleşme|elektronik haberleşme|spor kulüp|"
    r"eğitim kurum|millî eğitim|norm kadro|memur|personel", re.I)


class Mevzuat:
    FORM_KEY = {"Kanun": "kanunlar", "TumYonetmelik": "yonetmelikler", "Teblig": "tebligler"}

    def __init__(self):
        self.tokens = {}
        r = F.get(MEV + "/")
        for tur, fid in self.FORM_KEY.items():
            i = r.text.find('<form id="%s_form"' % fid)
            j = r.text.find("</form>", i)
            m = re.search(r'name="antiforgerytoken" type="hidden" value="([^"]+)"', r.text[i:j])
            self.tokens[tur] = m.group(1)

    def search(self, tur, term="", no="", where="2", length=200):
        out, start = [], 0
        while True:
            params = {"MevzuatTur": tur, "YonetmelikMevzuatTur": "OsmanliKanunu",
                      "AranacakIfade": term, "AranacakYer": where, "BaslangicTarihi": "",
                      "BitisTarihi": "", "antiforgerytoken": self.tokens[tur]}
            if tur == "Kanun":
                params["MevzuatNo"] = no
            body = {"draw": 1, "start": start, "length": length, "columns": [], "order": [],
                    "search": {"value": "", "regex": False}, "parameters": params}
            r = F.post(MEV + "/Anasayfa/MevzuatDatatable", json=body)
            j = r.json()
            rows = j.get("data") or []
            out += rows
            start += length
            if not rows or start >= j.get("recordsTotal", 0):
                break
        return out

    def fetch_doc(self, row, why):
        no, tur, tertip = str(row["mevzuatNo"]), int(row["mevzuatTur"]), str(row["mevzuatTertip"])
        title = re.sub(r"<[^>]+>", "", row["mevAdi"]).strip()
        key = (no, tur, tertip)
        page = "%s/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=%d&MevzuatNo=%s&MevzuatTertip=%s" % (
            MEV, tur, no, tertip)
        if key in seen_keys:
            skip(page, "duplicate MevzuatNo+Tur+Tertip")
            return
        doc_id = "mevzuat_%d_%s_%s" % (tur, no, tertip)
        path = os.path.join(OUT, "mevzuat", doc_id + ".txt")
        if os.path.exists(path):  # cached text without manifest row: rebuild row, no download
            text = open(path, encoding="utf-8").read().strip()
            os.remove(path)
        else:
            r = F.get(page)
            if r.status_code != 200:
                skip(page, "HTTP %d" % r.status_code)
                return
            text = html_to_text(r.content.decode("utf-8", "replace"))
        meta = {"title": tr_title(title) if title.isupper() else title, "url": page,
                "doc_type": TUR_TYPE.get(tur, "mevzuat"), "mevzuat_no": no, "tur": tur,
                "tertip": tertip, "selected_by": why}
        m = re.search(r"Resm[îi] Gazete(?: Tarihi)?\s*[:\-]?\s*(?:Tarih\s*:)?\s*(\d{1,2}[./]\d{1,2}[./]\d{4})"
                      r"[^\n]{0,30}?(?:Say[ıi]s?[ıi]?|Sayı)\s*:?\s*(\d+)", text[:3000])
        if m and not row.get("resmiGazeteTarihi"):
            row = dict(row, resmiGazeteTarihi=m.group(1).replace("/", "."), resmiGazeteSayisi=m.group(2))
        if row.get("resmiGazeteTarihi") and row["resmiGazeteTarihi"] != "..":
            meta["resmi_gazete_tarihi"] = row["resmiGazeteTarihi"]
        if row.get("resmiGazeteSayisi"):
            meta["resmi_gazete_sayisi"] = str(row["resmiGazeteSayisi"])
        if save("mevzuat", doc_id, text, meta):
            seen_keys.add(key)


def run_mevzuat():
    M = Mevzuat()
    cands, why = {}, {}
    old = os.path.join(SCRATCH, "mevzuat_candidates.json")  # titles-only cache from a first search pass

    def add(rows, reason, strict=True):
        for r in rows:
            t = re.sub(r"<[^>]+>", "", r["mevAdi"])
            if strict and (not TITLE_OK.search(t) or TITLE_BAD.search(t)):
                continue
            k = (str(r["mevzuatNo"]), int(r["mevzuatTur"]), str(r["mevzuatTertip"]))
            if k not in cands:
                cands[k] = r
                why[k] = reason

    cached = {}
    if os.path.exists(old):
        for k, v in json.load(open(old)).items():
            no, tur, tertip = k.split("|")
            cached[(no, int(tur), tertip)] = {"mevzuatNo": no, "mevzuatTur": int(tur),
                                              "mevzuatTertip": tertip, "mevAdi": v}
        for k, row in cached.items():
            add([row], "cached-search")
    print("mevzuat: core laws")
    for no in CORE_LAWS:
        add(M.search("Kanun", no=no, where="1"), "core-law", strict=False)
    print("mevzuat: core regulations by title")
    for t in ([] if cached else CORE_REG_TERMS):
        for tur in ("TumYonetmelik", "Teblig"):
            add(M.search(tur, term=t), "core-reg:" + t)
    core_keys = list(cands)
    print("mevzuat: topic searches")
    for t in ([] if cached else TOPIC_TERMS):
        for tur in ("TumYonetmelik", "Teblig", "Kanun"):
            add(M.search(tur, term=t), "topic:" + t)
    json.dump({"%s|%s|%s" % k: v for k, v in cands.items()},
              open(os.path.join(SCRATCH, "mevzuat_rows.json"), "w"), ensure_ascii=False, indent=0)
    print("mevzuat candidates:", len(cands), "core:", len(core_keys))
    prio = re.compile(r"belediye|büyükşehir|su ve kanalizasyon|zabıta|itfaiye|otopark|atık|gürültü|"
                      r"mezarlık|evlendirme|kanalizasyon|içme su|ruhsat|asansör|yangın", re.I)
    rest = [k for k in cands if k not in core_keys]
    rest.sort(key=lambda k: (0 if prio.search(re.sub(r"<[^>]+>", "", cands[k]["mevAdi"])) else 1))
    order = core_keys + rest
    for k in order:
        if total_words >= TARGET_WORDS:
            break
        try:
            M.fetch_doc(cands[k], why[k])
        except Blocked:
            skip(MEV, "site blocked client after repeated 403/429; stopped")
            break
        except Exception as e:  # keep going on single failures
            skip("%s#%s" % (MEV, "|".join(map(str, k))), "fetch error: %s" % e)


# ---------------------------------------------------------------- ibb.istanbul
IBB = "https://ibb.istanbul"
IBB_LISTS = [
    "/tum-hizmetler/bilgi-hizmetleri/yonetmelikler/",
    "/tum-hizmetler/bilgi-hizmetleri/kamu-hizmet-standartlari/",
    "/tum-hizmetler/bilgi-hizmetleri/kamu-hizmet-envanteri/",
    "/tum-hizmetler/e-belediye-hizmetleri/e-bilgi/ucret-tarifeleri/2026-ucret-tarifeleri/",
    "/tum-hizmetler/e-belediye-hizmetleri/e-bilgi/ucret-tarifeleri/2025-ucret-tarifeleri/",
    "/tum-hizmetler/e-belediye-hizmetleri/e-bilgi/ucret-tarifeleri/2024-ucret-tarifeleri/",
    "/tum-hizmetler/e-belediye-hizmetleri/e-bilgi/ucret-tarifeleri/2023-ucret-tarifeleri/",
    "/tum-hizmetler/e-belediye-hizmetleri/e-bilgi/ucret-tarifeleri/",
    "/tum-hizmetler/bilgi-hizmetleri/harciraha-esas-otobus-fiyat-listeleri/",
]
IBB_GUIDES = [  # citizen guide HTML pages (text kept only if >= 300 words)
    "/tum-hizmetler/bilgi-hizmetleri/cenaze-islemleri-nasil-yapilir/",
    "/tum-hizmetler/bilgi-hizmetleri/kentsel-donusum-masasi/",
    "/tum-hizmetler/e-belediye-hizmetleri/gelirler-mukellef-rehberi/",
    "/tum-hizmetler/e-belediye-hizmetleri/gelirler-mukellef-rehberi/sikca-sorulan-sorular/",
    "/tum-hizmetler/e-belediye-hizmetleri/gelirler-mukellef-rehberi/ilan-reklam-mukellefleri/",
    "/tum-hizmetler/e-belediye-hizmetleri/gelirler-mukellef-rehberi/diger-mukellefler/",
    "/tum-hizmetler/e-belediye-hizmetleri/gelirler-mukellef-rehberi/odeme-noktalari/",
]


def pdf_doc(source, url, title, doc_type, extra=None, doc_id=None):
    doc_id = doc_id or "%s_%s" % (source, slug(unquote(os.path.basename(urlparse(url).path)).rsplit(".", 1)[0], 80))
    if url in seen_urls or doc_id in seen_ids:
        return
    if NOT_LEGISLATION.search(title):
        skip(url, "not legislation/tariff/standard (title: %s)" % title[:60])
        return
    if os.path.exists(os.path.join(OUT, source, doc_id + ".txt")):
        os.remove(os.path.join(OUT, source, doc_id + ".txt"))  # re-register from disk is not possible without raw; refetch
    r = F.get(url)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        skip(url, "not a PDF / HTTP %d" % r.status_code)
        return
    text, cpp = pdf_to_text(r.content, doc_id[:40])
    if cpp < 50:
        skip(url, "scanned PDF without text layer (%.0f chars/page)" % cpp)
        return
    meta = {"title": title, "url": url, "doc_type": doc_type}
    meta.update(extra or {})
    save(source, doc_id, text, meta)


def doc_type_ibb(list_url, title):
    t = (list_url + " " + title).lower()
    if "tarife" in t or "fiyat" in t:
        return "tarife"
    if "standart" in t:
        return "kamu_hizmet_standardi"
    if "envanter" in t:
        return "kamu_hizmet_envanteri"
    if "yonetmelik" in t or "yönetmelik" in t:
        return "yonetmelik"
    return "diger"


def list_links(url):
    r = F.get(urljoin(IBB, url) if url.startswith("/") else url)
    if r.status_code != 200:
        skip(url, "HTTP %d" % r.status_code)
        return []
    out = []
    page = r.content.decode("utf-8", "replace")  # no charset header: r.text would guess latin-1
    for m in re.finditer(r'<a\b[^>]*href="([^"]+\.(?:pdf|PDF))"[^>]*>(.*?)</a>', page, re.S):
        href = html.unescape(m.group(1))
        title = normalise(re.sub(r"<[^>]+>", " ", html.unescape(m.group(2))))
        title = re.sub(r"\s*[\d.,]+\s*(KB|MB)\s*$", "", title).strip()
        out.append((urljoin(r.url, href), title or os.path.basename(href)))
    return out


def run_ibb():
    r = F.get(IBB + "/robots.txt")
    assert "Disallow: /_nuxt" in r.text and "Allow: /" in r.text, "unexpected robots.txt"
    site = urlparse(IBB).hostname
    for lst in IBB_LISTS:
        print("ibb list", lst)
        year = re.search(r"(20\d\d)-ucret", lst)
        for href, title in list_links(lst):
            if total_words >= TARGET_WORDS:
                return
            if allowed_site(urlparse(href).hostname) != site:
                skip(href, "off-allowlist host")
                continue
            dt = doc_type_ibb(lst, title)
            extra = {"source_page": IBB + lst}
            if year:
                extra["tarife_yili"] = year.group(1)
            did = "ibb_%s_%s" % (year.group(1) if year else dt, slug(title, 60))
            if "kamu-hizmet-standartlari" in lst or "envanteri" in lst:
                did = "ibb_%s_%s" % ("khs" if "standart" in lst else "khe", slug(title, 60))
            if "ucret-tarifeleri/" in lst and not year:
                did = "ibb_tarife_%s" % slug(title, 60)
            try:
                pdf_doc("ibb", href, title, dt, extra, did)
            except Blocked:
                skip(IBB, "site blocked client; stopped")
                return
            except Exception as e:
                skip(href, "fetch error: %s" % e)
    for g in IBB_GUIDES:
        if total_words >= TARGET_WORDS:
            return
        url = IBB + g
        if url in seen_urls:
            continue
        try:
            r = F.get(url)
            if r.status_code != 200:
                skip(url, "HTTP %d" % r.status_code)
                continue
            text = html_to_text(r.content.decode("utf-8", "replace"), only_main=True)
            title = (re.search(r"<title>([^<]*)</title>", r.content.decode("utf-8", "replace")) or [0, g])[1].split("|")[0].strip()
            save("ibb", "ibb_page_" + slug(g.strip("/").split("/")[-1], 60), text,
                 {"title": title, "url": url, "doc_type": "vatandas_rehberi"})
        except Blocked:
            skip(IBB, "site blocked client; stopped")
            return
        except Exception as e:
            skip(url, "fetch error: %s" % e)


# ---------------------------------------------------------------- iski.istanbul
ISKI_API = "https://iskiapi.iski.istanbul"
ISKI_PAGES = ["iski-mevzuati", "hizmet-standartlari"]


def walk(o, acc):
    if isinstance(o, dict):
        if "downloadMedia" in o:
            m = (((o.get("downloadMedia") or {}).get("data") or {}).get("attributes")) or {}
            if m.get("url"):
                acc.append((o.get("title") or m.get("name"), m["url"], m.get("ext", "")))
        for v in o.values():
            walk(v, acc)
    elif isinstance(o, list):
        for v in o:
            walk(v, acc)


def doc_to_text(data, tag):
    p = os.path.join(SCRATCH, "tmp_%s.doc" % tag)
    with open(p, "wb") as f:
        f.write(data)
    try:
        r = subprocess.run(["/usr/bin/textutil", "-convert", "txt", "-encoding", "UTF-8", "-stdout", p],
                           capture_output=True, timeout=120)
        return normalise(r.stdout.decode("utf-8", "replace"))
    finally:
        os.remove(p)


def run_iski():
    for host in ("https://iski.istanbul/robots.txt",):
        r = F.get(host)
        if "Disallow: /" in r.text and "<html" not in r.text[:200].lower():
            skip(host, "robots.txt disallows"); return
    for sl in ISKI_PAGES:
        api = "%s/api/sayfalar?filters%%5Bslug%%5D=%s&populate=deep,6&locale=tr" % (ISKI_API, sl)
        r = F.get(api)
        if r.status_code != 200:
            skip(api, "HTTP %d" % r.status_code)
            continue
        acc = []
        walk(r.json(), acc)
        page_url = "https://iski.istanbul/%s" % ("kurumsal/iski-mevzuati" if sl == "iski-mevzuati" else "abone-hizmetleri/" + sl)
        seen_dl = set()
        for title, rel, ext in acc:
            if rel in seen_dl:
                continue
            seen_dl.add(rel)
            if total_words >= TARGET_WORDS:
                return
            url = ISKI_API + rel
            title = title.strip()
            lt = title.lower()
            dt = "tarife" if "tarife" in lt else ("kamu_hizmet_standardi" if "standart" in lt else "yonetmelik")
            did = "iski_" + slug(title, 70)
            if url in seen_urls or did in seen_ids:
                continue
            if NOT_LEGISLATION.search(title):
                skip(url, "not legislation (title: %s)" % title[:60]); continue
            try:
                if ext.lower() == ".pdf":
                    pdf_doc("iski", url, title, dt, {"source_page": page_url}, did)
                elif ext.lower() in (".doc", ".docx"):
                    rr = F.get(url)
                    if rr.status_code != 200:
                        skip(url, "HTTP %d" % rr.status_code); continue
                    text = doc_to_text(rr.content, did[:40])
                    save("iski", did, text, {"title": title, "url": url, "doc_type": dt, "source_page": page_url})
                else:
                    skip(url, "unsupported file type %s" % ext)
            except Blocked:
                skip("https://iski.istanbul", "site blocked client; stopped"); return
            except Exception as e:
                skip(url, "fetch error: %s" % e)


def collect_html(o, acc):
    """Collect title/content strings (HTML or markdown) from a Strapi component tree."""
    if isinstance(o, dict):
        t = o.get("title")
        if isinstance(t, str) and t.strip() and "__component" not in o:
            acc.append(t.strip())
        c = o.get("content")
        if isinstance(c, str) and c.strip():
            acc.append(html_to_text(c) if "<" in c else c)
        for k, v in o.items():
            if k not in ("content", "title", "downloadMedia", "image", "icon"):
                collect_html(v, acc)
    elif isinstance(o, list):
        for v in o:
            collect_html(v, acc)


def run_iski_services():
    """Citizen service guides (abonelik, tarife, birim fiyat) from the public CMS API."""
    api = "%s/api/hizmetler?populate=deep,4&pagination%%5BpageSize%%5D=100&locale=tr" % ISKI_API
    r = F.get(api)
    if r.status_code != 200:
        skip(api, "HTTP %d" % r.status_code)
        return
    for x in r.json().get("data", []):
        a = x["attributes"]
        if not a.get("publishedAt") or a.get("external"):
            continue
        parts = []
        collect_html(a.get("content") or [], parts)
        text = normalise("\n".join(parts))
        title = a.get("title") or a["slug"]
        url = "https://iski.istanbul/abone-hizmetleri/%s" % a["slug"]
        lt = title.lower()
        dt = "tarife" if ("fiyat" in lt or "ücret" in lt or "uecret" in lt or "tarife" in lt) else "vatandas_rehberi"
        save("iski", "iski_hizmet_" + slug(a["slug"], 70), text,
             {"title": title, "url": url, "doc_type": dt, "source_api": "%s/api/hizmetler/%s" % (ISKI_API, x["id"])})


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    which = args[0] if args else "all"
    if "--max-words" in sys.argv:
        TARGET_WORDS = int(sys.argv[sys.argv.index("--max-words") + 1])
    t0 = time.time()
    scratch = os.environ.get("FETCH_SCRATCH")
    with (nullcontext(scratch) if scratch else tempfile.TemporaryDirectory(prefix="corpus-fetch-")) as SCRATCH:
        os.makedirs(SCRATCH, exist_ok=True)
        for source in PUBLISHERS:
            os.makedirs(os.path.join(OUT, source), exist_ok=True)
        if which in ("mevzuat", "all"):
            run_mevzuat()
        if which in ("ibb", "all"):
            run_ibb()
        if which in ("iski", "all"):
            run_iski()
            run_iski_services()
    print("done in %.0f s, total words %d, docs %d" % (time.time() - t0, total_words, len(manifest)))
