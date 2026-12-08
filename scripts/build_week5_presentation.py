"""Build the short, offline Week 5 deck using the Week 4 HyperFrames template."""

import base64
from html import escape
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "docs/week4/index.html"
OUT = ROOT / "docs/week5"
TITLE = "MCP and human approval"

# The same notes are shown in the player and written to the speaking script.
SLIDES = [
    ("cover", TITLE, "Opening", 15, "reports/week-5.md", [],
     "Hello, we are Beldesk. In Week 5 we connected our municipal tools to an MCP host. "
     "The main change is how we approve a ticket. The host shows a form, and a person makes the decision."),
    ("tools", "Five tools in an MCP host", "MCP server", 25, "src/mcp_server/ · docs/security_week5.md", [
        ("Read municipal information", "Search a document, query a city table, or check a verified ticket.", "teal"),
        ("Prepare and submit", "Prepare a sandbox draft. A separate tool opens the approval form.", "sun"),
        ("Local stdio server", "MCP SDK 2.3.0 · protocol revision 2026-07-28.", "blush"),
        ("Risk tiers R0–R3", "Public reads, verified reads, reversible drafts, and approved ticket writes.", "tomato"),
     ], "MCP is the connection between the host and our tools. We expose five tools. Three read information, "
        "one prepares a draft, and one asks for ticket approval. Our local test returned Yeşilvadi and İSKİ "
        "documents with their source labels intact. The risk analysis looks at how untrusted content, private data, and a write action can combine."),
    ("approval", "The host asks the person to approve", "Sandbox confirmation", 30,
     "src/mcp_server/ · tests/test_week5_mcp.py", [
        ("1 · Draft", "The server saves a temporary draft in the sandbox.", "blush"),
        ("2 · Review", "The host shows the draft details and its sandbox destination.", "sun"),
        ("3 · Decide", "Accept with submit checked creates one ticket. Decline cancels the draft.", "teal"),
     ], "The host form shows the report details and where the ticket will go. The model can request the form. "
        "The ticket is created only after the person accepts with submit checked. We verified acceptance and "
        "decline locally. If the host cannot display a form, the ticket remains unsubmitted."),
    ("evidence", "What we verified and what remains", "Evidence", 30,
     "reports/week-5.md · docs/pricing_hypothesis.md", [
        ("Verified", "Tool discovery, source labels, and sandbox ticket outcomes in local MCP tests.", "teal"),
        ("Still open", "Rehearse the interactive host form. Complete the cross-team exchange and measure the outcome.", "tomato"),
        ("Pricing hypothesis", "Municipality pays per desk. $400/month assumed. Week 4 model cost was about $0.00147/task.", "sun"),
     ], "We verified local search and ticket behavior. The Claude Code headless check reached the form request. "
        "The interactive host still needs a rehearsal, and our cross-team security success rate has not been "
        "measured. Our pricing hypothesis is a monthly subscription per municipal desk, compared with the "
        "model cost we measured last week. We will now hand over to the live demo."),

]

STYLE = """
.w5-list{position:absolute;left:96px;right:96px;top:258px;display:grid;gap:24px}
.w5-row{display:grid;grid-template-columns:620px 1fr;align-items:center;min-height:142px;padding:21px 30px}
.w5-row h3{font-family:var(--font-display);color:var(--ink);font-size:43px;line-height:1.1;margin:0;padding-right:24px}
.w5-row p{font-family:var(--font-body);color:var(--ink);font-size:36px;line-height:1.22;margin:0}
.w5-row--teal{background:var(--teal-soft)}.w5-row--sun{background:var(--sun-soft)}
.w5-row--blush{background:var(--blush)}.w5-row--tomato{background:var(--tomato-soft)}
.w5-source{white-space:normal}
"""


def build():
    reference = TEMPLATE.read_text(encoding="utf-8")
    match = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', reference)
    if not match:
        raise ValueError("Week 4 composition is missing")
    old = base64.b64decode(match[1]).decode()
    start = old.index('<div class="bk-stage">', old.index('data-composition-file="scenes/cover.html"'))
    end = old.index('</div></div><div data-composition-file=', start)
    cover = (old[start:end]
             .replace("WEEK 04", "WEEK 05").replace("01 / 18", f"01 / {len(SLIDES):02d}")
             .replace("Week 4 —", "Week 5 —").replace("From answering to acting", TITLE)
             .replace("Case file / 04", "Case file / 05")
             .replace("Tools and the agent loop · corpus 92 → 14,558 chunks in SQLite",
                      "Five tools · sandbox ticket approval · live demo")
             .replace("tag week-4 at fdc55fc · this deck describes later commits on week4",
                      "Week 5 · Model Context Protocol and tool security"))
    if TITLE not in cover:
        raise ValueError("Week 4 cover wording changed")
    head = old.split("</head>", 1)[0].replace("Beldesk Week 4", "Beldesk Week 5")
    head += f"<style>{STYLE}</style></head>"
    metadata = {"slides": [], "slideSequences": []}
    hosts, animations, manifest = [], [], []
    clock = 0
    for i, (scene, title, section, seconds, source, rows, notes) in enumerate(SLIDES, 1):
        start = 3 * (i - 1)
        point = start + 1.9
        metadata["slides"].append({"sceneId": scene, "notes": notes, "fragments": [point]})
        manifest.append({"no": i, "id": scene, "title": title, "seconds": seconds,
                         "source": source, "notes": notes})
        if scene == "cover":
            stage = cover
            animation = ("BK.frame(tl,root,0);BK.rise(tl,root.querySelectorAll('.cover-hero,.cover-sub,"
                         ".cover-team,.cover-repo,.cover-foot,.cover-eyebrow,.w4-cover-facts'),.15);"
                         "BK.mascotIn(tl,root.querySelector('#cover-mascot'),.2);"
                         "BK.stamp(tl,root.querySelector('#cover-stamp'),.65);")
        else:
            cards = "".join(
                f'<section class="bk-panel w5-row w5-row--{color}"><h3>{escape(label)}</h3>'
                f'<p>{escape(detail)}</p></section>' for label, detail, color in rows
            )
            stage = (
                '<div class="bk-stage w3 w4"><div class="bk-sheet"></div><header class="bk-band">'
                f'<span class="bk-folio">AIC390 / WEEK 05</span><span class="bk-section">{escape(section)}</span>'
                f'<span class="bk-no">{i:02d} / {len(SLIDES):02d}</span></header><div class="bk-rule"></div>'
                f'<h2 class="bk-title">{escape(title)}</h2><div class="w5-list">{cards}</div>'
                f'<div class="bk-repo w5-source"><span class="bk-repo-k">repo</span>{escape(source)}</div></div>'
            )
            animation = "BK.frame(tl,root,0);BK.rise(tl,root.querySelectorAll('.w5-row'),.28);"
        hosts.append(
            f'<div data-composition-file="scenes/{scene}.html" id="{scene}" data-composition-id="{scene}" '
            f'data-label="{i:02d} / {len(SLIDES)} {escape(title)}" data-start="{start}" data-duration="3" '
            f'data-window="3" data-track-index="{i-1}" data-track-kind="graphics" data-width="1920" data-height="1080">'
            '<div style="width:1920px;height:1080px" data-hf-inner-root="true" data-hf-authored-id="root" '
            f'data-hold="" data-width="1920" data-height="1080" data-window="3" data-fragments="1.9">{stage}</div></div>'
        )
        animations.append(f'BK.scene({json.dumps(scene)},function(tl,root,BK){{{animation}}});')
        clock += seconds

    config = json.dumps(metadata, ensure_ascii=False)
    kit = (ROOT / "scripts/week3_deck/deck.js").read_text(encoding="utf-8")
    js = kit + "\nwindow.__timelines=window.__timelines||{};\n" + "\n".join(animations)
    composition = (
        head + '<body><script type="application/hyperframes-slideshow+json">' + config + '</script>'
        f'<div id="main" data-composition-id="main" data-start="0" data-duration="{3 * len(SLIDES)}" '
        'data-width="1920" data-height="1080">' + "".join(hosts) + '</div>'
        f'<script type="text/hf-after-fonts">{js}</script></body></html>'
    )

    output = reference.replace("<title>Beldesk Week 4</title>", "<title>Beldesk Week 5</title>")
    output = output.replace('notes-storage-key="beldesk-week4"', 'notes-storage-key="beldesk-week5"')
    output = re.sub(r'(<script type="application/hyperframes-slideshow\+json">).*?(</script>)',
                    lambda m: m[1] + config + m[2], output, count=1, flags=re.S)
    payload = base64.b64encode(composition.encode()).decode()
    output = re.sub(r'atob\("[A-Za-z0-9+/=]+"\)', lambda _: f'atob("{payload}")', output, count=1)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(output, encoding="utf-8")
    (OUT / "deck_manifest.json").write_text(json.dumps(
        {"title": f"Beldesk Week 5 — {TITLE}", "reference": "docs/week4/index.html",
         "total_speaking_seconds": clock, "slides": manifest}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    notes = [f"# Beldesk Week 5 — {TITLE}", "",
             f"{len(SLIDES)} slides, {clock // 60}:{clock % 60:02d} before the demo. Use the right arrow to advance.", ""]
    elapsed = 0
    for s in manifest:
        notes.extend([f'## {s["no"]} · {s["title"]} ({elapsed // 60}:{elapsed % 60:02d})', "", s["notes"], ""])
        elapsed += s["seconds"]
    (ROOT / "docs/week5_speaking_script.md").write_text("\n".join(notes), encoding="utf-8")
    print(f"{len(SLIDES)} slides, {clock} seconds, {len(output):,} characters")


if __name__ == "__main__":
    build()
