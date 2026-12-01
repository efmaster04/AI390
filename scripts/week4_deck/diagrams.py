"""Inline SVG diagrams for slides 3 (route-to-loop), 4 (one-turn) and 8 (feedback).

Everything is drawn in one 1920x1080 SVG per slide (boxes, text and arrows), so the diagrams scale with
the slide and need no images. Text sizes follow the deck minimums (labels >= 28 px, body 34-40 px).
Each group has a class the scene timeline animates; arrows are paths (BK.string) plus a head (BK.fade).
"""
from __future__ import annotations

from html import escape
import re


def h(v):
    return escape(str(v), quote=True)


def svg(content, cls):
    return f'<svg class="w4-svg {cls}" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg">{content}</svg>'


def box(cls, x, y, w, hgt, lines, fill='var(--cream)', fs=34, mono=False, sub=None, subfs=28, rx=16, dash=False, shadow=True):
    """A card: offset shadow, outlined rect, centred lines (first line bold), optional smaller sub line."""
    out = [f'<g class="{cls}">']
    if shadow:
        out.append(f'<rect x="{x + 6}" y="{y + 6}" width="{w}" height="{hgt}" rx="{rx}" fill="var(--ink)"/>')
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{hgt}" rx="{rx}" fill="{fill}" stroke="var(--ink)" stroke-width="4"'
               + (' stroke-dasharray="12 10"' if dash else '') + '/>')
    allines = [(t, fs, 'w4-t' + (' w4-mono' if mono else '')) for t in lines] + ([(sub, subfs, 'w4-t w4-sub')] if sub else [])
    total = sum(f * 1.22 for _, f, _ in allines)
    cy = y + hgt / 2 - total / 2
    for t, f, c in allines:
        cy += f * 1.22
        out.append(f'<text class="{c}" x="{x + w / 2}" y="{cy - f * 0.3:.1f}" font-size="{f}" text-anchor="middle">{h(t)}</text>')
    out.append('</g>')
    return ''.join(out)


def head(x, y, dx, dy, size=18):
    """Arrowhead polygon at (x, y) pointing along (dx, dy) (unit axis directions)."""
    if dx:
        s = 1 if dx > 0 else -1
        pts = [(x, y), (x - s * size, y - size * 0.6), (x - s * size, y + size * 0.6)]
    else:
        s = 1 if dy > 0 else -1
        pts = [(x, y), (x - size * 0.6, y - s * size), (x + size * 0.6, y - s * size)]
    return '<polygon points="' + ' '.join(f'{a:.1f},{b:.1f}' for a, b in pts) + '" fill="var(--ink)"/>'


def arrow(cls, pts, color='var(--ink)', width=5, dash=False):
    """Orthogonal arrow along pts; the path is drawn by BK.string, the head (class cls-h) fades in after it."""
    d = 'M' + ' L'.join(f'{x} {y}' for x, y in pts)
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    dx, dy = (x2 > x1) - (x2 < x1), (y2 > y1) - (y2 < y1)
    hd = head(x2, y2, dx, dy).replace('var(--ink)', color)
    hcls = ' '.join(c + '-h' for c in cls.split())
    return (f'<path class="{cls}" d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"'
            + (' stroke-dasharray="14 12"' if dash else '') + f'/><g class="{hcls}">{hd}</g>')


def label(cls, x, y, t, fs=28, anchor='start', mono=True, color='var(--ink-2)'):
    return (f'<text class="{cls} w4-t{" w4-mono" if mono else ""}" x="{x}" y="{y}" font-size="{fs}" text-anchor="{anchor}" '
            f'style="fill:{color};font-weight:700">{h(t)}</text>')


# ------------------------------------------------------------------ slide 3
def route_to_loop(tools):
    s = []
    s.append(label('rl-a0', 96, 292, 'WEEK 3 · FIXED ROUTE, SAME FOR EVERY QUESTION'))
    xs = [96, 560, 1024]
    for i, t in enumerate(('Classify', 'Retrieve', 'Answer')):
        s.append(box(f'rl-a rl-a{i + 1}', xs[i], 318, 380, 96, [t], fs=40))
    s.append(arrow('rl-ar', [(482, 366), (552, 366)]))
    s.append(arrow('rl-ar', [(946, 366), (1016, 366)]))
    s.append(label('rl-a0n', 1450, 376, 'no choice, no writes', fs=32, mono=False))
    s.append('<path class="rl-div" d="M96 462 L1824 462" stroke="var(--ink)" stroke-width="3" stroke-dasharray="10 10" opacity=".5"/>')
    s.append(label('rl-b0', 96, 508, 'WEEK 4 · AGENT LOOP, THE MODEL PICKS ONE ACTION PER STEP'))
    # model + final answer
    s.append(box('rl-b rl-model', 96, 548, 420, 190, ['Model'], fill='var(--sun-soft)', fs=44, sub='one JSON action per step', subfs=30))
    s.append(box('rl-b rl-final', 96, 834, 420, 110, ['Final answer'], fs=36, sub='checked, then shown', subfs=28))
    s.append(arrow('rl-bf', [(306, 744), (306, 826)]))
    # model <-> bus
    s.append(arrow('rl-bc', [(522, 610), (700, 610)]))
    s.append(label('rl-bcl', 612, 594, 'tool call', anchor='middle'))
    s.append(arrow('rl-br', [(700, 690), (528, 690)]))
    s.append(label('rl-brl', 612, 728, 'result', anchor='middle'))
    s.append('<path class="rl-bus" d="M712 552 L712 936" stroke="var(--ink)" stroke-width="6" stroke-linecap="round"/>')
    # tools
    y0, pitch = 548, 80
    for i, t in enumerate(tools):
        y = y0 + i * pitch
        risk = t['risk']
        fill = 'var(--teal-soft)' if risk == 'read' else 'var(--tomato-soft)'
        s.append(f'<g class="rl-tool rl-tool{i}"><path d="M712 {y + 34} L760 {y + 34}" stroke="var(--ink)" stroke-width="5"/>'
                 + box('', 760, y, 512, 68, [t['name']], fs=32, mono=True, rx=12, shadow=False)
                 + f'<rect x="1290" y="{y + 10}" width="130" height="48" rx="10" fill="{fill}" stroke="var(--ink)" stroke-width="3"/>'
                 + f'<text class="w4-t w4-mono" x="1355" y="{y + 44}" font-size="28" text-anchor="middle">{h(risk)}</text></g>')
    writes = [i for i, t in enumerate(tools) if t['risk'] == 'write']
    if writes:
        top, bot = y0 + writes[0] * pitch - 10, y0 + writes[-1] * pitch + 78
        s.append(f'<g class="rl-sand"><rect x="1446" y="{top}" width="378" height="{bot - top}" rx="18" fill="none" stroke="var(--tomato)" stroke-width="5" stroke-dasharray="14 10"/>'
                 f'<text class="w4-t" x="1635" y="{top + (bot - top) / 2 - 8}" font-size="32" text-anchor="middle">sandbox only</text>'
                 f'<text class="w4-t w4-sub" x="1635" y="{top + (bot - top) / 2 + 30}" font-size="28" text-anchor="middle">draft, then confirm</text></g>')
    body = svg(''.join(s), 'rl-svg')
    js = ('BK.fade(tl,root.querySelectorAll(".rl-a0"),0.25);BK.slam(tl,root.querySelectorAll(".rl-a"),0.35,{stagger:.12});'
          'BK.string(tl,root.querySelectorAll("path.rl-ar"),0.75,{stagger:.12,duration:.3});BK.fade(tl,root.querySelectorAll(".rl-ar-h"),0.95,{stagger:.12,duration:.15});BK.fade(tl,root.querySelectorAll(".rl-a0n"),1.0,{duration:.2});'
          'BK.fade(tl,root.querySelectorAll(".rl-div, .rl-b0"),P.at[1],{duration:.25});BK.slam(tl,root.querySelectorAll(".rl-model"),P.at[1]+0.1);'
          'BK.string(tl,root.querySelectorAll("path.rl-bf"),P.at[1]+0.35,{duration:.25});BK.fade(tl,root.querySelectorAll(".rl-bf-h"),P.at[1]+0.55,{duration:.12});BK.slam(tl,root.querySelectorAll(".rl-final"),P.at[1]+0.5);'
          'BK.draw(tl,root.querySelectorAll(".rl-bus"),P.at[1]+0.4,{axis:"y",duration:.4});'
          'BK.string(tl,root.querySelectorAll("path.rl-bc, path.rl-br"),P.at[1]+0.45,{stagger:.15,duration:.25});BK.fade(tl,root.querySelectorAll(".rl-bc-h, .rl-br-h, .rl-bcl, .rl-brl"),P.at[1]+0.8,{duration:.15});'
          'BK.rise(tl,root.querySelectorAll(".rl-tool"),P.at[2],{y:12,stagger:.1,duration:.35});BK.fade(tl,root.querySelectorAll(".rl-sand"),P.at[2]+0.7,{duration:.3});')
    return body, js


# ------------------------------------------------------------------ slide 4
def one_turn(lim):
    s = []
    s.append(box('ot-a ot-1', 96, 290, 360, 130, ['1 · Build context'], fs=36, sub='history + tool results', subfs=28))
    s.append(box('ot-a ot-2', 540, 290, 400, 130, ['2 · Model is asked'], fs=36, sub='for one JSON object', subfs=28, fill='var(--sun-soft)'))
    s.append(arrow('ot-a12', [(462, 355), (532, 355)]))
    s.append(arrow('ot-a23', [(946, 355), (1016, 355)]))
    # decision diamond
    cx, cy, rw, rh = 1150, 355, 130, 92
    s.append(f'<g class="ot-a ot-dia"><polygon points="{cx + 6},{cy - rh + 6} {cx + rw + 6},{cy + 6} {cx + 6},{cy + rh + 6} {cx - rw + 6},{cy + 6}" fill="var(--ink)"/>'
             f'<polygon points="{cx},{cy - rh} {cx + rw},{cy} {cx},{cy + rh} {cx - rw},{cy}" fill="var(--cream)" stroke="var(--ink)" stroke-width="4"/>'
             f'<text class="w4-t" x="{cx}" y="{cy - 6}" font-size="30" text-anchor="middle">tool call</text>'
             f'<text class="w4-t" x="{cx}" y="{cy + 30}" font-size="30" text-anchor="middle">or final?</text></g>')
    # tool path
    s.append(arrow('ot-b1', [(cx, cy + rh + 6), (cx, 532)]))
    s.append(label('ot-bl', cx + 18, 478, 'tool', fs=30))
    s.append(box('ot-b ot-3', 960, 540, 380, 130, ['3 · Validate args'], fs=36, sub='run it in the sandbox', subfs=28))
    s.append(arrow('ot-b2', [(954, 605), (884, 605)]))
    s.append(box('ot-b ot-4', 480, 540, 400, 130, ['4 · Result appended'], fs=36, sub='to the history', subfs=28))
    s.append(arrow('ot-b3', [(474, 605), (276, 605), (276, 428)]))
    s.append(label('ot-bl2', 296, 520, 'next step', fs=28))
    # final path
    s.append(arrow('ot-c1', [(cx + rw + 6, cy), (1406, cy)]))
    s.append(label('ot-cl', 1340, cy - 18, 'final', fs=30, anchor='middle'))
    s.append(box('ot-c ot-5', 1414, 290, 410, 130, ['5 · Answer check'], fs=36, sub='ticket ids must be known', subfs=28))
    s.append(arrow('ot-c2', [(1619, 426), (1619, 532)]))
    s.append(box('ot-c ot-6', 1414, 540, 410, 130, ['Citizen sees it'], fs=36, fill='var(--teal-soft)'))
    s.append(label('ot-rej2', 540, 452, 'anything else is rejected', fs=28))
    body = svg(''.join(s), 'ot-svg')
    tiles = [(f'{lim["max_steps"]:,}', 'steps'), (f'{lim["max_total_tokens"]:,}', 'tokens'), (f'{int(lim["max_seconds"])}', 'seconds'),
             (f'{lim["max_repeated_calls"]}', 'repeated calls'), (f'{lim["max_invalid_outputs"]}', 'invalid outputs')]
    body += '<p class="bk-label w3-abs ot-limh" style="left:96px;top:746px">limits per turn (config/agent.json) · checked between model calls</p>'
    for i, (v, l_) in enumerate(tiles):
        body += (f'<section class="bk-panel w3-abs ot-lim" style="left:{96 + i * 352}px;top:800px;width:320px;height:150px;padding:16px 22px">'
                 f'<span class="w4-big" style="font-size:64px">{escape(v)}</span><p class="w4-small" style="margin-top:4px">{escape(l_)}</p></section>')
    js = ('BK.slam(tl,root.querySelectorAll(".ot-1"),0.3);BK.string(tl,root.querySelectorAll("path.ot-a12"),0.55,{duration:.2});BK.fade(tl,root.querySelectorAll(".ot-a12-h"),0.72,{duration:.1});'
          'BK.slam(tl,root.querySelectorAll(".ot-2"),0.6);BK.string(tl,root.querySelectorAll("path.ot-a23"),0.85,{duration:.2});BK.fade(tl,root.querySelectorAll(".ot-a23-h"),1.02,{duration:.1});'
          'BK.slam(tl,root.querySelectorAll(".ot-dia"),0.9);BK.fade(tl,root.querySelectorAll(".ot-rej2"),1.0,{duration:.2});'
          'var a=P.at[1];BK.string(tl,root.querySelectorAll("path.ot-b1"),a,{duration:.2});BK.fade(tl,root.querySelectorAll(".ot-b1-h, .ot-bl"),a+0.18,{duration:.12});BK.slam(tl,root.querySelectorAll(".ot-3"),a+0.2);'
          'BK.string(tl,root.querySelectorAll("path.ot-b2"),a+0.45,{duration:.15});BK.fade(tl,root.querySelectorAll(".ot-b2-h"),a+0.58,{duration:.1});BK.slam(tl,root.querySelectorAll(".ot-4"),a+0.55);'
          'BK.string(tl,root.querySelectorAll("path.ot-b3"),a+0.8,{duration:.3});BK.fade(tl,root.querySelectorAll(".ot-b3-h, .ot-bl2"),a+1.08,{duration:.12});'
          'BK.string(tl,root.querySelectorAll("path.ot-c1"),a+0.3,{duration:.2});BK.fade(tl,root.querySelectorAll(".ot-c1-h, .ot-cl"),a+0.48,{duration:.1});BK.slam(tl,root.querySelectorAll(".ot-5"),a+0.5);'
          'BK.string(tl,root.querySelectorAll("path.ot-c2"),a+0.8,{duration:.15});BK.fade(tl,root.querySelectorAll(".ot-c2-h"),a+0.93,{duration:.1});BK.slam(tl,root.querySelectorAll(".ot-6"),a+0.9);'
          'BK.fade(tl,root.querySelectorAll(".ot-limh"),P.at[2],{duration:.2});BK.slam(tl,root.querySelectorAll(".ot-lim"),P.at[2]+0.1,{stagger:.1});')
    return body, js


# ------------------------------------------------------------------ slide 8
def feedback(d, points):
    c = d['corpus']
    body = (f'<section class="bk-panel w3-abs fb-said" style="left:96px;top:262px;width:820px;height:300px;padding:26px 30px">'
            f'<span class="bk-tab bk-tab--sun">as relayed · wording not verified</span>'
            + ''.join(f'<p class="w4-body" style="margin-top:{14 if i == 0 else 8}px;font-size:36px">• {h(p)}</p>' for i, p in enumerate(points))
            + '</section>'
            f'<section class="bk-panel w3-abs fb-did" style="left:956px;top:262px;width:868px;height:300px;padding:26px 30px">'
            f'<span class="bk-tab bk-tab--teal">what we did</span>'
            f'<p class="w4-body" style="margin-top:14px;font-size:36px">{c["synthetic"]} synthetic guides + {c["external"]} real official documents = <b>{c["documents"]} documents</b></p>'
            f'<p class="w4-small" style="margin-top:4px;font-size:32px">{c["mevzuat"]} national legislation database · {c["iski"]} İSKİ · {c["ibb"]} İBB</p>'
            f'<p style="margin-top:6px"><span class="w4-big fb-n" style="font-size:64px">{c["chunks"]:,}</span><span class="w4-body"> chunks</span>'
            + (f'<span class="w4-label" style="margin-left:16px">was {h(re.search(r"from ([0-9,]+) to", d["index_change"]).group(1))} before the post-tag text fixes</span>'
               if d.get('index_change') else '') + '</p></section>')
    s = []
    xs = [96, 520, 944]
    steps = [('raw text', 'fetched, hashed'), ('clean + split', 'one section per article'),
             (f'{c["legal_window"]}-word chunks', f'guides keep {c["guide_window"]} words')]
    for i, (t, sub) in enumerate(steps):
        s.append(box(f'fb-p fb-p{i}', xs[i], 606, 360, 126, [t], fs=36, sub=sub, subfs=28))
        s.append(arrow(f'fb-pa fb-pa{i}', [(xs[i] + 366, 669), (xs[i] + 416, 669)]))
    # SQLite cylinder
    x, y, w, hh = 1368, 600, 456, 150
    s.append(f'<g class="fb-p fb-db"><path d="M{x} {y + 22} L{x} {y + hh - 22} A{w / 2} 22 0 0 0 {x + w} {y + hh - 22} L{x + w} {y + 22}" fill="var(--sun-soft)" stroke="var(--ink)" stroke-width="4"/>'
             f'<ellipse cx="{x + w / 2}" cy="{y + 22}" rx="{w / 2}" ry="22" fill="var(--sun)" stroke="var(--ink)" stroke-width="4"/>'
             f'<text class="w4-t" x="{x + w / 2}" y="{y + 92}" font-size="40" text-anchor="middle">SQLite · one file</text>'
             f'<text class="w4-t w4-sub" x="{x + w / 2}" y="{y + 130}" font-size="28" text-anchor="middle">{c["embeddings"]:,} embeddings</text></g>')
    # five tables
    tw = (1728 - 4 * 20) / 5
    for i, (name, what) in enumerate(d['tables']):
        tx = 96 + i * (tw + 20)
        s.append(f'<g class="fb-tb"><path d="M{x + w / 2} {y + hh + 4} L{x + w / 2} {y + hh + 26} L{tx + tw / 2:.0f} {y + hh + 26} L{tx + tw / 2:.0f} 806" fill="none" stroke="var(--ink)" stroke-width="3" stroke-dasharray="8 8"/>'
                 + box('', round(tx), 810, round(tw), 110, [name], fs=30, mono=True, sub=what if what != name else None, subfs=28, fill='var(--cream)', rx=12) + '</g>')
    body += svg(''.join(s), 'fb-svg')
    body += ('<p class="w3-cap w3-abs fb-meta" style="left:96px;top:926px;width:1728px;font-size:28px;line-height:1.2">+ a small meta table (settings, hashes) · '
             'search log = the agent’s searches; retrieval measurements run with logging off'
             + '</p>')
    js = ('BK.slam(tl,".fb-said",0.3);BK.slam(tl,".fb-did",0.5);'
          'BK.slam(tl,root.querySelectorAll(".fb-p"),P.at[1],{stagger:.12});BK.string(tl,root.querySelectorAll("path.fb-pa"),P.at[1]+0.25,{stagger:.12,duration:.2});'
          'BK.fade(tl,root.querySelectorAll(".fb-pa-h"),P.at[1]+0.55,{duration:.12});'
          'BK.rise(tl,root.querySelectorAll(".fb-tb"),P.at[2],{y:12,stagger:.1,duration:.35});BK.fade(tl,".fb-meta",P.at[2]+0.5);')
    return body, js
