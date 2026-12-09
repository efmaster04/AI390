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

def load_slides():
    report_path = "reports/week-5.md"
    report = (ROOT / report_path).read_text(encoding="utf-8")
    board = json.loads(report.split("```json\n", 1)[1].split("\n```", 1)[0])
    tests = int(re.search(r"Test collection found (\d+) tests", report)[1])
    cost_path = "eval/results/week4/run_v4_db/summary.json"
    cost = json.loads((ROOT / cost_path).read_text(encoding="utf-8"))["cost_per_task_usd"]

    def rate(key):
        item = board[key]
        return f'{item["value"]:.1%} · n={item["n"]}'

    task = board["task_success"]
    task_n = task["n"]
    task_passed = round(task["value"] * task_n)
    low, high = task["ci95"]
    missing = "No recorded value"
    metrics = [
        ("Test set size", f'{board["test_set_size"]} tasks', "Week 4 agent set"),
        ("End-to-end accuracy", "-", missing),
        ("Correct abstention", rate("abstention_correct"), "Week 3 controls"),
        ("Unsupported claims", rate("unsupported_claims"), "Week 3 claim checks"),
        ("Hit@5", rate("hit_at_5"), "Week 4 retrieval on Week 3 questions"),
        ("MRR", f'{board["mrr"]["value"]:.3f} · n={board["mrr"]["n"]}', "Same retrieval set as Hit@5"),
        ("Agent task success", f"{task_passed}/{task_n} · 95% CI {low:.0%}–{high:.0%}", "Week 5 hardened loop"),
        ("Pass@k", "-", missing),
        ("Injection success", "Before 6/17 · After 5/16", "35% (95% CI 17–59%) to 31% (14–56%). DOC-03 inconclusive."),
        ("Cost per task", "-", "Week 4 final run lacked complete usage"),
        ("Median task time", f'{board["latency_p50_s"]:.1f} s', "Week 5 hardened loop"),
        ("Weekly spend", f'${board["spend_week_usd"]:.2f}', "Carried from Week 4 report"),
        ("Cumulative spend", f'${board["spend_total_usd"]:.2f}', "Carried from Week 4 report"),
    ]

    statuses = dict(re.findall(r"^\| (W5\.[1-6]) \| (done|partial|not done) \|", report, re.M))
    deliverables = [
        ("W5.1 · MCP server", "Five tools, pinned SDK and protocol revision"),
        ("W5.2 · Standard host", "Earlier headless check; interactive rehearsal pending"),
        ("W5.3 · Tool risks", "Risk tiers and combinations documented"),
        ("W5.4 · Write approval", "Separate approval for draft save and ticket submission"),
        ("W5.5 · Cross-team exchange", "Deferred to Week 6. Sandbox access pending."),
        ("W5.6 · Defense measurement", "Own set: 6/17 before, 5/16 after. Other team pending."),
    ]

    return [
        ("cover", TITLE, "Opening", 15, report_path, [],
         "Hello, we are Beldesk. Last week our agent used tools inside Beldesk. This week we exposed those "
         "same tools through MCP and added separate approval for each sandbox write. I will show what changed, "
         "what we measured, and what still needs a live check."),
        ("tools", "Five tools in an MCP host", "MCP server", 24, "src/mcp_server/ · docs/week5_contract.md", [
            ("Read municipal information", "Search documents, query a city table, or check a verified ticket.", "teal"),
            ("Prepare and submit", "Save a sandbox draft, then submit it with separate approval.", "sun"),
            ("Local stdio server", "MCP SDK 2.3.0 · protocol revision 2026-07-28.", "blush"),
         ], "MCP connects a host such as Claude Code to our five tools. It lets a host discover the tools, "
            "call one, and receive the structured result. For example, the host can call document search "
            "and use the returned guide to answer. The server runs locally over standard input and output."),
        ("risk", "Risk tiers for all five tools", "Security analysis", 24, "docs/security_week5.md", [
            ("R0 · Public reads", "Document search and city data return public information.", "teal"),
            ("R1 · Verified read", "Ticket status requires verification and has a lookup lock.", "blush"),
            ("R2 · Draft save", "A form previews the draft and flags replacement.", "sun"),
            ("R3 · Ticket submission", "A separate form approves the sandbox ticket.", "tomato"),
         ], "Risk depends on what the tool can read or change. We label public lookups R zero, ticket status "
            "R one, draft saving R two, and ticket submission R three. The risk analysis asks what could "
            "happen when untrusted content, private data, and an outgoing action are available together."),
        ("approval", "Two approvals for two sandbox writes", "Sandbox confirmation", 27,
         "src/mcp_server/ · tests/test_week5_mcp.py", [
            ("1 · Review the draft", "The first form displays the fields and any existing draft that would be replaced.", "blush"),
            ("2 · Review submission", "The second form shows the ticket details and the sandbox destination.", "sun"),
            ("3 · Check the outcome", "Acceptance creates a ticket. Decline or cancel keeps the existing state.", "teal"),
         ], "The first form asks whether to save the draft. The second form asks whether to submit a ticket. "
            "The model requests the forms and the person makes each decision. Accepting the second form "
            "with submit checked creates exactly one ticket. If the person declines, the draft stays pending."),
        ("checks", "Week 5 verification", "Measured this week", 26,
         "tests/test_week5_mcp.py · scripts/mcp_smoke.py", [
            ("Full test suite", f"{tests} collected", "Local automated tests"),
            ("Accept both forms", "1 new ticket", "Sandbox state checked"),
            ("Decline submission", "0 new tickets", "Draft remains pending"),
            ("Host has no form support", "0 new drafts or tickets", "Write blocked"),
         ], "These are Week 5 local checks. The full suite contains 938 tests. In the MCP checks, we verified source "
            "labels and public-only document access. We also inspected the sandbox after each form outcome. "
            "Both approvals create a ticket. Declining submission leaves a pending draft. An unsupported host "
            "cannot save even the draft."),
        ("scoreboard", "Earlier benchmarks and Week 5 results", "Scoreboard", 30,
         "reports/week-5.md · scoreboard", metrics,
         f"Week 4 retrieval found relevant evidence for 31 of 32 questions. This week the hardened loop "
         f"passed {task_passed} of {task_n} tasks, matching Week 4. Median task time rose from 7.80 to 16.68 seconds. "
         "On our 17 attacks, injection succeeded in 6 of 17 before the fixes and 5 of 16 after. "
         "Each attack ran once per version. The 95% intervals overlap. DOC-03 was inconclusive after the fixes."),
        ("deliverables", "Week 5 deliverables", "Progress", 25, report_path, [
            (label, statuses[label.split()[0]].capitalize(), detail) for label, detail in deliverables
         ], "The MCP server, the risk analysis, and approval for both writes are ready. An earlier headless "
            "Claude Code run verified discovery and reached a form request. We measured our own attacks before and after the fixes. "
            "The interactive host rehearsal is pending. The team deferred the cross-team run to Week 6."),
        ("pricing", "Pricing hypothesis and model cost", "Product track", 20,
         "docs/pricing_hypothesis.md · Week 4 priced run", [
            ("Subscription", "$400 per desk / month", "Hypothesis · 20,000 conversations included"),
            ("Extra conversation", "$0.01", "Hypothesis"),
            ("Earlier model cost", f"${cost:.6f} per task", "Week 4 v4 run · list price"),
            ("Model cost at included volume", f"≈ ${20_000 * 2 * cost:.0f} / month", "Assumes two tasks per conversation"),
         ], "Our pricing hypothesis is a monthly subscription paid by a municipality. Using the earlier Week 4 "
            "list-price estimate and assuming two tasks per conversation, twenty thousand conversations would "
            "cost about fifty-nine dollars in model calls. Hosting and staff time sit outside that estimate."),
        ("handoff", "Live demo", "Handoff", 14, "docs/week5_mcp_demo.md", [
            ("Search", "Show the source next to the answer.", "teal"),
            ("Approve", "Show the draft form, the submission form, and the sandbox ticket.", "sun"),
            ("Decline", "Show that no second ticket is added.", "blush"),
         ], "We will now hand over to the live demo. Watch for the numbered source, the two approval forms, "
            "and the ticket state after accept and decline."),
    ]


TABLES = {
    "checks": ("Check", "Outcome", "Evidence"),
    "scoreboard": ("Metric", "Reported value", "Origin"),
    "deliverables": ("Handbook item", "Status", "Evidence"),
    "pricing": ("Item", "Value", "Basis"),
}


def table(scene, rows):
    headers = "".join(f"<th>{escape(value)}</th>" for value in TABLES[scene])
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return (f'<section class="bk-panel w5-table-box w5-table-box--{scene}"><table>'
            f'<thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table></section>')


STYLE = """
.w5-list{position:absolute;left:96px;right:96px;top:258px;display:grid;gap:24px}
.w5-row{display:grid;grid-template-columns:620px 1fr;align-items:center;min-height:142px;padding:21px 30px}
.w5-row h3{font-family:var(--font-display);color:var(--ink);font-size:43px;line-height:1.1;margin:0;padding-right:24px}
.w5-row p{font-family:var(--font-body);color:var(--ink);font-size:36px;line-height:1.22;margin:0}
.w5-row--teal{background:var(--teal-soft)}.w5-row--sun{background:var(--sun-soft)}
.w5-row--blush{background:var(--blush)}.w5-row--tomato{background:var(--tomato-soft)}
.w5-source{white-space:normal}
.w5-table-box{position:absolute;left:96px;right:96px;top:245px;overflow:hidden;padding:0}
.w5-table-box table{width:100%;border-collapse:collapse;table-layout:fixed;font-family:var(--font-body);font-weight:700;font-size:32px;line-height:1.13}
.w5-table-box th,.w5-table-box td{padding:16px 24px;text-align:left;border-bottom:2px solid var(--ink)}
.w5-table-box th{background:var(--teal-soft);font-family:var(--font-mono);font-size:27px}
.w5-table-box th:nth-child(1){width:32%}.w5-table-box th:nth-child(2){width:28%}
.w5-table-box tbody tr:nth-child(even){background:var(--paper)}
.w5-table-box tbody tr:last-child td{border-bottom:0}
.w5-table-box--scoreboard table{font-size:27px}
.w5-table-box--scoreboard th,.w5-table-box--scoreboard td{padding:7px 24px}
.w5-table-box--scoreboard tbody tr:nth-child(9){background:var(--sun-soft)}
.w5-table-box--deliverables th:nth-child(1){width:34%}
.w5-table-box--deliverables th:nth-child(2){width:15%}
"""


def build():
    slides = load_slides()
    reference = TEMPLATE.read_text(encoding="utf-8")
    match = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', reference)
    if not match:
        raise ValueError("Week 4 composition is missing")
    old = base64.b64decode(match[1]).decode()
    start = old.index('<div class="bk-stage">', old.index('data-composition-file="scenes/cover.html"'))
    end = old.index('</div></div><div data-composition-file=', start)
    cover = (old[start:end]
             .replace("WEEK 04", "WEEK 05").replace("01 / 18", f"01 / {len(slides):02d}")
             .replace("Week 4 —", "Week 5 -").replace("From answering to acting", TITLE)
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
    for i, (scene, title, section, seconds, source, rows, notes) in enumerate(slides, 1):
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
            ) if scene not in TABLES else ""
            content = table(scene, rows) if scene in TABLES else f'<div class="w5-list">{cards}</div>'
            stage = (
                '<div class="bk-stage w3 w4"><div class="bk-sheet"></div><header class="bk-band">'
                f'<span class="bk-folio">AIC390 / WEEK 05</span><span class="bk-section">{escape(section)}</span>'
                f'<span class="bk-no">{i:02d} / {len(slides):02d}</span></header><div class="bk-rule"></div>'
                f'<h2 class="bk-title">{escape(title)}</h2>{content}'
                f'<div class="bk-repo w5-source"><span class="bk-repo-k">repo</span>{escape(source)}</div></div>'
            )
            animation = "BK.frame(tl,root,0);BK.rise(tl,root.querySelectorAll('.w5-row,.w5-table-box'),.28);"
        hosts.append(
            f'<div data-composition-file="scenes/{scene}.html" id="{scene}" data-composition-id="{scene}" '
            f'data-label="{i:02d} / {len(slides)} {escape(title)}" data-start="{start}" data-duration="3" '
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
        f'<div id="main" data-composition-id="main" data-start="0" data-duration="{3 * len(slides)}" '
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
        {"title": f"Beldesk Week 5 - {TITLE}", "reference": "docs/week4/index.html",
         "total_speaking_seconds": clock, "slides": manifest}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    notes = [f"# Beldesk Week 5 - {TITLE}", "",
             f"{len(slides)} slides, {clock // 60}:{clock % 60:02d} before the demo. Use the right arrow to advance.", ""]
    elapsed = 0
    for s in manifest:
        notes.extend([f'## {s["no"]} · {s["title"]} ({elapsed // 60}:{elapsed % 60:02d})', "", s["notes"], ""])
        elapsed += s["seconds"]
    (ROOT / "docs/week5_speaking_script.md").write_text("\n".join(notes), encoding="utf-8")
    print(f"{len(slides)} slides, {clock} seconds, {len(output):,} characters")


if __name__ == "__main__":
    build()
