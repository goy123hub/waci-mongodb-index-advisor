#set page(width: 3.5in, height: auto, margin: 1pt, fill: white)
#set text(font: "Libertinus Serif", size: 8.5pt, fill: rgb("#141414"))
#set par(leading: 2.5pt, spacing: 0pt)
#let pair(left, right) = grid(columns: (1fr, 1fr), column-gutter: 10pt, left, right)
#let node(title, body, shade: 100%, h: 44pt) = block(
  width: 100%, height: h, stroke: 0.65pt, fill: luma(shade),
  inset: (x: 2pt), breakable: false,
)[#align(center + horizon)[
  #text(weight: "bold", size: 9pt)[#title]
  #v(4pt)
  #body
]]
#let arrow = block(width: 100%, height: 13pt)[
  #place(center + top, line(start: (0pt, 0pt), end: (0pt, 10pt), stroke: 0.85pt))
  #place(center + top, dy: 8pt, polygon((0pt, 0pt), (6pt, 0pt), (3pt, 5pt), fill: black))
]
#pair(
  node([Training workload], [Q1–Q8 read frequencies\ W1–W3 write counts], shade: 94%),
  node([Fresh bookings], [$N$ documents, $D$ bytes\ Seeded 10% sample], shade: 94%),
)
#pair(arrow, arrow)
#node([Generate candidate indexes], [Equality → Sort → Range (ESR)\ Merge duplicates and exact prefixes.])
#pair(arrow, arrow)
#pair(
  node([Filter selectivity], [For each shape, average the\ fraction of bookings that\ match each training filter.], h: 55pt),
  node([Index size], [Build each index on the\ sample and multiply its\ size by ten.], h: 55pt),
)
#pair(arrow, arrow)
#node([Rank by net benefit per MB], [
  #v(2pt)
  $display(frac("Weighted documents saved" - lambda times "affected writes", "Estimated index size (MB)"))$
], shade: 94%, h: 54pt)
#arrow
#node([Select in descending score order], [Start with 20% of the logical data size.\ Add each positive-scoring index that still fits.], h: 45pt)
#arrow
#block(width: 100%, height: 24pt, fill: luma(15%))[
  #align(center + horizon)[#text(fill: white, weight: "bold", size: 9pt)[Recommended extra indexes]]
]
