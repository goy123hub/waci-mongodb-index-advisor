#import "tables.typ": render
#set document(title: "WACI | Results from 100k to 1M bookings")
#set page(width: 8.5in, height: 11in, margin: (x: .625in, y: .53in), fill: white)
#set text(font: "Libertinus Serif", size: 9pt)
#set par(leading: 2pt, spacing: 3pt)
#let plot(file, number, caption) = block(width: 100%)[
  #image(file, width: 100%)
  #v(1pt)
  #text(size: 8.5pt)[Fig. #number. #caption]
]
#grid(columns: (1fr, auto), align: (left + horizon, right + horizon),
  text(size: 14pt, weight: "bold")[Indexing 100,000 hotel bookings],
  text(size: 9pt)[WACI  /  MongoDB 8.0.12])
#line(length: 100%, stroke: .75pt)
#v(5pt)
#grid(columns: (3.5in, 3.5in), column-gutter: .25in,
  stack(dir: ttb, spacing: 13pt,
    plot("fig2-latency.pdf", 2, [Mean latency across three runs per method and workload. Lower is faster. Fixed only retains the two permanent indexes.]),
    plot("fig3-storage.pdf", 3, [Speedup relative to the fixed-only latency for each workload. The dashed line marks WACI’s 5.64 MB budget. Higher values indicate greater speedup.]),
    plot("fig4-ablation.pdf", 4, [Change in mean latency after removing each component, relative to the full WACI controls in Table III. Positive values indicate slower execution.])
  ),
  stack(dir: ttb, spacing: 13pt, render(1), render(2), render(3))
)
#v(11pt)
#line(length: 100%, stroke: .45pt)
#grid(columns: (3.5in, 3.5in), column-gutter: .25in,
  [*Main comparison.* At 100k, AutoIndex had the lowest mean latency in all three workloads. WACI used 3.81–4.64 MB of extra storage compared with 10.55 MB for AutoIndex. Only WACI operated under the storage budget.],
  [*Ablation study.* Removing the budget reduced read-heavy latency by 69.7% and raised index storage from 4.64 to 9.42 MB. Equal weights also changed the scale of the read benefit relative to the write penalty.])
#pagebreak()
#grid(columns: (1fr, auto), align: (left + horizon, right + horizon),
  text(size: 14pt, weight: "bold")[Latency as the dataset grows],
  text(size: 9pt)[WACI  /  100k to 1M bookings])
#line(length: 100%, stroke: .75pt)
#v(5pt)
#grid(columns: (3.5in, 3.5in), column-gutter: .25in,
  stack(dir: ttb, spacing: 11pt,
    plot("fig5-growth.pdf", 5, [Mean latency by collection size. Whiskers show one sample SD across three repeats and may be hidden by the markers. Lines connect the means for each method.]),
    render(4),
    [*Run conditions.* Each workload used the same requests across methods and repeats at a given size. The 500k read-heavy batch stopped after the first WACI, fixed-only and Naive runs. Those three measurements were higher than the later repeats. All are included. The cause is unknown.]),
  stack(dir: ttb, spacing: 11pt, render(5), render(6)))
