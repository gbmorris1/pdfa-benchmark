---
title: "Your PDF API probably can't do compliance. I measured it."
published: false
description: "Most PDF generation services run headless Chromium. I tested eight PDF/A and PDF/UA conformance levels against the ISO reference validator to see what that costs you, and one result surprised me."
tags: pdf, accessibility, webdev, opensource
canonical_url:
---

*Disclosure: I build a Typst-based PDF API, so I benefit if you agree with me.
The test harness is MIT licensed and [on GitHub](https://github.com/gbmorris1/pdfa-benchmark).
If I got something wrong, please open a PR.*

---

Most PDF generation services run headless Chromium. PDFShift, PDFMonkey,
Api2Pdf, APITemplate and a dozen newer ones all take HTML in and run a browser
to produce PDF.

That is a reasonable design. You inherit a rendering engine that already
handles every CSS feature anyone will ask for.

Then a compliance requirement lands. An archival mandate under SEC 17a-4, or an
accessibility deadline under the ADA or the European Accessibility Act. Now the
question is whether your pipeline can produce PDF/A or PDF/UA.

I stopped guessing and tested it.

## Setup

The test document has a heading, a paragraph, and a table with a marked header
row. Plain, but semantic: `<thead>` and `<th scope="col">` give a renderer
everything it needs to build correct table tagging. Nothing is rigged to make
any engine fail.

I rendered it through headless Chrome and through [Typst](https://typst.app),
then validated both at eight conformance levels using veraPDF, the veraPDF
Consortium's ISO 19005 and 14289 reference validator.

The verdicts below are veraPDF's, not any vendor's claim about itself.

| level | headless Chrome | Typst |
|---|---|---|
| PDF/A-1b | FAIL, 9 rules | PASS |
| PDF/A-1a | FAIL, 9 rules | PASS |
| PDF/A-2b | FAIL, 3 rules | PASS |
| PDF/A-2u | FAIL, 3 rules | PASS |
| PDF/A-2a | FAIL, 3 rules | PASS |
| PDF/A-3b | FAIL, 3 rules | PASS |
| PDF/A-4 | FAIL, 6 rules | PASS |
| PDF/UA-1 | FAIL, 1 rule | PASS |

I get identical numbers on macOS/arm64 and on Linux/x86_64 in CI. Different OS,
different CPU, different Chrome build, same results.

### How I counted, because I almost cheated

The table reports distinct ISO rules violated, not failed checks.

veraPDF also gives raw check counts, and Chrome accumulates 120 of them at
PDF/A-2b. I nearly used that number. But 118 of those come from one rule that
fires once per colour operator, so the total mostly reflects how long my test
document is.

Three rules is the honest figure. If you read a conformance comparison quoting
large check counts, check whether it is doing the same thing.

## What Chrome actually violates

Three rules at PDF/A-2b:

| clause | requirement |
|---|---|
| 6.1.3 | file trailer must contain an `ID` |
| 6.6.2.1 | Catalog must contain an XMP `Metadata` stream |
| 6.2.4.3 | `DeviceRGB` needs a device-independent colour space or an OutputIntent |

The first two are bookkeeping. A post-processor can add a file identifier and an
XMP packet without touching page content.

The third one is different. PDF/A requires colour management. The format exists
so a document renders the same way in fifty years, which means colour cannot be
left to the device. You need an embedded output intent, an ICC profile that
pins down what red means.

A browser has no reason to carry one. Chromium renders for a screen, in the
screen's colour space, and `--print-to-pdf` inherits that. This is less a
missing feature than a consequence of what a browser is for.

## Where I was wrong

I started with the assumption that browsers cannot produce accessible PDFs.

The data says otherwise, immediately.

Chrome fails PDF/UA-1 on exactly one rule, the same missing XMP metadata
stream, and it does emit a tagged structure tree. Chrome is one metadata field
short of PDF/UA-1 and nine rules short of PDF/A-1b.

If your requirement is accessibility, a Chromium pipeline plus a metadata
post-process may well get you there. The real gap is archival conformance, not
tagging.

I would rather publish that than the stronger claim I set out to make.

## Where generate-then-convert stops working

The usual answer here is a two-step pipeline: render with Chromium, then convert
to PDF/A with a dedicated tool. For the baseline levels, 1b, 2b and 3b, that
works. Those levels are about file structure, and structure can be repaired
afterwards.

It breaks at the tagged levels: 1a, 2a and UA-1. Those need a semantic structure
tree. Headings marked as headings, table headers associated with their cells, a
defined reading order.

Once a page is rendered, that information is gone. A converter has to infer
intent from visual output, guessing that 18pt bold text was a heading, or that a
cell in the top row was a header. Sometimes the guess is right. It is still a
guess.

A generator that still holds the document model when it writes the PDF does not
face that problem. It knows the heading was a heading because it was told. That
is an ordering property more than a clever implementation: conformance is cheap
before rendering and expensive after.

## One behaviour worth copying

Typst refuses to compile when you request a conformance level the document
cannot satisfy. PDF/A requires title, author, date and language. Omit one and
you get a compile error instead of a PDF.

I hit this while writing the harness. I had set `date: none` and everything
failed. My bug, but the right failure mode. Silently emitting an invalid PDF/A
is worse than refusing, because the bad file goes into an archive and nobody
finds out until an audit.

If you build anything that claims conformance, fail loudly.

## Run it

```bash
git clone https://github.com/gbmorris1/pdfa-benchmark
cd pdfa-benchmark
docker build -t pdfa-benchmark . && docker run --rm pdfa-benchmark
```

Chrome, Typst and veraPDF are pinned in the image, so results do not depend on
what you have installed locally. Missing engines are skipped rather than failing
the run.

I would like results from wkhtmltopdf, WeasyPrint, Prince, LibreOffice and the
commercial APIs. `compare.py` takes one `render_*` function per engine, so
adding one is a small PR. That includes PRs that contradict everything above. A
benchmark is only useful if someone can check it, and I would rather be
corrected in public than stay wrong in private.
