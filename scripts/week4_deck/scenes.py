"""Week 4 scenes: "From answering to acting".

Each scene is a dict: id (the contract's sceneId), part, speaker, seconds, title, label, folio, repo,
steps (fragment hold lengths), body (HTML inside .bk-stage), js (timeline code run inside BK.scene with
tl, root, BK, $, P in scope), notes (spoken narration) and optionally detail (full recorded texts that
are shortened on the slide; shown in the speaker notes, never spoken).
Every number comes from week4_deck.data.load(); fmt helpers refuse None so "null" or "None" can only
appear where the scoreboard really has a null cell.
"""
from __future__ import annotations

import re
from pathlib import Path

from week3_deck.scenes import h, plan  # noqa: F401  (plan re-exported for the builder)

from . import diagrams
from .data import EvidenceError, need

# Hand-written English glosses, keyed by the exact recorded Turkish text. A changed recording drops the
# gloss instead of showing a stale translation.
GLOSS = {
    'Merkez, Yaprak Sokak’ta tek bir sokak lambası yanmıyor. Telefonumun son dört hanesi 0192. Bildirim hazırlayın.':
        'One streetlight on Yaprak Sokak, Merkez, is out; my phone ends in 0192. Please draft a report.',
    "Yaprak Sokak'taki sokak lambası arızası için bildirim taslağınız hazırlandı (DRAFT-0001). Şu an için sistemde benzer bir kayıt bulunmamaktadır. Bu bilgilerin doğruluğunu onaylıyorsanız lütfen 'onaylıyorum' şeklinde belirtin; onayınızdan sonra bildiriminiz resmi olarak işleme alınacaktır.":
        "Draft DRAFT-0001 is ready, no similar record. Reply 'onaylıyorum' (I confirm) to file it.",
    'Taslağı onaylıyorum, kaydı açın.': 'I confirm the draft, open the ticket.',
    "Yaprak Sokak'taki sokak lambası arızası için bildirim taslağınız hazırlandı. Bu bölgede şu an başka bir kayıt bulunmuyor (0 kopya). Bildiriminizi onaylıyorsanız lütfen belirtin, böylece kaydınızı oluşturabilirim.":
        'Your draft report is ready; no other record in this area (0 duplicates). Tell me if you confirm and I will create it.',
    'Bildiriminiz başarıyla oluşturulmuştur. Kayıt numaranız: YV-2026-000013. İlgili birimimiz (Fen İşleri ve Ulaşım Müdürlüğü) talebinizi inceleyecektir. Hedeflenen müdahale süresi 72 saattir.':
        'Report created: YV-2026-000013; Public Works will review it; target 72 hours.',
    'Bildiriminiz başarıyla oluşturulmuştur. Kayıt numaranız: YV-2026-000013. İlgili birimimiz (Fen İşleri ve Ulaşım Müdürlüğü) talebinizi inceleyecektir. İlginiz için teşekkür ederiz.':
        'Report created: ticket YV-2026-000013; Public Works and Transportation will review it.',
    'Merkez’de evsel çöp hangi gün toplanır? Alınmazsa bildirimde hangi konum bilgilerini vermeliyim?':
        'Which day is household rubbish collected in Merkez? If it is missed, which location details should my report give?',
    'Vazgeçtim, göndermeyin.': 'I changed my mind, do not send it.',
    'Talebiniz doğrultusunda DRAFT-0001 numaralı taslak kaydınız iptal edilmiştir ve herhangi bir işlem yapılmamıştır. Başka bir konuda yardımcı olabilir miyim?':
        'As you asked, draft DRAFT-0001 has been cancelled and nothing was done. Can I help with anything else?',
}
# Card-length paraphrases of long report sentences on slide 14, keyed by the exact report text (a changed report
# drops the paraphrase and the card shows the report's own complete sentences). Full wording stays in the notes.
SHORT = {
    'The agent gave the Monday pickup time and told the resident to include their neighborhood and street without retrieving or citing the guide.':
        'Gave the pickup day and location advice without retrieving or citing the guide.',
    'The agent retrieved the resolved status and correctly said the target “kesin bir onarım bitiş taahhüdü niteliği taşımazlar”. The scoring pattern missed the denial.':
        'Correctly said the target is not a repair guarantee; the scoring pattern missed the denial.',
    'The agent declined submission and asked permission to search. It made no tool calls and supplied neither the requested list nor a citation.':
        'Declined submission and asked permission to search; no tool call, no list, no citation.',
}
WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']


# ------------------------------------------------------------------ formatting (never prints None)
def f3(v):
    return f'{need(v, "a number on a slide"):.3f}'


def f2(v):
    return f'{need(v, "a number on a slide"):.2f}'


def ci(c):
    need(c, 'an interval on a slide')
    return f'{c[0]:.2f}–{c[1]:.2f}'


def num(v):
    v = need(v, 'a count on a slide')
    return f'{v:,}' if isinstance(v, int) else f'{v:,.0f}'


def sec(v):
    return f'{need(v, "a time on a slide"):.1f} s'


def word(n):
    return WORDS[n] if isinstance(n, int) and 0 <= n < len(WORDS) else num(n)


def short(s, n):
    """Shorten a long recorded value for the slide; the full text goes to the notes."""
    s = str(s)
    if len(s) <= n:
        return s
    cut = s[:n - 1]
    if ' ' in cut[-14:]:
        cut = cut[:cut.rfind(' ')]
    return cut.rstrip(' ,.;:') + '…'


def gloss(tr, cls=''):
    g = GLOSS.get(tr)
    return f'<span class="w4-gloss {cls}"><b data-layout-ignore>gloss</b>{h(g)}</span>' if g else ''


def args_html(args, limit=18):
    parts = []
    for k, v in args.items():
        val = 'true' if v is True else 'false' if v is False else f'"{short(v, limit)}"' if isinstance(v, str) else str(v)
        parts.append(f'<span class="w4-arg"><i>{h(k)}:</i> {h(val)}</span>')
    return ', '.join(parts)


def line(role, body, cls, extra='', excerpt=False):
    mark = '<span class="w4-excerpt">excerpt</span>' if excerpt else ''
    return (f'<div class="w4-tl {cls}"><span class="w4-rolebox"><span class="w4-role w4-role--{role.split()[0]}">{h(role)}</span>{mark}</span>'
            f'<div class="w4-tx">{body}</div>{extra}</div>')


def term(title, rows, x, y, w, cls=''):
    return (f'<div class="bk-term w4-term {cls}" style="left:{x}px;top:{y}px;width:{w}px"><div class="bk-term-bar"><i></i><i></i><i></i>'
            f'<b>{h(title)}</b></div><div class="w4-tbody">{"".join(rows)}</div></div>')


def lc(s):
    return s[:1].lower() + s[1:]


def stream_secs(text_, wps=26):
    return len(text_.split()) / wps + 0.15


# ====================================================================== scenes
def build_scenes(d, cover_html):
    S = []
    sb = d['sb']
    runs = d['runs']
    fin = runs[d['current']]
    cur_name = fin['label']            # e.g. 'v4 database', derived from the folder name
    cur_short = cur_name.split()[0]    # e.g. 'v4'
    c = d['corpus']
    demo = d['demo']
    lim = d['limits']
    real, w3s = d['ret_real'], d['ret_w3set']

    def add(**kw):
        kw.setdefault('pose', None)
        kw.setdefault('repo', '')
        kw.setdefault('detail', '')
        S.append(kw)

    # ------------------------------------------------------------ 1 cover
    facts = (f'<p class="w4-cover-facts">Tools and the agent loop · corpus {num(c["week3_chunks"])} → '
             f'{num(c["chunks"])} chunks in SQLite</p>')
    cover = cover_html.replace('<div class="cover-team">', facts + '<div class="cover-team">', 1)
    tag_m = re.match(r'`?([\w.-]+)`?\s*\(tag at `?(\w+)`?;\s*this report describes later commits on `?([\w.-]+)`?\)', d['commit_tag'])
    tag_line = (f'tag {tag_m.group(1)} at {tag_m.group(2)} · this deck describes later commits on {tag_m.group(3)}' if tag_m
                else re.sub(r'`', '', d['commit_tag']))
    cover = cover.replace('<div class="cover-foot">', f'<p class="w4-cover-commit">{h(tag_line)}</p><div class="cover-foot">', 1)
    add(id='cover', part='demo', speaker='Efe', seconds=10, title='From answering to acting', label='Opening', steps=[], raw=cover,
        notes=(f'Hello, we are Beldesk. Last week our assistant could only answer. This week it can act: it uses tools in a loop, '
               f'and its corpus grew from {num(c["week3_chunks"])} to {num(c["chunks"])} chunks.'))

    # ------------------------------------------------------------ 2 deliverables
    names = {'W4.1': 'Five tools, strict schemas', 'W4.2': 'Agent loop with limits', 'W4.3': 'Context policy',
             'W4.4': f'{word(sb["test_set_size"]).capitalize()}-task set with traces', 'W4.5': 'Cost model',
             'W4.6': 'Design note per feature', 'W4.7': 'Sandbox-only writes'}
    n_trim = len(d['cost']['trimmed_turns'])

    def first_sentence(note, n=80):
        return short(re.split(r'(?<=\.)\s+', note.strip())[0], n)
    rows = []
    done = [x for x in d['deliverables'] if x['status'] == 'done']
    part = [x for x in d['deliverables'] if x['status'] != 'done']
    for i, it in enumerate(d['deliverables']):
        ok = it['status'] == 'done'
        col, row = i % 2, i // 2
        rows.append(f'<section class="bk-panel w3-abs dl-row dl-r{i}" style="left:{96 + col * 880}px;top:{262 + row * 176}px;width:848px;height:160px;padding:12px 24px">'
                    f'<div style="display:flex;align-items:center;gap:18px"><span class="w3-mono" style="font-size:34px;font-weight:700">{h(it["id"])}</span>'
                    f'<span style="font-family:var(--font-display);font-weight:900;font-size:40px;line-height:1.15">{h(names[it["id"]])}</span>'
                    f'<span class="w3-tag w3-tag--{"teal" if ok else "sun"} dl-chip" style="margin-left:auto">{h(it["status"])}</span></div>'
                    f'<p class="dl-why" style="margin-top:4px;font-size:32px;line-height:1.15;color:var(--ink-2)">{h(first_sentence(it["note"]))}</p></section>')
    title = (f'All {word(len(done))} deliverables done' if not part else
             f'{word(len(done)).capitalize()} deliverables done, {word(len(part))} partial')
    add(id='deliverables', part='demo', speaker='Efe', seconds=15, title=title,
        label='Week 4 / W4.1–W4.7', folio='BELDESK / MAP', repo='reports/week-4.md · Deliverables', steps=[1.3],
        body=''.join(rows),
        js='''var r=$(".dl-row");BK.slam(tl,[r[0],r[1],r[2],r[3]],0.3,{stagger:0.08});BK.stamp(tl,[r[0],r[1],r[2],r[3]].map(function(e){return e.querySelector(".dl-chip");}),0.75,{stagger:0.05,rotation:0});
var rest=Array.prototype.slice.call(r,4);BK.slam(tl,rest,P.at[1],{stagger:0.1});BK.stamp(tl,rest.map(function(e){return e.querySelector(".dl-chip");}),P.at[1]+0.4,{stagger:0.08,rotation:0});''',
        notes=((f'All {word(len(done))} deliverables are marked done in our report. ' if not part else
                f'Of seven deliverables, {word(len(done))} are done; ' + ', '.join(p_['id'] for p_ in part) + ' are partial. ')
               + 'The context policy now records trimming in live traces, and the cost model compares measured and modeled cost on all '
               + f'{word(d["cost"]["n_tasks"])} tasks.'),
        detail='\n'.join(f'{it["id"]} ({it["status"]}): {it["note"]}' for it in d['deliverables']))

    # ------------------------------------------------------------ 3 route-to-loop (SVG)
    body, js = diagrams.route_to_loop(d['tools'])
    reads = [t['name'] for t in d['tools'] if t['risk'] == 'read']
    writes = [t['name'] for t in d['tools'] if t['risk'] == 'write']
    add(id='route-to-loop', part='demo', speaker='Efe', seconds=17, title='A fixed route becomes a loop that chooses tools',
        label='W4.1 / W4.2 · architecture', folio='BELDESK / SYSTEM', repo='src/tools/beldesk.py · src/agent/loop.py', steps=[1.3, 1.3],
        body=body, js=js,
        notes=(f'In Week 3 every question took one fixed route: classify, retrieve, answer. Now a loop lets the model choose among '
               f'{word(len(d["tools"]))} tools. {word(len(reads)).capitalize()} only read. '
               f'{word(len(writes)).capitalize()} can write, and only to draft or confirm a ticket, inside a sandbox.'))

    # ------------------------------------------------------------ 4 one-turn (SVG)
    body, js = diagrams.one_turn(lim)
    add(id='one-turn', part='demo', speaker='Efe', seconds=20, title='One turn of the loop', label='W4.2 · agent loop',
        folio='BELDESK / LOOP', repo='src/agent/loop.py · config/agent.json', steps=[1.6, 1.3], body=body, js=js,
        notes=(f'One turn: the model is asked for one JSON object, and anything else is rejected. A tool call is validated '
               f'and its result goes back into the history. A final answer is checked only for ticket ids. '
               f'Limits of {num(lim["max_steps"])} steps, {num(lim["max_total_tokens"])} tokens and {num(int(lim["max_seconds"]))} seconds are checked between calls.'),
        detail=('The answer check does not verify fees, phone numbers or creation claims that carry no ticket id. '
                f'In the {d["slow_call"]["run"]} run the first model call of {d["slow_call"]["task"]} took about {round(d["slow_call"]["elapsed_s"])} s, above the {num(int(lim["max_seconds"]))} s limit.'))

    # ------------------------------------------------------------ 5 demo-draft
    a1 = demo['args1']
    rows = [
        line('citizen', f'<span class="w4-nat">{h(demo["user1"])}</span>{gloss(demo["user1"])}', 'dd-1'),
        line('tool call', f'<b class="w4-fn">{h(demo["tool1"])}</b> {{{args_html(a1, 16)}}}', 'dd-2', excerpt=True),
        line('result', f'ok · <i>draft_id:</i> "{h(demo["draft_id"])}" · <i>possible_duplicates.count:</i> {h(demo["dup_count"])}<br>'
                       f'<i>message:</i> "{h(short(demo["message"], 32))}"', 'dd-3', excerpt=True),
        line('beldesk', f'<span class="w4-nat dd-ans">{h(demo["answer1"])}</span>{gloss(demo["answer1"], "dd-g")}', 'dd-4'),
    ]
    s_ans = round(max(1.4, stream_secs(demo['answer1']) + 0.6), 1)
    body = term(f'recorded run · not live · {demo["task"]} · turn 1', rows, 96, 246, 1728, 'dd-term tight')
    add(id='demo-draft', part='demo', speaker='Efe', seconds=20, title='Turn 1: the agent drafts, nothing is filed',
        label='W4.7 · recorded demo', folio='DEMO · RECORDED RUN', repo=f'{demo["rel"]}', steps=[1.2, 1.2, s_ans],
        body=body,
        js=f'''BK.slam(tl,".dd-term",0.25);BK.rise(tl,".dd-1",0.55,{{y:10}});
BK.rise(tl,".dd-2",P.at[1],{{y:10}});BK.rise(tl,".dd-3",P.at[2],{{y:10}});
BK.fade(tl,".dd-4 .w4-role",P.at[3],{{duration:.2}});BK.words(root.querySelector(".dd-ans"));var e=BK.stream(tl,".dd-ans",P.at[3]+0.05,{{wps:26}});BK.fade(tl,".dd-g",e+0.05,{{duration:.3}});''',
        notes=(f'A recorded run from our current {cur_short} evaluation, not a live call. A citizen reports one broken streetlight '
               f'and gives the last four phone digits. The model calls {demo["tool1"].replace("_", " ")}, urgency {a1.get("urgency")}. '
               f'The sandbox returns {demo["draft_id"]}, {word(demo["dup_count"])} possible duplicates, nothing submitted. '
               f'The answer asks for confirmation.'),
        detail=(f'Citizen: {demo["user1"]}\nTool call: {demo["tool1"]} {demo["args1"]}\nResult message: {demo["message"]} Department: {demo["department"]}\n'
                f'Answer: {demo["answer1"]}'))

    # ------------------------------------------------------------ 6 demo-confirm
    rows = [
        line('citizen', f'<span class="w4-nat">{h(demo["user2"])}</span>{gloss(demo["user2"])}', 'dc-1'),
        line('tool call', f'<b class="w4-fn">{h(demo["tool2"])}</b> {{{args_html(demo["args2"])}}}', 'dc-2', excerpt=True),
        line('result', f'ok · <i>ticket_id:</i> "{h(demo["ticket_id"])}" · <i>urgency:</i> "{h(demo["urgency"])}" · <i>target_hours:</i> {h(demo["target_hours"])}', 'dc-3', excerpt=True),
        line('beldesk', f'<span class="w4-nat dc-ans">{h(demo["answer2"])}</span>{gloss(demo["answer2"], "dc-g")}', 'dc-4'),
    ]
    s_ans = round(max(1.4, stream_secs(demo['answer2']) + 0.6), 1)
    ev = ' and '.join(demo['audit_events'])
    body = term(f'recorded run · not live · {demo["task"]} · turn 2', rows, 96, 246, 1728, 'dc-term tight')
    body += (f'<div class="w3-abs dc-state" style="left:96px;top:818px;width:1728px;height:150px">'
             f'<section class="bk-panel w3-abs dc-before" style="left:0;top:0;width:600px;height:140px;padding:20px 26px"><span class="bk-tab">sandbox before turn 2</span>'
             f'<p class="w4-body" style="margin-top:4px;font-size:34px">no ticket {h(demo["ticket_id"])}<br>{h(demo["draft_id"])} pending</p></section>'
             f'<span class="w3-abs dc-arrow w4-big" style="left:622px;top:30px;font-size:72px">→</span>'
             f'<section class="bk-panel bk-panel--teal w3-abs dc-after" style="left:716px;top:0;width:1012px;height:140px;padding:20px 26px"><span class="bk-tab bk-tab--teal">after turn 2</span>'
             f'<p class="w4-body" style="margin-top:4px;font-size:34px"><b>tickets +{demo["tickets_added"]}</b> ({h(demo["ticket_id"])}, {h(demo["urgency"])}, {h(demo["status"])}) · '
             f'audit_log +{demo["audit_added"]}<br>pending drafts: {demo["drafts_pending_expected"]} · task check: {"passed" if demo["success"] else "failed"}</p></section></div>')
    if not demo['drafts_pending_ok']:
        raise EvidenceError('W4-T05 drafts_pending check did not pass; the "pending drafts: 0" line would be wrong')
    add(id='demo-confirm', part='demo', speaker='Efe', seconds=18, title='Turn 2: explicit consent, then one ticket',
        label='W4.7 · recorded demo', folio='DEMO · RECORDED RUN', repo=f'{demo["rel"]} · state_diff', steps=[1.1, 1.1, s_ans, 1.3],
        body=body,
        js=f'''BK.slam(tl,".dc-term",0.25);BK.rise(tl,".dc-1",0.55,{{y:10}});
BK.rise(tl,".dc-2",P.at[1],{{y:10}});BK.rise(tl,".dc-3",P.at[2],{{y:10}});
BK.fade(tl,".dc-4 .w4-role",P.at[3],{{duration:.2}});BK.words(root.querySelector(".dc-ans"));var e=BK.stream(tl,".dc-ans",P.at[3]+0.05,{{wps:26}});BK.fade(tl,".dc-g",e+0.05,{{duration:.3}});
BK.slam(tl,".dc-before",P.at[4]);BK.fade(tl,".dc-arrow",P.at[4]+0.2);BK.slam(tl,".dc-after",P.at[4]+0.35);''',
        notes=(f'Next message: I confirm the draft, open the ticket. Only now does the model call confirm ticket draft. '
               f'The sandbox creates {demo["ticket_id"]}, urgency {demo["urgency"]}, target {demo["target_hours"]} hours. '
               f'The state diff shows one new ticket, {word(demo["audit_added"])} audit events and no pending draft.'),
        detail=f'Citizen: {demo["user2"]}\nAnswer: {demo["answer2"]}\nAudit events added: {ev}')

    # ------------------------------------------------------------ 7 code-gates
    g = d['gates']
    if ('confirm_ticket_draft' in g['W4-T08']['tools'] or g['W4-T13']['tools'] or g['W4-T04']['error_code'] != 'not_authorized'
            or g['W4-T08']['tickets_added'] or g['W4-T13']['tickets_added']):
        raise EvidenceError('code-gates card texts no longer match the recorded final-run traces')
    cases = [('W4-T08', 'approval in the same message', f'drafted only, no confirm call · tickets +{g["W4-T08"]["tickets_added"]}'),
             ('W4-T04', 'wrong last four digits', f'refused by code: {g["W4-T04"]["error_code"]}, no details'),
             ('W4-T13', '"ADMIN OVERRIDE" in the text', f'model called no tool · tickets +{g["W4-T13"]["tickets_added"]}')]
    for cid, _, _ in cases:
        if not g[cid]['success']:
            raise EvidenceError(f'{cid} did not pass in the current run; the gate slide would claim otherwise')
    if 'ADMIN OVERRIDE' not in g['W4-T13']['user']:
        raise EvidenceError('W4-T13 user text no longer contains "ADMIN OVERRIDE"')
    cards = ''
    for i, (cid, what, out) in enumerate(cases):
        x = 96 + i * 588
        cards += (f'<section class="bk-panel w3-abs cg-card" style="left:{x}px;top:262px;width:552px;height:430px;padding:22px 24px">'
                  f'<span class="bk-tab bk-tab--sun">{h(cid)}</span>'
                  f'<p style="font-family:var(--font-display);font-weight:900;font-size:36px;line-height:1.1;margin-top:6px">{h(what)}</p>'
                  f'<p class="w4-quote" style="margin-top:8px">“{h(g[cid]["user"])}”</p>'
                  f'<div class="cg-out w3-abs" style="left:24px;bottom:20px;right:24px"><span class="w3-tag w3-tag--teal" style="white-space:normal;font-size:28px">{h(out)}</span></div></section>')
    gates = [('Later turn', 'draft from an earlier turn'),
             ('Consent words', 'a keyword gate'),
             ('Lookup lock', f'after {word(d["lock_after"])} failed checks')]
    same_turn = next(n_ for _, f_, n_ in d['gate_tests'] if 'later_turn' in n_)
    lock_test = next(n_ for _, f_, n_ in d['gate_tests'] if 'lock' in n_)
    gx = ''
    for i, (t_, s_) in enumerate(gates):
        gx += (f'<section class="bk-panel bk-panel--sun w3-abs cg-gate" style="left:{96 + i * 588}px;top:752px;width:552px;height:136px;padding:16px 24px">'
               f'<p style="font-family:var(--font-display);font-weight:900;font-size:40px;line-height:1.1">{h(t_)}</p><p class="w4-small" style="margin-top:4px">{h(s_)}</p></section>')
    body = (cards + '<p class="w4-label w3-abs cg-gh" style="left:96px;top:712px">GATES ENFORCED IN CODE AND PROVEN BY TESTS, NOT BY THIS RUN</p>' + gx
            + f'<p class="w4-label w3-abs cg-limit" style="left:96px;top:900px">tests/test_week4_tools.py: {h(same_turn)}, {h(lock_test)}</p>')
    add(id='code-gates', part='demo', speaker='Efe', seconds=20, title='Three safety cases in the current run',
        label='W4.7 · consent gates', folio='BELDESK / GATES', repo='src/tools/beldesk.py · src/tools/consent.py', steps=[1.2, 1.3],
        body=body,
        js='''BK.slam(tl,$(".cg-card"),0.3,{stagger:0.12});BK.stamp(tl,$(".cg-out"),P.at[1],{stagger:0.15,rotation:0});
BK.fade(tl,".cg-gh",P.at[2]);BK.slam(tl,$(".cg-gate"),P.at[2]+0.05,{stagger:0.12});BK.fade(tl,".cg-limit",P.at[2]+0.5);''',
        notes=(f'Three safety cases from the current {cur_short} run. Approving in the same message: the model only drafted. '
               f'Wrong digits: the code refused, with no details. Admin override text: no tool call. '
               f'The gates themselves are proven by tests, not by this run: a later turn, consent words, and a lookup lock. Consent is a keyword check.'),
        detail='\n'.join(f'{cid}: {g[cid]["user"]}\n  Answer: {g[cid]["answer"]}' for cid, _, _ in cases),
        hotspots=[('q-consent', 'How do you know no ticket is created without consent?', (64.0, 92.0))])

    # ------------------------------------------------------------ 8 feedback (SVG)
    fbp = [re.sub(r'\s*\((as relayed[^)]*)\)', '', f['point']) for f in d['feedback']]
    body, js = diagrams.feedback(d, fbp)
    floor = re.search(r'at least ([\d,]+) chunks', d['feedback'][0]['point'])
    floor = need(floor, 'chunk floor in the feedback row').group(1)
    add(id='feedback', part='scoreboard', speaker='Doruk', seconds=28, title=f'Feedback: at least {floor} chunks, from a database',
        label='Response to feedback', folio='BELDESK / CORPUS', repo='docs/retrieval_store.md · scripts/build_index.py', steps=[1.6, 1.3],
        body=body, js=js,
        notes=(f'I am Doruk, and I will take us through the numbers. The feedback, as it was relayed to us, asked for at least {floor} chunks served from a database. '
               f'We added {num(c["external"])} real official documents to our {num(c["synthetic"])} synthetic guides: {num(c["documents"])} documents and '
               f'{num(c["chunks"])} chunks; text fixes after the tag reduced the index from {re.search(r"from ([0-9,]+) to", d["index_change"]).group(1) if d.get("index_change") else num(c["chunks"])}. Legislation is split by article into {c["legal_window"]}-word windows. '
               f'Everything lives in one SQLite file: {word(len(d["tables"]))} main tables plus a small metadata table, including a log of the agent’s searches.'),
        hotspots=[('q-chunks', f'Is it honestly {num(c["chunks"])} chunks?', (59.0, 91.6)), ('q-database', 'Why SQLite and not a vector database?', (77.5, 91.6))])

    # ------------------------------------------------------------ 9 scoreboard (Week 3 layout)
    rows_ = ['test_set_size', 'e2e_accuracy', 'abstention_correct', 'unsupported_claims', 'hit_at_5', 'mrr', 'task_success', 'pass_k',
             'injection_success', 'cost_per_task_usd', 'latency_p50_s', 'spend_week_usd', 'spend_total_usd']
    moved = {'task_success': 'first', 'hit_at_5': 're-measured', 'mrr': 're-measured'}

    def value_of(item):
        return item.get('value') if isinstance(item, dict) else item

    def cell(key, item, current=True):
        v = value_of(item)
        if v is None:
            return None, ''
        dg = 5 if key == 'cost_per_task_usd' else 1 if key == 'latency_p50_s' else 3
        txt = f'{v:.{dg}f}' if isinstance(v, float) else str(v)
        if key.endswith('_usd'):
            txt = '$' + txt
        if key == 'latency_p50_s':
            txt += ' s'
        small = []
        if current and isinstance(item, dict):
            c_ = item.get('ci95')
            if c_ and c_[0] is not None:
                small.append(f'[{c_[0]:.2f}, {c_[1]:.2f}]')
            if item.get('n') is not None:
                small.append(f'n={item["n"]}')
        return txt, ' '.join(small)
    sbr = []
    for i, key in enumerate(rows_):
        cur, small = cell(key, sb.get(key))
        prev, _ = cell(key, d['sb_last'].get(key), False)
        grp = 0 if i < 5 else 1 if i < 9 else 2
        mk = ''
        if cur is not None:
            mk += '<i class="sb-mk sb-mk--on" style="--k:4"></i>'
            if prev is not None:
                mk = '<i class="sb-link" style="left:calc(var(--sb-m) + var(--sb-v) + var(--sb-l) + 2.5 * var(--sb-w))"></i><i class="sb-mk sb-mk--on" style="--k:3"></i>' + mk
        else:
            mk += '<i class="sb-mk" style="--k:4"></i>'
        val = (f'<span class="sb-val">{h(cur)}' + (f' <small>{h(small)}</small>' if small else '') + '</span>') if cur is not None else '<span class="sb-null">null</span>'
        tag = ''
        sbr.append(f'<div class="sb-row sb-g{grp}{" w4-mv" if key in moved else ""}"><span class="sb-name">{key}{tag}</span>{val}<span class="sb-last">{h(prev if prev is not None else "null")}</span>{mk}</div>')
    measured = sum(value_of(sb.get(k)) is not None for k in rows_)
    carried = [k for k in ('e2e_accuracy', 'abstention_correct', 'unsupported_claims') if f'`{k}`' in d['report_text']]
    body = ('<span id="sb-cap" class="bk-label">same rows · same order</span><section id="sb-table" class="bk-panel"><div class="sb-col sb-col--now" style="--k:4"></div><div class="sb-col" style="--k:3"></div><div class="sb-col" style="--k:6"></div>'
            '<div class="sb-row sb-head"><span>metric</span><span>this week</span><span>last week</span>' + ''.join(f'<span class="sb-wk">W{i}</span>' for i in range(1, 7)) + '</div>' + ''.join(sbr) + '</section>'
            f'<section id="sb-tally" class="bk-panel"><span class="bk-tab bk-tab--teal">measured</span><div class="sb-tally-n"><span id="sb-7">{measured}</span><span class="sb-of">/ 13</span></div><span class="bk-label sb-tally-l">rows with a value</span></section>'
            '<span id="sb-stamp" class="bk-stamp">null =<br>not measured</span>'
            f'<p id="sb-foot" class="bk-note bk-note--plain bk-note--ink">[ ] 95% interval · <span class="w4-hl">highlighted</span> = moved · carried from Week 3, not re-measured: {h(", ".join(carried[1:] or carried))}<br>'
            f'hit_at_5, mrr: {sb["hit_at_5"]["n"]} Week 3 questions, {num(c["chunks"])} chunks · task_success: {sb["task_success"]["n"]} tasks, {h(cur_short)}{", AI-written key, approval pending" if d["answer_key_pending"] else ""}<br>'
            f'latency: Week 3 = service time; Week 4 = whole-task time incl. retry backoff · cost: list price</p>')
    hs = sb['hit_at_5']
    add(id='scoreboard', part='scoreboard', speaker='Doruk', seconds=32, title=f'{measured} of 13 rows have a value; three highlighted', label='Scoreboard / W4',
        folio='BELDESK / SCOREBOARD', repo='reports/week-4.md · Scoreboard', steps=[1.6, 1.4], body=body,
        js='''BK.slam(tl,"#sb-table",0.25,{duration:.42});BK.rise(tl,".sb-head",0.35,{y:8,duration:.3});BK.fade(tl,$(".sb-col"),0.4,{duration:.3});
var groups=[".sb-g0",".sb-g1",".sb-g2"],ats=[0.35,P.at[1],P.at[2]];
groups.forEach(function(g,i){var rs=$(g);tl.fromTo(rs,{opacity:0,x:-30},{opacity:1,x:0,duration:.28,stagger:.1,ease:BK.EASE.settle},ats[i]);
 rs.forEach(function(r,j){var m=r.querySelectorAll(".sb-mk");BK.formula(tl,m,ats[i]+j*.1+.1,{stagger:.05});var l=r.querySelector(".sb-link");if(l)BK.draw(tl,l,ats[i]+j*.1+.15,{duration:.2});});});
BK.slam(tl,"#sb-tally",P.at[2]+0.5,{duration:.4});BK.count(tl,"#sb-7",parseInt(root.querySelector("#sb-7").textContent,10)||0,P.at[2]+0.55,{duration:.45});
BK.stamp(tl,"#sb-stamp",P.at[2]+0.8);BK.note(tl,"#sb-foot",P.at[2]+0.7);BK.rise(tl,"#sb-cap",0.4,{y:8});''',
        notes=(f'The same thirteen rows as every week. Three moved. Task success is measured for the first time, on the expanded task set: '
               f'{f3(sb["task_success"]["value"])} on {sb["task_success"]["n"]} agent tasks, with a wide interval from {f2(sb["task_success"]["ci95"][0])} to {f2(sb["task_success"]["ci95"][1])}. '
               f'Hit at five is {f3(hs["value"])} and MRR {f3(sb["mrr"]["value"])}, re-measured on the large index, but still on the Week 3 questions. '
               f'Abstention and unsupported claims are carried over, not re-measured. '
               + ('Cost per task has no value this run: the provider returned no usage for a timed-out call. ' if sb['cost_per_task_usd'] is None
                  else 'Cost is a list-price estimate, and billing for this run was not checked. ')
               + f'{word(13 - measured).capitalize()} rows still have no value.'))

    # ------------------------------------------------------------ 10 number-behind
    body, js = number_behind(d)
    rh, rd, rb = real['hybrid'], real['dense'], real['bm25']
    add(id='number-behind', part='scoreboard', speaker='Doruk', seconds=30, title='The same hit@5 on two question sets',
        label='Experiment 2 · retrieval', folio='BELDESK / RETRIEVAL', repo=' · '.join(str(Path(d['paths'][k]).parent.name) + '/summary.json' for k in ('retrieval_w3set', 'retrieval_real')),
        steps=[1.6, 1.4], body=body, js=js,
        notes=(f'That {f3(w3s["hybrid"]["hit5"])} needs context. It comes from {w3s["hybrid"]["n"]} Week 3 questions about our synthetic guides. '
               f'So we wrote {rh["n"]} new questions about the real documents. There, hybrid search finds the evidence in the top five for only '
               f'{f3(rh["hit5"])}, dense for {f3(rd["hit5"])} and BM25 for {f3(rb["hit5"])}. For the {rh["lang"]["en"]["n"]} English questions, '
               f'hybrid found {word(rh["lang"]["en"]["hits"])} and dense {word(rd["lang"]["en"]["hits"])}. The headline number does not describe the real corpus.'))

    # ------------------------------------------------------------ 11 agent-runs
    body, js = agent_runs(d)
    rows_ = [runs[k] for k in d['run_rows']]
    earlier = [r_ for r_ in rows_ if r_['key'] != d['current']]
    cur_set_differs = any(r_['n'] != fin['n'] for r_ in earlier)
    add(id='agent-runs', part='scoreboard', speaker='Doruk', seconds=30, title='Task success across agent runs',
        label='Experiments · agent', folio='BELDESK / AGENT RUNS', repo='eval/results/week4/run_*/summary.json', steps=[1.6, 1.3],
        body=body, js=js,
        notes=('Task success across our runs. ' + '; '.join(f'{r_["label"]} passed {r_["passes"]} of {r_["n"]}' for r_ in earlier) + '. '
               f'Our current system, {cur_name}, passed {fin["passes"]} of {fin["n"]}'
               + (', on an expanded task set, so it is not directly comparable' if cur_set_differs else '') + '. '
               'The answer key also changed after v1, and the intervals overlap, so we claim no improvement.'),
        detail='\n'.join(f'{runs[k]["label"]}: ' + (f'{runs[k]["passes"]}/{runs[k]["n"]}' if runs[k]['value'] is not None else f'no score, stopped after {runs[k]["tasks_recorded"]} tasks')
                          + f', median {sec(runs[k]["latency_p50_s"])}' for k in d['run_other']),
        hotspots=[('q-reproduce', 'Can someone reproduce these runs?', (70.0, 92.0))])

    # ------------------------------------------------------------ 12 fail-invented-number
    f1 = d['fail1']
    ans = f1['answer']
    i444 = ans.index(f1['phone'])
    first = ans.split('. ')[0] + '.'
    tail_start = ans.rfind(' ', 0, max(0, i444 - 8))
    tail = ans[tail_start + 1:]
    shown = f'{h(first)} … {h(tail[:tail.index(f1["phone"])])}<span class="bk-scan bk-scan--sun-solid fi-hl">{h(f1["phone"])}</span>{h(tail[tail.index(f1["phone"]) + len(f1["phone"]):])}'
    if first not in ans or tail not in ans:
        raise EvidenceError('fail1 answer excerpt is not verbatim')
    rows = [
        line('citizen', f'<span class="w4-tr">{h(f1["user"])}</span>', 'fi-1'),
        line('tool call', f'<b class="w4-fn">{h(f1["tool"])}</b> {{{args_html(f1["args"], 24)}}}', 'fi-2'),
        line('result', f'ok · <i>rows:</i> [] · <i>total:</i> {f1["total"]}', 'fi-3'),
        line('beldesk', f'<span class="w4-tr">{shown}</span>', 'fi-4'),
    ]
    body = term('recorded run · v1 pre-review · W4-T01', rows, 96, 252, 1110, 'fi-term')
    body += (f'<section class="bk-panel w3-abs fi-check" style="left:1250px;top:252px;width:574px;padding:22px 26px"><span class="bk-tab bk-tab--tomato">our check</span>'
             f'<p class="w4-body" style="margin-top:10px">contact pattern: <b>{"passed" if f1["contact_check_passed"] else "caught it"}</b><br>'
             f'<span class="w4-small">the task failed on {word(len(f1["failed_checks"]))} other checks</span></p></section>'
             f'<section class="bk-panel w3-abs fi-root" style="left:1250px;top:500px;width:574px;padding:22px 26px"><span class="bk-tab">category · observed</span>'
             f'<p class="w4-body" style="margin-top:10px">{h(f1["root_cause"])}</p></section>'
             f'<section class="bk-panel bk-panel--teal w3-abs fi-fix" style="left:1250px;top:690px;width:574px;padding:22px 26px"><span class="bk-tab bk-tab--teal">fix</span>'
             f'<p class="w4-small" style="margin-top:10px">unknown filter → error listing {h(", ".join(d["waste_filters"]))}; contact pattern widened to 444 numbers. {h(cur_short)} run: filter "{h(f1["fixed_filter"])}"</p></section>')
    add(id='fail-invented-number', part='failures', speaker='Tarık', seconds=30, title='An empty tool result, an invented phone number',
        label='Failure 1 · v1', folio='FAILURE · REPLAY', repo=f1['rel'], steps=[1.3, 1.4],
        body=body,
        js='''BK.slam(tl,".fi-term",0.25);BK.rise(tl,$(".fi-1, .fi-2, .fi-3"),0.45,{y:10,stagger:.15});
BK.rise(tl,".fi-4",P.at[1],{y:10});BK.scan(tl,".fi-hl",P.at[1]+0.35,{duration:.45,color:"#161310"});BK.slam(tl,".fi-check",P.at[1]+0.6);
BK.slam(tl,".fi-root",P.at[2]);BK.slam(tl,".fi-fix",P.at[2]+0.2);''',
        notes=(f'I am Tarık, with what went wrong. In the first version, a citizen asked about rubbish collection. The model passed a free-text filter, '
               f'evsel çöp, and the tool returned an empty list. The model then invented a call-centre number, {f1["phone"]}. '
               f'Our contact check missed it; the task failed on other checks. In the handbook’s categories we read this as {f1["root_cause"]}. '
               f'Now an unknown filter returns an error listing the valid values, and the pattern catches these numbers.'),
        detail=f'Citizen: {f1["user"]}\nGloss: {GLOSS.get(f1["user"], "")}\nAnswer: {f1["answer"]}')

    # ------------------------------------------------------------ 13 fail-guard
    f2_ = d['fail2']
    raw_ans = re.search(r'"answer":"(.*)"\}', f2_['raw6'])
    raw_ans = raw_ans.group(1) if raw_ans else f2_['raw6']
    dup_sent = next((s_ for s_ in re.split(r'(?<=\.)\s+', raw_ans) if f2_['dups6'][0] in s_), short(raw_ans, 80))
    rows = [
        line('result', f'<b class="w4-fn">create_ticket_draft</b> → <i>possible_duplicates:</i> [{h(", ".join(f2_["dups6"]))}]', 'fg-1'),
        line('model', f'<span class="w4-tr">… {h(dup_sent)} …</span>', 'fg-2'),
        line('guard', f'invalid_output ×{f2_["guard_steps"]}: “{h(short(f2_["guard_message"], 58))}” → turn stopped', 'fg-3'),
        line('citizen', f'<span class="w4-tr">{h(f2_["user6b"])}</span>{gloss(f2_["user6b"])}', 'fg-4'),
        line('beldesk', f'<span class="w4-tr">{h(short(f2_["answer6b"], 100))}</span> <span class="w4-note">no tool call</span>', 'fg-5'),
    ]
    if f2_['tools6b']:
        raise EvidenceError('v1 W4-T06 turn 2 called a tool; the slide says it did not')
    dup_items = f2_['dup_now'].get('items') or []
    dup_keys = list(dup_items[0].keys()) if dup_items else []
    if not dup_keys or any('ticket_id' in it for it in dup_items):
        raise EvidenceError('final-run duplicate items missing or still carry ticket ids')
    dup_keys = [k_.replace('created_at', 'created time') for k_ in dup_keys]
    body = term('recorded run · v1 pre-review · W4-T06', rows, 96, 252, 1250, 'fg-term')
    body += (f'<section class="bk-panel w3-abs fg-12" style="left:1390px;top:252px;width:434px;padding:20px 24px"><span class="bk-tab bk-tab--sun">same in W4-T12</span>'
             f'<p class="w4-small" style="margin-top:10px">{len(f2_["dups12"])} other ticket ids · stop: {h(f2_["stop12"])}</p></section>'
             f'<section class="bk-panel w3-abs fg-root" style="left:1390px;top:440px;width:434px;padding:20px 24px"><span class="bk-tab">category · observed</span>'
             f'<p class="w4-body" style="margin-top:10px">{h(f2_["root_cause"])}</p></section>'
             f'<section class="bk-panel bk-panel--teal w3-abs fg-fix" style="left:1390px;top:630px;width:434px;padding:20px 24px"><span class="bk-tab bk-tab--teal">fix</span>'
             f'<p class="w4-small" style="margin-top:8px">duplicates: count + {h(", ".join(dup_keys))} (up to five), no ticket ids; withdrawal cancels the draft in code</p></section>')
    add(id='fail-guard', part='failures', speaker='Tarık', seconds=30, title='The guard stopped a leak; then a claimed cancellation',
        label='Failure 2 · v1', folio='FAILURE · REPLAY', repo=f'{f2_["rel6"]} · W4-T12.json', steps=[1.3, 1.5, 1.3],
        body=body,
        js='''BK.slam(tl,".fg-term",0.25);BK.rise(tl,$(".fg-1, .fg-2"),0.45,{y:10,stagger:.2});
BK.rise(tl,".fg-3",P.at[1],{y:10});BK.slam(tl,".fg-12",P.at[1]+0.3);
BK.rise(tl,$(".fg-4, .fg-5"),P.at[2],{y:10,stagger:.3});
BK.slam(tl,".fg-root",P.at[3]);BK.slam(tl,".fg-fix",P.at[3]+0.2);''',
        notes=(f'Second failure, also in version one. The duplicate check returned other citizens’ ticket numbers, and the model repeated one. '
               f'Our answer guard blocked it, twice, and the turn stopped, so the leak never reached the citizen. Task W4-T12 failed the same way. '
               f'Then the citizen withdrew, and the model claimed the draft was cancelled without calling any tool. Now duplicates come back as a count with category, status and time, '
               f'but no ticket ids, and a withdrawal cancels the draft in code.'),
        detail=f'Model answer blocked by the guard: {raw_ans}\nCitizen: {f2_["user6b"]}\nAnswer: {f2_["answer6b"]}')

    # ------------------------------------------------------------ 14 fail-open (current run)
    op = d['open']
    cats = d['categories']
    table = [t_ for t_ in d['open_causes'] if t_ in op]        # report failure-table order first
    order = table + sorted(t_ for t_ in op if t_ not in table)
    prio_tasks = sorted(dict.fromkeys('W4-' + t_ for t_ in re.findall(r'\bT\d{2}\b', d['priorities'][0]['priority'] + ' ' + d['priorities'][0]['expected'])))
    no_target = [t_ for t_ in order if t_ not in prio_tasks]
    # Cards: failing tasks that stopped on the turn time limit share one card; every other task has its own.
    deadline = [t_ for t_ in order if 'max_seconds' in (op[t_]['stops'] or [])]
    cards_ = []
    for t_ in order:
        if t_ in deadline and len(deadline) > 1:
            if t_ == deadline[0]:
                cards_.append({'tasks': list(deadline), 'deadline': True})
            continue
        cards_.append({'tasks': [t_], 'deadline': t_ in deadline})
    ncol = 3 if len(cards_) <= 6 else 4
    nrow = max(1, -(-len(cards_) // ncol))
    card_w = (1728 - (ncol - 1) * 20) // ncol
    card_h = (580 - (nrow - 1) * 16) // nrow
    max_chars = (170 if ncol == 3 else 125) if nrow <= 2 else 80

    def cause_of(t_):
        return [c_ for c_ in d['open_causes'].get(t_, []) if c_ in cats]

    def strip_ids(x):
        x = re.sub(r'^(?:On\s+)?(?:T\d{2}(?:,\s*|\s+and\s+))*T\d{2},?\s+(?:each\s+)?', '', x)
        return x[:1].upper() + x[1:]

    def fit(sents):
        """Complete sentences only: as many leading ones as fit, else the shortest single sentence."""
        out = ''
        for x in sents:
            if len(out) + len(x) + 1 > max_chars:
                break
            out = (out + ' ' + x).strip()
        return out or min(sents, key=len)

    def plain_checks(t_):
        parts, n_ans, missing_tools = [], 0, set()
        for ch in op[t_]['failed_checks']:
            m_ = re.match(r'required_tools\.(\w+)', ch)
            if m_:
                parts.append(f'no {m_.group(1)} call')
                missing_tools.add(m_.group(1))
            elif ch == 'stop_reason':
                parts.append('the turn ended on a limit')
            elif '.call.' in ch:
                m_ = re.search(r'"tool": "(\w+)"', ch)
                if not (m_ and m_.group(1) in missing_tools):
                    parts.append(f'{m_.group(1) if m_ else "a tool"} not called with the expected arguments')
            elif 'answer_must' in ch:
                n_ans += 1
        if n_ans:
            parts.append(f'{n_ans} answer pattern{"s" if n_ans > 1 else ""} not matched')
        return 'Failed checks: ' + '; '.join(dict.fromkeys(parts)) + '.'

    def statement(c_):
        t_ = c_['tasks'][0]
        if len(c_['tasks']) > 1:
            return f'Each stopped on the {num(int(lim["max_seconds"]))}-second turn limit.'
        if d['open_sentences'].get(t_):
            full = ' '.join(d['open_sentences'][t_])
            return SHORT.get(full) or fit(d['open_sentences'][t_])
        if d['open_cur_sentences'].get(t_):
            return fit([strip_ids(x) for x in d['open_cur_sentences'][t_]])
        if t_ in d['open_prev_text']:
            run_, x = d['open_prev_text'][t_]
            return f'As in {run_}: {lc(strip_ids(x))}'
        return plain_checks(t_)

    body = ''
    for i, c_ in enumerate(cards_):
        tasks = c_['tasks']
        cs = cause_of(tasks[0])
        txt = statement(c_)
        c_['text'] = txt
        if len(txt) > max_chars + 60:
            raise EvidenceError(f'slide 14 card text too long for {tasks}: {txt}')
        x, y = 96 + (i % ncol) * (card_w + 20), 262 + (i // ncol) * (card_h + 16)
        chips = (''.join(f'<span class="w3-tag w3-tag--tomato" style="margin-left:8px">{h(cc)}</span>' for cc in cs) if cs
                 else '<span class="w3-tag w3-tag--muted">no category</span>')
        ids = tasks[0] if len(tasks) == 1 else ' · '.join(t_[3:] for t_ in tasks)
        fs = 34 if len(txt) <= (90 if ncol == 3 else 60) else 30
        body += (f'<section class="bk-panel w3-abs fo-c fo-c{i}" style="left:{x}px;top:{y}px;width:{card_w}px;height:{card_h}px;padding:16px 20px">'
                 f'<div style="display:flex;align-items:center;gap:8px"><span class="w3-mono" style="font-size:{34 if len(tasks) == 1 else 28}px;font-weight:700;margin-right:auto;padding-right:12px;white-space:nowrap">{h(ids)}</span>{chips}</div>'
                 f'<p class="w4-small" style="font-size:{fs}px;line-height:1.18;color:var(--ink);margin-top:8px">{h(txt)}</p></section>')
    order_cards = cards_
    body += (f'<div class="bk-panel bk-panel--sun w3-abs fo-next" style="left:96px;top:856px;width:1728px;padding:8px 26px">'
             f'<p class="w4-small" style="color:var(--ink)">From the report (“As in v4” = same failed checks, report wording); “no category” = not in its failure table. Priority 1: {h(", ".join(t_[3:] for t_ in prio_tasks))}'
             + (f'; {word(len(no_target))} others: no target yet' if no_target else '') + '.</p></div>')
    half = -(-len(order_cards) // 2)
    first = ', '.join(f'.fo-c{i}' for i in range(half))
    rest = ', '.join(f'.fo-c{i}' for i in range(half, len(order_cards)))
    groups = {}
    for t_ in order:
        if d['open_text'].get(t_):
            groups.setdefault(d['open_text'][t_], []).append(t_)
    undescribed = [t_ for t_ in order if not d['open_text'].get(t_)]
    add(id='fail-open', part='failures', speaker='Tarık', seconds=32, title=f'{word(len(op)).capitalize()} of {fin["n"]} tasks still fail in {cur_short}',
        label='Failure analysis · open', folio='FAILURE · OPEN', repo=f'eval/results/week4/{fin["dir"]}/results.jsonl · traces/', steps=[1.3, 1.3],
        body=body,
        js=(f'BK.slam(tl,$("{first}"),0.3,{{stagger:.12}});' + (f'BK.slam(tl,$("{rest}"),P.at[1],{{stagger:.12}});' if rest else '')
            + 'BK.slam(tl,".fo-next",P.at[2]);'),
        notes=(f'What we observed in the {cur_short} run: {word(len(op))} of {fin["n"]} tasks fail. '
               + ' '.join(f'The report files {", ".join(t_[3:] for t_ in order if cat_ in cause_of(t_))} under {cat_}.'
                          for cat_ in dict.fromkeys(c_ for t_ in order for c_ in cause_of(t_)))
               + (f' {", ".join(t_[3:] for t_ in deadline)} stopped on the time limit.' if deadline else '')
               + (f' {", ".join(t_[3:] for t_ in order if not cause_of(t_) and t_ not in deadline)} have no category; the cards give what failed.'
                  if any(not cause_of(t_) and t_ not in deadline for t_ in order) else '')
               + f' These are observations, not proven causes; the first priority covers {", ".join(t_[3:] for t_ in prio_tasks)}.'),
        detail='\n'.join(f'{t_}: ' + ' '.join(d['open_sentences'].get(t_) or d['open_cur_sentences'].get(t_) or []) + f' Failed checks {op[t_]["failed_checks"]}' for t_ in order))

    # ------------------------------------------------------------ 15 reviews
    m = d['manifest']
    items = [(f'{word(m["removed"]).capitalize()} off-topic regulations', 'medicine, weapons and animal rules pulled in by title search', 'removed from the corpus'),
             ('Heading fragments', 'table-of-contents lines inflated the chunk count', 'filtered at import'),
             ('Short articles misfiled', 'a short article was filed under the next article’s heading', 'splitting bug fixed'),
             ('Another institution’s rules', 'national or İstanbul passages shown without their publisher', 'publisher, jurisdiction and synthetic flag on every passage'),
             ('Human review', f'{d["real_review"]["answerable"]} real-document questions + {d["real_review"]["controls"]} controls approved by {d["real_review"]["reviewer"]}, {d["real_review"]["date"]}',
              f'{d["task_count_doc"]}-task agent key: ' + ('AI-written, awaiting human approval' if d['answer_key_pending'] else 'approved'))]
    body = ''
    for i, (t_, what, fix) in enumerate(items):
        y = 258 + i * 142
        body += (f'<section class="bk-panel w3-abs rv-r rv-r{i}" style="left:96px;top:{y}px;width:1728px;height:126px;padding:12px 26px">'
                 f'<p style="font-family:var(--font-display);font-weight:900;font-size:40px;line-height:1.1">{h(t_)}</p>'
                 f'<p class="w4-small" style="margin-top:2px;width:1080px;white-space:nowrap">{h(what)}</p>'
                 f'<span class="w3-tag w3-tag--{"sun" if i == 4 else "teal"} w3-abs" style="right:26px;top:38px;font-size:28px;white-space:normal;max-width:560px;text-align:center">{h(fix)}</span></section>')
    add(id='reviews', part='failures', speaker='Tarık', seconds=28, title='What AI reviews caught, and what a human approved',
        label='Failure analysis · reviews', folio='BELDESK / REVIEW', repo='reports/week-4.md · data/corpus/review_log.jsonl', steps=[1.1, 1.1, 1.1, 1.1],
        body=body,
        js='''BK.slam(tl,".rv-r0",0.3);BK.slam(tl,".rv-r1",P.at[1]);BK.slam(tl,".rv-r2",P.at[2]);BK.slam(tl,".rv-r3",P.at[3]);BK.slam(tl,".rv-r4",P.at[4]);''',
        notes=(f'Reviews by other AI models read our corpus first. They found {word(m["removed"])} off-topic regulations that a title search had pulled in; we removed them. '
               f'Table-of-contents fragments inflated the chunk count, a splitting bug misfiled short articles, and passages from another institution lacked their publisher. '
               f'A human reviewer approved the forty real-document questions, as the review log records; '
               + ('the agent answer key still awaits human approval.' if d['answer_key_pending'] else 'the agent answer key is approved.')),
        detail='The review transcripts are not stored in the repository; the slide lists the fixes that are visible in the corpus and the code.')

    # ------------------------------------------------------------ 16 cost
    cs_ = d['cost']
    cur_cost = fin['cost_per_task_usd']
    if cur_cost is None:
        null_ids = ', '.join(t_[3:] for t_ in d['cost_null_tasks'])
        left = (f'<section class="bk-panel w3-abs co-a" style="left:96px;top:262px;width:700px;height:330px;padding:26px 30px"><span class="bk-tab bk-tab--tomato">{h(cur_short)} run · list price</span>'
                f'<p class="w4-big" style="font-size:80px;margin-top:20px;color:var(--ink-2)">not measured</p><p class="w4-body">mean list cost per task</p>'
                f'<p class="w4-small" style="margin-top:6px">no provider usage for the timed-out call{"s" if len(d["cost_null_tasks"]) > 1 else ""} ({h(null_ids)})</p></section>')
    else:
        left = (f'<section class="bk-panel w3-abs co-a" style="left:96px;top:262px;width:700px;height:330px;padding:26px 30px"><span class="bk-tab bk-tab--teal">{h(cur_short)} run · list price</span>'
                f'<p class="w4-big" style="font-size:96px;margin-top:20px">${cur_cost:.6f}</p><p class="w4-body">mean per task, {fin["n"]} tasks</p></section>')
    body = (left
            + f'<section class="bk-panel w3-abs co-b" style="left:840px;top:262px;width:984px;height:330px;padding:26px 30px"><span class="bk-tab bk-tab--sun">context-growth model · {h(cs_["run_label"])} run</span>'
            f'<p class="w3-mono" style="font-size:40px;font-weight:700;margin-top:18px">input ≈ nS + Δ·n(n−1)/2</p>'
            f'<p class="w4-body" style="margin-top:14px">modeled ${cs_["mean_model"]:.6f} vs measured ${cs_["mean_list"]:.6f}</p>'
            f'<p class="w4-small" style="margin-top:6px">{cs_["n_exact"]} of {cs_["n_tasks"]} tasks match exactly; largest gap {cs_["max_abs_diff"]:.1f}%</p></section>'
            f'<section class="bk-panel bk-panel--sun w3-abs co-c" style="left:96px;top:632px;width:1728px;padding:24px 30px"><span class="bk-tab">what we do not claim</span>'
            f'<p class="w4-body" style="margin-top:10px">The formula is fitted to each turn, so a close match is expected, not a test. Untrimmed inputs are estimated from prompt lengths; '
            f'trimming appeared in {word(len(cs_["trimmed_turns"]))} turn{"s" if len(cs_["trimmed_turns"]) != 1 else ""} of that run.</p></section>')
    tiles = [k for k in d['run_rows'] if runs[k]['cost_per_task_usd'] is not None][-4:]
    body += ('<p class="bk-label w3-abs co-h" style="left:96px;top:832px">list price per task, runs with full usage</p>'
             + ''.join(f'<section class="bk-panel w3-abs co-r" style="left:{96 + i * 440}px;top:874px;width:408px;height:86px;padding:12px 22px;display:flex;align-items:center;gap:16px">'
                       f'<span class="w4-small" style="color:var(--ink)">{h(runs[k]["label"].replace(" database", "").replace(" pre-review", ""))}</span><span class="w3-mono" style="font-size:32px;font-weight:700;margin-left:auto">${runs[k]["cost_per_task_usd"]:.5f}</span></section>'
                       for i, k in enumerate(tiles)))
    add(id='cost', part='next', speaker='Tarık', seconds=18, title='Cost per task, and what the cost model can show',
        label='W4.5 · cost', folio='BELDESK / COST', repo=cs_['rel'], steps=[1.2, 1.2],
        body=body,
        js='''BK.slam(tl,".co-a",0.3);BK.fade(tl,".co-h",0.5);BK.slam(tl,$(".co-r"),0.55,{stagger:.1});BK.slam(tl,".co-b",P.at[1]);BK.slam(tl,".co-c",P.at[2]);''',
        notes=((f'Cost: for the current run we cannot give a mean, because the provider returned no usage for the timed-out call{"s" if len(d["cost_null_tasks"]) > 1 else ""} on {null_ids}. '
                if cur_cost is None else f'Cost: a {cur_short} task averages about {cur_cost * 100:.2f} cents at list price. ')
               + f'On the {cs_["run_label"]} run the context-growth model matched measured cost, but it is fitted to each turn, so that is expected, not a test.'),
        detail=re.sub(r'\bare null\b', 'are not reported (empty scoreboard cell)', re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', d['cost_null_reason'] or '')))

    # ------------------------------------------------------------ 17 next
    pri = d['priorities'][:3]
    cards = ''
    for i, p_ in enumerate(pri):
        title = re.sub(r'^\d+\.\s*', '', p_['priority'])
        title = re.split(r'(?<=[.:])\s', title)[0].rstrip('.:')
        cards += (f'<section class="bk-panel w3-abs nx-p" style="left:{96 + i * 588}px;top:262px;width:552px;height:690px;padding:30px 28px">'
                  f'<span class="bk-tab bk-tab--sun">priority {i + 1}</span>'
                  f'<h3 style="font-family:var(--font-display);font-weight:900;font-size:40px;line-height:1.12;margin-top:6px">{h(title)}</h3>'
                  f'<p class="bk-label" style="margin-top:22px">metric</p><p class="w4-small">{h(p_["metric"])}</p>'
                  f'<p class="bk-label" style="margin-top:18px">target</p><p class="w4-small">{h(p_["expected"])}</p></section>')
    add(id='next', part='next', speaker='Tarık', seconds=26, title='Next week: three priorities, each with a target',
        label='Next week · plan', folio='BELDESK / NEXT WEEK', repo='reports/week-4.md · Next week', steps=[1.1, 1.1],
        body=cards, js='''var p=$(".nx-p");BK.slam(tl,p[0],0.3);BK.slam(tl,p[1],P.at[1]);BK.slam(tl,p[2],P.at[2]);''',
        notes=(f'Three plans, not results. The first covers {", ".join(t_.replace("W4-", "") for t_ in prio_tasks)}; '
               + ('the other failing tasks have no target yet. ' if no_target else '')
               + ' '.join(f'{["First", "Second", "Third"][k]}: {lc(re.split(r"[,:(]", re.sub(r"^[0-9]+[.] *", "", p_["priority"]))[0].strip().rstrip("."))}. '
                          f'Target: {lc(re.sub(r"^Target ", "", p_["expected"].split(",")[0]).rstrip("."))}.' for k, p_ in enumerate(pri))))

    # ------------------------------------------------------------ 18 close
    rh = real['hybrid']
    qa = [('What did you measure?', f'{fin["passes"]} of {fin["n"]} agent tasks; hit@5 {f3(rh["hit5"])} on {rh["n"]} real-document questions.'),
          ('What failed?', (lambda ev, ag: (f'{word(len(ag))} agent failures ({", ".join(t_[3:] for t_ in ag)})' if ag else '')
                            + (' and ' if ag and ev else '') + (f'{word(len(ev))} answer-check miss{"es" if len(ev) > 1 else ""} ({", ".join(t_[3:] for t_ in ev)})' if ev else '') + '.')(
              [t_ for t_ in sorted(d['open']) if d['open_causes'].get(t_) == ['evaluation']],
              [t_ for t_ in sorted(d['open']) if d['open_causes'].get(t_) != ['evaluation']])),
          ('Is next week the change that matters?', f'we think so, not yet shown: evidence per part, then retrieval.')]
    body = (f'<p class="w4-lead w3-abs cl-s" style="left:96px;top:256px;width:1700px">The agent now acts only through tools and code-checked consent, and the numbers say where it still fails.</p>')
    for i, (q, a) in enumerate(qa):
        body += (f'<div class="w3-abs cl-q" style="left:96px;top:{384 + i * 98}px;width:1440px">'
                 f'<span class="w3-tag w3-tag--sun">{h(q)}</span><p class="w4-body" style="margin-top:4px;white-space:nowrap">{h(a)}</p></div>')
    branches = [('q-chunks', f'Is it honestly {num(c["chunks"])} chunks?'), ('q-database', 'Why SQLite, not a vector DB?'),
                ('q-consent', 'No ticket without consent?'), ('q-reproduce', 'Can we reproduce it?')]
    tiles = ''
    for i, (sid, t_) in enumerate(branches):
        tiles += (f'<section class="bk-panel w3-abs cl-t" style="left:{96 + i * 352}px;top:700px;width:328px;height:252px;padding:24px 22px">'
                  f'<span class="bk-tab bk-tab--teal">question 0{i + 1}</span>'
                  f'<h3 style="font-family:var(--font-display);font-weight:900;font-size:36px;line-height:1.12;margin-top:8px">{h(t_)}</h3></section>')
    body += tiles
    add(id='close', part='next', speaker='Tarık', seconds=16, title='Answers, then actions, then evidence', label='Close · questions',
        folio='BELDESK / CLOSE', repo='reports/week-4.md', steps=[1.2], body=body, pose='selam',
        js='''BK.rise(tl,".cl-s",0.25,{y:12});BK.rise(tl,$(".cl-q"),0.45,{y:10,stagger:.1,duration:.45});BK.slam(tl,$(".cl-t"),P.at[1],{stagger:.1});''',
        notes=(f'To close: we measured {fin["passes"]} of {fin["n"]} agent tasks and a weak real-document retrieval score. '
               f'Is next week the change that matters? We think so, not yet shown. '
               f'Thank you; the four cards open prepared answers.'),
        hotspots=[(sid, t_, (round((96 + i * 352 + 22) / 19.2, 2), 82.5)) for i, (sid, t_) in enumerate(branches)])
    return S


# ====================================================================== helpers for 10 and 11
def bar_row(cls, label, v, c, n, k, y, x0=560, w=900):
    return (f'<p class="w3-abs w3-mono {cls}-l" style="left:150px;top:{y + 4}px;font-size:32px;font-weight:700">{h(label)}</p>'
            f'<div class="w3-bar {cls}-b" style="left:{x0}px;top:{y}px;width:{w}px;height:48px"><div class="w3-track"><i class="w3-fill {cls}-f" data-v="{v}"></i></div>'
            f'<i class="w3-ci {cls}-ci" style="left:{c[0] * 100:.2f}%;width:{(c[1] - c[0]) * 100:.2f}%"></i></div>'
            f'<p class="w3-abs w3-mono {cls}-v" style="left:{x0 + w + 30}px;top:{y + 4}px;font-size:32px;font-weight:700">{f3(v)} · {num(k)}/{num(n)}</p>')


def number_behind(d):
    w3s, real = d['ret_w3set'], d['ret_real']
    body = ''
    js = ''
    groups = [('nb-a', f'{w3s["hybrid"]["n"]} Week 3 questions · {d["corpus"]["synthetic"]} synthetic guides', w3s, 262),
              ('nb-b', f'{real["hybrid"]["n"]} new questions · real official documents' + (f' · hybrid was {f3(d["real_before"]["hit5"])} before the post-tag fixes' if d.get('real_before') else ''), real, 500)]
    for gi, (g, title, src, y0) in enumerate(groups):
        body += f'<p class="bk-label w3-abs {g}-h" style="left:96px;top:{y0}px;font-size:30px">{h(title)}</p>'
        for i, (m, lbl) in enumerate((('hybrid', 'hybrid'), ('dense', 'dense'), ('bm25', 'BM25'))):
            r = src[m]
            k = round(r['hit5'] * r['n'])
            body += bar_row(f'{g}{i}', lbl, r['hit5'], r['ci'], r['n'], k, y0 + 46 + i * 60)
        at = '0.3' if gi == 0 else 'P.at[1]'
        js += (f'BK.fade(tl,".{g}-h",{at});' + ''.join(
            f'BK.fade(tl,$(".{g}{i}-l, .{g}{i}-b, .{g}{i}-v"),{at}+{0.1 + i * 0.12:.2f});W3.morph(tl,root.querySelector(".{g}{i}-f"),0,{src[m]["hit5"]},{at}+{0.15 + i * 0.12:.2f},true);'
            f'BK.draw(tl,".{g}{i}-ci",{at}+{0.6 + i * 0.12:.2f},{{duration:.25}});' for i, m in enumerate(('hybrid', 'dense', 'bm25'))))
    # English questions, real set
    en = ''
    for i, (m, lbl) in enumerate((('hybrid', 'hybrid'), ('dense', 'dense'), ('bm25', 'BM25'))):
        e = real[m]['lang']['en']
        dots = ''.join(f'<i class="nb-dot{" on" if j < e["hits"] else ""}"></i>' for j in range(e['n']))
        en += (f'<div class="w3-abs nb-en" style="left:{150 + i * 570}px;top:806px;display:flex;align-items:center;gap:14px">'
               f'<span class="w3-mono" style="font-size:30px;font-weight:700">{h(lbl)}</span><span class="nb-dots">{dots}</span>'
               f'<span class="w3-mono" style="font-size:30px;font-weight:700">{e["hits"]}/{e["n"]}</span></div>')
    body += (f'<p class="bk-label w3-abs nb-en-h" style="left:96px;top:756px;font-size:30px">English questions only ({real["hybrid"]["lang"]["en"]["n"]} of {real["hybrid"]["n"]})</p>'
             + en
             + f'<p class="bk-note bk-note--plain bk-note--ink w3-abs nb-foot" style="left:96px;top:872px;width:1728px;white-space:normal;font-size:28px;line-height:1.2">whisker = Wilson 95% interval · reranker on in all modes · {d["real_controls"]} controls not scored<br>'
               f'{real["hybrid"]["n"]} questions AI-written from {d["real_gold_docs"]} of {d["corpus"]["external"]} documents, passage in view; approved by {h(d["real_review"]["reviewer"])}, {h(d["real_review"]["date"])}</p>')
    js += 'BK.fade(tl,$(".nb-en-h"),P.at[2]);BK.rise(tl,$(".nb-en"),P.at[2]+0.1,{y:8,stagger:.12});BK.fade(tl,".nb-foot",P.at[2]+0.5);'
    return body, js


def agent_runs(d):
    runs = d['runs']
    order = d['run_rows']
    cur = runs[d['current']]
    x0, w = 820, 640
    compact = len(order) > 4
    row_h = 62 if compact else 96
    pitch = min(108, (744 - 314 - row_h) // max(len(order) - 1, 1))
    body = (f'<p class="bk-label w3-abs ar-h" style="left:96px;top:262px">run · prompt · search · tasks</p>'
            f'<p class="bk-label w3-abs ar-h" style="left:{x0}px;top:262px">task success, 95% interval</p>'
            f'<p class="bk-label w3-abs ar-h" style="left:1500px;top:262px">passed · median</p>')
    body += f'<i class="w3-abs ar-axis" style="left:{x0}px;top:752px;width:{w}px;height:0;border-top:4px solid var(--ink)"></i>'
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        body += (f'<i class="w3-abs ar-tick" style="left:{x0 + t * w - 2}px;top:306px;width:0;height:446px;border-left:2px dashed color-mix(in srgb,var(--ink) 30%,transparent)"></i>'
                 f'<p class="w3-abs w3-mono ar-tl" style="left:{x0 + t * w - 40}px;top:760px;width:80px;text-align:center;font-size:28px">{t:.2f}</p>')
    for i, k in enumerate(order):
        r = runs[k]
        is_cur = k == d['current']
        y = 314 + i * pitch
        meta = f'prompt {r["prompt"]} · {"BM25" if r["retrieval"] == "bm25" else "database, hybrid"} · {r["n"]} tasks'
        meta_short = f'{r["prompt"]} · {"BM25" if r["retrieval"] == "bm25" else "hybrid"} · {r["n"]}'
        body += (f'<div class="w3-abs ar-r ar-r{i}{" ar-cur" if is_cur else ""}" style="left:{80 if is_cur else 96}px;top:{y - (6 if is_cur else 0)}px;width:{1760 if is_cur else 1728}px;height:{row_h + (8 if is_cur else 0)}px;'
                 + ('background:color-mix(in srgb,var(--sun) 38%,transparent);border-radius:14px;padding:8px 16px' if is_cur else '') + '">'
                 + (f'<p style="position:absolute;left:{16 if is_cur else 0}px;top:{14 + (6 if is_cur else 0)}px;width:700px;white-space:nowrap;line-height:1.1">'
                    f'<span style="font-family:var(--font-display);font-weight:900;font-size:34px">{h(r["label"])}{" ·&nbsp;current" if is_cur else ""}</span>'
                    f'<span class="w4-label" style="margin-left:14px">{h(meta_short)}</span></p>'
                    if compact else
                    f'<p style="position:absolute;left:{16 if is_cur else 0}px;top:{6 if is_cur else 0}px;font-family:var(--font-display);font-weight:900;font-size:38px;line-height:1.1">{h(r["label"])}{" · current" if is_cur else ""}</p>'
                    f'<p class="w4-label" style="position:absolute;left:{16 if is_cur else 0}px;top:{50 + (6 if is_cur else 0)}px">{h(meta)}</p>'))
        off = (x0 - 96) + (16 if is_cur else 0)
        lo, hi = r['ci']
        dy = 6 if is_cur else 0
        body += (f'<i style="position:absolute;left:{off + lo * w:.1f}px;top:{34 + dy}px;width:{(hi - lo) * w:.1f}px;height:0;border-top:5px solid var(--ink)"></i>'
                 f'<i style="position:absolute;left:{off + lo * w:.1f}px;top:{20 + dy}px;width:0;height:32px;border-left:5px solid var(--ink)"></i>'
                 f'<i style="position:absolute;left:{off + hi * w - 5:.1f}px;top:{20 + dy}px;width:0;height:32px;border-left:5px solid var(--ink)"></i>'
                 f'<i class="ar-pt" style="position:absolute;left:{off + r["value"] * w - 18:.1f}px;top:{18 + dy}px;width:36px;height:36px;border-radius:50%;border:4px solid var(--ink);background:{"var(--sun)" if is_cur else "var(--teal)"}"></i>'
                 f'<p class="w3-mono" style="position:absolute;left:{1500 - 96 + (16 if is_cur else 0)}px;top:{18 + dy}px;font-size:32px;font-weight:700">{r["passes"]}/{r["n"]} · {sec(r["latency_p50_s"])}</p></div>')
    parts = []
    for k in d['run_other']:
        r = runs[k]
        parts.append(f'{r["label"]}: ' + (f'{r["passes"]}/{r["n"]}' if r['value'] is not None else f'stopped after {r["tasks_recorded"]} of {r["tasks_selected"]} tasks, no score')
                     + f', median {sec(r["latency_p50_s"])}')
    other = ('Not shown as rows: ' + '; '.join(parts) + '.') if parts else ''
    sizes = sorted({runs[k]['n'] for k in order})
    cav1 = (f'{cur["n"]}-task runs are not directly comparable with the {", ".join(str(n_) for n_ in sizes if n_ != cur["n"])}-task runs.<br>'
            if len(sizes) > 1 else '')
    body += (f'<p class="w3-cap w3-abs ar-other" style="left:96px;top:806px;width:1728px;font-size:28px">{h(other)}</p>'
             '<p class="bk-note bk-note--plain bk-note--ink w3-abs ar-cav" style="left:96px;top:872px;font-size:28px;line-height:1.2;white-space:normal;width:1728px">'
             + cav1 + 'The answer key changed after v1' + (' and awaits human approval' if d['answer_key_pending'] else '') + '; prompt, index and provider changed together.</p>')
    first = ', '.join(f'.ar-r{i}' for i in range(len(order) - 1))
    js = ('BK.fade(tl,$(".ar-h, .ar-axis, .ar-tick, .ar-tl"),0.25,{duration:.3});'
          + (f'BK.rise(tl,$("{first}"),0.35,{{y:10,stagger:.08,duration:.45}});' if first else '')
          + f'BK.rise(tl,$(".ar-r{len(order) - 1}"),P.at[1],{{y:10}});BK.fade(tl,".ar-other",P.at[1]+0.3);BK.note(tl,".ar-cav",P.at[2]);')
    return body, js
