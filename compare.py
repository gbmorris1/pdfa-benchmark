#!/usr/bin/env python3
"""Reproducible comparison: can a PDF generator emit conformant PDF/A?

Renders the same logical document through each available engine, then validates
every output with veraPDF -- the veraPDF Consortium's ISO 19005 / 14289
reference validator. No vendor's own conformance claim is trusted; only
veraPDF's verdict is recorded.

Engines are skipped, not failed, when not installed.
"""

import argparse
import hashlib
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

# Per-engine spelling of each ISO flavour. An engine whose value is None for a
# flavour is asked to produce it anyway and expected to refuse; an engine with
# no map at all (Chrome) has no conformance switch, so one render is judged
# against every flavour.
TYPST_STANDARD = {
    "1b": "a-1b", "1a": "a-1a", "2b": "a-2b", "2u": "a-2u",
    "2a": "a-2a", "3b": "a-3b", "4": "a-4", "ua1": "ua-1",
}

# WeasyPrint advertises these variants but documents that output "is not
# guaranteed to be valid" and that checking conformance is the caller's job.
# That disclaimer is precisely what this harness adjudicates.
# Note "4": WeasyPrint offers no plain pdf/a-4, only a-4e, a-4f and a-4u.
# PDF/A-4U is a conformance level of PDF/A-4, so it is substituted rather than
# recorded as unsupported. That is the reading most generous to WeasyPrint,
# which is the right way to resolve an ambiguity in a benchmark whose author
# ships a competitor.
WEASY_VARIANT = {
    "1b": "pdf/a-1b", "1a": "pdf/a-1a", "2b": "pdf/a-2b", "2u": "pdf/a-2u",
    "2a": "pdf/a-2a", "3b": "pdf/a-3b", "4": "pdf/a-4u", "ua1": "pdf/ua-1",
}

# LibreOffice exposes PDF/A through SelectPdfVersion (1/2/3 = A-1b/A-2b/A-3b)
# and PDF/UA through a separate boolean. It has no notion of the 'a' or 'u'
# levels, so those are left unmapped rather than faked.
# Values are quoted even for long/boolean: that is the form LibreOffice's own
# CLI documentation uses, and its parser is fussier than JSON about it.
LO_FILTER = {
    "1b": '{"SelectPdfVersion":{"type":"long","value":"1"}}',
    "2b": '{"SelectPdfVersion":{"type":"long","value":"2"}}',
    "3b": '{"SelectPdfVersion":{"type":"long","value":"3"}}',
    "ua1": '{"PDFUACompliance":{"type":"boolean","value":"true"}}',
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


def file_digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def engine_version(binary, *args):
    """First line of the engine's own version output, or None.

    Recorded per engine because a conformance result is only meaningful
    against a specific build -- WeasyPrint 57 and 69 disagree about which
    standards exist at all.
    """
    try:
        r = subprocess.run([binary, *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    text = ((r.stdout or b"") + b" " + (r.stderr or b"")).decode(errors="replace")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return lines[0] if lines else None


VERSION_ARGS = {
    "chrome": ("--version",),
    "typst": ("--version",),
    "weasyprint": ("--version",),
    "libreoffice": ("--version",),
}


def find_weasyprint():
    return which("weasyprint")


def find_libreoffice():
    return which("soffice", "libreoffice") or next(
        (p for p in ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]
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


def render_weasyprint(weasyprint, out, flavour):
    """WeasyPrint is not Chromium: it keeps a document model, so unlike a
    browser it has something left to build a tag tree from."""
    variant = WEASY_VARIANT.get(flavour)
    if variant is None:
        return False
    r = subprocess.run(
        [weasyprint, "--pdf-variant", variant,
         os.path.join(DOCS, "document.html"), out],
        capture_output=True, timeout=180)
    return r.returncode == 0 and os.path.exists(out)


def render_libreoffice(soffice, out, flavour):
    """LibreOffice names its output after the input, so it renders into a
    scratch directory and the result is moved into place.

    Two export filters are tried. LibreOffice opens HTML in its Writer/Web
    module, whose filter is ``writer_web_pdf_Export``; ``writer_pdf_Export`` is
    the one for native Writer documents. Which one applies to an HTML input
    varies by build, and picking the wrong one fails quietly -- LibreOffice can
    exit 0 having ignored the FilterData entirely, which would publish a plain
    PDF as though the engine had refused PDF/A. Trying both is cheaper than
    being wrong in that direction.
    """
    data = LO_FILTER.get(flavour)
    if data is None:
        return False
    src = os.path.join(DOCS, "document.html")
    for filt in ("writer_web_pdf_Export", "writer_pdf_Export"):
        outdir = tempfile.mkdtemp()
        env = dict(os.environ, HOME=outdir)   # LO needs a writable profile dir
        try:
            r = subprocess.run(
                [soffice, "--headless", "--norestore", "--convert-to",
                 f"pdf:{filt}:{data}", "--outdir", outdir, src],
                capture_output=True, timeout=300, env=env)
        except subprocess.SubprocessError:
            continue
        produced = os.path.join(outdir, "document.pdf")
        if r.returncode == 0 and os.path.exists(produced):
            shutil.move(produced, out)
            return True
    return False


#: key, human label, finder, renderer, per-flavour map.
#: A ``None`` map means the engine has no conformance switch at all, so a
#: single render is validated against every flavour.
ENGINES = [
    ("chrome",      "Headless Chrome", find_chrome,      None,               None),
    ("typst",       "Typst",           find_typst,       render_typst,       TYPST_STANDARD),
    ("weasyprint",  "WeasyPrint",      find_weasyprint,  render_weasyprint,  WEASY_VARIANT),
    ("libreoffice", "LibreOffice",     find_libreoffice, render_libreoffice, LO_FILTER),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "results", "results.json"))
    args = ap.parse_args()

    found = {key: finder() for key, _, finder, _, _ in ENGINES}
    verapdf = find_verapdf()
    if not verapdf:
        sys.exit("veraPDF not found. See README for install, or use Docker.")

    version = verapdf_version(verapdf)
    if version is None:
        sys.exit(f"veraPDF found at {verapdf} but it would not run.\n"
                 f"It is a JVM wrapper -- check that Java is installed and on "
                 f"PATH, or use Docker, which pins everything.")

    if not any(found.values()):
        sys.exit("no rendering engines found. Install at least one, or use "
                 "Docker, which pins all four.")

    report = {
        "generated": time.strftime("%Y-%m-%d"),
        "platform": f"{platform.system()} {platform.machine()}",
        "validator": version,
        "engines": {}, "labels": {}, "results": {},
    }
    report["versions"] = {}
    for key, label, _, _, _ in ENGINES:
        report["engines"][key] = found[key] or "not installed (skipped)"
        report["labels"][key] = label
        if found[key]:
            report["versions"][key] = engine_version(
                found[key], *VERSION_ARGS.get(key, ("--version",)))

    work = tempfile.mkdtemp()
    digests = {}
    for label, flavour in FLAVOURS:
        row = {}

        for key, _, _, render, variants in ENGINES:
            binary = found[key]
            if not binary:
                continue
            out = os.path.join(work, f"{key}-{flavour}.pdf")

            if render is None:
                # No conformance switch: render once, judge against everything.
                shared = os.path.join(work, f"{key}-shared.pdf")
                if not os.path.exists(shared):
                    render_chrome(binary, shared)
                if not os.path.exists(shared):
                    continue
                out = shared
            elif variants.get(flavour) is None:
                # The engine has no spelling for this standard. Recording that
                # is a real result: it is why the two-vendor workaround exists.
                row[key] = {"verdict": "UNSUPPORTED", "rules_violated": None}
                continue
            elif not render(binary, out, flavour):
                row[key] = {"verdict": "REFUSED", "rules_violated": None}
                continue

            verdict, rules = validate(verapdf, out, flavour)
            row[key] = {"verdict": verdict, "rules_violated": len(rules),
                        "rules": rules}
            if render is not None:
                digests.setdefault(key, {})[label] = file_digest(out)

        report["results"][label] = row

        def cell(name, v):
            n = v["rules_violated"]
            if n is None:
                return f"{name}: {v['verdict']}"
            return f"{name}: {v['verdict']} ({n} rule{'' if n == 1 else 's'})"

        print(f"  {label:<10} " + "   ".join(cell(k, v) for k, v in row.items()))

    # An engine asked for two different standards should not return the same
    # bytes twice: the declared conformance level lives in the XMP metadata, so
    # identical output means the request did not reach the exporter. This is
    # the failure that looks like a real result -- a plain PDF recorded as
    # "engine fails PDF/A" when the engine was never actually asked.
    report["warnings"] = warnings = []
    for key, per_flavour in digests.items():
        seen = {}
        for label, digest in per_flavour.items():
            seen.setdefault(digest, []).append(label)
        for shared in (v for v in seen.values() if len(v) > 1):
            warnings.append(
                f"{key}: identical output for {', '.join(shared)} -- the "
                f"conformance request may have been ignored")
    for w in warnings:
        print(f"  WARNING  {w}")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(report, f, indent=1)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
