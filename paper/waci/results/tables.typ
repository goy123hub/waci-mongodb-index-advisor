// Render one table at a time, or import the same tables into the results sheet.
#let main = json("../../../results/benchmark/main-100k.json").mixes
#let medium = json("../../../results/benchmark/main-500k.json").mixes
#let large = json("../../../results/benchmark/main-1000k.json").mixes
#let local = json("../../../results/local-ablations-100k/summary.json").mixes
#let mixes = ("read-heavy", "mixed", "write-heavy")
#let methods = ("no_index", "naive", "mindexer", "autoindex", "WACI")
#let names = ("Fixed only", "Naive", "Mindexer", "AutoIndex", "WACI")
#let variants = ("WACI", "WACI-no-frequency", "WACI-no-esr", "WACI-no-budget", "WACI-no-write-penalty")
#let labels = ("Full WACI", "No frequency", "No ESR", "No budget", "No penalty")

#let fixed(value, places) = {
  let n = str(int(calc.round(value * calc.pow(10, places))))
  let padded = "0" * calc.max(0, places + 1 - n.len()) + n
  padded.slice(0, -places) + "." + padded.slice(-places)
}
#let pair(metric, p: 3) = {
  let avg = fixed(metric.mean, p)
  let sd = fixed(metric.sample_sd, p)
  [#avg ± #sd]
}
#let header(number, title) = {
  align(center)[#text(size: 9pt)[TABLE #number] #linebreak()
    #text(size: 8.5pt)[#upper(title)]]
  v(2pt)
}
#let format-table(widths, cells) = {
  table(
    columns: widths, align: (x, y) => if x == 0 { left } else { right },
    stroke: none, inset: (x: 2pt, y: 2.2pt),
    table.hline(stroke: .7pt), ..cells, table.hline(stroke: .7pt)
  )
}
#let group(mix, count, data: main) = {
  let ids = data.at(mix).operation_counts
  let reads = ids.pairs().filter(x => x.first().starts-with("Q")).map(x => x.last()).sum()
  let writes = ids.pairs().filter(x => x.first().starts-with("W")).map(x => x.last()).sum()
  table.cell(colspan: count, fill: luma(240))[
    *#(upper(mix.first()) + mix.slice(1))* #h(4pt) #reads reads and #writes writes per run
  ]
}
#let performance(data: main, number: "I", size: "100,000") = {
  header(number, "Latency and throughput at " + size + " bookings")
  let cells = ([*Method*], [*Mean (ms)*], [*p95 (ms)*], [*Rate (ops/s)*], table.hline(stroke: .4pt))
  for mix in mixes {
    cells.push(group(mix, 4, data: data))
    for (i, key) in methods.enumerate() {
      let m = data.at(mix).methods.at(key)
      cells += (names.at(i), pair(m.latency_ms), pair(m.p95_ms), pair(m.throughput_ops_s, p: 1))
    }
  }
  format-table((.76fr, 1.08fr, 1.08fr, 1fr), cells)
  [Each cell gives the mean ± sample SD of three runs. Each p95 is the 95th percentile of 4,000 operation times in one run.]
}
#let cost() = {
  header("II", "Extra indexes, build time and write latency")
  let cells = ([*Method*], [*Indexes*], [*MB*], [*Build (s)*], [*Write (ms)*], table.hline(stroke: .4pt))
  for mix in mixes {
    cells.push(group(mix, 5))
    for (i, key) in methods.enumerate() {
      let m = main.at(mix).methods.at(key)
      assert(m.extra_index_mb.sample_sd == 0)
      let build = if m.index_count == 0 { [—] } else { pair(m.build_s) }
      cells += (names.at(i), str(m.index_count), fixed(m.extra_index_mb.mean, 3), build, pair(m.write_ms, p: 4))
    }
  }
  format-table((.8fr, .59fr, .54fr, .96fr, 1.1fr), cells)
  [Counts and sizes exclude both permanent indexes and were identical across repeats. Build and write times show mean ± sample SD. One MB equals 1,000,000 bytes.]
}
#let ablations() = {
  header("III", "Ablation latency per operation (ms)")
  let cells = ([*Variant*], [*Read-heavy*], [*Mixed*], [*Write-heavy*], table.hline(stroke: .4pt))
  for (i, key) in variants.enumerate() {
    cells.push(labels.at(i))
    for mix in mixes {
      let m = local.at(mix).methods.at(key)
      let same = i > 0 and m.same_indexes_as_full
      cells.push([#pair(m.latency_ms)#if same [#super[†]]])
    }
    if i == 0 { cells.push(table.hline(stroke: .3pt)) }
  }
  format-table((1fr, 1.1fr, 1.1fr, 1.1fr), cells)
  [Values give mean ± sample SD across three runs. Full WACI uses separate controls for this study. A dagger (†) marks the same indexes as the control. Timing differences in these cells reflect run variation.]
}
#let larger-cost() = {
  header("VI", "Extra index costs at 500k and 1M bookings")
  let cells = ([*Method*], [*Count*], [*Size (MB)*], [*Build (s)*], [*Write (ms)*], table.hline(stroke: .4pt))
  for (size, data) in (("500k", medium), ("1M", large)) {
    for mix in mixes {
      cells.push(table.cell(colspan: 5, fill: luma(240))[*#size bookings · #mix*])
      for (i, key) in methods.enumerate() {
        let m = data.at(mix).methods.at(key)
        let build = if m.index_count == 0 { [—] } else { pair(m.build_s, p: 2) }
        let mb = if m.extra_index_mb.sample_sd == 0 { fixed(m.extra_index_mb.mean, 2) } else { pair(m.extra_index_mb, p: 2) }
        cells += (names.at(i), str(m.index_count), mb, build, pair(m.write_ms))
      }
    }
  }
  format-table((.78fr, .46fr, .95fr, .92fr, 1fr), cells)
  [Mean ± sample SD across three runs. Sizes without SD were constant. At 500k read-heavy, MongoDB reported 0.004 MB for Mindexer’s bookingDate index once and 5.509 MB twice. All three values are included.]
}
#let render(n) = block(width: 100%)[
  #set text(font: "Libertinus Serif", size: 8.3pt)
  #set par(leading: 2pt, spacing: 3pt)
  #set block(above: 2pt, below: 3pt)
  #if n == 4 { performance(data: medium, number: "IV", size: "500,000") } else if n == 5 { performance(data: large, number: "V", size: "1,000,000") } else if n == 6 { larger-cost() } else { (performance, cost, ablations).at(n - 1)() }
]
#set page(width: 3.5in, height: auto, margin: (x: 0pt, y: 2pt), fill: white)
#if "table" in sys.inputs { render(int(sys.inputs.table)) }
