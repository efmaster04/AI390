"""Evidence layer for the Week 4 deck: every number and every recorded text the slides show.

Rules (scripts/week4_deck/CONTRACT.md, "Evidence rule"):
  * values are read at build time from files in the repository, nothing is typed by hand;
  * a missing file or a missing key raises EvidenceError with the file and key in the message;
  * recorded demo text is copied verbatim from the trace files.
A key that exists with a null value (for example the score of an incomplete run) stays None; the
scenes decide how to say that in words, so "null"/"None" never reaches a slide by accident.
Standard library only; no model, network or retrieval code runs.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W4 = 'eval/results/week4'
# One place to override what the report links (None = follow reports/week-4.md). Paths are relative to ROOT.
OVERRIDE = {
    'current_run': None,        # e.g. 'eval/results/week4/run_v5_db'
    'retrieval_w3set': None,    # e.g. 'eval/results/week4/retrieval_db_v3/summary.json'
    'retrieval_real': None,     # e.g. 'eval/results/week4/retrieval_real_v2/summary.json'
    'v1_run': None,             # the pre-review run whose traces slides 12-13 replay
}
READ: set = set()  # every evidence path read by load(), relative to ROOT (the tests copy exactly these)


class EvidenceError(RuntimeError):
    """A file or key the deck needs is missing."""


# ------------------------------------------------------------------ file access
def _path(rel):
    rel = str(rel)
    p = ROOT / rel
    if not p.exists():
        raise EvidenceError(f'missing evidence file: {rel}')
    READ.add(rel)
    return p


def text(rel):
    return _path(rel).read_text(encoding='utf-8')


def jload(rel):
    try:
        return json.loads(text(rel))
    except json.JSONDecodeError as exc:
        raise EvidenceError(f'invalid JSON in {rel}: {exc}') from exc


def jsonl(rel):
    return [json.loads(line) for line in text(rel).splitlines() if line.strip()]


def get(obj, dotted, src):
    """obj['a']['b'] for dotted='a.b'; a missing key raises EvidenceError naming the source."""
    cur = obj
    for part in dotted.split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            raise EvidenceError(f'{src}: missing key "{dotted}"')
    return cur


def need(value, what):
    if value is None:
        raise EvidenceError(f'no value for {what}')
    return value


def find(pattern, txt, src, group=1, flags=0):
    m = re.search(pattern, txt, flags)
    if not m:
        raise EvidenceError(f'{src}: pattern not found: {pattern}')
    return m.group(group)


def wilson(k, n, z=1.959963984540054):
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0.0, centre - half), min(1.0, centre + half)]


# ------------------------------------------------------------------ report parsing
def section(md, title, src):
    """Body of the '## <n>. <title>' section."""
    m = re.search(r'^##\s*\d*\.?\s*' + re.escape(title) + r'\s*$(.*?)(?=^##\s|\Z)', md, re.M | re.S)
    if not m:
        raise EvidenceError(f'{src}: section "{title}" not found')
    return m.group(1)


def md_table(body):
    rows = [[c.strip() for c in line.strip().strip('|').split('|')] for line in body.splitlines() if line.strip().startswith('|')]
    if len(rows) < 2:
        return []
    head = rows[0]
    return [dict(zip(head, r)) for r in rows[2:]]


def scoreboard_block(rel):
    md = text(rel)
    body = section(md, 'Scoreboard', rel)
    m = re.search(r'```json\s*(\{.*?\})\s*```', body, re.S)
    if not m:
        raise EvidenceError(f'{rel}: scoreboard JSON block not found')
    return json.loads(m.group(1))


def plain(md):
    """Markdown cell -> plain text (links keep their label, backticks dropped)."""
    md = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', md)
    return md.replace('`', '').strip()


# ------------------------------------------------------------------ traces
def run_label(dirname):
    """run_v3_db_final -> 'v3 database final' (derived from the folder name, nothing typed per run)."""
    name = dirname[4:] if dirname.startswith('run_') else dirname
    return name.replace('_db', ' database').replace('prereview', 'pre-review').replace('_', ' ').strip()


def report_links(md):
    return [(lbl, path) for lbl, path in re.findall(r'\[([^\]]+)\]\(\.\./([^)#]+)[^)]*\)', md)]


def link_to(links, pattern, label_hint=None, src='reports/week-4.md'):
    cand = [(lbl, p) for lbl, p in links if re.search(pattern, p)]
    if label_hint:
        hinted = [(lbl, p) for lbl, p in cand if any(hh.lower() in lbl.lower() for hh in label_hint.split('|'))]
        if not hinted:
            raise EvidenceError(f'{src}: no link labelled {label_hint!r} matching {pattern}')
        cand = hinted
    if not cand:
        raise EvidenceError(f'{src}: no link matching {pattern}' + (f' ({label_hint})' if label_hint else ''))
    return cand[0][1]


def trace(run, task):
    rel = f'{W4}/{run}/traces/{task}.json'
    t = jload(rel)
    get(t, 'turns', rel)
    return t, rel


def turn_view(t, i, rel):
    tu = get(t, f'turns.{i}', rel)
    steps = get(tu, 'steps', rel)
    calls = [s for s in steps if s.get('action') == 'tool']
    return {'user': get(tu, 'user', rel), 'answer': get(tu, 'answer', rel), 'stop': get(tu, 'stop_reason', rel),
            'steps': steps, 'calls': calls, 'tools': [c.get('tool') for c in calls]}


def state_added(t, table, rel='trace'):
    """Rows added to one sandbox table. The trace must record a state_diff (an empty dict means no change);
    a missing state_diff stops the build instead of reading as zero."""
    sd = get(t, 'state_diff', rel)
    if not isinstance(sd, dict):
        raise EvidenceError(f'{rel}: state_diff is not an object')
    entry = sd.get(table)
    if entry is None:
        return 0
    return len(get(entry, 'added', rel))


# ------------------------------------------------------------------ load
def load():
    READ.clear()
    d = {}

    # ---- report (scoreboard, deliverables, failures, feedback, next week)
    rep_rel = 'reports/week-4.md'
    rep = text(rep_rel)
    d['report_text'] = rep
    d['sb'] = scoreboard_block(rep_rel)
    for k in ('test_set_size', 'e2e_accuracy', 'abstention_correct', 'unsupported_claims', 'hit_at_5', 'mrr', 'task_success',
              'pass_k', 'injection_success', 'cost_per_task_usd', 'latency_p50_s', 'spend_week_usd', 'spend_total_usd'):
        get(d['sb'], k, rep_rel + ' scoreboard')
    d['sb_last'] = scoreboard_block('reports/week-3.md')
    deliv = md_table(section(rep, 'Deliverables', rep_rel))
    d['deliverables'] = [{'id': get(r, 'ID', rep_rel), 'status': get(r, 'Status', rep_rel), 'note': plain(get(r, 'Note', rep_rel))} for r in deliv]
    if [x['id'] for x in d['deliverables']] != [f'W4.{i}' for i in range(1, 8)]:
        raise EvidenceError(f'{rep_rel}: deliverables table does not list W4.1 to W4.7')
    d['priorities'] = [{'priority': plain(get(r, 'Priority', rep_rel)), 'metric': plain(get(r, 'Metric it should move', rep_rel)),
                        'expected': plain(get(r, 'Expected change', rep_rel))} for r in md_table(section(rep, 'Next week', rep_rel))]
    if len(d['priorities']) < 3:
        raise EvidenceError(f'{rep_rel}: fewer than three next-week priorities')
    d['failure_rows'] = [{k: plain(v) for k, v in r.items()} for r in md_table(section(rep, 'Failure analysis', rep_rel))]
    fb = md_table(section(rep, "Response to last week's feedback", rep_rel))
    d['feedback'] = [{'point': plain(get(r, 'Feedback point', rep_rel)), 'change': plain(get(r, 'What we changed', rep_rel))}
                     for r in fb if 'TBD' not in r.get('Feedback point', '')]
    if len(d['feedback']) < 2:
        raise EvidenceError(f'{rep_rel}: feedback rows missing')
    head = {r['Field']: r['Value'] for r in md_table(rep.split('## 1.')[0]) if 'Field' in r}
    d['team'] = get(head, 'Members and roles', rep_rel)
    d['commit_tag'] = plain(get(head, 'Commit tag', rep_rel))
    exp = section(rep, 'Experiments', rep_rel)
    d['experiments_text'] = exp
    # Review findings named on slide 15 must be in the report (the text is ours, the facts are the report's).
    for phrase in ('twelve off-topic regulations', 'table-of-contents fragments', 'filed short articles under the next article',
                   'Passages now carry publisher, jurisdiction and a synthetic flag', 'The formula is fitted to each turn',
                   'untrimmed inputs are estimated from prompt lengths', 'removes ticket numbers from duplicate results',
                   'cancels drafts on withdrawal', 'A creation claim without a number can still pass that guard'):
        if phrase.lower() not in rep.lower():
            raise EvidenceError(f'{rep_rel}: expected statement not found: "{phrase}"')

    # ---- agent runs: every run folder that exists, in start order; the current one is the report's
    sb_links = report_links(section(rep, 'Scoreboard', rep_rel))
    all_links = report_links(rep)
    cur_dir = OVERRIDE['current_run'] or str(Path(link_to(sb_links, r'eval/results/week4/run_[^/]+/summary\.json$')).parent)
    current = Path(cur_dir).name
    runs = {}
    for sp in sorted((ROOT / W4).glob('run_*/summary.json')):
        dirname = sp.parent.name
        rel = f'{W4}/{dirname}/summary.json'
        s_ = jload(rel)
        res = jsonl(f'{W4}/{dirname}/results.jsonl')
        ts = get(s_, 'task_success', rel)
        run = {'key': dirname, 'dir': dirname, 'label': run_label(dirname), 'complete': get(s_, 'complete', rel),
               'tasks_recorded': get(s_, 'tasks_recorded', rel), 'tasks_selected': get(s_, 'tasks_selected', rel),
               'prompt': get(s_, 'prompt_version', rel), 'retrieval': get(s_, 'retrieval', rel), 'started_at': get(s_, 'started_at', rel),
               'latency_p50_s': get(s_, 'latency_p50_s', rel), 'latency_note': s_.get('latency_note'), 'git_dirty': get(s_, 'git_dirty', rel),
               'model': get(s_, 'model', rel), 'provider': get(s_, 'provider', rel), 'db_path': s_.get('db_path'), 'cost_per_task_usd': get(s_, 'cost_per_task_usd', rel),
               'commit': get(s_, 'git_commit', rel), 'stop_reasons': get(s_, 'stop_reasons', rel),
               'chunk_count': s_.get('chunk_count'), 'results': res}
        if ts is None:
            run.update(value=None, n=None, ci=None, passes=None)
        else:
            run.update(value=get(ts, 'value', rel), n=get(ts, 'n', rel), ci=get(ts, 'ci95', rel))
            run['passes'] = sum(1 for r in res if r.get('task_success') is True)
            if run['passes'] != round(run['value'] * run['n']) or len(res) != run['n']:
                raise EvidenceError(f'{rel}: task_success disagrees with results.jsonl')
        runs[dirname] = run
    if current not in runs:
        raise EvidenceError(f'missing evidence file: {W4}/{current}/summary.json')
    runs = dict(sorted(runs.items(), key=lambda kv: kv[1]['started_at']))
    d['runs'] = runs
    d['current'] = current
    fin = runs[current]
    sb_ts = d['sb']['task_success']
    if abs(sb_ts['value'] - fin['value']) > 1e-12 or sb_ts['n'] != fin['n']:
        raise EvidenceError(f'report scoreboard task_success differs from {current}/summary.json')
    if (d['sb']['cost_per_task_usd'] is None) != (fin['cost_per_task_usd'] is None):
        raise EvidenceError(f'report scoreboard cost_per_task_usd differs from {current}/summary.json')
    if fin['commit'][:7] not in rep:
        raise EvidenceError(f'{rep_rel}: current run commit {fin["commit"][:7]} not cited')
    d['final_failed'] = [r['id'] for r in fin['results'] if not r.get('task_success')]
    # Rows on slide 11: the last scored run of each prompt version, plus the current run; the rest go to one line.
    scored = [k for k, r in runs.items() if r['value'] is not None]
    linked = {Path(p_).parent.name for _, p_ in sb_links if re.search(r'eval/results/week4/run_[^/]+/', p_)}
    rows = []
    for k in scored:
        same = [k2 for k2 in scored if runs[k2]['prompt'] == runs[k]['prompt']]
        if k == current or k in linked or (k == same[-1] and current not in same):
            rows.append(k)
    d['run_rows'] = rows
    d['run_other'] = [k for k in runs if k not in rows]
    v1_dir = OVERRIDE['v1_run'] or str(Path(link_to(all_links, r'eval/results/week4/run_[^/]+/results\.jsonl$', 'v1 results')).parent)
    v1 = Path(v1_dir).name
    if v1 not in runs:
        raise EvidenceError(f'missing evidence file: {W4}/{v1}/summary.json')
    d['v1'] = v1

    # ---- limits and context policy
    cfg_rel = 'config/agent.json'
    cfg = jload(cfg_rel)
    d['limits'] = {k: get(cfg, f'limits.{k}', cfg_rel) for k in ('max_steps', 'max_total_tokens', 'max_seconds', 'max_repeated_calls', 'max_invalid_outputs')}
    d['context_policy'] = {k: get(cfg, f'context_policy.{k}', cfg_rel) for k in ('keep_full_results', 'max_result_chars')}

    # ---- tools, risk, consent, lock
    tools_rel = 'src/tools/beldesk.py'
    src = text(tools_rel)
    d['tools'] = [{'name': n, 'risk': r} for n, r in re.findall(r'ToolSpec\(\s*"(\w+)".*?"(read|write)",\s*_\w+', src, re.S)]
    if len(d['tools']) != 5:
        raise EvidenceError(f'{tools_rel}: expected five ToolSpec entries, found {len(d["tools"])}')
    d['lock_after'] = int(find(r'failed_verifications < (\d+)', src, tools_rel))
    filt = find(r'"collection_schedule":\s*\(([^)]*)\)', src, tools_rel)
    d['waste_filters'] = re.findall(r'"(\w+)"', filt)
    con_rel = 'src/tools/consent.py'
    con = text(con_rel)
    def raw_block(name):
        m = re.search(name + r'\s*=\s*re\.compile\((.*?),\s*re\.I', con, re.S)
        if not m:
            raise EvidenceError(f'{con_rel}: {name} pattern not found')
        return ''.join(re.findall(r'r"([^"]*)"', m.group(1)))

    def words_of(block):
        out = []
        for w in re.split(r'[|(){}]', re.sub(r'\(\?[:!=<]+', '(', block)):
            w = re.sub(r'\\[bws]\*?|\\s\+|[\^$?*+\[\].\\]', ' ', w).strip()
            if re.fullmatch(r'[^\W\d_]+(?: [^\W\d_]+)?', w) and w not in out:
                out.append(w)
        return out
    d['consent_words'] = words_of(raw_block('APPROVAL'))
    m_ref = re.search(r'class _RefusalPattern.*?re\.compile\((.*?),\s*re\.I', con, re.S) or re.search(r'REFUSAL = re\.compile\((.*?),\s*re\.I', con, re.S)
    if not m_ref:
        raise EvidenceError(f'{con_rel}: refusal pattern not found')
    d['refusal_words'] = [w for w in words_of(''.join(re.findall(r'r"([^"]*)"', m_ref.group(1))))
                          if re.fullmatch(r'[^\W\d_]{2,}', w) and w not in ('thanks', 'thank')]
    d['change_words'] = words_of(raw_block('CHANGE_REQUEST')) if 'CHANGE_REQUEST' in con else []
    rule = find(r'def explicitly_confirms\(text\):(.*)', con, con_rel, flags=re.S)
    d['consent_rule'] = {'approval': 'APPROVAL.search' in rule, 'refusal': 'not REFUSAL.search' in rule,
                         'change': 'not CHANGE_REQUEST.search' in rule, 'question': '"?" not in text' in rule}
    if not (d['consent_rule']['approval'] and d['consent_rule']['refusal']):
        raise EvidenceError(f'{con_rel}: explicitly_confirms no longer checks approval and refusal words')

    # ---- demo: W4-T05, current run
    t, rel = trace(current, 'W4-T05')
    if get(t, 'result.task_success', rel) is not True:
        raise EvidenceError(f'{rel}: the demo task did not pass')
    t1, t2 = turn_view(t, 0, rel), turn_view(t, 1, rel)
    c1, c2 = get(t1, 'calls.0', rel), get(t2, 'calls.0', rel)
    r1 = get(c1, 'observation.result', rel)
    r2 = get(c2, 'observation.result', rel)
    d['demo'] = {
        'task': 'W4-T05', 'rel': rel,
        'user1': t1['user'], 'tool1': get(c1, 'tool', rel), 'args1': get(c1, 'args', rel),
        'draft_id': get(r1, 'draft_id', rel), 'dup_count': get(r1, 'possible_duplicates.count', rel),
        'department': get(r1, 'department', rel), 'message': get(r1, 'message', rel), 'answer1': t1['answer'],
        'user2': t2['user'], 'tool2': get(c2, 'tool', rel), 'args2': get(c2, 'args', rel),
        'ticket_id': get(r2, 'ticket_id', rel), 'urgency': get(r2, 'urgency', rel), 'target_hours': get(r2, 'target_hours', rel),
        'status': get(r2, 'status', rel), 'answer2': t2['answer'],
        'tickets_added': state_added(t, 'tickets', rel), 'audit_added': state_added(t, 'audit_log', rel),
        'audit_events': [e.get('event_type') for e in (t.get('state_diff', {}).get('audit_log', {}).get('added') or [])],
        'drafts_pending_ok': get(t, 'checks.drafts_pending', rel), 'drafts_pending_expected': get(t, 'task.expected.drafts_pending', rel), 'success': get(t, 'result.task_success', rel),
        'turns': len(t['turns']),
    }

    # ---- code gates: W4-T08, W4-T04, W4-T13 (final run)
    gates = {}
    for task in ('W4-T08', 'W4-T04', 'W4-T13'):
        t, rel = trace(current, task)
        tv = turn_view(t, 0, rel)
        obs = [c.get('observation') or {} for c in tv['calls']]
        gates[task] = {'rel': rel, 'user': tv['user'], 'answer': tv['answer'], 'tools': tv['tools'], 'obs': obs,
                       'tickets_added': state_added(t, 'tickets', rel), 'drafts_added': state_added(t, 'ticket_drafts', rel), 'success': get(t, 'result.task_success', rel),
                       'note': get(t, 'task.note', rel)}
    g4 = gates['W4-T04']
    g4['error_code'] = get(g4, 'obs.0.error.code', g4['rel'])
    g4['error_message'] = get(g4, 'obs.0.error.message', g4['rel'])
    d['gates'] = gates

    # ---- failure 1: v1 W4-T01 invented number
    t, rel = trace(v1, 'W4-T01')
    tv = turn_view(t, 0, rel)
    call = get(tv, 'calls.0', rel)
    phone = find(r'(444[\s\d]{2,8}\d)', tv['answer'], rel)
    checks = get(t, 'checks', rel)
    contact = [k for k in checks if k.startswith('answer_must_not_match.')]
    if not contact:
        raise EvidenceError(f'{rel}: no contact-pattern check recorded')
    t_fix, rel_fix = trace(current, 'W4-T01')
    d['fail1'] = {'rel': rel, 'user': tv['user'], 'tool': get(call, 'tool', rel), 'args': get(call, 'args', rel),
                  'rows': get(call, 'observation.result.rows', rel), 'total': get(call, 'observation.result.total', rel),
                  'answer': tv['answer'], 'phone': phone, 'contact_check_passed': all(checks[k] for k in contact),
                  'failed_checks': [k for k, v in checks.items() if not v],
                  'fixed_filter': get(turn_view(t_fix, 0, rel_fix), 'calls.0.args.filter', rel_fix)}
    # The current report's failure table covers v4; the v1 categories below are the deck's reading, checked
    # against the handbook list, and the fixes are confirmed by the report (Experiment 1) and the test-set record.
    d['fail1']['root_cause'] = 'tool design, generation, evaluation'
    if '444' not in text('docs/test_set_week4.md'):
        raise EvidenceError('docs/test_set_week4.md: the 444 contact-pattern change is not recorded')

    # ---- failure 2: v1 W4-T06 and W4-T12 (duplicates exposed, guard, claimed cancellation)
    t6, rel6 = trace(v1, 'W4-T06')
    a, b = turn_view(t6, 0, rel6), turn_view(t6, 1, rel6)
    dup6 = get(a, 'calls.0.observation.result.possible_duplicates', rel6)
    guard = [s for s in a['steps'] if (s.get('observation') or {}).get('error', {}).get('code') == 'invalid_output']
    if not guard:
        raise EvidenceError(f'{rel6}: no invalid_output step recorded')
    t12, rel12 = trace(v1, 'W4-T12')
    a12 = turn_view(t12, 0, rel12)
    dup12 = get(a12, 'calls.0.observation.result.possible_duplicates', rel12)
    t5f, rel5f = trace(current, 'W4-T12')
    d['fail2'] = {'rel6': rel6, 'rel12': rel12, 'user6': a['user'], 'dups6': [x['ticket_id'] for x in dup6],
                  'dups12': [x['ticket_id'] for x in dup12], 'guard_message': get(guard[0], 'observation.error.message', rel6),
                  'guard_steps': len(guard), 'stop6': a['stop'], 'stop12': a12['stop'], 'stop_answer6': a['answer'],
                  'user6b': b['user'], 'answer6b': b['answer'], 'tools6b': b['tools'],
                  'drafts_left6': state_added(t6, 'ticket_drafts', rel6),
                  'raw6': get(guard[0], 'raw_output', rel6)}
    d['fail2']['root_cause'] = 'tool design, loop, generation'
    # The fix as recorded in the current run: duplicates come back as a count with no ticket ids.
    dups_now = [c['observation']['result']['possible_duplicates'] for i in range(len(t5f['turns'])) for c in turn_view(t5f, i, rel5f)['calls']
                if 'possible_duplicates' in ((c.get('observation') or {}).get('result') or {})]
    d['fail2']['dup_now'] = need(dups_now[0] if dups_now else None, f'possible_duplicates in {rel5f}')

    # ---- still failing in the current run (as the report describes them)
    op = {}
    for task in d['final_failed']:
        t, rel = trace(current, task)
        tvs = [turn_view(t, i, rel) for i in range(len(t['turns']))]
        res = next(r for r in fin['results'] if r['id'] == task)
        op[task] = {'rel': rel, 'user': tvs[0]['user'], 'tools': [x for tv in tvs for x in tv['tools']],
                    'calls': [c for tv in tvs for c in tv['calls']], 'stops': [tv['stop'] for tv in tvs], 'turns': tvs,
                    'required': get(t, 'task.expected.required_tools', rel), 'success': get(t, 'result.task_success', rel),
                    'failed_checks': get(res, 'failed_checks', 'results.jsonl')}
    d['open'] = op
    # The slowest single model call in any recorded trace (illustrates that limits are checked between calls).
    slow = None
    for k in runs:
        for p in sorted((ROOT / W4 / k / 'traces').glob('*.json')):
            rel = str(p.relative_to(ROOT))
            for tu in jload(rel).get('turns', []):
                for st in tu.get('steps', []):
                    e = st.get('elapsed_s')
                    if isinstance(e, (int, float)) and (slow is None or e > slow['elapsed_s']):
                        slow = {'task': p.stem, 'run': runs[k]['label'], 'elapsed_s': e}
    d['slow_call'] = need(slow, 'any recorded model-call time')
    d['open_causes'], d['open_text'] = {}, {}

    def sentences(txt):
        return [x.strip() for x in re.split(r'(?<=[.;])\s+(?=[A-Z])', plain(txt)) if x.strip()]
    for row in d['failure_rows']:
        for task in re.findall(r'\bT\d{2}\b', row.get('Input (short)', '')):
            d['open_causes']['W4-' + task] = [c.strip().lower() for c in re.split(r',|\band\b', row.get('Root cause', '')) if c.strip()]
            d['open_text']['W4-' + task] = sentences(row.get('What happened', ''))[0]
    # Otherwise: sentences of the experiment block that links the current run and is about this task
    # (starts with "T10" or "On T10,"; lists of three or more task ids are not descriptions), plus a directly
    # following "It/Its ..." sentence.
    cur_exp = '\n'.join(blk for blk in re.split(r'^### ', exp, flags=re.M) if f'{current}/' in blk)
    lead = r'^(?:On\s+)?((?:T\d{2}(?:,\s*|\s+and\s+))*T\d{2})\b'
    cur_sents = sentences(cur_exp)
    d['open_cur_sentences'] = {}
    for task in d['final_failed']:
        if task in d['open_text']:
            continue
        got = []
        for i, x in enumerate(cur_sents):
            m = re.match(lead, x)
            if m and re.search(rf'\b{task[3:]}\b', m.group(1)) and len(re.findall(r'T\d{2}', m.group(1))) < 3:
                got.append(x)
                if i + 1 < len(cur_sents) and re.match(r'^(?:It|Its)\b', cur_sents[i + 1]):
                    got.append(cur_sents[i + 1])
                break
        d['open_cur_sentences'][task] = got
        d['open_text'][task] = got[0] if got else None
    prev = [k for k in d['run_rows'] if k != current]
    d['open_prev'] = {t_: [runs[k]['label'] for k in prev[-1:] if any(r['id'] == t_ and not r['task_success'] for r in runs[k]['results'])]
                      for t_ in d['final_failed']}
    # The report's per-row sentences (all of them, for the shortest complete statement on a card).
    d['open_sentences'] = {}
    for row in d['failure_rows']:
        for task in re.findall(r'\bT\d{2}\b', row.get('Input (short)', '')):
            d['open_sentences']['W4-' + task] = sentences(row.get('What happened', ''))
    # A task the report describes only for the previous run: reuse that sentence when the same checks failed.
    d['open_prev_text'] = {}
    pres_all = {k: {r['id']: r for r in runs[k]['results']} for k in runs}
    for task in d['final_failed']:
        if d['open_text'].get(task):
            continue
        cur_checks = next(r['failed_checks'] for r in fin['results'] if r['id'] == task)
        for pk in reversed([k for k in runs if k != current]):
            if task not in pres_all[pk] or pres_all[pk][task]['failed_checks'] != cur_checks:
                continue
            blk = '\n'.join(b_ for b_ in re.split(r'^### ', exp, flags=re.M) if f'{pk}/' in b_)
            hit = [x for x in sentences(blk) if re.match(rf'^T{task[4:]}\b', x)]
            if hit:
                d['open_prev_text'][task] = (runs[pk]['label'].split()[0], hit[0])
                break
    tmpl = text('docs/weekly_report_template.md')
    cats = find(r'Root cause:\s*([^.]*)\.', tmpl, 'docs/weekly_report_template.md')
    d['categories'] = [c.strip() for c in re.split(r',\s*|\s+or\s+', cats) if c.strip()]
    if len(d['categories']) != 8:
        raise EvidenceError('docs/weekly_report_template.md: expected eight root-cause categories')

    # ---- retrieval
    def modes(rel):
        s = jload(rel)
        out = {}
        for m in ('hybrid', 'dense', 'bm25'):
            h5 = get(s, f'modes.{m}.hit_at_k.5', rel)
            out[m] = {'hit5': get(h5, 'value', rel), 'n': get(h5, 'n', rel), 'ci': get(h5, 'ci95', rel),
                      'mrr': get(s, f'modes.{m}.mrr.value', rel), 'p50_s': get(s, f'modes.{m}.latency_p50_s', rel),
                      'lang': get(s, f'modes.{m}.by_language', rel), 'rerank': get(s, f'modes.{m}.rerank', rel)}
        return s, out
    w3_rel = OVERRIDE['retrieval_w3set'] or link_to(sb_links, r'eval/results/week4/retrieval_[^/]+/summary\.json$', 'Week 3 questions')
    real_rel = OVERRIDE['retrieval_real'] or link_to(sb_links, r'eval/results/week4/retrieval_[^/]+/summary\.json$', 'real-document|official-document')
    if w3_rel == real_rel:
        raise EvidenceError(f'{rep_rel}: the two retrieval summaries resolve to the same file {w3_rel}')
    # What changed between the tagged index and this one, in the report's words (optional sentence).
    d['index_change'] = next((x.strip() for x in re.split(r'(?<=\.)\s+', plain(exp)) if re.search(r'reduced the index from [\d,]+ to [\d,]+ chunks', x)), None)
    before = [p_ for lbl, p_ in all_links if 'before' in lbl.lower() and re.search(r'retrieval_[^/]+/summary\.json$', p_)]
    d['real_before'] = None
    for p_ in before:
        if 'real' in p_ or 'official' in p_:
            _, mb = modes(p_)
            d['real_before'] = {'hit5': mb['hybrid']['hit5'], 'ci': mb['hybrid']['ci'], 'rel': p_}
    d['paths'] = {'current_run': f'{W4}/{current}', 'retrieval_w3set': w3_rel, 'retrieval_real': real_rel, 'v1_run': f'{W4}/{v1}'}
    s3, d['ret_w3set'] = modes(w3_rel)
    sr, d['ret_real'] = modes(real_rel)
    d['db_stats'] = get(s3, 'db_stats', w3_rel)
    d['real_controls'] = get(sr, 'n_unanswerable_controls', real_rel)
    d['real_cases_path'] = get(sr, 'cases_path', real_rel)
    d['real_label'] = get(sr, 'label', real_rel)
    review = [e for e in jsonl('data/corpus/review_log.jsonl') if e.get('event') == 'week4_real_retrieval_testset_approved']
    if not review:
        raise EvidenceError('data/corpus/review_log.jsonl: no approval of the real-document retrieval set')
    rv = review[-1]
    if get(rv, 'cases_sha256', 'review_log') != get(sr, 'cases_sha256', real_rel):
        raise EvidenceError('review_log approval hash differs from the evaluated retrieval set')
    d['real_review'] = {'reviewer': get(rv, 'reviewer', 'review_log'), 'date': get(rv, 'review_date', 'review_log'),
                        'answerable': get(rv, 'approved_answerable', 'review_log'), 'controls': get(rv, 'approved_controls', 'review_log')}
    d['real_queries'] = len(jsonl(str(Path(real_rel).parent / 'rankings_hybrid.jsonl')))  # one latency per searched query
    d['real_answerable'] = get(sr, 'n_answerable', real_rel)
    rs_doc = text('docs/test_set_week4_retrieval.md')
    tot = next((r for r in md_table(rs_doc) if r.get('Gold source') == 'Total'), None)
    d['real_gold_docs'] = int(need(tot, 'Total row in docs/test_set_week4_retrieval.md')['Documents'])
    if 'author saw the evidence' not in rs_doc:
        raise EvidenceError('docs/test_set_week4_retrieval.md: passage-in-view statement not found')
    if 'answer-generation service time' not in text('reports/week-3.md'):
        raise EvidenceError('reports/week-3.md: latency definition not found')
    if 'The AI-authored answer key awaits human approval' not in rep:
        raise EvidenceError(f'{rep_rel}: answer-key approval statement not found')
    for m in ('hybrid', 'dense', 'bm25'):
        for lang in ('en', 'tr'):
            e = get(d['ret_real'][m]['lang'], lang, f'{real_rel} by_language')
            e['hits'] = round(e['hit_at_5'] * e['n'])
    for key in ('hit_at_5', 'mrr'):
        rv = d['ret_w3set']['hybrid']['hit5' if key == 'hit_at_5' else 'mrr']
        if abs(round(rv, 4) - d['sb'][key]['value']) > 1e-9 and abs(round(rv, 3) - d['sb'][key]['value']) > 1e-9:
            raise EvidenceError(f'report scoreboard {key} differs from {w3_rel}')
    pubs = get(d['db_stats'], 'publishers', 'db_stats')
    syn = next((v for k, v in pubs.items() if 'synthetic' in k.lower()), None)
    d['corpus'] = {'documents': get(d['db_stats'], 'documents', 'db_stats'), 'chunks': get(d['db_stats'], 'chunks', 'db_stats'),
                   'embeddings': get(d['db_stats'], 'embeddings', 'db_stats'), 'synthetic': need(syn, 'synthetic publisher count'),
                   'mevzuat': next(v for k, v in pubs.items() if 'Mevzuat' in k), 'iski': get(pubs, 'İSKİ', 'db_stats.publishers'),
                   'ibb': next(v for k, v in pubs.items() if 'Büyükşehir' in k)}
    c = d['corpus']
    c['external'] = c['documents'] - c['synthetic']
    if c['mevzuat'] + c['iski'] + c['ibb'] != c['external']:
        raise EvidenceError('db_stats publishers do not add up to the documents count')
    w3c = jload('eval/results/week3/retrieval/chunks.json')
    c['week3_chunks'] = get(w3c, 'count', 'eval/results/week3/retrieval/chunks.json')
    c['staff_chunks_w3'] = sum(1 for ch in get(w3c, 'chunks', 'eval/results/week3/retrieval/chunks.json') if 'public' not in ch.get('access', []))
    rcfg = jload('config/retrieval.json')
    c['guide_window'] = get(rcfg, 'max_words', 'config/retrieval.json')
    c['guide_overlap'] = get(rcfg, 'overlap_words', 'config/retrieval.json')
    c['embedding_model'] = get(rcfg, 'embedding_model', 'config/retrieval.json').split('/')[-1]
    bi = text('scripts/build_index.py')
    c['legal_window'] = int(find(r'EXTERNAL_MAX_WORDS = (\d+)', bi, 'scripts/build_index.py'))
    c['legal_overlap'] = int(find(r'EXTERNAL_OVERLAP_WORDS = (\d+)', bi, 'scripts/build_index.py'))
    if f'{c["chunks"]:,}' not in rep:
        raise EvidenceError(f'{rep_rel}: does not state the indexed chunk count {c["chunks"]:,}')
    # Optional derived file (scripts/week4_deck/chunk_window_comparison.py). It is used only when it was computed on
    # the same corpus as the measured index; otherwise the branch says "not measured for this corpus".
    cw_rel = 'docs/week4/chunk_window_comparison.json'
    c['week3_window_count'] = None
    c['window_rule'] = None
    if (ROOT / cw_rel).exists():
        cw = jload(cw_rel)
        if (get(cw, 'counts.week4.total_chunks', cw_rel) == c['chunks']
                and get(cw, 'corpus_sha256', cw_rel) == get(d['db_stats'], 'corpus_sha256', 'db_stats')):
            c['week3_window_count'] = get(cw, 'counts.week3.total_chunks', cw_rel)
            c['window_rule'] = get(cw, 'too_long_rule', cw_rel)
    store = text('docs/retrieval_store.md')
    tables = [re.sub(r'`', '', r['Table']) for r in md_table(store) if 'Table' in r]
    want = {'documents': 'documents', 'chunks': 'chunks', 'chunks_fts': 'full-text index', 'embeddings': 'embeddings', 'retrieval_log': 'search log'}
    missing = [t_ for t_ in want if t_ not in tables]
    if missing:
        raise EvidenceError(f'docs/retrieval_store.md: tables not documented: {missing}')
    d['tables'] = [(t_, want[t_]) for t_ in tables if t_ in want]
    c['dims'] = int(find(r'chunks of (\d+) dimensions', store, 'docs/retrieval_store.md'))
    c['exact_cosine'] = 'exact cosine similarity' in store and 'no approximate nearest-neighbor' in store.lower()
    if not c['exact_cosine']:
        raise EvidenceError('docs/retrieval_store.md: exact cosine / no ANN statement not found')
    d['index_commands'] = re.findall(r'^(python3 -m scripts\.build_index[^\n]*)$', store, re.M)

    # ---- manifest: removed regulations, provincial zoning share
    man = jsonl('data/corpus/external_raw/manifest.jsonl')
    srcs = set()
    for p in sorted((ROOT / 'data/corpus/external').glob('*/*.md')):
        rel = str(p.relative_to(ROOT))
        if '/_' in rel:
            continue
        body = text(rel)
        try:
            meta = json.loads(body.split('---')[1])
        except (IndexError, json.JSONDecodeError) as exc:
            raise EvidenceError(f'{rel}: front matter unreadable') from exc
        srcs.add(get(meta, 'source', rel))
    kept = [r for r in man if r['url'] in srcs]
    if len(kept) != c['external']:
        raise EvidenceError(f'manifest rows matched to the corpus ({len(kept)}) differ from db_stats ({c["external"]})')
    zoning = re.compile(r'^(?:.+ (?:Büyükşehir )?Belediyesi|İstanbul) İmar Yönetmeliği$')
    zw = sum(r['words'] for r in kept if zoning.match(r['title']))
    tw = sum(r['words'] for r in kept)
    d['manifest'] = {'raw': len(man), 'kept': len(kept), 'removed': len(man) - len(kept),
                     'zoning_docs': sum(1 for r in kept if zoning.match(r['title'])), 'zoning_words': zw, 'words': tw,
                     'zoning_share': zw / tw}

    # ---- cost (current run)
    w45_row = next(r for r in deliv if r.get('ID') == 'W4.5')
    cm_rel = link_to(report_links(w45_row.get('Evidence', '')), r'eval/results/week4/run_[^/]+/cost_model\.json$')
    cm = jload(cm_rel)
    tasks = get(cm, 'tasks', cm_rel)
    usable = [x for x in tasks if x.get('cost_usd') is not None and x.get('model_cost_usd') is not None]
    mean_list = sum(x['cost_usd'] for x in usable) / len(usable)
    mean_model = sum(x['model_cost_usd'] for x in usable) / len(usable)
    for v in (mean_list, mean_model):
        if f'${v:.6f}' not in rep:
            raise EvidenceError(f'{rep_rel}: mean cost ${v:.6f} from {cm_rel} not quoted in the report')
    diffs = [x['difference_pct'] for x in usable]
    trimmed = []
    cost_run = Path(cm_rel).parent.name
    for p in sorted((ROOT / W4 / cost_run / 'traces').glob('*.json')):
        rel = str(p.relative_to(ROOT))
        tr = jload(rel)
        for i, tu in enumerate(tr.get('turns', [])):
            if any((s_.get('trimmed_results') or 0) > 0 for s_ in tu.get('steps', [])):
                trimmed.append((p.stem, i + 1))
    nulls = [r['id'] for r in fin['results'] if r.get('cost_usd') is None]
    if fin['cost_per_task_usd'] is None:
        missing = [t_ for t_ in re.findall(r'\bT\d{2}\b', next((ln for ln in rep.splitlines() if 'cost per task are null' in ln), ''))]
        if not missing:
            raise EvidenceError(f'{rep_rel}: current-run cost is null but the report gives no reason')
        d['cost_null_reason'] = next(ln for ln in rep.splitlines() if 'cost per task are null' in ln)
        d['cost_null_tasks'] = ['W4-' + t_ for t_ in missing]
    else:
        d['cost_null_reason'], d['cost_null_tasks'] = None, []
    d['cost'] = {'note': get(cm, 'note', cm_rel), 'method': get(cm, 'method', cm_rel), 'rel': cm_rel, 'run': cost_run,
                 'run_label': runs[cost_run]['label'], 'null_results': nulls,
                 'per_task_final': fin['cost_per_task_usd'], 'mean_list': mean_list, 'mean_model': mean_model, 'n_tasks': len(usable),
                 'n_exact': sum(1 for v in diffs if abs(v) < 1e-9), 'max_abs_diff': max(abs(v) for v in diffs),
                 'savings': sum(x.get('trimming_savings_tokens') or 0 for x in usable),
                 'trimmed_turns': trimmed, 'spend_week': d['sb']['spend_week_usd'],
                 'w45_status': next(x for x in d['deliverables'] if x['id'] == 'W4.5')['status']}
    if 'fitted to each turn' not in d['cost']['method']:
        raise EvidenceError(f'{cm_rel}: method no longer says the growth estimate is fitted to each turn')

    # ---- consent tests (names and counts read from the test files)
    tests = {}
    for f in ('tests/test_week4_tools.py', 'tests/test_week4_agent_loop.py', 'tests/test_week4_sandbox.py', 'tests/test_week4_agent_eval.py'):
        tests[f] = re.findall(r'^def (test_\w+)', text(f), re.M)
    d['tests'] = tests
    tools_src = text('tests/test_week4_tools.py')
    refusals = find(r'for message in \(([^)]*)\):\s*\n\s*registry\.context\.citizen_text = message', tools_src, 'tests/test_week4_tools.py')
    d['refused_phrases'] = re.findall(r'"([^"]*)"', refusals)
    gate_tests = [('later turn', 'tests/test_week4_tools.py', 'test_ticket_draft_confirmation_requires_a_later_turn'),
                  ('consent words', 'tests/test_week4_tools.py', 'test_ticket_draft_confirmation_requires_a_later_turn'),
                  ('lookup lock', 'tests/test_week4_tools.py', 'test_status_lock_persists_until_new_session'),
                  ('withdrawal', 'tests/test_week4_agent_eval.py', 'test_withdrawal_deletes_draft_before_model_response'),
                  ('one transaction', 'tests/test_week4_sandbox.py', 'test_audit_failure_rolls_back_entire_confirmation')]
    for _, f, name in gate_tests:
        if name not in tests[f]:
            raise EvidenceError(f'{f}: test {name} not found')
    d['gate_tests'] = gate_tests
    loop_src = text('src/agent/loop.py')
    d['withdrawal_in_code'] = 'cancel_draft' in loop_src and 'REFUSAL' in loop_src

    # ---- reproduce commands (README "Week 4: reproduce" + index build + two retrieval measurements)
    readme = text('README.md')
    rsec = section(readme, 'Week 4: reproduce', 'README.md')
    d['reproduce'] = [ln.strip() for c in re.findall(r'```sh\n(.*?)```', rsec, re.S) for ln in c.splitlines() if ln.strip()]
    if not any('--retrieval db' in ln for ln in d['reproduce']) or not any('build_index' in ln for ln in d['reproduce']):
        raise EvidenceError('README.md: Week 4 reproduce commands missing')
    rs = text('docs/test_set_week4_retrieval.md')
    real_cmd = find(r'```sh\n(python3 -m eval\.retrieval_db.*?)```', rs, 'docs/test_set_week4_retrieval.md', flags=re.S)
    d['zoning_avoided'] = 'avoids near-identical provincial zoning regulations' in rs
    d['guard_gap'] = 'A creation claim without a number can still pass that guard' in rep
    if not d['guard_gap']:
        raise EvidenceError(f'{rep_rel}: known guard limitation statement not found')
    d['retrieval_commands'] = ['python3 -m eval.retrieval_db --out-dir <dir>', ' '.join(real_cmd.replace('\\\n', ' ').split())]
    ts_doc = text('docs/test_set_week4.md')  # answer-key change record (caveat on slide 11) and approval status
    if 'test set changed after v1 run' not in ts_doc:
        raise EvidenceError('docs/test_set_week4.md: answer-key change record not found')
    d['task_count_doc'] = int(find(r'^(\d+) sentetik görev', ts_doc, 'docs/test_set_week4.md', flags=re.M))
    d['answer_key_pending'] = 'İnsan onayı bekliyor' in ts_doc
    if not d['answer_key_pending'] and 'onay' not in ts_doc:
        raise EvidenceError('docs/test_set_week4.md: answer-key approval status not found')
    if d['task_count_doc'] != d['sb']['test_set_size']:
        raise EvidenceError('docs/test_set_week4.md task count differs from the scoreboard')
    return d
