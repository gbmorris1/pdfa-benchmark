# Test documents

The same logical document, expressed once per engine. Deliberately minimal but
semantically rich: a heading, a paragraph, and a table with a marked header
row — the least you need for a meaningful accessibility structure tree.

`document.html` uses `<th scope="col">` and `<thead>`, so a renderer has every
signal it needs to build correct table tagging. Nothing here is contrived to
make any engine fail.
