"""Build the Week 4 deck: "From answering to acting".

One command rebuilds everything from recorded evidence (standard library only, no network, no model calls):

    python3 scripts/build_week4_presentation.py [--composition-dir DIR]

Outputs
  docs/week4/index.html          single self-contained HTML (HyperFrames slideshow, opens offline)
  docs/week4/deck_manifest.json  slide order, timing, proposed speakers, narration word counts
  docs/week4_speaking_script.md  the narration, generated from the same notes as the speaker notes

docs/index.html is never written (the published root stays on Week 3 until the team decides).
The Week 2 deck (docs/week2/index.html) supplies the player, runtime, fonts, design kit and mascot art; it is
read, never edited. The Week 3 deck.css/deck.js helpers are read from scripts/week3_deck/ and also not edited.
Slide content lives in scripts/week4_deck/ and follows scripts/week4_deck/CONTRACT.md.
"""
from __future__ import annotations

import argparse
import html
import base64
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from week4_deck import data as deckdata  # noqa: E402
from week4_deck.scenes import build_scenes, h, plan, num, word  # noqa: E402

KIT3 = Path(__file__).resolve().parent / 'week3_deck'
KIT = Path(__file__).resolve().parent / 'week4_deck'
OUT = ROOT / 'docs/week4/index.html'
MANIFEST = ROOT / 'docs/week4/deck_manifest.json'
SCRIPT = ROOT / 'docs/week4_speaking_script.md'
WPM = 150
MAX_NARRATION_S = 450
RECORDED = ('demo-draft', 'demo-confirm', 'code-gates', 'fail-invented-number', 'fail-guard', 'fail-open')
PARTS = [('demo', 'Demo', 120), ('scoreboard', 'Scoreboard', 120), ('failures', 'Failures and root causes', 120), ('next', 'Next week', 60)]
SCENE_IDS = ['cover', 'deliverables', 'route-to-loop', 'one-turn', 'demo-draft', 'demo-confirm', 'code-gates', 'feedback', 'scoreboard',
             'number-behind', 'agent-runs', 'fail-invented-number', 'fail-guard', 'fail-open', 'reviews', 'cost', 'next', 'close']
BRANCH_IDS = ['q-chunks', 'q-database', 'q-consent', 'q-reproduce']
SPEAKERS = {'Efe': (1, 7), 'Doruk': (8, 11), 'Tarık': (12, 18)}


class AssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.divs = []
        self.poses = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'div':
            self.divs.append(a)
        if tag == 'img' and 'bk-mascot-pose' in a.get('class', '') and self.divs:
            for pose in re.findall(r'bk-mascot--(\w+)', self.divs[-1].get('class', '')):
                if pose not in {'hero', 'aide'}:
                    self.poses.setdefault(pose, a['src'])

    def handle_endtag(self, tag):
        if tag == 'div' and self.divs:
            self.divs.pop()


def words(text):
    return len(re.findall(r"[\w’'.-]+", text))


def strip(text):
    text = re.sub(r'</span>(?=\s*<span[^>]*display:block)|<span[^>]*display:block[^>]*>', '\n', text)
    return html.unescape(re.sub('<[^>]+>', '', text)).strip()


def qa_slides(d):
    c, m = d['corpus'], d['manifest']
    rh = d['ret_real']['hybrid']
    tests = d['tests']
    n_tests = sum(len(v) for v in tests.values())
    gate_names = []
    for gate, f, name in d['gate_tests']:
        if name not in gate_names and gate != 'one transaction':
            gate_names.append(name)
    gb = c['dims'] * 4 * 1_000_000 / 1e9
    fin = d['runs'][d['current']]
    if fin['retrieval'] != 'db' or not fin['db_path']:
        raise deckdata.EvidenceError(f'{d["current"]}/summary.json: expected retrieval "db" with a db_path')
    db_rel = re.sub(r'^.*?(data/index/[^/]+)$', r'\1', fin['db_path'])
    real_cmd = re.sub(r'--out-dir \S+', f'--out-dir {Path(d["paths"]["retrieval_real"]).parent}', d['retrieval_commands'][1])
    readme_cmds = [x for x in d['reproduce'] if 'pip install' not in x]
    cmds = (['# README "Week 4: reproduce" (current system: database search)'] + readme_cmds
            + [f'# retrieval: {d["ret_w3set"]["hybrid"]["n"]} Week 3 questions, then the {d["ret_real"]["hybrid"]["n"]} real-document questions',
               f'python3 -m eval.retrieval_db --db {db_rel} --out-dir {Path(d["paths"]["retrieval_w3set"]).parent}', real_cmd])
    zoning = (f'<strong>Provincial zoning regulations:</strong> {m["zoning_docs"]} of {m["kept"]} real documents, '
              f'{m["zoning_share"] * 100:.1f}% of their words (manifest word counts).'
              + (' The real-document question set avoids these near-identical texts.' if d['zoning_avoided'] else ''))
    floor = int(re.search(r'at least ([\d,]+) chunks', d['feedback'][0]['point']).group(1).replace(',', ''))
    rule = d['consent_rule']
    w47 = next(x['note'] for x in d['deliverables'] if x['id'] == 'W4.7')
    gate_sentence = next((x for x in re.split(r'(?<=\.)\s+', w47) if x.startswith('The gate')), '')
    extra = []
    if rule['change']:
        extra.append(f'no change-request word ({h(", ".join(w for w in ("ama", "but", "if", "instead") if w in d["change_words"]))} …)')
    if rule['question']:
        extra.append('no question mark')
    consent_rule = (f'an approval word ({h(", ".join(d["consent_words"][:2] + [w for w in d["consent_words"] if w in ("yes", "confirm")]))} …) and no refusal word '
                    f'({h(", ".join(d["refusal_words"][:4]))} …)' + ''.join(f', {x}' for x in extra))
    return [
        ('q-chunks', f'Is it honestly {num(c["chunks"])} chunks?', [
            f'<strong>Two windows:</strong> legislation is cut into {c["legal_window"]}-word chunks with {c["legal_overlap"]}-word overlap; '
            f'the {c["synthetic"]} guides keep the Week 3 setting of {c["guide_window"]} words with {c["guide_overlap"]}-word overlap.'
            + (f' After the tag: {h(d["index_change"])}' if d.get('index_change') else ''),
            ((f'<strong>Same corpus, both settings</strong> (chunk_window_comparison.py, same code path as the index build, {h(c["window_rule"])} length rule): '
              f'{c["legal_window"]}/{c["legal_overlap"]} gives <strong>{num(c["chunks"])}</strong> chunks; the Week 3 setting {c["guide_window"]}/{c["guide_overlap"]} would give '
              f'<strong>{num(c["week3_window_count"])}</strong>.' + (f' Both are above the requested {num(floor)}.' if min(c['chunks'], c['week3_window_count']) > floor else ''))
             if c['week3_window_count'] is not None else
             '<strong>At the Week 3 window for everything:</strong> not measured for this corpus yet, so we do not quote a count.'),
            zoning]),
        ('q-database', 'Why SQLite and not a vector database?', [
            '<strong>One file:</strong> documents, chunks, an FTS5 full-text index, embeddings and the search log. FTS5 gives BM25 inside SQLite, so there is no separate search service.',
            f'<strong>Exact dense search:</strong> cosine over the {num(c["embeddings"])} stored vectors ({c["dims"]} dimensions), no approximate index; '
            f'the {c["staff_chunks_w3"]} staff-only guide chunks (Week 3 chunk record) are filtered out for the public role. '
            f'Median search time {rh["p50_s"]:.2f} s for hybrid with the reranker, over {d["real_queries"]} queries ({d["real_answerable"]} answerable + {d["real_controls"]} controls).',
            f'<strong>At one million chunks:</strong> the vectors alone would take about {gb:.1f} GB (computed: 1M × {c["dims"]} × 4 bytes). '
            'We would add an approximate index and measure its recall against exact search. This is a plan, not a result.']),
        ('q-consent', 'How do you know no ticket is created without consent?', [
            f'<strong>Rule in code (src/tools/consent.py):</strong> confirm only a draft from an earlier turn, and only if the citizen’s message has '
            f'{consent_rule}. Lookup locks after {d["lock_after"]} failed checks. '
            + h(gate_sentence),
            '<strong>Tests:</strong> ' + ''.join(f'<span class="w3-mono" style="display:block;font-size:34px">{h(n_)}</span>' for n_ in gate_names)
            + f'<span style="display:block">The first rejects {len(d["refused_phrases"])} non-consent messages · {n_tests} test functions in {len(tests)} Week 4 files.</span>',
            '<strong>Two known limits:</strong> consent is a keyword gate, not understanding; '
            'a creation claim without a ticket number can still pass the final-answer guard.']),
        ('q-reproduce', 'Can someone else reproduce these numbers?', [
            '<span class="w3-mono" style="display:block;font-size:34px;line-height:1.28;white-space:pre-wrap">' + '\n'.join(h(x) for x in cmds) + '</span>']),
    ]


def build(composition_dir=None, out=OUT, manifest=MANIFEST, script=SCRIPT):
    reference = (ROOT / 'docs/week2/index.html').read_text(encoding='utf-8')
    m = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', reference)
    if not m:
        raise ValueError('Week 2 composition payload not found')
    comp = base64.b64decode(m[1]).decode()
    parser = AssetParser()
    parser.feed(comp)
    d = deckdata.load()

    # Week 2 cover, retitled.
    cs = comp.index('<div class="bk-stage">', comp.index('data-composition-file="scenes/cover.html"'))
    ce = comp.index('  </div></div>', cs)
    cover = (comp[cs:ce].replace('WEEK 02', 'WEEK 04').replace('Week 2 —', 'Week 4 —')
             .replace('Prompts and the evaluation harness', 'From answering to acting').replace('Case file / 02', 'Case file / 04'))
    if 'From answering to acting' not in cover:
        raise ValueError('Week 2 cover text changed; cover retitling failed')

    scenes = build_scenes(d, cover)
    ids = [s['id'] for s in scenes]
    if ids != SCENE_IDS:
        raise ValueError(f'scene order differs from the contract: {ids}')
    qa = qa_slides(d)
    if [q[0] for q in qa] != BRANCH_IDS:
        raise ValueError('branch ids differ from the contract')
    total = len(scenes)
    scenes[0]['raw'] = re.sub(r'01 / \d+', f'01 / {total:02d}', scenes[0]['raw'])
    poses = parser.poses
    for i, s in enumerate(scenes, 1):
        who = next(k for k, (a, b) in SPEAKERS.items() if a <= i <= b)
        if s['speaker'] != who:
            raise ValueError(f'slide {i} speaker {s["speaker"]} differs from the proposal ({who})')

    def mascot(pose, sid, style=''):
        src = poses.get(pose) or next(iter(poses.values()))
        return f'<div id="{sid}-mascot" class="bk-mascot bk-mascot--aide bk-mascot--{pose} w3-mascot" style="{style}"><img class="bk-mascot-pose" src="{src}" alt=""></div>'

    mascot_pos = {'close': 'left:1560px;top:640px;--h:330px'}
    metadata = {'slides': [], 'slideSequences': []}
    hosts, js_parts, offset, clock = [], [], 0.0, 0
    for index, s in enumerate(scenes, 1):
        sid = s['id']
        rests = plan(s.get('steps', []))
        window = math.ceil((rests[-1] + 0.6) * 2) / 2 if sid != 'cover' else 3.0
        s['fragments_local'] = rests
        s['window'] = window
        frags = [round(offset + r, 3) for r in rests]
        note = ('[RECORDED RUN — not live] ' if sid in RECORDED else '') + s['notes']
        s['start_clock'] = clock
        full_note = f'{s["speaker"].upper()} (proposed) · {s["seconds"]} s · starts {clock // 60}:{clock % 60:02d}\n{note}'
        if s.get('detail'):
            full_note += '\n\nFull recorded text (not spoken):\n' + s['detail']
        clock += s['seconds']
        meta = {'sceneId': sid, 'notes': full_note, 'fragments': frags}
        if s.get('hotspots'):
            meta['hotspots'] = [{'id': f'{sid}-h{i}', 'label': lbl, 'target': tgt, 'region': {'x': x, 'y': y, 'w': 16, 'h': 5}}
                                for i, (tgt, lbl, (x, y)) in enumerate(s['hotspots'])]
        metadata['slides'].append(meta)
        if sid == 'cover':
            stage = s['raw']
        else:
            pose = s.get('pose')
            stage = (f'<div class="bk-stage w3 w4"><div class="bk-sheet"></div><header class="bk-band"><span class="bk-folio">{h(s.get("folio", "AIC390 / WEEK 04"))}</span>'
                     f'<span class="bk-section">{h(s["label"])}</span><span class="bk-no">{index:02d} / {total}</span></header><div class="bk-rule"></div>'
                     f'<h2 class="bk-title">{h(s["title"])}</h2>{s["body"]}<div class="bk-repo"><span class="bk-repo-k">repo</span>{h(s.get("repo", ""))}</div>'
                     + (mascot(pose, sid, mascot_pos.get(sid, '')) if pose else '') + '</div>')
        fr = ','.join(str(r) for r in rests)
        hosts.append(f'<div data-composition-file="scenes/{sid}.html" id="{sid}" data-composition-id="{sid}" data-label="{index:02d} / {total} {h(strip(s["title"]))}" '
                     f'data-start="{offset}" data-duration="{window}" data-window="{window}" data-track-index="{index - 1}" data-track-kind="graphics" data-width="1920" data-height="1080">'
                     f'<div style="width:1920px;height:1080px" data-hf-inner-root="true" data-hf-authored-id="root" data-hold="" data-width="1920" data-height="1080" data-window="{window}" data-fragments="{fr}">{stage}</div></div>')
        if sid == 'cover':
            js = ("BK.frame(tl,root,0);BK.rise(tl,root.querySelectorAll('.cover-hero,.cover-sub,.cover-team,.cover-repo,.cover-foot,.cover-eyebrow,.w4-cover-facts'),.15);"
                  "BK.mascotIn(tl,root.querySelector('#cover-mascot'),.2);BK.stamp(tl,root.querySelector('#cover-stamp'),.65);")
        else:
            js = 'BK.frame(tl,root,0);' + s['js'] + (f'BK.mascotIn(tl,root.querySelector("#{sid}-mascot"),0.3);' if s.get('pose') else '')
        js_parts.append(f'BK.scene({json.dumps(sid)},function(tl,root,BK){{var $=function(s){{return root.querySelectorAll(s);}};var P=BK.plan({json.dumps(s.get("steps", []))});{js}}});')
        offset = round(offset + window, 3)

    # Hotspots on the closing slide must sit on its four tiles; every branch must be reachable from it.
    close_targets = [hs['target'] for hs in metadata['slides'][-1].get('hotspots', [])]
    if close_targets != BRANCH_IDS:
        raise ValueError('closing slide does not link every branch')

    for i, (sid, title, panels) in enumerate(qa):
        steps = [1.1] * (len(panels) - 1)
        rests = plan(steps)
        window = math.ceil((rests[-1] + 0.6) * 2) / 2
        metadata['slideSequences'].append({'id': sid, 'label': title, 'slides': [{'sceneId': sid, 'notes': '\n'.join(strip(p) for p in panels),
                                                                                   'fragments': [round(offset + r, 3) for r in rests]}]})
        fs = 36 if sid == 'q-consent' else 40  # q-consent: three dense panels; 40 px would overflow the slide
        body = ''.join(f'<section class="bk-panel qa-p qa-p{k}" style="padding:20px 30px;font-size:{fs}px;line-height:1.22">{p}</section>' for k, p in enumerate(panels))
        stage = (f'<div class="bk-stage w3 w4"><div class="bk-sheet"></div><header class="bk-band"><span class="bk-folio">BELDESK / Q&amp;A</span><span class="bk-section">Week 4 · prepared answer</span>'
                 f'<span class="bk-no">Q{i + 1}</span></header><div class="bk-rule"></div><h2 class="bk-title w3-title-sm">{h(title)}</h2>'
                 f'<div class="w3-abs" style="left:96px;top:262px;width:1728px;display:flex;flex-direction:column;gap:24px">{body}</div>'
                 f'<p class="w4-label w3-abs qa-c" style="left:96px;top:1000px;white-space:nowrap">Left arrow returns to the main flow.</p></div>')
        hosts.append(f'<div data-composition-file="scenes/{sid}.html" id="{sid}" data-composition-id="{sid}" data-label="Q{i + 1} {h(title)}" data-start="{offset}" data-duration="{window}" data-window="{window}" '
                     f'data-track-index="{total + i}" data-track-kind="graphics" data-width="1920" data-height="1080"><div style="width:1920px;height:1080px" data-hf-inner-root="true" '
                     f'data-hf-authored-id="root" data-hold="" data-width="1920" data-height="1080" data-window="{window}" data-fragments="{",".join(str(r) for r in rests)}">{stage}</div></div>')
        js = 'BK.slam(tl,root.querySelector(".qa-p0"),0.3);BK.fade(tl,root.querySelector(".qa-c"),0.6);' + ''.join(
            f'BK.slam(tl,root.querySelector(".qa-p{k}"),P.at[{k}]);' for k in range(1, len(panels)))
        js_parts.append(f'BK.scene({json.dumps(sid)},function(tl,root,BK){{var P=BK.plan({json.dumps(steps)});BK.frame(tl,root,0);{js}}});')
        offset = round(offset + window, 3)

    css = (KIT3 / 'deck.css').read_text(encoding='utf-8') + '\n' + (KIT / 'deck.css').read_text(encoding='utf-8')
    kitjs = (KIT3 / 'deck.js').read_text(encoding='utf-8')
    head = comp[:comp.index('</head>')].replace('<title>Beldesk Week 2</title>', '<title>Beldesk Week 4</title>')
    head += f'<style>{css}</style></head>'
    config = json.dumps(metadata, ensure_ascii=False, indent=2).replace('</', '<\\/')
    anim = kitjs + '\nwindow.__timelines=window.__timelines||{};\n' + '\n'.join(js_parts)
    composition = (head + '<body><script type="application/hyperframes-slideshow+json">' + config + '</script>'
                   + f'<div id="main" data-composition-id="main" data-start="0" data-duration="{offset}" data-width="1920" data-height="1080">' + ''.join(hosts)
                   + '</div><script type="text/hf-after-fonts">' + anim.replace('</script', '<\\/script') + '</script></body></html>')
    output = reference.replace('<title>Beldesk Week 2</title>', '<title>Beldesk Week 4</title>').replace('notes-storage-key="beldesk-week2"', 'notes-storage-key="beldesk-week4"')
    output = re.sub(r'(<script type="application/hyperframes-slideshow\+json">).*?(</script>)', lambda mm: mm[1] + config + mm[2], output, count=1, flags=re.S)
    payload = base64.b64encode(composition.encode()).decode()
    output = re.sub(r'atob\("[A-Za-z0-9+/=]+"\)', lambda _: f'atob("{payload}")', output, count=1)

    # ---- narration timing (fails above MAX_NARRATION_S)
    part_secs = {p: sum(s['seconds'] for s in scenes if s['part'] == p) for p, _, _ in PARTS}
    part_words = {p: sum(words(s['notes']) for s in scenes if s['part'] == p) for p, _, _ in PARTS}
    narration_s = sum(part_words.values()) * 60 / WPM
    for p, lbl, target in PARTS:
        print(f'  {lbl:<26} target {target:>3} s · planned {part_secs[p]:>3} s · {part_words[p]:>4} words ≈ {part_words[p] * 60 / WPM:5.1f} s spoken')
    print(f'  {"total":<26} target 420 s · planned {sum(part_secs.values())} s · {sum(part_words.values())} words ≈ {narration_s:.1f} s spoken')
    if narration_s > MAX_NARRATION_S:
        raise SystemExit(f'narration is {narration_s:.0f} s at {WPM} wpm, above the {MAX_NARRATION_S} s limit')
    for text_ in [s['notes'] for s in scenes] + [s.get('detail', '') for s in scenes] + [strip(p) for q in qa for p in q[2]]:
        bad = re.search(r'\b(null|None|undefined|NaN)\b', text_)
        if bad:
            raise ValueError(f'"{bad.group(0)}" in notes: {text_[:120]}')

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(output, encoding='utf-8')
    if composition_dir:
        cd = Path(composition_dir)
        cd.mkdir(parents=True, exist_ok=True)
        (cd / 'index.html').write_text(composition, encoding='utf-8')
        (cd / 'hyperframes.json').write_text(json.dumps({'paths': {'blocks': 'compositions', 'components': 'compositions/components', 'assets': 'assets'}, 'media': {'autoProxy': True}}, indent=2))
        (cd / 'meta.json').write_text(json.dumps({'id': 'beldesk-week4', 'name': 'Beldesk Week 4'}))

    # ---- manifest + speaking script from the same notes
    man = {'title': 'Beldesk Week 4 — From answering to acting', 'build_command': 'python3 scripts/build_week4_presentation.py',
           'contract': 'scripts/week4_deck/CONTRACT.md',
           'total_speaking_seconds': sum(s['seconds'] for s in scenes), 'words_per_minute': WPM,
           'narration_seconds_at_wpm': round(narration_s, 1), 'max_narration_seconds': MAX_NARRATION_S,
           'parts': [{'part': p, 'label': lbl, 'target_seconds': t, 'planned_seconds': part_secs[p], 'narration_words': part_words[p],
                      'narration_seconds_at_wpm': round(part_words[p] * 60 / WPM)} for p, lbl, t in PARTS],
           'speakers': {k: f'{a}–{b}' for k, (a, b) in SPEAKERS.items()},
           'speakers_status': 'proposed, not confirmed',
           'slides': [{'no': i, 'id': s['id'], 'title': strip(s['title']), 'label': s['label'], 'part': s['part'], 'speaker': s['speaker'],
                       'speaker_status': 'proposed, not confirmed', 'seconds': s['seconds'], 'narration_words': words(s['notes']),
                       'fragments_local': s['fragments_local'], 'window_s': s['window'], 'recorded_run': s['id'] in RECORDED,
                       'hotspots': [t for t, _, _ in s.get('hotspots', [])], 'notes': s['notes'], 'repo': s.get('repo', '')}
                      for i, s in enumerate(scenes, 1)],
           'qa_branches': [q[0] for q in qa], 'reference': 'docs/week2/index.html (read only)',
           'evidence_files': sorted(deckdata.READ),
           'note': 'Generated file. Numbers and recorded texts are read from evidence files at build time; a missing file or key stops the build.'}
    Path(manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(manifest).write_text(json.dumps(man, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    lines = ['# Beldesk Week 4 — seven-minute speaking script', '',
             '_Generated by `python3 scripts/build_week4_presentation.py` from the same notes as the speaker notes. Edit scripts/week4_deck/scenes.py, not this file._', '',
             f'English delivery, {len(scenes)} slides, {man["total_speaking_seconds"]} s planned; narration {sum(part_words.values())} words ≈ {narration_s:.0f} s at {WPM} words per minute.', '',
             'Speakers (proposed, not confirmed): ' + ' · '.join(f'**{k}: slides {v}**' for k, v in man['speakers'].items()) + '.', '',
             'Parts: ' + ' · '.join(f'{p["label"]} {p["planned_seconds"]} s ({p["narration_words"]} words ≈ {p["narration_seconds_at_wpm"]} s)' for p in man['parts']), '']
    for p, lbl, _ in PARTS:
        lines += [f'## {lbl}', '']
        for i, s in enumerate(scenes, 1):
            if s['part'] != p:
                continue
            c = s['start_clock']
            tag = ' · recorded run, not live' if s['id'] in RECORDED else ''
            lines += [f'### {i} · {strip(s["title"])} · {s["speaker"]} (proposed) · {s["seconds"]} s · {c // 60}:{c % 60:02d}{tag}', s['notes'], '']
    lines += ['## Prepared answers (question branches, not part of the seven minutes)', '']
    for sid, title, panels in qa:
        lines += [f'### {title}'] + [strip(p) + '\n' for p in panels]
    Path(script).write_text('\n'.join(lines), encoding='utf-8')
    print(f'Created {out}: {len(scenes)} main slides + {len(qa)} question branches; {len(output):,} bytes')
    return man


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--composition-dir')
    build(ap.parse_args().composition_dir)
