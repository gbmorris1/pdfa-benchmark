# Why headless Chrome can't generate PDF/A

*Disclosure up front: I build a Typst-based PDF API, so I have a stake in this
conclusion. Everything below is reproducible — the harness is
[on GitHub](https://github.com/gbmorris1/pdfa-benchmark), the validator is veraPDF,
and I'd genuinely like to be corrected if I've got something wrong.*

---

Most PDF generation services are headless Chromium underneath. PDFShift,
PDFMonkey, Api2Pdf, APITemplate and a dozen newer entrants all take HTML in and
run a browser to get PDF out. It's a sensible architecture: you get a rendering
engine that already handles every CSS feature anyone will ask for.

Then a compliance requirement arrives — an archival mandate under SEC 17a-4 or
FOIA, or an accessibility deadline under the ADA or the European Accessibility
Act — and the question becomes whether that pipeline can emit **PDF/A** or
**PDF/UA**.

I measured it rather than guessing.

## The test

One document: a heading, a paragraph, and a table with a properly marked header
row. Deliberately plain, and deliberately semantic — `<thead>` and
`<th scope="col">` give a renderer every signal it needs to build correct table
tagging. Nothing is contrived to make anything fail.

Rendered through headless Chrome and through Typst, then validated at eight
conformance levels with **veraPDF**, the veraPDF Consortium's ISO 19005 / 14289
reference validator. Not the generator's own claim about itself — the
validator's verdict.

| level | headless Chrome | Typst |
|---|---|---|
| PDF/A-1b | FAIL — 9 rules | PASS |
| PDF/A-1a | FAIL — 9 rules | PASS |
| PDF/A-2b | FAIL — 3 rules | PASS |
| PDF/A-2u | FAIL — 3 rules | PASS |
| PDF/A-2a | FAIL — 3 rules | PASS |
| PDF/A-3b | FAIL — 3 rules | PASS |
| PDF/A-4 | FAIL — 6 rules | PASS |
| PDF/UA-1 | FAIL — 1 rule | PASS |

A note on counting, because it matters. I'm reporting **distinct ISO rules
violated**, not failed checks. veraPDF also reports raw check counts, and on
this document Chrome racks up 120 of them at PDF/A-2b — a number I could have
put in the headline. But 118 of those come from a *single* rule, tripped once
per colour operator. A raw total measures how long your document is more than
how non-conformant it is. Three rules is the honest figure.

## What Chrome actually violates

At PDF/A-2b:

| clause | requirement |
|---|---|
| 6.1.3 | the file trailer must contain an `ID` |
| 6.6.2.1 | the Catalog must contain an XMP `Metadata` stream |
| 6.2.4.3 | `DeviceRGB` needs a device-independent colour space or an OutputIntent |

The first two are bookkeeping. A post-processor can add a file identifier and
an XMP packet without touching page content, and several tools do exactly that.

The third is the interesting one. **PDF/A requires colour management.** The
format's purpose is that a document renders the same in fifty years as it does
today, which means colour cannot be left to the device — it needs an embedded
output intent, an ICC profile pinning down what "red" means.

A browser has no reason to carry one. Chromium renders for a screen, in the
screen's colour space, and `--print-to-pdf` inherits that assumption. This isn't
a missing feature so much as a consequence of what a browser is for. You could
bolt an output intent on afterwards, but you're now guessing at colour intent
that was never captured.

## The part I got wrong first

My initial framing was that browsers can't produce accessible PDFs. That's
overstated, and the data says so plainly.

**Chrome fails PDF/UA-1 on exactly one rule** — the same missing XMP metadata
stream — and it *does* emit a tagged structure tree. Chrome is one metadata
field away from PDF/UA-1 and nine rules away from PDF/A-1b. If your requirement
is accessibility, a Chromium pipeline plus a metadata post-process may well get
you there.

The durable gap is **archival conformance**, not tagging. I'd rather say that
clearly than sell a stronger claim than the evidence supports.

## Where conversion stops working

The usual answer to all this is a two-step pipeline: generate with Chromium,
then convert to PDF/A with a dedicated tool. For the baseline levels — `1b`,
`2b`, `3b` — that's fine. Those are about file structure, and structure can be
repaired after the fact.

It breaks down at the tagged levels: `1a`, `2a`, `UA-1`. Those require a
semantic structure tree — headings marked as headings, table headers associated
with their cells, a defined reading order. And once a page has been rendered,
that information no longer exists. A converter is inferring intent from visual
output: guessing that 18pt bold text was a heading, that a cell in the top row
was a header.

Sometimes the guess is right. It is structurally a guess.

A generator that still holds the document model when it writes the PDF doesn't
face that problem — it knows the heading was a heading because it was told.
That's why Typst can emit `2a` and `UA-1` directly, and it's less a clever
implementation than an ordering consequence: conformance is cheap before
rendering and expensive after.

## Typst refusing to compile

One behaviour worth calling out, because it surprised me. PDF/A requires
document title, author, date and language. If they're missing, Typst **fails
the compile** rather than emitting a PDF that declares conformance it doesn't
have.

I hit this while writing the harness — I'd set `date: none` and everything
errored. My bug, but the right failure mode. Silently producing an invalid
PDF/A is worse than refusing, because the invalid file goes into an archive and
nobody discovers the problem until an audit.

## Run it yourself

```bash
docker build -t pdfa-benchmark . && docker run --rm pdfa-benchmark
```

Chrome, Typst and veraPDF are pinned in the image, so results don't depend on
what's installed locally. Engines that are absent are skipped rather than
failed.

I'd like results from wkhtmltopdf, WeasyPrint, Prince, LibreOffice and the
commercial APIs. `compare.py` takes one `render_*` function per engine and PRs
are welcome — **including ones that contradict the above**. The value of a
benchmark is that it can be checked, and I'd rather be corrected in public than
be confidently wrong.

---

*I maintain [typstapi](https://github.com/gbmorris1/typstapi), which does one-pass
conformant generation. That's the stake I mentioned at the top. The benchmark
runs fine without it and I've tried to write this so it's useful whether or not
you ever touch my code.*
