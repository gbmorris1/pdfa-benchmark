// Same logical document as document.html.
// Title, author, date and language are set because PDF/A and PDF/UA require
// them; Typst refuses to compile a conformance level without them rather than
// emitting an invalid file.
#set document(
  title: "Quarterly Statement",
  author: "pdfa-benchmark",
  date: datetime(year: 2026, month: 8, day: 17),
)
#set text(lang: "en")

= Quarterly Statement

This paragraph exists so the structure tree has real content to tag.

#table(
  columns: 2,
  table.header([Item], [Amount]),
  [Consulting], [2160.00],
  [Tooling], [4500.00],
)
