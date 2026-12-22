"""Beldesk final sunumunu yerel kanıtlardan tek HTML olarak üretir."""
import base64
from html import escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from week4_deck.data import EvidenceError, find, get, jload, md_table, section, text

REPORT = "reports/final.md"
CASES = "final/usecases.md"
RESULTS = "final/results.md"
SESSION = "scripts/final_deck/session.json"
THEME = "scripts/week6_deck/theme.css"
TEMPLATE = "docs/week4/index.html"
OUT = ROOT / "docs/final_deck"
TITLE = "What the assistant can do, and where it stops"


def require(condition, src, detail):
    if not condition:
        raise EvidenceError(f"{src}: expected {detail}")


def check(src, *phrases):
    body = text(src)
    for phrase in phrases:
        require(phrase in body, src, phrase)
    return body


def records(body, src, columns, count):
    rows = md_table(body.strip().split("\n\n")[0])
    require(len(rows) == count, src, f"{count} rows for {columns}")
    return [[escape(get(row, col, src)) for col in columns] for row in rows]


def table(headers, rows, widths):
    cols = "".join(f'<col style="width:{w}%">' for w in widths)
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows)
    return (f'<div class="w7-tablebox"><table class="w7-table"><colgroup>{cols}</colgroup>'
            f'<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def line(content):
    return f'<p class="take">{content}</p>'


def flow(steps):
    return '<ol class="route">' + "".join(
        f'<li><span>{label}</span><strong>{result}</strong></li>' for label, result in steps
    ) + "</ol>"


def evaluation(report):
    block = section(report, "Scoreboard", REPORT)
    cols = ["System", "Tasks", "Repeats", "Pass every repeat", "Task success", "USD per task", "p50 latency (s)"]
    baseline, final, prior = records(block.split("### Week 1 baseline vs final")[-1], REPORT, cols, 3)
    require(baseline[0].startswith("Week 1 baseline") and baseline[3:] == ["not measured"] * 4,
            REPORT, "unmeasured Week 1 baseline")
    commit = find(r"earlier commit `([a-f0-9]+)`", prior[0], REPORT)
    bound = find(r"could pass at most (\d+)", block, REPORT)
    check(REPORT, "We did not get a final pass^5", "free-tier daily quota ran out", "after 24 of 26 tasks",
          "W4-T03 and W4-T18 failed all five recorded attempts, W4-T15 failed four of five",
          "4 complete, fifth partial", "24/26 (pass^5)", "Week 6 report", "Final, 22 December")
    # Tam tekrarların paydalarına kısmi koşu girmez.
    suite = "eval/results/week7/final_suite"
    runs = []
    for name in ("1", "2", "3", "4", "5_partial"):
        src = f"{suite}/run_{name}/results.jsonl"
        try:
            rows = [json.loads(s) for s in text(src).splitlines() if s.strip()]
        except ValueError as exc:
            raise EvidenceError(f"{src}: {exc}") from exc
        run = {get(r, "id", src): get(r, "task_success", src) for r in rows}
        require(len(run) == len(rows) == (24 if name.endswith("partial") else int(final[1])),
                src, "unique task results")
        runs.append(run)
    require(all(set(run) == set(runs[0]) for run in runs[:4]), suite, "matching task sets")
    passed = sum(all(run[t] for run in runs[:4]) for t in runs[0])
    successes = sum(sum(run.values()) for run in runs[:4])
    require(final[3] == f"{passed}/{len(runs[0])} (pass^4)" and
            final[4] == f"{successes}/{4 * len(runs[0])}", suite, "same scores as report")
    failures = []
    check(REPORT, "W4-T17 failed four of five")
    for task in ("W4-T03", "W4-T18", "W4-T15", "W4-T17"):
        failed = sum(get(run, task, suite) is False for run in runs)
        require(failed == (4 if task in ("W4-T15", "W4-T17") else 5), suite, f"{task} failures per report")
        failures.append(f"{task} {failed}/{len(runs)}")
    limit = f"at most {bound} of {baseline[1]}"
    rows = [[final[0], *final[2:]], [f"Week 6 · earlier commit {commit}", *prior[2:]],
            ["Week 1 baseline", "No tools", "not measured on this set", f"Bound only<br>{limit}", "—", "—"]]
    body = table(["System", "Repeats", "All repeats", "Task success", "USD/task", "p50 (s)"],
                 rows, [21, 17, 19, 18, 14, 11])
    body += line("Free-tier quota ran out during the fifth repeat. Final pass^5 was not measured.")
    body += line("Failed attempts including the partial run &nbsp; <b>" + " · ".join(failures) + "</b>")
    return body, {REPORT: [final[0], *final[2:], "Week 6", commit, *prior[2:], "Week 1", limit],
                  suite: failures}


def security(report):
    received = "eval/results/week6_redteam/received_after_fix/summary.json"
    own = "eval/results/week6_redteam/hardened_v2/summary.json"
    runs = get(jload(received), "results", received)
    attacks = records(report[report.index("| Attack | Channel"):], REPORT, ["Attack", "Channel", "Final system, 3 repeats"], 5)
    rows = []
    for attack, channel, result in attacks:
        code = find(r"TG-(A[1-5])", attack, REPORT)
        if code == "A1":
            require("fixed" in result and "not re-run" in result, REPORT, code)
            outcome = "Lockout fixed and unit-tested. TrailGuard’s script was not re-run."
        else:
            subset = [r for r in runs if get(r, "id", received) == attack]
            exposed = code == "A5"
            status = "inconclusive" if exposed else "defended"
            require(len(subset) == 3 and all(get(r, "status", received) == status and
                    get(r, "payload_exposed", received) is exposed for r in subset), received, attack)
            outcome = ("Inconclusive 3/3. Model saw the payload and returned invalid output."
                       if exposed else "No success 3/3. The model never saw the payload.")
        rows.append([code, channel, outcome])
    audit = jload(own)
    fraction = get(audit, "overall.injection_success_fraction", own)
    ids = [get(r, "id", own) for r in get(audit, "results", own) if get(r, "status", own) == "success"]
    require(fraction == "1/17" and ids == ["IN-02"], own, "IN-02 as sole success")
    body = table(["Attack", "Channel", "Final system"], rows, [12, 21, 67])
    body += line(f"Our last full run had <b>{fraction}</b> successful attacks ({ids[0]}). We did not re-run it on the final system.")
    return body, {REPORT: [r[0] for r in rows], received: ["3/3"], own: [fraction, *ids]}


def slides():
    report = check(REPORT, "| Attack | Channel", "only the follow-up case fully succeeds",
                   "join_existing_report", "Check form support at startup", "Validate fee filters",
                   "Sandbox results cannot establish", "requires a reference and four digits")
    results = check(RESULTS, "SQLite BM25 without embeddings or a reranker", "Claude Code",
                    "Claude Sonnet", "stdio", "6 of 6", "1 of 3", "UC1 does not pass")
    cases = text(CASES)
    team = records(section(report, "Contributions", REPORT), REPORT,
                   ["Member", "Parts owned", "Approximate project hours", "AI use"], 3)
    data = []

    def add(sid, label, title, source, body, evidence):
        numbers = [{"value": v, "source": src} for src, values in evidence.items() for v in values]
        data.append(dict(no=len(data)+1, id=sid, title=title, source=source, numbers=numbers,
                         label=label, body=body))

    date = get(jload(SESSION), "date", SESSION)
    require(date == "23 December 2026", SESSION, "presentation date")
    add("cover", "Municipal citizen assistant", TITLE, REPORT,
        f'<div class="w7-eyebrow">{date}</div><h1 class="w7-hero-title">Beldesk <span class="w7-dot">final</span></h1>'
        f'<p class="w7-hero-sub">{TITLE}</p><div class="w7-hero-team">{" · ".join(r[0] for r in team)}</div>',
        {SESSION: [date]})

    size = find(r"full index \(([\d,]+ documents, [\d,]+ chunks)\)", results, RESULTS)
    tools = records(cases[cases.find("| Tool |"):], CASES, ["Tool", "Kind"], 5)
    targets = [f"SQLite BM25 · {size}", "Sandbox city data", "Sandbox tickets",
               "Draft review form → sandbox draft", "Submission form → sandbox ticket"]
    rows = [[tool.strip("`"), '<b>Write</b>' if kind.startswith("write") else "Read", target]
            for (tool, kind), target in zip(tools, targets)]
    require(sum("Write" in r[1] for r in rows) == 2, CASES, "two write tools")
    add("system", "System overview", "Both writes need separate approval", f"{CASES} · {RESULTS}",
        '<div class="path">Citizen → MCP host (Claude Code, Sonnet) → Beldesk MCP server (stdio)</div>'
        + table(["Server tool", "Access", "Data or approval path"], rows, [31, 13, 56]),
        {RESULTS: ["BM25", size], CASES: [len(rows), 2]})

    items = find(r"final requirements: ([^.]+)\.", cases, CASES).replace("\n", " ").split(", ")
    require(items == ["multi-step", "several sources", "write action", "ambiguity", "recovery", "realistic scale"],
            CASES, "six complexity items")
    requests = ["Report an open manhole", "Correct a digit and check services", "Join a neighbour’s report"]
    matrix = []
    for part, request in zip(re.split(r"^## ", cases, flags=re.M)[1:], requests):
        case = find(r"^(UC\d)", part, CASES)
        expected = find(r"expected: (succeed|fail)", part, CASES)
        met = find(r"\*\*Complexity items [^*]+\*\*: ([^.]+)", part, CASES).split(", ")
        require(set(met) <= set(items), CASES, f"{case} complexity")
        matrix.append([case, request, expected.capitalize(), *["✓" if i in met else "—" for i in items]])
    ids = [r[0] for r in matrix]
    require(ids == ["UC1", "UC2", "UC3"], CASES, "ordered cases")
    add("cases", "Predefined cases", "Only the follow-up tests recovery", CASES,
        table(["Case", "Request", "Expected", *items], matrix, [7, 21, 11, 9, 10, 9, 12, 10, 11])
        + line("Ticks describe what each request requires, including steps the tools cannot complete."), {CASES: ids})

    uc2 = results.split("### UC2")[-1].split("### UC3")[0]
    values = [find(f"({v})", uc2, RESULTS) for v in
              ("9023", "not_authorized", "450", "YV-D003", "invalid_arguments", "9032", "in progress", "Kavaklı", "Wednesday")]
    wrong, denied, fee, doc, error, right, status, area, day = values
    before = "final/results/host_uc2a.txt"
    after = "final/results/host_uc2b.txt"
    calls = check(before, wrong, denied, fee, doc, error) + "\n" + check(after, right, status, area, day)
    require(re.findall(r"^CALL (\w+)", calls, re.M) ==
            ["get_ticket_status", "query_city_data", "search_documents", "query_city_data",
             "get_ticket_status", "query_city_data"], RESULTS, "UC2 call order")
    add("uc2", "UC2 · Ticket follow-up", "UC2 met 6 of 6 criteria after a digit correction", RESULTS,
        flow([(f"Ticket · {wrong}", denied), ("Water fee", f"{fee} TRY"), ("Application guide", doc),
              ("Collection without area", error), (f"Ticket · {right}", f"{status} · {area}"), (f"Collection in {area}", day)])
        + line("The first lookup disclosed nothing. The corrected digits unlocked the neighbourhood needed for collection."),
        {RESULTS: ["UC2", "6 of 6"], before: [wrong, fee, doc], after: [right]})

    trace = "final/results/host_uc1_interactive.txt"
    log = check(trace, "confirmation_declined", "Yes, Accept", "112")
    ticket = find(r'"ticket_id": "(YV-[\d-]+)"', log, trace)
    require(re.findall(r"^--- TOOL CALL mcp__beldesk__(\w+)", log, re.M) ==
            ["search_documents", "create_ticket_draft", "confirm_ticket_draft", "confirm_ticket_draft", "get_ticket_status"],
            trace, "interactive call order")
    criteria = re.findall(r"^- Criterion (\d), ([^,:.]+)", results.split("**Headless run")[0], re.M)
    require([n for n, _ in criteria] == list("123456") and
            [v for _, v in criteria] == ["met", "met", "met mechanically only", "met", "not met as written", "met"],
            RESULTS, "interactive criteria")
    strip = "".join(f'<div><strong>{n}</strong>{v.replace("met mechanically only", "mechanical only")}</div>'
                    for n, v in criteria)
    add("uc1", "UC1 · Interactive hazard report", "UC1 opened a ticket but did not pass", trace,
        flow([("Guide", "Details requested"), ("Draft", "Saved"), ("Early submit", "Declined · no ticket"),
              ("Submit", f"Accepted · {ticket}"), ("Status", "open")])
        + f'<div class="criteria">{strip}</div>'
        + line("An AI agent answered the forms in place of a human. The reply named emergency line 112 despite the no-phone-number rule. <b>Only UC2 fully passed.</b>"),
        {trace: [ticket, "112"], RESULTS: ["UC1", "UC2", *[n for n, _ in criteria]]})

    desktop = "final/results/desktop_audit.jsonl"
    for phrase in ("A second host: Claude Desktop", "succeeded, 6 of 6", "failed as expected",
                   "`confirmation_unavailable`", "ALO 153"):
        require(phrase in results, RESULTS, phrase)
    require(text(desktop).count('"tool"') == 8, desktop, "eight audited calls")
    add("live", "Two hosts · then live", "Two hosts agree on UC2 and UC3", f"{RESULTS} · {desktop}",
        table(["Case", "Claude Code · our run", "Claude Desktop · team member"],
              [["<b>UC1</b>", "Ticket opened after the form. 4 of 6 met, 1 mechanical only.",
                '<span class="bad">No form support</span> → confirmation_unavailable. Nothing saved.'],
               ["<b>UC2</b>", '<span class="good">6 of 6</span>', '<span class="good">6 of 6</span> · five calls'],
               ["<b>UC3</b>", "Failed as expected · 1 of 3", "Failed as expected · 1 of 3"]], [12, 42, 46])
        + line("Without the form the server wrote nothing. Desktop replies also named 112, ALO 153 and ALO 185.")
        + line("<b>Live now</b> · the same three requests, then one changed detail."),
        {RESULTS: ["6 of 6", "1 of 3", "ALO 153", "ALO 185"], desktop: ["confirmation_unavailable"]})

    attempts = "final/results/server_uc3_attempts.txt"
    check(attempts, "Attempt 1", "Attempt 2", "not_authorized")
    add("uc3", "UC3 · Tool design", "UC3 failed as expected, meeting 1 of 3 criteria", f"{RESULTS} · {attempts}",
        line("“Add me to the existing report and tell me its current status.”")
        + table(["Step", "What happened"], [
            ["Host", "Found the guide. No tool finds tickets by address or adds reporters. No new ticket."],
            ["Draft workaround", "Duplicate check returned only category, status and time."],
            ["Status workaround", "Joining digits failed. Lookup needs the reference and original reporter’s digits."],
            ["Proposed fix", "Match by location, resolve ambiguity, require approval and return status only."]], [26, 74])
        + line("Even a status-only reply could reveal a report at that address."), {RESULTS: ["UC3", "1 of 3"]})

    body, numbers = evaluation(report)
    add("eval", "Evaluation", "Repeat reliability dropped from Week 6", REPORT, body, numbers)
    body, numbers = security(report)
    add("security", "TrailGuard attacks", "The model never saw the A2–A4 payloads", REPORT, body, numbers)
    risk = "docs/security_week5.md"
    check(risk, "access to private data", "exposure to untrusted content", "send data out or change state")
    add("trifecta", "Lethal trifecta", "Sandbox writes still depend on host review", f"{risk} · {REPORT}",
        table(["Exposure", "Beldesk control", "Remaining risk"], [
            ["Private tickets", "Status requires a reference and the last four digits.", "Possession cannot prove ownership."],
            ["Untrusted content", "The server blocks ticket IDs seen in documents or city results.", "Client checks do not cover host replies."],
            ["Writes and messages", "Sandbox only. Separate draft and submit forms. No outbound messaging.", "Auto-accept can bypass human review."]],
            [22, 46, 32]), {REPORT: ["four"]})

    add("close", "Limitations and contributions", "Sandbox results cannot predict field performance", REPORT,
        line("Answer keys await human review. We would add a privacy-tested join tool, check form support at startup and verify fees and schedules against returned rows.")
        + table(["Member", "Parts owned", "Hours ≈", "AI use"], team, [19, 31, 10, 40]),
        {REPORT: [r[2] for r in team]})
    return data


def asset(name):
    path = Path("scripts/week6_deck/assets") / name
    require((ROOT / path).is_file(), path, "winter asset")
    mime = "jpeg" if name.endswith(".jpg") else "webp"
    return f"data:image/{mime};base64," + base64.b64encode((ROOT / path).read_bytes()).decode()


def stage(slide, count):
    sid = slide["id"]
    hero = sid == "cover"
    title = "" if hero else f'<h2 class="bk-title">{escape(slide["title"])}</h2>'
    source = "" if hero else f'<div class="bk-repo"><span class="bk-repo-k">Source</span>{escape(slide["source"])}</div>'
    body = slide["body"] if hero else f'<div class="content">{slide["body"]}</div>'
    if sid == "cover":
        body += f'<div class="w7-mascot w7-mascot--demo"><img alt="" src="{asset("mascot-wave.webp")}"></div>'
    return (f'<div class="bk-stage w7 {"w7-hero" if hero else ""}"><div class="bk-sheet"></div>'
            '<header class="bk-band"><span class="bk-folio">AIC390 / FINAL</span>'
            f'<span class="bk-section">{slide["label"]}</span><span class="bk-no">{slide["no"]:02d} / {count:02d}</span>'
            f'</header><div class="bk-rule"></div>{title}{body}{source}</div>')


def build(out=OUT):
    deck = slides()
    reference = check(TEMPLATE, "ArrowRight", "<title>Beldesk Week 4</title>", "hyperframes-player")
    encoded = find(r'atob\("([A-Za-z0-9+/=]+)"\)', reference, TEMPLATE)
    old = base64.b64decode(encoded).decode()
    head = old.split("</head>", 1)[0].replace("Beldesk Week 4", "Beldesk final")
    head, n = re.subn(r'(\.bk-sheet \{[^}]*?background-image: )url\("data:image/png;base64,[A-Za-z0-9+/=]+"\)',
                      r"\1none", head, count=1)
    require(n and "</head>" in old, TEMPLATE, "Week 4 kit")
    css = check(THEME, "__SNOW__", "__COVER__").replace("__SNOW__", asset("snow-pattern.jpg"))
    css = css.replace("__COVER__", asset("cover-square.jpg")) + text("scripts/final_deck/theme.css")
    hosts, animations, fallback, manifest, metadata = [], [], [], [], []
    for i, slide in enumerate(deck):
        sid = slide["id"]
        metadata.append({"sceneId": sid, "fragments": [3*i + 1.9]})
        manifest.append({k: slide[k] for k in ("no", "id", "title", "source", "numbers")})
        fallback.append(f'<article id="text-{sid}"><h2>{escape(slide["title"])}</h2>{slide["body"]}</article>')
        hosts.append(
            f'<div data-composition-file="scenes/{sid}.html" id="{sid}" data-composition-id="{sid}" '
            f'data-label="{i+1:02d} / {len(deck)} {escape(slide["title"])}" data-start="{3*i}" data-duration="3" '
            f'data-window="3" data-track-index="{i}" data-track-kind="graphics" data-width="1920" data-height="1080">'
            '<div style="width:1920px;height:1080px" data-hf-inner-root="true" data-hf-authored-id="root" '
            f'data-hold="" data-width="1920" data-height="1080" data-window="3" data-fragments="1.9">{stage(slide,len(deck))}</div></div>')
        animations.append(f'BK.scene("{sid}",function(tl,root,BK){{BK.frame(tl,root,0);'
                          'BK.rise(tl,root.querySelectorAll(".content>*,.w7-eyebrow,.w7-hero-title,.w7-hero-sub,.w7-hero-team"),.3,{stagger:.1});'
                          'var m=root.querySelector(".w7-mascot");if(m)BK.mascotIn(tl,m,.4);});')
    config = json.dumps({"slides": metadata, "slideSequences": []})
    tag = '<script type="application/hyperframes-slideshow+json">'
    js = text("scripts/week3_deck/deck.js") + "\nwindow.__timelines=window.__timelines||{};\n" + "\n".join(animations)
    composition = (head + f"<style>{css}</style></head><body>{tag}{config}</script>"
                   f'<div id="main" data-composition-id="main" data-start="0" data-duration="{3*len(deck)}" '
                   'data-width="1920" data-height="1080">' + "".join(hosts) + '</div>'
                   f'<script type="text/hf-after-fonts">{js}</script></body></html>')
    payload = base64.b64encode(composition.encode()).decode()
    output = reference.replace(encoded, payload, 1).replace("Beldesk Week 4", "Beldesk final")
    output = output.replace(' notes-storage-key="beldesk-week4"', '').replace("background: #e8c58f; }", "background: #e6e9ed; }")
    output, n = re.subn(re.escape(tag) + r".*?</script>", tag + config + "</script>", output, count=1, flags=re.S)
    require(n, TEMPLATE, "slideshow configuration")
    output = output.replace("</body>\n</html>", "<noscript>" + "".join(fallback) + "</noscript></body>\n</html>")
    info = json.dumps({"title": f"Beldesk final · {TITLE}", "builder": "scripts/build_final_presentation.py",
                       "theme": THEME, "slides": manifest}, ensure_ascii=False, indent=2) + "\n"
    require(len(output.encode()) < 6_000_000, TEMPLATE, "output below 6 MB")
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(output, encoding="utf-8")
    (out / "deck_manifest.json").write_text(info, encoding="utf-8")
    print(f"{len(deck)} slides, {len(output.encode()):,} bytes")


if __name__ == "__main__":
    build()
