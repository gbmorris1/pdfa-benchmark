#!/usr/bin/env python3
"""Reproducible comparison: can a PDF generator emit conformant PDF/A?

Renders the same logical document through each available engine, then validates
every output with veraPDF -- the veraPDF Consortium's ISO 19005 / 14289
reference validator. No vendor's own conformance claim is trusted; only
veraPDF's verdict is recorded.

Engines are skipped, not failed, when not installed.
"""

import argparse
import json
import re
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")

# ISO flavours to test. "b" levels are baseline conformance; "a" levels and
# UA-1 additionally require a complete accessibility tag tree, and those are
# the ones post-hoc conversion struggles with.
FLAVOURS = [
    ("PDF/A-1b", "1b"), ("PDF/A-1a", "1a"),
    ("PDF/A-2b", "2b"), ("PDF/A-2u", "2u"), ("PDF/A-2a", "2a"),
    ("PDF/A-3b", "3b"), ("PDF/A-4", "4"), ("PDF/UA-1", "ua1"),
]

TYPST_STANDARD = {
    "1b": "a-1b", "1a": "a-1a", "2b": "a-2b", "2u": "a-2u",
    "2a": "a-2a", "3b": "a-3b", "4": "a-4", "ua1": "ua-1",
}


def which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def find_chrome():
    return which("google-chrome", "google-chrome-stable", "chromium",
                 "chromium-browser") or next(
        (p for p in [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ] if os.path.exists(p)), None)


def find_typst():
    return which("typst") or next(
        (p for p in [os.path.join(HERE, "bin", "typst"),
                     os.path.join(HERE, "..", "typstapi", "bin", "typst")]
         if os.path.exists(p)), None)


def verapdf_version(verapdf):
    """Probe the validator. Returns a version string, or None if unrunnable.

    veraPDF is a shell wrapper around a JVM, so it can be present on disk and
    still fail -- most commonly with no Java installed. Detecting that here
    produces an actionable message instead of an IndexError three lines later.
    """
    try:
        out = subprocess.run([verapdf, "--version"], capture_output=True,
                             timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (out.stdout or b"").decode(errors="replace").strip()
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[0] if lines else None


def find_verapdf():
    return which("verapdf") or next(
        (p for p in [os.path.join(HERE, "tools", "verapdf", "verapdf"),
                     os.path.join(HERE, "..", "typstapi", "tools", "verapdf", "verapdf")]
         if os.path.exists(p)), None)


RULE_RE = re.compile(
    r'<rule[^>]*clause="([^"]*)"[^>]*testNumber="([^"]*)"[^>]*failedChecks="([0-9]+)"')


def validate(verapdf, pdf_path, flavour):
    """Returns (verdict, [violated rules]).

    Report *distinct ISO rules violated*, not raw check counts. A single rule
    can trip hundreds of times -- an unmanaged DeviceRGB colour space fails
    once per colour operator -- so a raw total says more about document length
    than about conformance. Rules violated is the honest measure.
    """
    txt = subprocess.run(
        [verapdf, "--flavour", flavour, "--format", "text", pdf_path],
        capture_output=True, timeout=180).stdout.decode()
    verdict = txt.strip().split()[0] if txt.strip() else "NO_OUTPUT"

    xml = subprocess.run(
        [verapdf, "--flavour", flavour, "--format", "xml", pdf_path],
        capture_output=True, timeout=180).stdout.decode()
    rules = [{"clause": c, "test": int(t), "failed_checks": int(n)}
             for c, t, n in RULE_RE.findall(xml)]
    return verdict, rules


def render_chrome(chrome, out):
    """Chrome exposes no PDF/A switch; print-to-PDF is the only option."""
    subprocess.run(
        [chrome, "--headless", "--disable-gpu", "--no-sandbox",
         f"--print-to-pdf={out}", "--print-to-pdf-no-header",
         "file://" + os.path.join(DOCS, "document.html")],
        capture_output=True, timeout=120)
    return os.path.exists(out)


def render_typst(typst, out, flavour):
    r = subprocess.run(
        [typst, "compile", "--pdf-standard", TYPST_STANDARD[flavour],
         "--ignore-system-fonts", os.path.join(DOCS, "document.typ"), out],
        capture_output=True, timeout=120)
    return r.returncode == 0 and os.path.exists(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "results", "results.json"))
    args = ap.parse_args()

    chrome, typst, verapdf = find_chrome(), find_typst(), find_verapdf()
    if not verapdf:
        sys.exit("veraPDF not found. See README for install, or use Docker.")

    version = verapdf_version(verapdf)
    if version is None:
        sys.exit(f"veraPDF found at {verapdf} but it would not run.\n"
                 f"It is a JVM wrapper -- check that Java is installed and on "
                 f"PATH, or use Docker, which pins everything.")

    if not (chrome or typst):
        sys.exit("no rendering engines found. Install Chrome and/or typst, "
                 "or use Docker.")

    report = {
        "generated": time.strftime("%Y-%m-%d"),
        "platform": f"{platform.system()} {platform.machine()}",
        "validator": version,
        "engines": {}, "results": {},
    }

    work = tempfile.mkdtemp()
    for engine, found in (("chrome", chrome), ("typst", typst)):
        report["engines"][engine] = found or "not installed (skipped)"

    for label, flavour in FLAVOURS:
        row = {}

        if chrome:
            out = os.path.join(work, f"chrome-{flavour}.pdf")
            # One Chrome render is reused: it has no conformance switch, so the
            # same file is judged against every flavour.
            if not os.path.exists(out):
                render_chrome(chrome, out)
            if os.path.exists(out):
                verdict, rules = validate(verapdf, out, flavour)
                row["chrome"] = {"verdict": verdict, "rules_violated": len(rules),
                                 "rules": rules}

        if typst:
            out = os.path.join(work, f"typst-{flavour}.pdf")
            if render_typst(typst, out, flavour):
                verdict, rules = validate(verapdf, out, flavour)
                row["typst"] = {"verdict": verdict, "rules_violated": len(rules),
                                "rules": rules}
            else:
                row["typst"] = {"verdict": "COMPILE_REFUSED", "rules_violated": None}

        report["results"][label] = row
        def cell(name, v):
            n = v["rules_violated"]
            if n is None:
                return f"{name}: {v['verdict']}"
            return f"{name}: {v['verdict']} ({n} rule{'' if n == 1 else 's'})"

        cells = "   ".join(cell(k, v) for k, v in row.items())
        print(f"  {label:<10} {cells}")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(report, f, indent=1)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
