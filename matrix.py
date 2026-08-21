#!/usr/bin/env python3
"""Render results.json as an SVG conformance matrix and a markdown table.

Both outputs are generated, never hand-written, so the README cannot drift
from the data the way a pasted table does. CI regenerates them on every run.

The SVG paints its own background rather than inheriting the page's, because
GitHub strips <style> blocks from embedded SVG and serves the same file to
readers in light and dark themes.
"""

import argparse
import json
import os
import sys

W_LABEL = 132          # left column
W_CELL = 118
H_HEAD = 56
H_ROW = 40
PAD = 20

INK = "#1a1a1a"
MUTED = "#6b6b6b"
RULE = "#e2e2e2"
CARD = "#ffffff"
PASS_BG, PASS_INK = "#e7f5ec", "#136c33"
FAIL_BG, FAIL_INK = "#fdeaea", "#a51b1b"
NA_BG, NA_INK = "#f4f4f4", "#8a8a8a"

FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif")


def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def cell_text(v):
    """What one engine did at one conformance level, in three words or fewer."""
    verdict = v.get("verdict")
    n = v.get("rules_violated")
    if verdict == "PASS":
        return "PASS", PASS_BG, PASS_INK, None
    if verdict in ("UNSUPPORTED", "REFUSED", "COMPILE_REFUSED"):
        return {"UNSUPPORTED": "no switch",
                "REFUSED": "refused",
                "COMPILE_REFUSED": "refused"}[verdict], NA_BG, NA_INK, None
    if verdict == "FAIL":
        sub = f"{n} rule{'' if n == 1 else 's'}" if n is not None else None
        return "FAIL", FAIL_BG, FAIL_INK, sub
    return esc(verdict or "?"), NA_BG, NA_INK, None


def build_svg(report):
    labels = report.get("labels", {})
    results = report["results"]
    engines = [e for e in report.get("engines", {})
               if any(e in row for row in results.values())]
    rows = list(results)

    width = W_LABEL + W_CELL * len(engines) + PAD * 2
    height = H_HEAD + H_ROW * len(rows) + PAD * 2 + 48

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" '
        f'font-family="{FONT}">',
        f'<rect width="{width}" height="{height}" rx="10" fill="{CARD}"/>',
    ]

    # Column headers
    for i, e in enumerate(engines):
        x = PAD + W_LABEL + i * W_CELL + W_CELL / 2
        out.append(
            f'<text x="{x:.0f}" y="{PAD + 30}" text-anchor="middle" '
            f'font-size="13" font-weight="600" fill="{INK}">'
            f'{esc(labels.get(e, e))}</text>')

    y0 = PAD + H_HEAD
    out.append(f'<line x1="{PAD}" y1="{y0 - 12}" x2="{width - PAD}" '
               f'y2="{y0 - 12}" stroke="{RULE}" stroke-width="1"/>')

    for r, flavour in enumerate(rows):
        y = y0 + r * H_ROW
        out.append(
            f'<text x="{PAD}" y="{y + H_ROW / 2 + 4:.0f}" font-size="13" '
            f'font-weight="500" fill="{INK}">{esc(flavour)}</text>')

        for i, e in enumerate(engines):
            v = results[flavour].get(e)
            x = PAD + W_LABEL + i * W_CELL
            if not v:
                continue
            text, bg, ink, sub = cell_text(v)
            out.append(
                f'<rect x="{x + 5}" y="{y + 4}" width="{W_CELL - 10}" '
                f'height="{H_ROW - 9}" rx="5" fill="{bg}"/>')
            cx = x + W_CELL / 2
            if sub:
                out.append(
                    f'<text x="{cx:.0f}" y="{y + 18:.0f}" text-anchor="middle" '
                    f'font-size="12" font-weight="700" fill="{ink}">{text}</text>'
                    f'<text x="{cx:.0f}" y="{y + 29:.0f}" text-anchor="middle" '
                    f'font-size="10" fill="{ink}" opacity="0.85">{sub}</text>')
            else:
                out.append(
                    f'<text x="{cx:.0f}" y="{y + H_ROW / 2 + 4:.0f}" '
                    f'text-anchor="middle" font-size="12" font-weight="700" '
                    f'fill="{ink}">{text}</text>')

    versions = report.get("versions", {})
    engine_str = " · ".join(
        esc(versions[e]) for e in engines if versions.get(e))
    foot = (f'{esc(report.get("validator", "veraPDF"))} · '
            f'{esc(report.get("platform", ""))} · generated '
            f'{esc(report.get("generated", ""))}')
    out.append(f'<text x="{PAD}" y="{height - PAD - 10}" font-size="11" '
               f'fill="{MUTED}">{foot}</text>')
    if engine_str:
        out.append(f'<text x="{PAD}" y="{height - PAD + 4}" font-size="10" '
                   f'fill="{MUTED}">{engine_str}</text>')
    out.append("</svg>")
    return "\n".join(out)


def build_markdown(report):
    labels = report.get("labels", {})
    results = report["results"]
    engines = [e for e in report.get("engines", {})
               if any(e in row for row in results.values())]

    head = "| Standard | " + " | ".join(labels.get(e, e) for e in engines) + " |"
    sep = "|---|" + "---|" * len(engines)
    lines = [head, sep]
    for flavour, row in results.items():
        cells = []
        for e in engines:
            v = row.get(e)
            if not v:
                cells.append("—")
                continue
            text, _, _, sub = cell_text(v)
            cells.append(f"**{text}**" + (f", {sub}" if sub else ""))
        lines.append(f"| {flavour} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


BEGIN = "<!-- BEGIN RESULTS -->"
END = "<!-- END RESULTS -->"


def splice_readme(path, table):
    """Replace the marked region in the README, leaving the prose alone."""
    if not os.path.exists(path):
        return False
    text = open(path).read()
    if BEGIN not in text or END not in text:
        return False
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    open(path, "w").write(f"{head}{BEGIN}\n\n{table}\n\n{END}{tail}")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results/results.json")
    ap.add_argument("--svg", default="results/matrix.svg")
    ap.add_argument("--readme", default="README.md")
    args = ap.parse_args()

    if not os.path.exists(args.results):
        sys.exit(f"{args.results} not found -- run compare.py first")
    report = json.load(open(args.results))

    os.makedirs(os.path.dirname(args.svg) or ".", exist_ok=True)
    open(args.svg, "w").write(build_svg(report))
    print(f"wrote {args.svg}")

    table = build_markdown(report)
    if splice_readme(args.readme, table):
        print(f"spliced results table into {args.readme}")
    else:
        print(f"no {BEGIN} markers in {args.readme}; table not spliced")


if __name__ == "__main__":
    main()
