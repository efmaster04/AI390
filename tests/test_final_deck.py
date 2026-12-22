import base64
import json
import re

import pytest

from scripts import build_final_presentation as builder


IDS = "cover system cases uc2 uc1 live uc3 eval security trifecta close".split()


@pytest.fixture(scope="module")
def output(tmp_path_factory):
    out = tmp_path_factory.mktemp("final")
    builder.build(out)
    files = [out / "index.html", out / "deck_manifest.json"]
    first = [f.read_bytes() for f in files]
    builder.build(out)
    assert first == [f.read_bytes() for f in files]
    assert len(first[0]) < 6_000_000
    html, manifest = (v.decode() for v in first)
    inner = base64.b64decode(re.search(r'atob\("([^"]+)"\)', html)[1]).decode()
    assert "/Users/" not in html + manifest + inner
    assert not re.search(r'"notes"\s*:', manifest)
    return html, inner, json.loads(manifest)


def test_slides(output):
    html, inner, manifest = output
    assert [s["id"] for s in manifest["slides"]] == IDS
    assert re.findall(r'data-composition-file="scenes/([^"]+)\.html"', inner) == IDS
    for page in (html, inner):
        config = json.loads(re.search(r'application/hyperframes-slideshow\+json">(.*?)</script>', page)[1])
        assert [s["sceneId"] for s in config["slides"]] == IDS
        assert all("notes" not in s for s in config["slides"])
        for value in ("14/26", "80/104", "YV-2026-000013", "IN-02", "112"):
            assert value in page
    for slide in manifest["slides"]:
        assert slide["source"]
        for item in slide["numbers"]:
            assert item["value"] and (builder.ROOT / item["source"]).exists()


def test_limits(output):
    _, inner, _ = output
    evaluation = inner.split('id="eval"', 1)[1].split('id="security"', 1)[0]
    assert "not measured on this set" in evaluation
    final, prior, baseline = re.findall(r"<tr>(.*?)</tr>", evaluation)[1:]
    assert "14/26 (pass^4)" in final and "80/104" in final and "pass^5" not in final
    assert "24/26 (pass^5)" in prior and "Bound only" in baseline
    uc1 = inner.split('id="uc1"', 1)[1].split('id="live"', 1)[0]
    assert all(x in uc1 for x in ("mechanical only", "not met as written", "Only UC2", "112"))


def test_missing_evidence(monkeypatch):
    read = builder.text
    monkeypatch.setattr(builder, "text", lambda src: "" if src == builder.RESULTS else read(src))
    with pytest.raises(builder.EvidenceError, match=builder.RESULTS):
        builder.slides()
