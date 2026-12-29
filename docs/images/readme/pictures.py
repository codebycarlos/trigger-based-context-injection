#!/usr/bin/env python3
"""Draws the README pictures, light and dark, as PNG files beside this script.

    python3 docs/images/readme/pictures.py --chrome /path/to/chrome-headless-shell [name ...]

Needs Python 3.9 and any headless Chromium. Nothing is fetched from the network.
Blue backdrops are for the command alone, amber ones for the Claude Code plugin.
"""

import argparse
import html
import pathlib
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
e = html.escape

CSS = """
:root{--fg:#1f2328;--mut:#59636e;--card:#fff;--line:#d1d9e0;--soft:#f6f8fa;--acc:#0969da;
--pick:#ddf4ff;--pickl:#54aeff;--add:#dafbe1;--addt:#1a7f37;--del:#ffebe9;--delt:#cf222e;
--warn:#9a6700;--shadow:0 10px 30px rgba(31,45,80,.16),0 2px 6px rgba(31,45,80,.08)}
.dark{--fg:#e6edf3;--mut:#9198a1;--card:#151b23;--line:#3d444d;--soft:#0d1117;--acc:#58a6ff;
--pick:#12294a;--pickl:#316dca;--add:#12311d;--addt:#56d364;--del:#3c1618;--delt:#ff7b72;
--warn:#e3b341;--shadow:0 10px 30px rgba(0,0,0,.45)}
.blue{--b1:#d3e2fb;--b2:#e8effc;--p:#b4ccf3;--lit:#7ea6e8}
.amber{--b1:#f6dfac;--b2:#fbf0d6;--p:#efcf8c;--lit:#dcaa48}
.dark.blue{--b1:#142a50;--b2:#10203c;--p:#21406f;--lit:#3c69ad}
.dark.amber{--b1:#46330f;--b2:#33260e;--p:#614716;--lit:#8f6a22}
*{box-sizing:border-box;margin:0}
html,body{background:transparent}
body{font:14px/1.45 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:var(--fg)}
.pic{position:relative;width:880px;overflow:hidden;border-radius:16px;
background:linear-gradient(140deg,var(--b1),var(--b2))}
.pill{position:absolute;height:13px;border-radius:7px;background:var(--p);opacity:.55}
.pill.lit{background:var(--lit);opacity:.75}
.stage{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;
box-shadow:var(--shadow);overflow:hidden}
.head{padding:9px 14px;background:var(--soft);border-bottom:1px solid var(--line);
font-size:12.5px;color:var(--mut)}
.pad{padding:14px}
.title{font-weight:600;font-size:14px}
.mut{color:var(--mut)} .acc{color:var(--acc)} .ok{color:var(--addt)} .bad{color:var(--delt)}
.warn{color:var(--warn)} b{font-weight:600}
.mono,pre{font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace}
pre{white-space:pre;padding:14px 16px}
.row{padding:3px 14px;white-space:pre}
.add{background:var(--add)} .del{background:var(--del)}
.ins{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 12px;
border:1px solid var(--line);border-radius:8px;margin-top:7px;color:var(--mut)}
.ins small,.got small{display:block;font-size:12px;color:var(--mut)}
.ins.on{background:var(--pick);border-color:var(--pickl);color:var(--fg)}
.ins.on em{color:var(--acc);font-weight:600}
em{font-style:normal;font-size:12px}
.step{display:inline-flex;width:20px;height:20px;border-radius:50%;background:var(--acc);
color:var(--card);font-size:12px;font-weight:600;align-items:center;justify-content:center;
margin-right:7px}
.got{padding:10px 12px;border-left:3px solid var(--acc);background:var(--soft);
border-radius:0 8px 8px 0;margin-top:9px}
.arrow{font-size:24px;color:var(--mut)}
.tag{font-size:12px;color:var(--mut);padding:0 0 0 12px}
.key{color:var(--acc)}
.bub{background:var(--pick);border-radius:12px;padding:8px 13px;display:inline-block}
"""

# (y, [(x, width, lit), ...]); repeated down the picture. A few rows are lit: the ones picked.
ROWS = [
    [(92, 76, 0), (182, 31, 0), (227, 161, 0), (610, 90, 0), (716, 60, 0)],
    [(58, 160, 0), (560, 120, 0), (700, 150, 0)],
    [(24, 90, 1), (128, 200, 1), (640, 130, 1), (786, 60, 1)],
    [(92, 110, 0), (700, 100, 0)],
    [(24, 180, 0), (520, 210, 0), (746, 90, 0)],
]


def pills(height):
    out = []
    for i, y in enumerate(range(18, height, 38)):
        for x, w, lit in ROWS[i % len(ROWS)]:
            out.append(f'<i class="pill{" lit" if lit else ""}" style="left:{x}px;top:{y}px;width:{w}px"></i>')
    return "".join(out)


def ins(name, trigger, on):
    return (
        f'<div class="ins{" on" if on else ""}"><div><b>{name}</b><small>{e(trigger)}</small></div>'
        f'<em>{"picked" if on else "left out"}</em></div>'
    )


def got(name, text):
    return f'<div class="got"><b>{name}</b><small>{e(text)}</small></div>'


def card(width, body, head=""):
    head = f'<div class="head mono">{head}</div>' if head else ""
    return f'<div class="card" style="width:{width}px">{head}{body}</div>'


def step(n, text):
    return f'<div class="title"><span class="step">{n}</span>{text}</div>'


HERO = (
    card(
        238,
        f'<div class="pad">{step(1, "You change a file")}</div>'
        '<div class="row mono mut" style="font-size:11.5px">migrations/0007_notes.sql</div>'
        '<div class="row mono add">+ ALTER TABLE notes</div>'
        '<div class="row mono add">+ DROP COLUMN draft;</div><div style="height:14px"></div>',
    )
    + card(
        286,
        f'<div class="pad">{step(2, "Code checks each trigger")}'
        + ins("destructive-sql", "added line: DROP COLUMN", 1)
        + ins("image-alt-text", "added line: <img> without alt", 0)
        + ins("migration-review", "path: migrations/**", 1)
        + ins("no-print", "added line: print(", 0)
        + ins("removed-assertion", "removed line: assert", 0)
        + "</div>",
    )
    + card(
        238,
        f'<div class="pad">{step(3, "The model reads these")}'
        + got("destructive-sql", "Write down how to restore what is dropped.")
        + got("migration-review", "Ask for a second review before merging a migration.")
        + "</div>",
    )
)

SPLIT = card(
    430,
    '<pre><span class="mut">---</span>\n'
    '<span class="key">description</span>: Dropping data needs a rollback plan\n'
    '<span class="key">paths</span>:\n  - \'**/*.sql\'\n'
    '<span class="key">added</span>:\n  - \'(?i)\\bdrop\\s+(table|column)\\b\'\n'
    '<span class="key">match</span>:\n  - \'migrations/1.sql: DROP TABLE drafts;\'\n'
    '  - \'db/x.sql: alter table t drop column c;\'\n'
    '<span class="key">skip</span>:\n  - \'db/x.sql: CREATE TABLE drafts (id int);\'\n'
    '<span class="mut">---</span>\n<b>Write down how to restore what is dropped.</b></pre>',
    ".instructions/destructive-sql.md",
) + (
    '<div style="width:270px;display:grid;gap:14px">'
    + card(270, '<div class="pad"><b>When it applies</b><div class="mut">An added line in a .sql file that drops a table or column.</div></div>')
    + card(270, '<div class="pad"><b>Examples that test it</b><div class="mut">Lines that should trigger it, and one that should not.</div></div>')
    + card(270, '<div class="pad"><b>What the model reads</b><div class="mut">The text at the bottom.</div></div>')
    + "</div>"
)


def edit(title, kind, sign, line, name, text):
    return (
        '<div style="width:384px;display:grid;gap:12px">'
        + card(
            384,
            f'<div style="height:9px"></div><div class="row mono {kind}">{sign} {e(line)}</div><div style="height:9px"></div>',
            f'tests/test_total.py <span style="float:right">{title}</span>',
        )
        + '<div class="arrow" style="text-align:center;line-height:1">&#8595;</div>'
        + card(384, f'<div class="pad">{ins(name, text, 1).replace('class="ins on"', 'class="ins on" style="margin:0"')}</div>')
        + "</div>"
    )


LINES = edit("first edit", "add", "+", "time.sleep(5)", "no-sleep-in-tests", "Wait for the thing, not for a length of time") + edit(
    "second edit", "del", "-", "assert total == 3", "removed-assertion", "Say why an assertion was removed"
)

WHY = (
    '<div style="display:grid;gap:18px">'
    + card(
        690,
        "<pre><b>destructive-sql: Dropping data needs a rollback plan</b>\n"
        '  <span class="acc">cleanup.sql:1</span>  (glob **/*.sql, added line matches (?i)\\bdrop\\s+(table|column)\\b)\n'
        "      DROP TABLE drafts;</pre>",
        "git diff HEAD | trigger-based-context-injection check",
    )
    + card(
        690,
        "<pre><b>Instruction no-print</b>\n\nsrc/report.py: does not apply\n"
        '  paths     <span class="ok">pass</span>\n  exclude   <span class="ok">pass</span>\n'
        '  patterns  <span class="bad">FAILED (first failure)</span>\n'
        "            none of 1 added lines match: ^\\s*print\\(\n"
        '  unless    <span class="mut">not reached</span></pre>',
        "git diff HEAD | trigger-based-context-injection explain no-print",
    )
    + "</div>"
)

LINT = card(
    700,
    '<pre>broad     <span class="warn">broad</span>: pattern \\w matches 87% of ordinary code lines\n'
    'failed    <span class="bad">failed</span>: skip example applies: a.py: model.eval()\n'
    'invalid   <span class="bad">invalid</span>: unknown key \'path\', did you mean \'paths\'?\n'
    'narrow    <span class="warn">narrow</span>: added pattern \\bexecfile\\( hits no match example\n'
    'untested  <span class="warn">untested</span>: no skip example</pre>',
    "trigger-based-context-injection lint",
)

EDITING = card(
    290,
    '<div style="height:9px"></div><div class="row mono">  import subprocess</div>'
    '<div class="row mono add">+ subprocess.run(cmd, shell=True)</div><div style="height:9px"></div>',
    "src/run.py",
) + card(
    500,
    '<pre style="font-size:12px">Written instructions that apply to the changes in src/run.py:\n'
    '- <b>no-shell-true</b>: Pass subprocess arguments as a list (line 2)\n\n'
    "## no-shell-true\nPass arguments as a list so that no shell parses them.</pre>",
    "Added to what Claude reads",
)

REVIEW = (
    '<div style="width:300px;display:grid;gap:14px">'
    + card(300, '<div class="pad"><div class="mut" style="margin-bottom:6px">You</div><span class="bub">Review my current changes</span></div>')
    + card(
        300,
        '<div class="pad"><div class="mut">Instructions triggered</div>'
        + ins("destructive-sql", "cleanup.sql:1", 1)
        + ins("removed-assertion", "tests/test_total.py:8", 1)
        + "</div>",
    )
    + "</div>"
) + card(
    430,
    '<div class="pad"><div class="title">Review</div>'
    '<div class="got"><span class="mono">cleanup.sql:1</span><div>This drops <span class="mono">drafts</span> with no way back. Say how to restore it.</div>'
    "<small>From <b>destructive-sql</b></small></div>"
    '<div class="got"><span class="mono">tests/test_total.py:8</span><div>The check on the total is gone. Say why it was removed.</div>'
    "<small>From <b>removed-assertion</b></small></div></div>",
)

PICTURES = {
    "hero": ("blue", 460, HERO),
    "split": ("blue", 400, SPLIT),
    "lines": ("blue", 270, LINES),
    "why": ("blue", 420, WHY),
    "lint": ("blue", 240, LINT),
    "editing": ("amber", 270, EDITING),
    "review": ("amber", 330, REVIEW),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chrome", required=True, help="a headless Chromium to draw with")
    parser.add_argument("names", nargs="*", help="pictures to draw (default: all)")
    args = parser.parse_args()
    for name in args.names or PICTURES:
        tone, height, body = PICTURES[name]
        for theme in ("light", "dark"):
            page = (
                f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
                f'<body class="{theme} {tone}"><div class="pic" style="height:{height}px">'
                f'{pills(height)}<div class="stage">{body}</div></div>'
            )
            with tempfile.TemporaryDirectory() as folder:
                source = pathlib.Path(folder, "page.html")
                source.write_text(page, encoding="utf-8")
                subprocess.run(
                    [
                        args.chrome, "--headless", "--hide-scrollbars", "--force-device-scale-factor=2",
                        "--default-background-color=00000000", f"--window-size=880,{height}",
                        f"--user-data-dir={folder}/profile",
                        f"--screenshot={HERE / f'{name}-{theme}.png'}", source.as_uri(),
                    ],
                    check=True, capture_output=True, timeout=60,
                )
            print(f"{name}-{theme}.png")


if __name__ == "__main__":
    main()
