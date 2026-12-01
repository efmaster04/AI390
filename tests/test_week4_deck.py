"""Checks for the generated Week 4 deck (scripts/build_week4_presentation.py) against scripts/week4_deck/CONTRACT.md."""
import base64
from html import escape
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('build_week4_presentation', ROOT / 'scripts/build_week4_presentation.py')
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)
from week4_deck import data as deckdata  # noqa: E402  (the builder put scripts/ on sys.path)

W4 = ROOT / 'eval/results/week4'
CONTRACT = (ROOT / 'scripts/week4_deck/CONTRACT.md').read_text(encoding='utf-8')
INDEX = ROOT / 'docs/index.html'
EV = deckdata.load()          # what the report links: current run, retrieval summaries (no run names in these tests)
CUR = ROOT / EV['paths']['current_run']
RET_W3 = ROOT / EV['paths']['retrieval_w3set']
RET_REAL = ROOT / EV['paths']['retrieval_real']


def jl(path):
    return [json.loads(x) for x in Path(path).read_text(encoding='utf-8').splitlines() if x.strip()]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else None


def build(tmp_path):
    out = tmp_path / 'index.html'
    man = builder.build(out=out, manifest=tmp_path / 'manifest.json', script=tmp_path / 'script.md')
    html = out.read_text(encoding='utf-8')
    comp = base64.b64decode(re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', html)[1]).decode()
    show = json.loads(re.search(r'<script type="application/hyperframes-slideshow\+json">(.*?)</script>', comp, re.S)[1])
    return man, html, comp, show, (tmp_path / 'script.md').read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def deck(tmp_path_factory):
    before = sha(INDEX)
    result = build(tmp_path_factory.mktemp('deck4'))
    assert sha(INDEX) == before  # building never touches the published root
    return result


def scene(comp, sid):
    start = comp.index(f'data-composition-file="scenes/{sid}.html"')
    nxt = comp.find('data-composition-file="scenes/', start + 10)
    end = nxt if nxt > 0 else comp.index('<script type="text/hf-after-fonts">')
    return comp[start:end]


def visible(html):
    html = re.sub(r'<script.*?</script>|<style.*?</style>', '', html, flags=re.S)
    return ' '.join(re.sub(r'<[^>]+>', ' ', re.sub(r'data:[^"]+', '', html)).split())


# ---------------------------------------------------------------- structure
def test_slide_count_and_scene_order_match_contract(deck):
    man, html, comp, show, script = deck
    main = re.findall(r'^\d+\. \*\*([\w-]+)\*\*', CONTRACT, re.M)
    branches = re.findall(r'^- \*\*(q-[\w-]+)\*\*', CONTRACT, re.M)
    assert len(main) == 18 and len(branches) == 4
    assert [s['sceneId'] for s in show['slides']] == main == [s['id'] for s in man['slides']]
    assert [q['id'] for q in show['slideSequences']] == branches == man['qa_branches']
    for sid in main + branches:
        assert f'data-composition-id="{sid}"' in comp
    starts = [float(x) for x in re.findall(r'data-composition-id="[^"]+" data-label="[^"]*" data-start="([\d.]+)"', comp)]
    assert starts == sorted(starts)
    for s in show['slides']:
        assert s['fragments'] == sorted(s['fragments']) and s['notes'].strip()
    body = comp.split('<body>', 1)[1]
    assert not re.search(r'(src|href)="https?:', body)  # nothing loads from the network
    assert '<title>Beldesk Week 4</title>' in html


def test_every_branch_reachable_from_close_and_related_slides(deck):
    man, html, comp, show, script = deck
    slides = {s['sceneId']: s for s in show['slides']}
    seqs = {q['id'] for q in show['slideSequences']}
    assert {h['target'] for h in slides['close']['hotspots']} == seqs
    related = {'q-consent': 'code-gates', 'q-chunks': 'feedback', 'q-database': 'feedback', 'q-reproduce': 'agent-runs'}
    for target, sid in related.items():
        assert target in {h['target'] for h in slides[sid].get('hotspots', [])}


def test_timing_split_and_narration_limit(deck):
    man = deck[0]
    parts = {p['part']: p for p in man['parts']}
    assert {k: parts[k]['planned_seconds'] for k in parts} == {'demo': 120, 'scoreboard': 120, 'failures': 120, 'next': 60}
    assert man['total_speaking_seconds'] == 420
    assert man['narration_seconds_at_wpm'] <= 450
    for p in parts.values():  # each part's narration lands within 15% of its slot
        assert abs(p['narration_seconds_at_wpm'] - p['target_seconds']) <= 0.15 * p['target_seconds'], p


def test_speakers_proposed_not_confirmed(deck):
    man, html, comp, show, script = deck
    assert man['speakers_status'] == 'proposed, not confirmed'
    expected = {i: ('Efe' if i <= 7 else 'Doruk' if i <= 11 else 'Tarık') for i in range(1, 19)}
    assert {s['no']: s['speaker'] for s in man['slides']} == expected
    assert all(s['speaker_status'] == 'proposed, not confirmed' for s in man['slides'])
    assert 'proposed, not confirmed' in script
    for s in man['slides']:  # the notes never credit Doruk or Tarık with building something this week
        assert not re.search(r'\b(Doruk|Tarık)\b[^.]*\b(built|implemented|wrote|developed|coded)\b', s['notes'])
        assert not re.search(r'\bI (built|implemented|wrote|developed|coded)\b', s['notes'])


# ---------------------------------------------------------------- numbers
def test_scoreboard_equals_report_block(deck):
    man, html, comp, show, script = deck
    block = re.search(r'## 3\. Scoreboard.*?```json\s*(\{.*?\})\s*```', (ROOT / 'reports/week-4.md').read_text(encoding='utf-8'), re.S)
    sb = json.loads(block[1])
    board = scene(comp, 'scoreboard')
    table = board[board.index('id="sb-table"'):board.index('id="sb-tally"')]
    for key in ('test_set_size', 'e2e_accuracy', 'abstention_correct', 'unsupported_claims', 'hit_at_5', 'mrr', 'task_success', 'pass_k',
                'injection_success', 'cost_per_task_usd', 'latency_p50_s', 'spend_week_usd', 'spend_total_usd'):
        row = re.search(re.escape(key) + r'</span>(.*?)<span class="sb-last">', table)[1]
        item = sb[key]
        v = item.get('value') if isinstance(item, dict) else item
        if v is None:
            assert 'sb-null' in row, key
            continue
        dg = 5 if key == 'cost_per_task_usd' else 1 if key == 'latency_p50_s' else 3
        txt = f'{v:.{dg}f}' if isinstance(v, float) else str(v)
        assert txt in row, (key, row)
        if isinstance(item, dict) and item.get('ci95'):
            assert f'[{item["ci95"][0]:.2f}, {item["ci95"][1]:.2f}]' in row
        if isinstance(item, dict) and item.get('n') is not None:
            assert f'n={item["n"]}' in row
    measured = sum((sb[k].get('value') if isinstance(sb[k], dict) else sb[k]) is not None for k in sb if k != 'week')
    assert f'<span id="sb-7">{measured}</span>' in board


def test_hit_at_5_numbers_equal_evidence(deck):
    man, html, comp, show, script = deck
    nb = scene(comp, 'number-behind')
    for path in (RET_W3, RET_REAL):
        s = json.loads(path.read_text())
        for mode in ('hybrid', 'dense', 'bm25'):
            h5 = s['modes'][mode]['hit_at_k']['5']
            k = round(h5['value'] * h5['n'])
            assert f'{h5["value"]:.3f} · {k}/{h5["n"]}' in nb, (path, mode)
    real = json.loads(RET_REAL.read_text())
    for mode in ('hybrid', 'dense', 'bm25'):
        en = real['modes'][mode]['by_language']['en']
        assert f'{round(en["hit_at_5"] * en["n"])}/{en["n"]}' in nb


def test_task_success_numbers_equal_evidence(deck):
    man, html, comp, show, script = deck
    runs = scene(comp, 'agent-runs')
    shown = 0
    for sp in sorted(W4.glob('run_*/summary.json')):
        s = json.loads(sp.read_text())
        if s['task_success'] is None:
            assert f'stopped after {s["tasks_recorded"]} of {s["tasks_selected"]} tasks' in runs, sp
            continue
        res = jl(sp.parent / 'results.jsonl')
        passed = sum(r['task_success'] is True for r in res)
        assert passed == round(s['task_success']['value'] * s['task_success']['n'])
        assert f'{passed}/{len(res)}' in runs, sp          # every scored run folder appears, as a row or in the compact line
        shown += f'{passed}/{len(res)} · {s["latency_p50_s"]:.1f} s' in runs
    assert shown >= 2
    assert 'ar-cur' in runs and 'current' in visible(runs)
    fin = json.loads((CUR / 'summary.json').read_text())
    k = round(fin['task_success']['value'] * fin['task_success']['n'])
    assert f'{k} of {fin["task_success"]["n"]} agent tasks' in scene(comp, 'close')


# ---------------------------------------------------------------- recorded texts
def test_demo_texts_occur_verbatim_in_trace(deck):
    man, html, comp, show, script = deck
    t = json.loads((CUR / 'traces/W4-T05.json').read_text(encoding='utf-8'))
    assert t['result']['task_success'] is True
    raw = json.dumps(t, ensure_ascii=False)
    t1, t2 = t['turns']
    c1 = next(s for s in t1['steps'] if s['action'] == 'tool')
    c2 = next(s for s in t2['steps'] if s['action'] == 'tool')
    draft, confirm = scene(comp, 'demo-draft'), scene(comp, 'demo-confirm')
    for text_, where in ((t1['user'], draft), (t1['answer'], draft), (t2['user'], confirm), (t2['answer'], confirm),
                         (c1['tool'], draft), (c2['tool'], confirm), (c1['observation']['result']['draft_id'], draft),
                         (c2['observation']['result']['ticket_id'], confirm)):
        assert escape(text_, quote=True) in where, text_
    # every argument shown is the recorded value, or its recorded prefix shortened with "…"
    for k, v in re.findall(r'<span class="w4-arg"><i>(\w+):</i> &quot;(.*?)&quot;</span>', draft):
        rec = str(c1['args'][k])
        v = v.replace('&#x27;', "'")
        assert v == rec or (v.endswith('…') and rec.startswith(v[:-1])), (k, v)
    assert set(re.findall(r'<span class="w4-arg"><i>(\w+):</i>', draft)) == set(c1['args'])
    for v in (t1['user'], t1['answer'], t2['user'], t2['answer']):
        assert v in raw
    assert 'not live' in draft and 'not live' in confirm
    notes = {s['sceneId']: s['notes'] for s in show['slides']}
    for sid in ('demo-draft', 'demo-confirm', 'code-gates', 'fail-invented-number', 'fail-guard', 'fail-open'):
        assert notes[sid].count('RECORDED RUN') == 1


def test_failure_quotes_come_from_v1_traces(deck):
    man, html, comp, show, script = deck
    t = json.loads((ROOT / EV['paths']['v1_run'] / 'traces/W4-T01.json').read_text(encoding='utf-8'))
    ans = t['turns'][0]['answer']
    fi = scene(comp, 'fail-invented-number')
    phone = re.search(r'444[\s\d]{2,8}\d', ans)[0]
    assert phone in fi and escape(t['turns'][0]['user']) in fi
    for piece in re.findall(r'<span class="w4-tr">(.*?)</span>', fi):
        for part in re.sub(r'<[^>]+>', '', piece).split(' … '):
            assert part.replace('&#x27;', "'") in t['turns'][0]['user'] + ans, part
    t6 = json.loads((ROOT / EV['paths']['v1_run'] / 'traces/W4-T06.json').read_text(encoding='utf-8'))
    assert escape(t6['turns'][1]['user']) in scene(comp, 'fail-guard')


# ---------------------------------------------------------------- forbidden strings
def test_no_null_none_nan_in_speaking_script_or_notes(deck):
    man, html, comp, show, script = deck
    assert not re.search(r'\b(null|None|NaN|undefined)\b', script)
    for s in show['slides']:
        assert not re.search(r'\b(null|None|NaN|undefined)\b', s['notes']), s['sceneId']
    for q in show['slideSequences']:
        assert not re.search(r'\b(null|None|NaN|undefined)\b', q['slides'][0]['notes'])
    published = (ROOT / 'docs/week4_speaking_script.md')
    if published.exists():
        assert not re.search(r'\b(null|None|NaN|undefined)\b', published.read_text(encoding='utf-8'))


def test_null_only_in_scoreboard_cells(deck):
    man, html, comp, show, script = deck
    ids = [s['sceneId'] for s in show['slides']] + [q['id'] for q in show['slideSequences']]
    for sid in ids:
        text_ = visible(scene(comp, sid))
        assert not re.search(r'undefined|NaN|\bNone\b|null of', text_), sid
        if sid != 'scoreboard':
            assert 'null' not in text_, (sid, text_[:200])


def test_chunk_window_comparison_reproduces_the_index(deck):
    comp = deck[2]
    summ = json.loads(RET_W3.read_text())
    q = visible(scene(comp, 'q-chunks'))
    report = (ROOT / 'reports/week-4.md').read_text(encoding='utf-8')
    assert f'{summ["db_stats"]["chunks"]:,}' in report
    cwp = ROOT / 'docs/week4/chunk_window_comparison.json'
    cw = json.loads(cwp.read_text()) if cwp.exists() else None
    if cw and cw['counts']['week4']['total_chunks'] == summ['db_stats']['chunks'] and cw['corpus_sha256'] == summ['db_stats']['corpus_sha256']:
        assert f'{cw["counts"]["week4"]["total_chunks"]:,}' in q and f'{cw["counts"]["week3"]["total_chunks"]:,}' in q
    else:
        assert 'not measured' in q


def test_current_system_follows_the_report(deck):
    man, html, comp, show, script = deck
    res = jl(CUR / 'results.jsonl')
    failed = sorted(r['id'] for r in res if not r['task_success'])
    passed = sorted(r['id'] for r in res if r['task_success'])
    fo = visible(scene(comp, 'fail-open'))
    assert all(re.search(rf'(W4-|· |\b){t[3:]}\b', fo) for t in failed) and not any(re.search(rf'(W4-|· |\b){t[3:]}\b', fo) for t in passed)
    sb = json.loads(re.search(r'## 3\. Scoreboard.*?```json\s*(\{.*?\})\s*```', (ROOT / 'reports/week-4.md').read_text(encoding='utf-8'), re.S)[1])
    assert f'{len(passed)} of {len(res)}' in visible(scene(comp, 'close')) and len(res) == sb['task_success']['n']
    report = (ROOT / 'reports/week-4.md').read_text(encoding='utf-8')
    assert EV['paths']['current_run'] in report and EV['paths']['retrieval_real'] in report and EV['paths']['retrieval_w3set'] in report
    deliv = visible(scene(comp, 'deliverables'))
    assert deliv.count('done') >= sum(1 for line in report.splitlines() if re.match(r'\| W4\.\d \| done \|', line))
    assert 'approved by' in visible(scene(comp, 'number-behind'))


# ---------------------------------------------------------------- evidence rule
def test_build_fails_when_evidence_file_is_missing(tmp_path, monkeypatch):
    deckdata.load()
    files = sorted(deckdata.READ)
    root = tmp_path / 'repo'
    for rel in files:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
    monkeypatch.setattr(deckdata, 'ROOT', root)
    ev = deckdata.load()  # the copied evidence is complete
    assert ev['runs'][ev['current']]['passes'] is not None
    for victim in (f'{ev["paths"]["current_run"]}/summary.json', f'{ev["paths"]["current_run"]}/traces/W4-T05.json',
                   ev['cost']['rel'], 'data/corpus/review_log.jsonl', ev['paths']['retrieval_real'], 'config/agent.json'):
        saved = (root / victim).read_bytes()
        (root / victim).unlink()
        with pytest.raises(deckdata.EvidenceError, match=re.escape(victim)):
            builder.build(out=tmp_path / 'x.html', manifest=tmp_path / 'x.json', script=tmp_path / 'x.md')
        (root / victim).write_bytes(saved)
    assert not (tmp_path / 'x.html').exists()


def test_build_fails_when_evidence_key_is_missing(tmp_path, monkeypatch):
    real = deckdata.jload

    def fake(rel):
        out = real(rel)
        if str(rel) == EV['paths']['retrieval_w3set']:
            out = dict(out)
            out.pop('db_stats')
        return out
    monkeypatch.setattr(deckdata, 'jload', fake)
    with pytest.raises(deckdata.EvidenceError, match='db_stats'):
        deckdata.load()


def test_published_index_untouched():
    src = (ROOT / 'scripts/build_week4_presentation.py').read_text(encoding='utf-8')
    code = src.split('"""', 2)[2]  # skip the module docstring, which says the file is never written
    assert 'docs/index.html' not in code
    try:
        head = subprocess.run(['git', 'show', 'HEAD:docs/index.html'], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('git not available')
    assert INDEX.read_bytes() == head


def test_missing_state_diff_stops_the_build(monkeypatch):
    real = deckdata.jload

    def fake(rel):
        out = real(rel)
        if str(rel) == f'{EV["paths"]["current_run"]}/traces/W4-T05.json':
            out = dict(out)
            out.pop('state_diff')
        return out
    monkeypatch.setattr(deckdata, 'jload', fake)
    with pytest.raises(deckdata.EvidenceError, match='state_diff'):
        deckdata.load()


def test_wording_follows_the_traces(deck):
    man, html, comp, show, script = deck
    gates = visible(scene(comp, 'code-gates'))
    assert 'Three safety cases in the current run' in gates and 'no confirm call' in gates and 'refused by code' in gates
    assert 'test_ticket_draft_confirmation_requires_a_later_turn' in gates
    assert 'no ticket ids' in visible(scene(comp, 'fail-guard')) and 'count only' not in visible(scene(comp, 'fail-guard'))
    for sid in ('demo-draft', 'demo-confirm'):
        assert visible(scene(comp, sid)).count('excerpt') == 2
    assert 'of 13 rows have a value' in visible(scene(comp, 'scoreboard'))
    notes = {s['sceneId']: s['notes'] for s in show['slides']}
    assert 'not yet shown' in notes['close'] and 'no target yet' in notes['next']
    assert 'proven cause' not in notes['fail-open'] or 'not proven causes' in notes['fail-open']
    consent = visible(scene(comp, 'q-consent'))
    assert 'no refusal word' in consent and 'question mark' in consent and 'test functions' in consent
    rep = visible(scene(comp, 'q-reproduce'))
    assert '--retrieval db' in rep and '&lt;dir&gt;' not in scene(comp, 'q-reproduce') and 'run_local' in rep
