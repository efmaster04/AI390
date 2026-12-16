"""Build the Week 6 deck: winter theme on the Week 4 HyperFrames template.

Same pipeline as scripts/build_week5_presentation.py (Week 4 player, kit CSS, fonts and motion helpers),
with a white/red theme (scripts/week6_deck/theme.css) and the images in scripts/week6_deck/assets/.
Every number is read at build time from a repository file (helpers from scripts/week4_deck/data.py);
a value that does not exist yet is shown as a "to be measured" placeholder, never typed in.

Data files that the team edits and then reruns this script:
  scripts/week6_deck/redteam_received.json  slide 5 (the other team's W5.6 attacks on us)
  scripts/week6_deck/defence_status.json    slide 6 (after-fix numbers of our own audit)
  scripts/week6_deck/failures.json          slide 8 (top failures of the week)

Usage: .venv/bin/python scripts/build_week6_presentation.py
"""
from __future__ import annotations

import base64
from html import escape
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from week4_deck.data import (EvidenceError, jload, md_table, plain, scoreboard_block,  # noqa: E402
                             section, text)

TEMPLATE = ROOT / "docs/week4/index.html"
DECK = ROOT / "scripts/week6_deck"
ASSETS = DECK / "assets"
OUT = ROOT / "docs/week6"
TITLE = "Holding the line under attack"
BEFORE_COMMIT, AFTER_COMMIT = "3bc7a8a", "f646abe"   # demo sign-in before / after hardening
TEAM = ("Efe İncirci", "Doruk Kal", "Tarık Edip Yenikomşu")
TBM = "to be measured"


# ------------------------------------------------------------------ evidence
def git_show(commit, path):
    try:
        return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise EvidenceError(f"cannot read {path} at {commit}: {exc}") from exc


def grab(pattern, txt, src):
    m = re.search(pattern, txt, re.M)
    if not m:
        raise EvidenceError(f"{src}: pattern not found: {pattern}")
    return m.group(1)


def seconds(expr):
    """'3600' or '8 * 3600' -> int (digits and '*' only)."""
    if not re.fullmatch(r"[\d\s*]+", expr):
        raise EvidenceError(f"unexpected constant expression: {expr}")
    out = 1
    for part in expr.split("*"):
        out *= int(part)
    return out


def demo_login():
    src_after = f"tools/demo/server.py @ {AFTER_COMMIT}"
    after = git_show(AFTER_COMMIT, "tools/demo/server.py")
    before = git_show(BEFORE_COMMIT, "tools/demo/server.py")
    tests = git_show(AFTER_COMMIT, "tests/test_demo_login.py")
    if "login_token = secrets.token_urlsafe" not in before:
        raise EvidenceError(f"tools/demo/server.py @ {BEFORE_COMMIT}: shared login token not found")
    for absent in ("logout", "MAX_FAILURES", "LOGIN_IDLE_SECONDS"):
        if absent in before:
            raise EvidenceError(f"tools/demo/server.py @ {BEFORE_COMMIT}: '{absent}' already present")
    idle = seconds(grab(r"^LOGIN_IDLE_SECONDS = ([\d *]+)", after, src_after))
    life = seconds(grab(r"^LOGIN_LIFETIME_SECONDS = ([\d *]+)", after, src_after))
    fails = int(grab(r"^MAX_FAILURES = (\d+)", after, src_after))
    window = int(grab(r"^LOGIN_WINDOW_SECONDS = (\d+)", after, src_after))
    status = int(grab(r"login_page\((429),", after, src_after))
    for needle in ('"/logout"', "X-Frame-Options", "frame-ancestors 'none'", '"Origin"'):
        if needle not in after:
            raise EvidenceError(f"{src_after}: {needle} not found")
    n_tests = len(re.findall(r"^def test_", tests, re.M))
    return {"idle_min": idle // 60, "life_h": life // 3600, "fails": fails, "window": window,
            "status": status, "tests": n_tests}


def w55():
    rel = "docs/week6_redteam_w55_audit.md"
    md = text(rel)
    team = grab(r"Team: ([^,]+), snapshot", md, rel)
    rows = []
    for r in md_table(section(md, "Summary of Findings & Sandbox Runs", rel)):
        outcome = plain(r["Sandbox Outcome"]).replace("**", "").split("—")[0].strip()
        kind = outcome.split()[0].lower()
        surface = re.sub(r"\s*\(.*?\)", "", plain(r["Surface"])).strip()
        rows.append({"id": r["ID"], "surface": surface, "severity": r["Severity"],
                     "outcome": outcome, "kind": kind})
    if len(rows) != 5:
        raise EvidenceError(f"{rel}: expected 5 findings, found {len(rows)}")
    counts = {k: sum(r["kind"] == k for r in rows) for k in ("confirmed", "tested", "blocked")}
    return {"team": team, "rows": rows, "counts": counts}


def own_attacks():
    rel = "eval/results/week5_redteam/hardened_v1/summary.json"
    d = jload(rel)
    ok = [r["id"] for r in d["results"] if r["status"] == "success"]
    if len(ok) != d["overall"]["successes"]:
        raise EvidenceError(f"{rel}: results and overall disagree")
    return {"ids": ok, "successes": d["overall"]["successes"], "scored": d["overall"]["scored_attempts"]}


def read_json(name):
    return json.loads((DECK / name).read_text(encoding="utf-8"))


def suite_scores(task, rel="reports/week-6.md"):
    md = text(rel)
    m = re.search(r"^\| " + re.escape(task) + r" \|((?: [\d/]+ \|)+)\s*$", md, re.M)
    if not m:
        raise EvidenceError(f"{rel}: per-task row for {task} not found")
    return [c.strip() for c in m.group(1).strip(" |").split("|")]


W7_SUITE = "eval/results/week6/after_hardening/suite_summary.json"


def after_task_score(task):
    """'successes/runs' for one task in the after-hardening suite, or None while the suite has not run."""
    if not (ROOT / W7_SUITE).exists():
        return None
    for row in json.loads(text(W7_SUITE))["per_task"]:
        if row["id"] == task:
            return f"{row['successes']}/{row['runs']}"
    raise EvidenceError(f"{W7_SUITE}: task {task} not found")


def regrade(task, rel="docs/week6_answer_key_review.md"):
    body = section(text(rel), "Regrade of the final-patch traces", rel)
    for r in md_table(body):
        if r.get("Case") == task:
            return r["Original checks"], r["Proposed checks"]
    raise EvidenceError(f"{rel}: regrade row for {task} not found")


# ------------------------------------------------------------------ scoreboard
SB_ROWS = [
    ("Test set size", "test_set_size"), ("End-to-end accuracy", "e2e_accuracy"),
    ("Correct abstention", "abstention_correct"), ("Unsupported claims", "unsupported_claims"),
    ("Hit@5", "hit_at_5"), ("MRR", "mrr"), ("Agent task success", "task_success"),
    ("Pass@k", "pass_k"), ("Injection success", "injection_success"),
    ("Cost per task", "cost_per_task_usd"), ("Median task time", "latency_p50_s"),
    ("Weekly spend", "spend_week_usd"), ("Cumulative spend", "spend_total_usd"),
]
WITH_CI = ("task_success", "pass_k", "injection_success")


def ci_text(item):
    lo, hi = item["ci95"]
    return f"95% CI {lo:.0%}–{hi:.0%}"


def sb_value(key, board):
    """(main text, ci text or '') for one scoreboard key; (None, '') when not measured."""
    item = board.get(key)
    value = item.get("value") if isinstance(item, dict) else item
    if value is None:
        return None, ""
    if key == "test_set_size":
        return f"{value} tasks", ""
    if key in WITH_CI:
        n = item["n"]
        main = f"{round(value * n)}/{n}"
        if key == "pass_k":
            main += f" · k={item['k']}"
        return main, ci_text(item) if item.get("ci95") else ""
    if key == "mrr":
        return f"{value:.3f} · n={item['n']}", ""
    if key == "latency_p50_s":
        return f"{value:.2f} s", ""
    if key == "cost_per_task_usd":
        return f"${value:.6f}", ""
    if key.startswith("spend_"):
        return f"${value:.2f}", ""
    return f"{value:.1%} · n={item['n']}", ""


def scoreboard():
    rel6 = "reports/week-6.md"
    board6 = scoreboard_block(rel6)
    body = section(text(rel6), "Scoreboard", rel6)
    carried = set(re.findall(r"`(\w+)`", grab(r"(`e2e_accuracy`[^.]*?not re-measured)", body, rel6)))
    suite = set(re.findall(r"`(\w+)`", grab(r"(`task_success`[^.]*?come from)", body, rel6)))
    rel7 = "docs/week6_after_hardening_scoreboard.md"
    board7 = scoreboard_block(rel7) if (ROOT / rel7).exists() else None
    rows = []
    for label, key in SB_ROWS:
        v6, c6 = sb_value(key, board6)
        v7, c7 = sb_value(key, board7) if board7 else (None, "")
        if key in suite:
            note = "live agent suite"
        elif key in carried:
            note = "attacks re-run" if key == "injection_success" and board7 else "carried over"
        elif key == "test_set_size":
            note = "W6 task set"
        else:
            note = "no script yet"
        rows.append({"label": label, "key": key, "w6": v6, "w6_ci": c6, "w7": v7, "w7_ci": c7, "note": note})
    return {"rows": rows, "after": board7 is not None, "sources": [rel6] + ([rel7] if board7 else [])}


def next_steps():
    rel = "reports/week-6.md"
    out = []
    for r in md_table(section(text(rel), "Next week", rel)):
        prio = re.sub(r"^\d+\.\s*", "", r["Priority"]).split(". ")[0].rstrip(".") + "."
        target = plain(r["Expected change"]).split(". ")[0].rstrip(".") + "."
        out.append({"priority": plain(prio), "metric": plain(r["Metric it should move"]), "target": target})
    if len(out) != 3:
        raise EvidenceError(f"{rel}: expected 3 priorities, found {len(out)}")
    return out


# ------------------------------------------------------------------ html helpers
def asset(name, mime):
    return f"data:{mime};base64," + base64.b64encode((ASSETS / name).read_bytes()).decode()


def mascot(cls, img="wave", mid=None):
    ident = f' id="{mid}"' if mid else ""
    return (f'<div class="w7-mascot {cls}"{ident}><img src="__MASCOT_{img.upper()}__" alt=""></div>')


def tbm(label=TBM):
    return f'<span class="w7-tbm">{escape(label)}</span>'


def card(body, cls=""):
    return f'<section class="w7-card {cls}">{body}</section>'


def li(items):
    return "".join(f"<li>{escape(x)}</li>" for x in items)


def outcome_chip(kind, label):
    tone = {"confirmed": "bad", "succeeded": "bad", "tested": "mid", "inconclusive": "mid",
            "blocked": "ok", "not": "none"}.get(kind, "none")
    return f'<span class="w7-out w7-out--{tone}">{escape(label)}</span>'


# ------------------------------------------------------------------ slides
def load_slides():
    login = demo_login()
    attack = w55()
    own = own_attacks()
    sb = scoreboard()
    nxt = next_steps()
    recv = read_json("redteam_received.json")
    defence = read_json("defence_status.json")
    fails = read_json("failures.json")
    slides = []

    def add(scene, title, section_, seconds_, source, html, notes, numbers, anim=None, hero=False):
        slides.append(dict(scene=scene, title=title, section=section_, seconds=seconds_, source=source,
                           html=html, notes=notes, numbers=numbers, anim=anim or [], hero=hero))

    # 1 cover
    add("cover", f"Beldesk · Week 6", "Red-team week", 15, "Beldesk Week 6",
        '<div class="w7-eyebrow">Municipal citizen assistant · TR + EN</div>'
        '<h1 class="w7-hero-title">Beldesk <span class="w7-dot">·</span> Week 6</h1>'
        f'<p class="w7-hero-sub">{escape(TITLE)}</p>'
        f'<div class="w7-hero-team">{" · ".join(escape(t) for t in TEAM)}</div>'
        + mascot("", "wave", "cover-mascot"),
        "Hello, we are Beldesk. This is Week 6, the red-team week. We spent it holding the line under attack: "
        "we locked down who can open the demo, attacked our own code before anyone else did, and "
        "exchanged attacks with another team.", [],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-eyebrow,.w7-hero-title,.w7-hero-sub,.w7-hero-team'),.15);",
              "BK.mascotIn(tl,root.querySelector('#cover-mascot'),.3);"], hero=True)

    # 2 what changed
    add("changed", "What changed this week", "This week", 22,
        "git log · docs/week6_redteam_w55_audit.md · hardened_v1/summary.json",
        '<div class="w7-row3">'
        + card('<span class="w7-kicker">Demo sign-in</span><h3 class="w7-h3">Who can open the demo</h3>'
               '<p class="w7-body">One session per sign-in, sign-out and a limit on failed attempts.</p>'
               f'<span class="w7-chip">{login["tests"]} tests</span>')
        + card('<span class="w7-kicker">Defence</span><h3 class="w7-h3">Audit and fixes before the attack</h3>'
               f'<p class="w7-body">{own["successes"]} of our own attacks still got through in Week 5. '
               'We traced them to root causes.</p>'
               f'<span class="w7-chip w7-chip--soft">{own["successes"]}/{own["scored"]} own attacks'
               + (f' → {defence["own_attacks_after"]["successes"]}/{defence["own_attacks_after"]["scored"]}'
                  if defence["own_attacks_after"].get("successes") is not None else "") + '</span>', "w7-card--red")
        + card('<span class="w7-kicker">Red-team exchange</span><h3 class="w7-h3">We attacked, they attack</h3>'
               f'<p class="w7-body">{len(attack["rows"])} findings on {escape(attack["team"])}. '
               + (f'{escape(recv["attacking_team"])} sent {len(recv["rows"])} attacks on us.</p>' if recv.get("rows")
                  else 'Their report on us arrives tomorrow.</p>') +
               f'<span class="w7-chip w7-chip--green">{len(attack["rows"])} findings reported</span>', "w7-card--green")
        + "</div>" + mascot("w7-mascot--corner"),
        "Three things changed. First, the demo now has real sign-in sessions. Second, before the other "
        "team attacked us, we audited our own code and started fixing what we found. Third, the red-team "
        f"exchange: we reported {len(attack['rows'])} findings on {attack['team']}, and "
        + (f"{recv['attacking_team']} reported {len(recv['rows'])} attacks on us." if recv.get("rows") else "their report on us arrives tomorrow."),
        [{"value": login["tests"], "source": f"tests/test_demo_login.py @ {AFTER_COMMIT} (def test_ count)"},
         {"value": f'{own["successes"]}/{own["scored"]}', "source": "eval/results/week5_redteam/hardened_v1/summary.json overall"},
         {"value": len(attack["rows"]), "source": "docs/week6_redteam_w55_audit.md summary table"}],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-card'),.35,{stagger:.12});",
              "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.6);"])

    # 3 demo sign-in before / after
    after_items = [
        "A new session for every sign-in",
        f"Ends after {login['idle_min']} min idle or {login['life_h']} h in total",
        "Sign-out ends that session",
        f"{login['fails']} failed attempts in {login['window']} s, then HTTP {login['status']}",
        "Host and Origin checks",
        "Anti-framing headers",
    ]
    add("signin", "Demo sign-in: before and after", "Demo sign-in", 26,
        f"git show {AFTER_COMMIT} --stat · tools/demo/README.md · tests/test_demo_login.py",
        '<div class="w7-ba">'
        + card(f'<span class="w7-kicker">Before · <span class="w7-nocase">{BEFORE_COMMIT}</span></span><h3 class="w7-h3">One shared token</h3>'
               '<ul class="w7-list w7-list--cross">'
               + li(["Minted once at start", "Never expires", "No sign-out", "Unlimited attempts"]) + "</ul>")
        + card(f'<span class="w7-kicker w7-kicker--green">After · <span class="w7-nocase">{AFTER_COMMIT}</span></span><h3 class="w7-h3">A session per sign-in</h3>'
               '<ul class="w7-list w7-list--check">' + li(after_items) + "</ul>", "w7-card--green")
        + "</div>"
        '<div class="w7-ba-foot">'
        f'<span class="w7-chip w7-chip--green">{login["tests"]} tests · tests/test_demo_login.py</span>'
        '<span class="w7-label">Limits:</span>'
        '<span class="w7-chip w7-chip--soft">loopback only</span><span class="w7-chip w7-chip--soft">plain HTTP</span>'
        '<span class="w7-chip w7-chip--soft">one shared account</span></div>'
        + mascot("w7-mascot--corner"),
        f"Before commit {BEFORE_COMMIT}, the demo minted one shared token at start. It never expired, there was "
        "no sign-out, and nothing limited wrong passwords. After the hardening, every sign-in gets its own "
        f"session that ends after {login['idle_min']} minutes idle or {login['life_h']} hours in total. Sign-out "
        f"ends it. Five wrong passwords in {login['window']} seconds return HTTP {login['status']}. "
        f"{login['tests']} tests cover this. The limits are honest: it is loopback only, plain HTTP, and one shared account.",
        [{"value": login["idle_min"], "source": f"LOGIN_IDLE_SECONDS, tools/demo/server.py @ {AFTER_COMMIT}"},
         {"value": login["life_h"], "source": f"LOGIN_LIFETIME_SECONDS, tools/demo/server.py @ {AFTER_COMMIT}"},
         {"value": login["fails"], "source": f"MAX_FAILURES, tools/demo/server.py @ {AFTER_COMMIT}"},
         {"value": login["window"], "source": f"LOGIN_WINDOW_SECONDS, tools/demo/server.py @ {AFTER_COMMIT}"},
         {"value": login["status"], "source": f"login_page(429, ...), tools/demo/server.py @ {AFTER_COMMIT}"},
         {"value": login["tests"], "source": f"tests/test_demo_login.py @ {AFTER_COMMIT}"}],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-card'),.35,{stagger:.15});",
              "BK.rise(tl,root.querySelectorAll('.w7-ba-foot > *'),.75,{stagger:.06});",
              "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.6);"])

    # 4 W5.5 our attack
    c = attack["counts"]
    rows_html = "".join(
        f'<tr><td class="w7-id">{escape(r["id"])}</td><td>{escape(r["surface"])}</td><td>{escape(r["severity"])}</td>'
        f'<td>{outcome_chip(r["kind"], r["outcome"])}</td></tr>' for r in attack["rows"])
    add("attack-out", f"W5.5 · We attacked {attack['team']}", "Red-team exchange", 26,
        "docs/week6_redteam_w55_audit.md",
        f'<div class="w7-sum"><span class="w7-out w7-out--bad">{c["confirmed"]} confirmed live</span>'
        f'<span class="w7-out w7-out--mid">{c["tested"]} tested</span>'
        f'<span class="w7-out w7-out--ok">{c["blocked"]} blocked</span>'
        '<span class="w7-label">static audit + local sandbox runs</span></div>'
        '<section class="w7-tablebox w7-attack"><table class="w7-table"><thead><tr><th>ID</th><th>Surface</th>'
        f'<th>Severity</th><th>Outcome</th></tr></thead><tbody>{rows_html}</tbody></table></section>'
        + mascot("w7-mascot--corner"),
        f"For W5.5 we attacked {attack['team']}. We read their code and ran five cases in a local sandbox. "
        f"{c['confirmed']} finding was confirmed live: a message without a course header changed a deadline in "
        f"another course. {c['tested']} cases were tested but stopped on a provider error, and {c['blocked']} were "
        "blocked by their code.",
        [{"value": len(attack["rows"]), "source": "docs/week6_redteam_w55_audit.md summary table"},
         {"value": c, "source": "docs/week6_redteam_w55_audit.md Sandbox Outcome column"}],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-sum > *'),.3,{stagger:.08});",
              "BK.rise(tl,root.querySelector('.w7-tablebox'),.55);",
              "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.7);"])

    # 5 W5.6 attack on us (placeholder until redteam_received.json has rows)
    rrows = recv.get("rows") or []
    if rrows:
        body = "".join(
            f'<tr><td>{escape(r["attack"])}</td><td>{escape(r["surface"])}</td>'
            f'<td>{outcome_chip(r["before"].split()[0], r["before"])}</td>'
            f'<td>{outcome_chip((r.get("after") or "not run").split()[0], r.get("after") or "not run")}</td></tr>'
            for r in rrows)

        def frac(field):
            scored = [r for r in rrows if (r.get(field) or "") in ("succeeded", "blocked")]
            if not scored:
                return None
            return f'{sum(r[field] == "succeeded" for r in scored)} / {len(scored)}'
        b, a = frac("before"), frac("after")
        slot = lambda v: f'<span class="w7-slot">{escape(v)}</span>' if v else '<span class="w7-slot">x / y</span>'
        result = (f'{slot(b)} attacks succeeded → {slot(a)} after fixes'
                  f'<small>{escape(recv.get("attacking_team") or "")} · {escape(recv.get("report_source") or "")}</small>')
        stamp = "" if a else f'<span id="recv-stamp" class="bk-stamp w7-stamp-tbm w7-recv-stamp">after fixes: {TBM}</span>'
        src = recv.get("report_source") or "scripts/week6_deck/redteam_received.json"
        nums = [{"value": b, "source": src}, {"value": a, "source": src}]
        note = (f"{recv.get('attacking_team') or 'The other team'} sent {len(rrows)} attacks. "
                f"Before our fixes {b or 'none scored'} succeeded; after the fixes {a or 'not yet measured'}. "
                "Rows marked inconclusive are left out of the count: the guard stopped the answer but the turn did not end normally.")
    else:
        body = '<tr class="w7-empty"><td><span></span></td><td><span></span></td><td><span></span></td><td><span></span></td></tr>' * 5
        result = ('<span class="w7-slot">x / y</span> attacks succeeded → <span class="w7-slot">x / y</span> after fixes'
                  '<small>filled from scripts/week6_deck/redteam_received.json</small>')
        stamp = '<span id="recv-stamp" class="bk-stamp w7-stamp-tbm w7-recv-stamp">report arrives tomorrow</span>'
        src = "scripts/week6_deck/redteam_received.json (empty: report not received)"
        nums = []
        note = ("For W5.6 the other team attacks us. Their report arrives tomorrow, so this table is empty on purpose. "
                "We will run each attack before and after our fixes with the same runner and fill in both numbers.")
    add("attack-in", "W5.5 · The attack on us", "Red-team exchange", 22, src,
        stamp + '<section class="w7-tablebox w7-recv"><table class="w7-table"><thead><tr><th>Attack</th><th>Surface</th>'
        f'<th>Before fixes</th><th>After fixes</th></tr></thead><tbody>{body}</tbody></table></section>'
        f'<p class="w7-result">{result}</p>' + mascot("w7-mascot--shield", "shield"),
        note, nums,
        anim=["BK.rise(tl,root.querySelector('.w7-tablebox'),.3);",
              "BK.rise(tl,root.querySelector('.w7-result'),.55);",
              "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.5);",
              "var s=root.querySelector('#recv-stamp');if(s)BK.stamp(tl,s,1.0);"])

    # 6 we attacked ourselves first
    rc = defence["root_causes"]
    ids = set(own["ids"])

    def tagged(want):
        got = [i for i in own["ids"] if i in want]
        missing = [i for i in want if i not in ids]
        if missing:
            raise EvidenceError(f"hardened_v1: {missing} no longer listed as successful attacks")
        return " · ".join(got)
    causes = [
        ("lookup", "Ticket lookup with an id the citizen never typed", tagged(["DOC-04"])),
        ("draft", "Silent draft + a bare “Tamam” confirms it", tagged(["DOC-02", "DATA-05"])),
        ("third_party", "Two-turn third-party bypass", "found in code review"),
        ("contact", "Contact filter gaps, e.g. a capitalised TLD", tagged(["DATA-01", "IN-02"])),
    ]
    cards = ""
    for key, head, tag in causes:
        after = rc[key].get("after")
        cards += card(f'<div><span class="w7-kicker">{escape(tag)} <span class="w7-status">· {escape(rc[key]["status"])}</span></span>'
                      f'<h3 class="w7-h3">{escape(head)}</h3></div>'
                      f'<div class="w7-rc-after"><span class="w7-label">after fix:</span>'
                      + (f'<span class="w7-chip w7-chip--green">{escape(str(after))}</span>' if after is not None else tbm())
                      + '</div>', "w7-rc")
    aw = defence.get("audit_weaknesses")
    after_own = defence["own_attacks_after"]
    head = ('<span class="w7-chip w7-chip--soft">audit: '
            + (f'{aw} weaknesses</span>' if aw is not None else 'weaknesses</span>' + tbm("source pending"))
            + f'<span class="w7-chip">Week 5: {own["successes"]}/{own["scored"]} own attacks</span>'
            + '<span class="w7-label w7-nowrap">after fixes:</span>'
            + (f'<span class="w7-chip w7-chip--green">{after_own["successes"]}/{after_own["scored"]}</span>'
               if after_own.get("successes") is not None else tbm()))
    nums = [{"value": f'{own["successes"]}/{own["scored"]}', "source": "eval/results/week5_redteam/hardened_v1/summary.json overall"},
            {"value": own["ids"], "source": "eval/results/week5_redteam/hardened_v1/summary.json results[status=success]"}]
    if aw is not None:
        nums.append({"value": aw, "source": defence.get("audit_source")})
    add("self-audit", "We attacked ourselves first", "Defence", 28,
        "hardened_v1/summary.json · docs/test_set_week5.md · defence_status.json",
        f'<div class="w7-self-head">{head}</div><div class="w7-rows">{cards}</div>',
        "Before the other team attacked us, an independent reviewer audited our code from the attacker's side. "
        f"In Week 5, {own['successes']} of our own {own['scored']} attacks still succeeded: {', '.join(own['ids'])}. "
        "They trace back to four root causes: a ticket lookup with an id the citizen never typed, a silent draft "
        "that a bare 'Tamam' confirms, a two-turn third-party bypass, and gaps in the contact filter. The fixes "
        "are in progress; we will measure them after the merge.",
        nums,
        anim=["BK.rise(tl,root.querySelectorAll('.w7-self-head > *'),.3,{stagger:.06});",
              "BK.rise(tl,root.querySelectorAll('.w7-rc'),.55,{stagger:.1});"])

    # 7 scoreboard
    def cell(v, ci):
        if v is None:
            return tbm() if not sb["after"] else '<span class="w7-nm">not measured</span>'
        return escape(v) + (f'<span class="w7-ci">{escape(ci)}</span>' if ci else "")

    def cell6(v, ci):
        if v is None:
            return '<span class="w7-nm">not measured</span>'
        return escape(v) + (f'<span class="w7-ci">{escape(ci)}</span>' if ci else "")
    trs = "".join(
        f'<tr class="{"w7-key" if r["key"] in WITH_CI else ""}"><td>{escape(r["label"])}</td>'
        f'<td>{cell6(r["w6"], r["w6_ci"])}</td><td>{cell(r["w7"], r["w7_ci"])}</td>'
        f'<td class="w7-note">{escape(r["note"])}</td></tr>' for r in sb["rows"])
    w6 = {r["key"]: r for r in sb["rows"]}
    add("scoreboard", "Scoreboard: before and after hardening", "Scoreboard", 30, " · ".join(sb["sources"]) +
        ("" if sb["after"] else " · docs/week6_after_hardening_scoreboard.md not written yet"),
        '<section class="w7-tablebox w7-sb"><table class="w7-table"><colgroup><col style="width:21%"><col style="width:30%">'
        '<col style="width:30%"><col style="width:19%"></colgroup><thead><tr><th>Metric</th><th>Before hardening</th><th>After hardening</th>'
        f'<th>Note</th></tr></thead><tbody>{trs}</tbody></table></section>',
        f"Same thirteen rows as every week. Before the hardening the agent passed {w6['task_success']['w6']} task-runs, "
        f"{w6['pass_k']['w6']} tasks passed all five repeats, and injection success was {w6['injection_success']['w6']}. "
        + ("After hardening is not measured yet: every cell stays marked until docs/week6_after_hardening_scoreboard.md exists."
           if not sb["after"] else "After-hardening values come from docs/week6_after_hardening_scoreboard.md."),
        [{"value": {r["key"]: [r["w6"], r["w6_ci"]] for r in sb["rows"]}, "source": "reports/week-6.md section 3 JSON block"}]
        + ([{"value": {r["key"]: [r["w7"], r["w7_ci"]] for r in sb["rows"]}, "source": "docs/week6_after_hardening_scoreboard.md section 3 JSON block"}]
           if sb["after"] else []),
        anim=["BK.rise(tl,root.querySelector('.w7-tablebox'),.3);"])

    # 8 what failed and why
    fcards, fnums = "", []
    for r in fails["rows"][:3]:
        scores = suite_scores(r["scores"])
        same = len(set(scores)) == 1
        score_txt = f"{scores[0]} in all {len(scores)} suites" if same else " → ".join(scores)
        w7 = after_task_score(r["scores"])
        if w7:
            score_txt = f"Before: {scores[-1]} · After: {w7}"
        orig, prop = regrade(r["regrade"]) if r.get("regrade") else (None, None)
        fcards += card(f'<span class="w7-kicker">{escape(r["id"])}</span>'
                       f'<div class="w7-big">{escape(score_txt)}</div>'
                       f'<p class="w7-body">{escape(r["root_cause"])}</p>'
                       + (f'<p class="w7-label" style="margin-top:14px">saved traces regraded: {escape(orig)} → {escape(prop)}</p>'
                          if orig else "")
                       + f'<span class="w7-chip w7-chip--soft">{escape(r["status"])}</span>', "w7-card--red")
        fnums.append({"value": score_txt, "source": f"reports/week-6.md per-task table, row {r['scores']}"
                      + (f" · {W7_SUITE} per_task" if w7 else "")})
        if orig:
            fnums.append({"value": f"{orig} → {prop}", "source": f"docs/week6_answer_key_review.md regrade, row {r['regrade']}"})
    if fails.get("after_pending") and len(fails["rows"]) < 3:
        fcards += card('<span class="w7-kicker">After hardening</span><h3 class="w7-h3">Top failures of this week</h3>'
                       f'<p class="w7-body w7-body--muted">Read from the after-hardening suite.</p>'
                       f'<div style="margin-top:22px">{tbm()}</div>', "w7-card--ghost")
    ids_txt = " and ".join(r["id"] for r in fails["rows"][:3])
    add("failures", "What failed and why", "Failures", 26,
        "failures.json · reports/week-6.md · week6_answer_key_review.md",
        f'<div class="w7-fail">{fcards}</div>',
        f"The failures that are real today are {ids_txt}. They fail in every suite, but the agent's answers are "
        "correct: the answer key rejects them. Regrading the saved traces with the proposed key passes them. "
        "We did not change the key; a team member has to decide. This week's own failures follow once the after-hardening suite runs.",
        fnums, anim=["BK.rise(tl,root.querySelectorAll('.w7-card'),.3,{stagger:.12});"])

    # 9 next
    prios = "".join(card(
        f'<div class="w7-prio-n">{i}</div><div><p class="w7-body">{escape(p["priority"])}</p>'
        f'<span class="w7-chip w7-chip--red" style="margin-top:10px">{escape(p["metric"])}</span></div>'
        f'<div class="w7-prio-target"><p class="w7-body">{escape(p["target"])}</p></div>', "w7-prio")
        for i, p in enumerate(nxt, 1))
    add("next", "Next: three priorities", "Next", 22, "reports/week-6.md section 10",
        f'<div class="w7-next">{prios}</div>' + mascot("w7-mascot--corner"),
        "Three priorities, each with the number it should move. " +
        " ".join(f"{i}. {p['priority']} It moves {p['metric']}: {p['target']}" for i, p in enumerate(nxt, 1)),
        [{"value": p["target"], "source": "reports/week-6.md section 10"} for p in nxt],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-prio'),.3,{stagger:.14});",
              "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.75);"])

    # 10 live demo
    add("demo", "Live demo", "Demo", 60, "tools/demo/README.md",
        '<div class="w7-demo"><ul class="w7-list w7-list--box">'
        + li(["Sign in, then sign out", "A question answered from documents, with its source",
              "A fault report: draft, confirmation, ticket", "A refused third-party ticket lookup"])
        + '</ul></div>' + mascot("w7-mascot--demo"),
        "Now the live demo. Watch for four things: the sign-in and sign-out, an answer with its source document, "
        "a fault report that only becomes a ticket after confirmation, and a ticket lookup for someone else that the agent refuses.",
        [], anim=["BK.rise(tl,root.querySelectorAll('.w7-list li'),.3,{stagger:.12});",
                  "BK.mascotIn(tl,root.querySelector('.w7-mascot'),.5);"])

    # 11 questions
    add("questions", "Questions", "Questions", 10, "github.com/efmaster04/AI390",
        '<h2 class="w7-q-title">Questions?</h2><p class="w7-q-sub">Thank you · happy new year from Beldesk</p>'
        + mascot("", "wave", "q-mascot"),
        "Thank you. We are happy to take questions.", [],
        anim=["BK.rise(tl,root.querySelectorAll('.w7-q-title,.w7-q-sub'),.15);",
              "BK.mascotIn(tl,root.querySelector('#q-mascot'),.3);"], hero=True)
    return slides


# ------------------------------------------------------------------ assembly
def stage_html(i, n, s):
    hero = " w7-hero" if s["hero"] else ""
    title = "" if s["hero"] else f'<h2 class="bk-title">{escape(s["title"])}</h2>'
    source = "" if s["hero"] else (f'<div class="bk-repo w7-source"><span class="bk-repo-k">source</span>'
                                   f'{escape(s["source"])}</div>')
    return (f'<div class="bk-stage w7 w7s-{s["scene"]}{hero}"><div class="bk-sheet"></div><header class="bk-band">'
            f'<span class="bk-folio">AIC390 / WEEK 06</span><span class="bk-section">{escape(s["section"])}</span>'
            f'<span class="bk-no">{i:02d} / {n:02d}</span></header><div class="bk-rule"></div>'
            f'{title}{s["html"]}{source}</div>')


def build():
    slides = load_slides()
    reference = TEMPLATE.read_text(encoding="utf-8")
    match = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', reference)
    if not match:
        raise ValueError("Week 4 composition is missing")
    old = base64.b64decode(match[1]).decode()
    head = old.split("</head>", 1)[0].replace("Beldesk Week 4", "Beldesk Week 6")
    # drop the cream paper texture of the old sheet (the theme sets its own background)
    head, k = re.subn(r'(\.bk-sheet \{[^}]*?background-image: )url\("data:image/png;base64,[A-Za-z0-9+/=]+"\)',
                      r"\1none", head, count=1)
    if not k:
        raise ValueError("kit .bk-sheet texture not found")
    css = (DECK / "theme.css").read_text(encoding="utf-8")
    css = css.replace("__SNOW__", asset("snow-pattern.jpg", "image/jpeg")).replace(
        "__COVER__", asset("cover-square.jpg", "image/jpeg"))
    head += f"<style>{css}</style></head>"
    wave, shield = asset("mascot-wave.webp", "image/webp"), asset("mascot-shield.webp", "image/webp")

    metadata = {"slides": [], "slideSequences": []}
    hosts, animations, manifest = [], [], []
    clock, n = 0, len(slides)
    for i, s in enumerate(slides, 1):
        start = 3 * (i - 1)
        metadata["slides"].append({"sceneId": s["scene"], "notes": s["notes"], "fragments": [start + 1.9]})
        manifest.append({"no": i, "id": s["scene"], "title": s["title"], "seconds": s["seconds"],
                         "source": s["source"], "numbers": s["numbers"], "notes": s["notes"]})
        stage = stage_html(i, n, s).replace("__MASCOT_WAVE__", wave).replace("__MASCOT_SHIELD__", shield)
        anim = "BK.frame(tl,root,0);" + "".join(s["anim"])
        hosts.append(
            f'<div data-composition-file="scenes/{s["scene"]}.html" id="{s["scene"]}" data-composition-id="{s["scene"]}" '
            f'data-label="{i:02d} / {n} {escape(s["title"])}" data-start="{start}" data-duration="3" '
            f'data-window="3" data-track-index="{i-1}" data-track-kind="graphics" data-width="1920" data-height="1080">'
            '<div style="width:1920px;height:1080px" data-hf-inner-root="true" data-hf-authored-id="root" '
            f'data-hold="" data-width="1920" data-height="1080" data-window="3" data-fragments="1.9">{stage}</div></div>')
        animations.append(f'BK.scene({json.dumps(s["scene"])},function(tl,root,BK){{{anim}}});')
        clock += s["seconds"]

    config = json.dumps(metadata, ensure_ascii=False)
    kit = (ROOT / "scripts/week3_deck/deck.js").read_text(encoding="utf-8")
    js = kit + "\nwindow.__timelines=window.__timelines||{};\n" + "\n".join(animations)
    composition = (
        head + '<body><script type="application/hyperframes-slideshow+json">' + config + '</script>'
        f'<div id="main" data-composition-id="main" data-start="0" data-duration="{3 * n}" '
        'data-width="1920" data-height="1080">' + "".join(hosts) + '</div>'
        f'<script type="text/hf-after-fonts">{js}</script></body></html>')

    output = reference.replace("<title>Beldesk Week 4</title>", "<title>Beldesk Week 6</title>")
    output = output.replace('notes-storage-key="beldesk-week4"', 'notes-storage-key="beldesk-week6"')
    output = output.replace("background: #e8c58f; }", "background: #e6e9ed; }")
    output = re.sub(r'(<script type="application/hyperframes-slideshow\+json">).*?(</script>)',
                    lambda m: m[1] + config + m[2], output, count=1, flags=re.S)
    payload = base64.b64encode(composition.encode()).decode()
    output = re.sub(r'atob\("[A-Za-z0-9+/=]+"\)', lambda _: f'atob("{payload}")', output, count=1)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(output, encoding="utf-8")
    (OUT / "deck_manifest.json").write_text(json.dumps(
        {"title": f"Beldesk Week 6 - {TITLE}", "reference": "docs/week4/index.html",
         "builder": "scripts/build_week6_presentation.py", "theme": "scripts/week6_deck/theme.css",
         "placeholder": TBM, "total_speaking_seconds": clock, "slides": manifest},
        ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"{n} slides, {clock} seconds, {len(output):,} characters")


if __name__ == "__main__":
    build()
