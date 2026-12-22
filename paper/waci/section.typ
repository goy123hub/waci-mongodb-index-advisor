#set page(width: 7.55in, height: auto, margin: 11pt, fill: white)
#set text(font: "Libertinus Serif", size: 10pt)
#set par(justify: true, leading: 3pt)
#text(style: "italic", size: 11pt)[D. WACI Design]
#v(5pt)
#grid(columns: (3.5in, 3.5in), column-gutter: 17pt,
  [
    WACI recommends extra indexes for a MongoDB booking collection under a storage budget. It profiles 4,000 training operations with the two permanent indexes in place. Each query shape retains the filter fields, operators and sort directions. Its weight is its share of all reads. Fig. 1 shows how the measurements enter the selection procedure in Algorithm 1.
    #v(9pt)
    #image("algorithm.pdf", width: 100%)
    #v(9pt)
    For Q7, WACI places the equality fields #emph[city], #emph[roomType] and #emph[numGuests] before the sort field #emph[price]. For Q4, it orders the two ranges by the fraction of bookings each matches within a city, averaged using the workload’s city probabilities. The smaller fraction comes first. If a candidate exceeds the remaining budget, WACI skips it and considers the next candidate in score order.
    #v(6pt)
    WACI samples fresh data without replacement using seed 2104. It replays training filters from seed 2103 and counts matching documents with #emph[explain()] before Q6 groups the results or Q7 limits them to 20. Repeated filters contribute once per occurrence. The timed workload uses a separate seed, 2102.
  ],
  [
    #image("overview.pdf", width: 100%)
    #v(4pt)
    #text(size: 8.5pt)[Fig. 1. WACI combines workload counts with sample estimates to rank candidate indexes and select a set within the storage budget.]
    #v(9pt)
    WACI uses MongoDB’s #raw("$collStats") to measure each trial index in bytes. It multiplies this size by $N slash n$ to estimate storage on the full collection. The budget excludes the permanent #raw("_id") index and the unique key on #emph[hotelNo], #emph[guestNo] and #emph[dateFrom].
    #v(6pt)
    Each insert affects every index. Cancellations affect status indexes. Every checkout changes status, and an open checkout also changes #emph[dateTo] and #emph[totalPrice]. WACI counts each affected index once per write. We set $lambda = 5$ for the 4,000-operation training workload.
    #v(6pt)
    The default benefit model assumes a full scan before indexing. It can overstate savings for Q2 and Q5 because the permanent unique index already supports hotel lookups. The score estimates read savings per megabyte after the write penalty. It does not predict elapsed time.
  ]
)
