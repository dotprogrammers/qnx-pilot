#!/usr/bin/env python3
"""Build the codelab: Markdown sources -> one self-contained docs/index.html.

No third-party packages. The converter understands the subset of Markdown
used in this folder: front matter, ATX headings, paragraphs, fenced code
blocks, bullet and numbered lists (nested by indentation), pipe tables,
block quotes, horizontal rules, inline code/links/bold/italic, and three
directives:

    ::: checkpoint Title
    ::: note Title
    ::: details Summary text
    ...blocks...
    :::

Run from the codelab directory:  python3 build.py
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "docs" / "index.html"

FENCE_RE = re.compile(r"^```(\w*)\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
DIRECTIVE_RE = re.compile(r"^:::\s*(\w+)(?:\s+(.*?))?\s*$")
END_RE = re.compile(r"^:::\s*$")
HR_RE = re.compile(r"^(\s*)(-{3,}|\*{3,})\s*$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
ORDERED_RE = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


# ----------------------------------------------------------------- front matter

def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            for line in text[4:end].splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip().strip('"')
            return meta, text[end + 4:].lstrip("\n")
    return meta, text


# ----------------------------------------------------------------- inline

def inline(text: str) -> str:
    """Inline Markdown to HTML. Code spans are protected first."""
    stash: list[str] = []

    def keep_code(m: re.Match) -> str:
        stash.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00{len(stash) - 1}\x00"

    text = re.sub(r"`([^`]+)`", keep_code, text)
    text = html.escape(text, quote=False)
    text = re.sub(r'\[([^\]]+)\]\((https?://[^)"\s]+|#[\w-]+)\)',
                  r'<a href="\2" rel="noopener">\1</a>', text)
    text = re.sub(r'&lt;(https?://[^"&\s]+)&gt;', r'<a href="\1" rel="noopener">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", text)
    for i, snippet in enumerate(stash):
        text = text.replace(f"\x00{i}\x00", snippet)
    return text


# ----------------------------------------------------------------- blocks

def slug(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    return re.sub(r"\s+", "-", text) or "section"


def code_block(lang: str, lines: list[str]) -> str:
    if lang in ("expected", "observed"):
        label = "Recorded output" if lang == "observed" else "Expected output"
        cls = "code code-expected"
    else:
        label = html.escape(lang or "text")
        cls = "code"
    body = html.escape("\n".join(lines))
    return (f'<div class="{cls}"><div class="code-bar"><span class="lang">{label}</span>'
            f'<button type="button" class="copy" aria-label="Copy code" hidden>Copy</button></div>'
            f'<pre><code>{body}</code></pre></div>')


def table_block(lines: list[str]) -> str:
    rows = [[c.strip() for c in row.strip().strip("|").split("|")] for row in lines]
    header, body = rows[0], rows[2:]
    out = ['<div class="table-wrap"><table><thead><tr>']
    out += [f"<th>{inline(c)}</th>" for c in header]
    out.append("</tr></thead><tbody>")
    for row in body:
        out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def list_block(lines: list[str], ordered: bool) -> str:
    """Render a list, honouring one or more nesting levels by indentation."""
    items: list[tuple[int, str, list[str]]] = []
    for line in lines:
        m = BULLET_RE.match(line) or ORDERED_RE.match(line)
        indent = len(m.group(1))
        content = m.group(2)
        items.append((indent, content, []))
    # Subsequent indented continuation lines are folded into the last item's
    # own list when they are list items, or appended as text otherwise.

    def build(idx: int, indent: int) -> tuple[str, int]:
        tag = "ol" if ordered else "ul"
        out = [f"<{tag}>"]
        while idx < len(items):
            it_indent, content, _ = items[idx]
            if it_indent < indent:
                break
            if it_indent > indent:
                sub, idx = build(idx, it_indent)
                out.append(sub)
                continue
            inner = inline(content)
            idx += 1
            if idx < len(items) and items[idx][0] > indent:
                sub, idx = build(idx, items[idx][0])
                inner += sub
            out.append(f"<li>{inner}</li>")
        out.append(f"</{tag}>")
        return "".join(out), idx

    return build(0, items[0][0])[0]


def render(md: str, heading_offset: int = 1) -> str:
    """Markdown -> HTML for one document. Headings are shifted so that a
    step's '# Title' becomes an <h2> inside the page."""
    lines = md.splitlines()
    out: list[str] = []
    para: list[str] = []
    i = 0
    quote: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para = []

    def flush_quote() -> None:
        nonlocal quote
        if quote:
            out.append(f"<blockquote>{inline(' '.join(quote))}</blockquote>")
            quote = []

    while i < len(lines):
        line = lines[i]

        # directive container
        m = DIRECTIVE_RE.match(line)
        if m and not END_RE.match(line):
            flush_para(); flush_quote()
            kind, title = m.group(1), (m.group(2) or "").strip()
            depth, j = 1, i + 1
            inner: list[str] = []
            while j < len(lines) and depth:
                if DIRECTIVE_RE.match(lines[j]) and not END_RE.match(lines[j]):
                    depth += 1
                elif END_RE.match(lines[j]):
                    depth -= 1
                    if depth == 0:
                        break
                inner.append(lines[j])
                j += 1
            body = render("\n".join(inner), heading_offset)
            if kind == "details":
                out.append(f'<details class="answer"><summary>{inline(title or "Show answer")}</summary>{body}</details>')
            else:
                cls = "callout callout-" + html.escape(kind)
                summary = f'<p class="callout-title">{inline(title or kind.capitalize())}</p>' if title else ""
                out.append(f'<aside class="{cls}">{summary}{body}</aside>')
            i = j + 1
            continue

        # fenced code
        m = FENCE_RE.match(line)
        if m:
            flush_para(); flush_quote()
            lang, block = m.group(1), []
            i += 1
            while i < len(lines) and not FENCE_RE.match(lines[i]):
                block.append(lines[i])
                i += 1
            i += 1
            out.append(code_block(lang, block))
            continue

        # heading
        m = HEADING_RE.match(line)
        if m:
            flush_para(); flush_quote()
            level = min(6, len(m.group(1)) + heading_offset)
            text = inline(m.group(2))
            hid = slug(m.group(2))
            out.append(f'<h{level} id="{hid}">{text}</h{level}>')
            i += 1
            continue

        # table
        if line.strip().startswith("|") and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1]):
            flush_para(); flush_quote()
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            out.append(table_block(block))
            continue

        # lists
        if BULLET_RE.match(line) or ORDERED_RE.match(line):
            flush_para(); flush_quote()
            ordered = bool(ORDERED_RE.match(line))
            block = []
            while i < len(lines) and (BULLET_RE.match(lines[i]) or ORDERED_RE.match(lines[i])):
                block.append(lines[i])
                i += 1
            out.append(list_block(block, ordered))
            continue

        # block quote
        if line.startswith(">"):
            flush_para()
            quote.append(line[1:].strip())
            i += 1
            continue
        flush_quote()

        # horizontal rule
        if HR_RE.match(line):
            flush_para()
            out.append("<hr>")
            i += 1
            continue

        # blank line
        if not line.strip():
            flush_para()
            i += 1
            continue

        para.append(line.strip())
        i += 1

    flush_para(); flush_quote()
    return "\n".join(out)


# ----------------------------------------------------------------- page

# Sanitized snapshots keep codelab/ independently rebuildable.
E06_EXCERPT = (
    "$ python3.11 -m qnx_pilot --backend ssh run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60\n"
    "Guest: QNX 8.0.0  |  channel: serial  |  exit: 0"
)
E02_SAMPLES = 100
E02_PERIOD_US = 1_000
E02_BINS = ((1, 0), (5, 0), (10, 0), (25, 0), (50, 0), (100, 0), (250, 0), (500, 1), (None, 99))


def verify_challenge(experiments: Path) -> None:
    live = experiments / "e06-live-cli"
    transcript = (live / "transcript.txt").read_bytes()
    evidence = json.loads((live / "evidence.json").read_text(encoding="utf-8"))
    cast = (live / "live.cast").read_bytes()
    _, *events = map(json.loads, cast.splitlines())
    if (hashlib.sha256(transcript).hexdigest() != evidence["transcript_sha256"]
            or hashlib.sha256(cast).hexdigest() != evidence["terminal_sha256"]
            or "".join(event[2] for event in events).replace("\r\n", "\n").encode() != transcript):
        raise ValueError("E06 terminal recording and transcript do not agree")
    _, command, result, *_ = transcript.decode().splitlines()
    if (command + "\n" + result != E06_EXCERPT
            or (evidence["guest_release"], evidence["guest_channel"], evidence["exit_code"])
            != ("QNX 8.0.0", "serial", 0)):
        raise ValueError("E06 challenge excerpt differs from the recording")

    latency = json.loads((experiments / "e02-pilot-serial" / "latency.json").read_text(encoding="utf-8"))
    bins = tuple((item["upper_us"], item["count"]) for item in latency["histogram"])
    if (bins != E02_BINS or sum(count for _, count in bins) != E02_SAMPLES
            or (latency["samples"], latency["period_us"], latency["guest_channel"])
            != (E02_SAMPLES, E02_PERIOD_US, "serial")):
        raise ValueError("E02 challenge histogram differs from the latency record")


def starter_challenge() -> str:
    experiments = HERE.parent / "experiments"
    if experiments.is_dir():
        verify_challenge(experiments)
    grouped = (sum(count for _, count in E02_BINS[:-2]), E02_BINS[-2][1], E02_BINS[-1][1])
    excerpt = html.escape(E06_EXCERPT)
    return f"""
<section class="challenge" id="challenge" aria-labelledby="challenge-title">
<h2 id="challenge-title">Can you trust the 1 ms deadline?</h2>
<p>Read two records and make a call in about a minute. No SDP or sign-in needed.</p>
<h3>E06 · Live CLI capture, shown here as a transcript</h3>
<pre class="evidence"><code>{excerpt}</code></pre>
<h3>E02 · Separate QEMU measurement</h3>
<p>{E02_SAMPLES} wake-up intervals with a requested period of <strong>{E02_PERIOD_US / 1_000:g} ms</strong>. The probe used QNX <code>ClockCycles()</code> to calculate absolute interval error. The smaller recorded bins are grouped below.</p>
<table class="quick-bins">
<caption>Absolute interval error</caption>
<thead><tr><th scope="col">Error range</th><th scope="col">Intervals</th></tr></thead>
<tbody><tr><th scope="row">Below 250 µs</th><td>{grouped[0]}</td></tr>
<tr><th scope="row">250 to below 500 µs</th><td>{grouped[1]}</td></tr>
<tr><th scope="row">500 µs or more</th><td>{grouped[2]}</td></tr></tbody>
</table>
<h3 id="decision-title">What needs testing on a physical board?</h3>
<div role="group" aria-labelledby="decision-title">
<details class="answer" name="board-choice"><summary>Skip board tests because the guest exited 0</summary>
<p>Try again. Exit 0 confirms the deployed program ran successfully in the QNX guest. Check what the separate histogram says about timing before deciding what to test on hardware.</p>
</details>
<details class="answer" name="board-choice"><summary>Repeat only the QEMU run under more host load</summary>
<p>Try again. More emulator runs can expose variability. A physical board has its own timer, interrupts and workload, so collect measurements there under representative load.</p>
</details>
<details class="answer" name="board-choice"><summary>Measure wake-up timing and deadline misses on the board</summary>
<p>Correct. Reuse the <code>ClockCycles()</code> probe on the intended QNX target under representative load. Also measure lateness against each scheduled deadline and count misses against your application’s budget. E02 had {grouped[2]} intervals with at least 500 µs of absolute error, which can include both shorter and longer intervals.</p>
</details>
<button id="retry-challenge" class="small-control" type="button" hidden>Retry challenge</button>
</div>
<p><strong>Try it yourself.</strong> <a href="#read-the-measurement-code">Step 6 explains the timing calculation</a> and <a href="#run-the-verified-serial-path">step 7 runs the deployed probe</a>. For a license-free rehearsal, <a href="#rehearse-the-tool-order-without-the-sdp">try step 7 with simulator fixtures</a>.</p>
<p class="evidence-source">E06 ran on a real QNX guest under QEMU TCG. This page displays archived text and does not run a guest. E02 is a different live guest run. The simulator uses fixtures.</p>
</section>
"""


CSS = """
:root{--bg:#fff;--fg:#1c2330;--muted:#5b6575;--accent:#0b5fff;--accent-soft:#e8f0ff;--border:#e3e7ee;
--code-bg:#f3f5f9;--note-bg:#f1f8f4;--note-bar:#1f9d6a;--warn-bg:#fff7e6;--warn-bar:#e69b00;
--radius:12px;--shadow:0 1px 2px rgba(0,0,0,.06),0 8px 24px rgba(0,0,0,.05)}
@media (prefers-color-scheme:dark){:root{--bg:#0f1319;--fg:#e6e9ef;--muted:#9aa4b5;--accent:#6ea0ff;
--accent-soft:#152238;--border:#262d3a;--code-bg:#161b24;--note-bg:#11201a;--warn-bg:#2a2110;--shadow:none}}
*{box-sizing:border-box}html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
[hidden]{display:none!important}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
p,li,td,th{overflow-wrap:anywhere}
code{font:0.9em/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;background:var(--code-bg);
padding:.1em .35em;border-radius:4px;border:1px solid var(--border)}
[id]{scroll-margin-top:4.5rem}
header.top{position:sticky;top:0;z-index:40;background:var(--bg);border-bottom:1px solid var(--border)}
header.top .inner{max-width:1200px;margin:0 auto;display:flex;align-items:center;gap:12px;padding:.6rem 1rem}
header.top .brand{font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;min-width:0}
header.top .brand span{color:var(--muted);font-weight:400}
#progress{position:absolute;left:0;bottom:-1px;height:2px;background:var(--accent);width:0}
.menu-btn,.small-control{display:inline-flex;align-items:center;gap:.4rem;border:1px solid var(--border);background:var(--bg);
color:var(--fg);border-radius:999px;padding:.35rem .8rem;font:inherit;font-size:.9rem;cursor:pointer}
.small-control{min-height:2.5rem;white-space:nowrap}
.small-control[aria-pressed=true]{border-color:var(--accent);background:var(--accent-soft)}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.layout{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:260px minmax(0,1fr);gap:2rem;padding:0 1rem 4rem}
nav.toc{position:sticky;top:3.6rem;align-self:start;max-height:calc(100vh - 4.2rem);overflow:auto;padding:1.2rem 0;font-size:.95rem}
nav.toc .toc-title{font-weight:650;margin:0 0 .5rem;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;font-size:.75rem}
nav.toc a{display:block;padding:.35rem .6rem;border-radius:8px;color:var(--fg)}
nav.toc a:hover{background:var(--accent-soft);text-decoration:none}
nav.toc a.active{background:var(--accent-soft);color:var(--accent);font-weight:600}
nav.toc a .n{display:inline-block;min-width:1.6em;color:var(--muted)}
nav.toc a.active .n{color:var(--accent)}
main{min-width:0;padding-top:1rem}
.hero{padding:1.5rem 0 .5rem;border-bottom:1px solid var(--border);margin-bottom:1.5rem}
.hero h1{font-size:clamp(1.7rem,4.5vw,2.4rem);line-height:1.2;margin:.3rem 0 .6rem;letter-spacing:-.01em}
.hero .kicker{color:var(--accent);font-weight:650;text-transform:uppercase;letter-spacing:.08em;font-size:.8rem}
.hero .sub{font-size:1.1rem;color:var(--muted);margin:0 0 1rem}
.hero .meta{display:flex;flex-wrap:wrap;gap:.5rem;margin:0 0 .5rem}
.pill{display:inline-flex;align-items:center;gap:.35rem;border:1px solid var(--border);border-radius:999px;
padding:.25rem .75rem;font-size:.85rem;color:var(--muted);background:var(--bg)}
.pill.sdp{border-color:var(--warn-bar);background:var(--warn-bg);color:var(--fg)}
h2,h3,h4{line-height:1.25;letter-spacing:-.005em;margin-top:2rem}
h2{font-size:1.6rem;margin-top:2.4rem}h3{font-size:1.25rem;margin-top:1.8rem}h4{font-size:1.05rem}
section.step{padding-bottom:1rem;border-bottom:1px solid var(--border);margin-bottom:2rem}
.step-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:.5rem .8rem;margin-bottom:.5rem}
.step-head .num{color:var(--accent);font-weight:700;font-size:.85rem;letter-spacing:.08em;text-transform:uppercase}
.step-head h2{margin:0}
.step-nav{display:flex;justify-content:space-between;gap:1rem;margin:2rem 0 .5rem;font-size:.95rem}
.step-nav a{font-weight:600}
.step-nav .next{text-align:right}
.step-nav .small{display:block;font-weight:400;color:var(--muted);font-size:.8rem}
div.code{margin:1.1rem 0;border:1px solid var(--border);border-radius:var(--radius);overflow:hidden;background:var(--code-bg)}
div.code .code-bar{display:flex;justify-content:space-between;align-items:center;padding:.3rem .6rem .3rem .9rem;
border-bottom:1px solid var(--border);font-size:.75rem;color:var(--muted)}
div.code .copy{border:1px solid var(--border);background:var(--bg);color:var(--fg);border-radius:6px;
padding:.2rem .6rem;font:inherit;font-size:.75rem;cursor:pointer}
div.code .copy:hover{background:var(--accent-soft);color:var(--accent)}
div.code pre{margin:0;padding:.9rem 1rem;overflow:auto;-webkit-overflow-scrolling:touch;font-size:.85rem;line-height:1.55;tab-size:4}
div.code pre code{background:none;border:0;padding:0;font:inherit}
div.code-expected{background:var(--note-bg);border-color:var(--note-bar)}
div.code-expected .lang{color:var(--fg);font-weight:650;text-transform:uppercase;letter-spacing:.06em}
aside.callout{margin:1.3rem 0;padding:.9rem 1rem .9rem 1.1rem;border-radius:var(--radius);background:var(--accent-soft);
border-left:4px solid var(--accent)}
aside.callout-note{background:var(--note-bg);border-left-color:var(--note-bar)}
aside.callout-checkpoint{background:var(--warn-bg);border-left-color:var(--warn-bar)}
aside.callout p{margin:.4rem 0}
aside.callout .callout-title{margin:0 0 .2rem;font-weight:700;font-size:.9rem;text-transform:uppercase;letter-spacing:.06em}
details.answer{margin:.8rem 0 1.4rem;border:1px solid var(--border);border-radius:var(--radius);background:var(--bg);box-shadow:var(--shadow)}
details.answer summary{cursor:pointer;padding:.75rem 1rem;font-weight:600;color:var(--accent);list-style:none}
details.answer summary::-webkit-details-marker{display:none}
details.answer summary::before{content:"▸ ";color:var(--accent)}
details.answer[open] summary::before{content:"▾ "}
details.answer > *:not(summary){margin-left:1rem;margin-right:1rem}
.challenge{padding:clamp(.85rem,3vw,1.6rem);border:2px solid var(--accent);border-radius:var(--radius);margin:1rem 0 2rem}
.challenge h2{margin:0}
.challenge h3{margin-top:1.2rem}
.challenge .evidence{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--code-bg);
border:1px solid var(--border);border-radius:var(--radius);padding:.7rem}
.challenge .evidence code{border:0;padding:0}
.quick-bins caption{text-align:left;font-weight:650}
.quick-bins th[scope="row"]{background:none;font-weight:400}
.challenge .evidence-source{font-size:.88rem;color:var(--muted)}
blockquote{margin:1rem 0;padding:.5rem 1rem;border-left:3px solid var(--border);color:var(--muted)}
.table-wrap{overflow:auto;-webkit-overflow-scrolling:touch;margin:1rem 0;border:1px solid var(--border);border-radius:var(--radius)}
table{border-collapse:collapse;width:100%;font-size:.92rem;background:var(--bg)}
th,td{padding:.6rem .8rem;border-bottom:1px solid var(--border);text-align:left;vertical-align:top}
th{background:var(--code-bg);font-weight:650}
tr:last-child td{border-bottom:0}
ul,ol{padding-left:1.5rem}li{margin:.25rem 0}li>ul,li>ol{margin:.25rem 0 .5rem}
hr{border:0;border-top:1px solid var(--border);margin:2rem 0}
footer{color:var(--muted);font-size:.9rem;padding:1rem 0 0;border-top:1px solid var(--border);margin-top:2rem}
@media (max-width:999px){.layout{grid-template-columns:1fr;gap:0}
nav.toc{display:none;position:fixed;inset:3.4rem 0 0;z-index:30;background:var(--bg);padding:1rem;max-height:none}
body.nav-open nav.toc{display:block}
body.nav-open{overflow:hidden}}
@media (max-width:420px){header.top .inner{gap:.5rem;padding:.5rem}.menu-btn,.small-control{padding-inline:.6rem}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media (min-width:1000px){.menu-btn{display:none}}
@media print{header.top,nav.toc,.menu-btn,.step-nav{display:none}.layout{display:block}details.answer{display:block}details.answer>*{display:block!important}}
"""

JS = """
(function(){
  var nav=document.querySelector('nav.toc'),btn=document.getElementById('menu'),body=document.body;
  btn.hidden=false;
  function showNav(open){
    body.classList.toggle('nav-open',open);
    btn.setAttribute('aria-expanded',String(open));
    btn.textContent=open?'Close contents':'☰ Contents';
  }
  btn.addEventListener('click',function(){
    var open=!body.classList.contains('nav-open');
    showNav(open);
    if(open)nav.querySelector('a').focus();
  });
  nav.addEventListener('click',function(e){
    var link=e.target.closest('a');
    if(!link || !body.classList.contains('nav-open'))return;
    showNav(false);
    var target=document.getElementById(link.hash.slice(1));
    target.setAttribute('tabindex','-1');
    target.focus({preventScroll:true});
  });
  document.addEventListener('keydown',function(e){
    if(e.key==='Escape' && body.classList.contains('nav-open')){
      showNav(false);
      btn.focus();
    }
  });
  window.matchMedia('(min-width:1000px)').addEventListener('change',function(e){
    if(e.matches)showNav(false);
  });
  var bar=document.getElementById('progress');
  var links=[].slice.call(nav.querySelectorAll('a[href^="#"]'));
  var targets=links.map(function(a){return document.querySelector(a.getAttribute('href'));}).filter(Boolean);
  function onScroll(){
    var h=document.documentElement,max=h.scrollHeight-h.clientHeight;
    bar.style.width=(max>0?h.scrollTop/max*100:0)+'%';
    var current=targets[0];
    targets.forEach(function(t){if(t.getBoundingClientRect().top<=120)current=t;});
    links.forEach(function(a){a.classList.toggle('active',a.getAttribute('href')==='#'+current.id);});
  }
  document.addEventListener('scroll',onScroll,{passive:true});onScroll();
  document.querySelectorAll('.copy').forEach(function(button){button.hidden=false;});
  document.addEventListener('click',function(e){
    var b=e.target.closest('.copy');if(!b)return;
    var pre=b.closest('.code').querySelector('pre'),text=pre.innerText;
    function done(ok){b.textContent=ok?'Copied!':'Select and copy';setTimeout(function(){b.textContent='Copy';},1500);}
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(function(){done(true);},function(){done(false);});}
    else{var r=document.createRange();r.selectNodeContents(pre);var s=getSelection();s.removeAllRanges();s.addRange(r);done(document.execCommand('copy'));}
  });
  var retry=document.getElementById('retry-challenge');
  var choices=document.querySelectorAll('#challenge details');
  retry.hidden=false;
  retry.addEventListener('click',function(){
    choices.forEach(function(choice){choice.open=false;});
    choices[0].querySelector('summary').focus();
  });
})();
"""


MUSIC_JS = """
(function(){
  const Audio = window.AudioContext || window.webkitAudioContext;
  if (!Audio) return;
  const button = document.getElementById('music');
  const status = document.getElementById('music-status');
  // Original 8.32-second motif. MIDI note numbers at half-second intervals.
  const melody = [76, 81, 84, null, 79, 83, 81, null, 74, 77, 81, 84, 83, 79, 76, null];
  const bass = [45, 48, 50, 43];
  const beat = 0.52;
  let playing;

  function show(on){
    button.setAttribute('aria-pressed', String(on));
    button.textContent = on ? 'Music on' : 'Music off';
  }

  function stop(){
    const player = playing;
    if (!player) return;
    playing = null;
    window.clearInterval(player.timer);
    player.volume.gain.value = 0;
    player.audio.close().catch(function(){});
    show(false);
  }

  function tone(player, note, start, length, level){
    const osc = player.audio.createOscillator();
    const envelope = player.audio.createGain();
    osc.type = 'sine';
    osc.frequency.value = 440 * Math.pow(2, (note - 69) / 12);
    envelope.gain.setValueAtTime(0, start);
    envelope.gain.linearRampToValueAtTime(level, start + 0.045);
    envelope.gain.exponentialRampToValueAtTime(0.0001, start + length - 0.02);
    envelope.gain.linearRampToValueAtTime(0, start + length);
    osc.connect(envelope).connect(player.volume);
    osc.start(start);
    osc.stop(start + length);
  }

  function schedule(player){
    const now = player.audio.currentTime;
    if (player.next < now) player.next = now + 0.02;
    while (player.next < now + 0.22) {
      const note = melody[player.step];
      if (note !== null) tone(player, note, player.next, 0.48, 0.16);
      if (player.step % 4 === 0) tone(player, bass[player.step / 4], player.next, 1.65, 0.23);
      player.step = (player.step + 1) % melody.length;
      player.next += beat;
    }
  }

  async function toggle(){
    if (playing) {
      stop();
      return;
    }
    status.textContent = '';
    let player;
    try {
      const audio = new Audio();
      const volume = audio.createGain();
      volume.gain.value = 0.12;
      volume.connect(audio.destination);
      player = {audio, volume, step: 0, next: 0};
      playing = player;
      show(true);
      await audio.resume();
      if (playing !== player) return;
      player.next = audio.currentTime + 0.03;
      schedule(player);
      player.timer = window.setInterval(function(){schedule(player);}, 80);
    } catch (error) {
      if (player && playing !== player) return;
      stop();
      status.textContent = 'Music could not start in this browser.';
    }
  }

  button.hidden = false;
  button.addEventListener('click', toggle);
  window.addEventListener('pagehide', stop);
})();
"""


def build() -> int:
    steps = sorted(p for p in HERE.glob("[0-9][0-9]-*.md"))
    index_meta, index_body = split_front_matter((HERE / "index.md").read_text(encoding="utf-8"))

    # Table of contents from the step files
    toc_items = []
    docs = []
    for path in steps:
        meta, body = split_front_matter(path.read_text(encoding="utf-8"))
        number = meta.get("step", path.stem.split("-")[0].lstrip("0") or "0")
        title = meta.get("title", path.stem)
        docs.append((path, meta, body, number, title))
        requires = meta.get("requires_toolchain", "false").lower() == "true"
        toc_items.append(
            f'<a href="#step-{html.escape(number)}"><span class="n">{html.escape(number)}</span>'
            f'{html.escape(title)}{" · SDP" if requires else ""}</a>')

    toc = '<nav class="toc" id="toc" aria-label="Contents"><p class="toc-title">Contents</p>' + "".join(toc_items) + "</nav>"
    toc_md = "\n".join(
        f"- [{n}. {t}](#step-{n}){' — **Requires SDP 8.0**' if m.get('requires_toolchain', 'false').lower() == 'true' else ''}"
        for (_, m, _, n, t) in docs)
    index_body = index_body.replace("<!-- TOC -->", toc_md)

    total_minutes = sum(int(m.get("minutes", 0)) for (_, m, _, _, _) in docs) + int(index_meta.get("minutes", 0) or 0)

    sections = []
    prose_words = len(re.findall(r"\w+", re.sub(r"```.*?```", "", index_body, flags=re.S)))
    sections.append(f'<section id="intro">{render(index_body, heading_offset=1)}</section>')
    for idx, (path, meta, body, number, title) in enumerate(docs):
        requires = meta.get("requires_toolchain", "false").lower() == "true"
        minutes = meta.get("minutes", "")
        badge = '<span class="pill sdp">Requires SDP 8.0</span>' if requires else ""
        if number == "7":
            badge = '<span class="pill sdp">Live path requires SDP 8.0</span>'
        time_pill = f'<span class="pill">~{html.escape(minutes)} min</span>' if minutes else ""
        prev_link = next_link = '<span></span>'
        if idx > 0:
            pn, pt = docs[idx - 1][3], docs[idx - 1][4]
            prev_link = f'<a class="prev" href="#step-{pn}">← {pn}. {html.escape(pt)}</a>'
        if idx + 1 < len(docs):
            nn, nt = docs[idx + 1][3], docs[idx + 1][4]
            next_link = f'<a class="next" href="#step-{nn}">{nn}. {html.escape(nt)} →</a>'
        prose_words += len(re.findall(r"\w+", re.sub(r"```.*?```", "", body, flags=re.S)))
        rendered = render(body, heading_offset=1)
        # The step's own "# N. Title" heading is replaced by a styled header.
        rendered = re.sub(r'^\s*<h2 id="[^"]+">.*?</h2>\s*', "", rendered, count=1)
        section_title = html.escape(re.sub(r"^[\d.]+\s*", "", title))
        sections.append(
            f'<section class="step" id="step-{html.escape(number)}" data-step="{html.escape(number)}">'
            f'<div class="step-head"><span class="num">Step {html.escape(number)}</span>'
            f'<h2>{section_title}</h2>{time_pill}{badge}</div>'
            f'{rendered}'
            f'<div class="step-nav">{prev_link}{next_link}</div>'
            f"</section>")

    title = index_meta.get("title", "Codelab")
    subtitle = index_meta.get("subtitle", "")
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{html.escape(subtitle)}">
<meta name="color-scheme" content="light dark">
<title>{html.escape(title)}</title>
<style>{CSS}</style>
</head>
<body>
<header class="top"><div class="inner">
<button class="menu-btn" id="menu" type="button" aria-controls="toc" aria-expanded="false" hidden>☰ Contents</button>
<div class="brand">{html.escape(title)}</div>
<button class="small-control" id="music" type="button" aria-label="Music" aria-pressed="false" hidden>Music off</button>
<span id="music-status" class="sr-only" role="status"></span>
</div><div id="progress"></div></header>
<div class="layout">
{toc}
<main>
<div class="hero">
<div class="kicker">QNX 8.0 codelab</div>
<h1>{html.escape(title)}</h1>
<p class="sub">{html.escape(subtitle)}</p>
<div class="meta"><span class="pill">~{total_minutes} min</span><span class="pill">{len(docs)} steps</span><span class="pill">QNX SDP 8.0 · QEMU · x86_64</span><span class="pill sdp">Steps 2–7 need the SDP</span></div>
</div>
{starter_challenge()}
{"".join(sections)}
<footer>Written for the QNX Global Hackathon, December 2026. QNX is a trademark of BlackBerry Limited. Code samples in this codelab are released under the MIT license.</footer>
</main>
</div>
<script>{JS}</script>
<script>{MUSIC_JS}</script>
</body>
</html>
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    size = OUT.stat().st_size
    print(f"wrote {OUT.relative_to(HERE)}  ({size/1024:.1f} KB, {len(docs)} steps, ~{prose_words} words of prose)")
    return 0


if __name__ == "__main__":
    sys.exit(build())
