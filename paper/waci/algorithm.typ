#set page(width: 3.5in, height: auto, margin: (x: 1pt, y: 2pt), fill: white)
#set text(font: "Libertinus Serif", size: 9.5pt)
#set par(leading: 2.2pt, spacing: 0pt)
#let rule(weight) = block(width: 100%, height: weight, fill: black)
#let step(n, level, body) = grid(
  columns: (12pt, 1fr), column-gutter: 6pt,
  align: (right + top, left + top),
  text(size: 8pt, fill: luma(30%))[#n],
  pad(left: level * 10pt, body),
)
#rule(0.95pt)
#v(4pt)
#text(size: 10.5pt)[*Algorithm 1* #h(4pt) WACI index selection]
#v(4pt)
#rule(0.5pt)
#v(5pt)
*Input* #h(3pt) Training workload $T$, $N$ bookings, logical data size $D$\
#h(26pt) in bytes, write weight $lambda$.
#v(2pt)
*Output* #h(2pt) Set $A$ of recommended extra indexes.
#v(5pt)
#rule(0.4pt)
#v(5pt)
#set block(spacing: 3.6pt)
#step(1, 0)[Profile $T$ with only the two permanent indexes.]
#step(2, 0)[Count reads $c_q$ per shape $q$ and writes by type.]
#step(3, 0)[Set $f_q arrow.l c_q slash R$, where $R$ is the total read count.]
#step(4, 0)[Build ESR key patterns from the query shapes.]
#step(5, 0)[Merge duplicate and prefix keys into candidates $C$.]
#step(6, 0)[Assign each shape once to its retained candidate.]
#step(7, 0)[Draw a random 10% sample of $n$ fresh bookings.]
#step(8, 0)[*for each* shape $q$ *do*]
#step(9, 1)[$s_q arrow.l$ mean sample fraction matching a filter of $q$]
#step(10, 0)[*for each* candidate $i in C$ *do*]
#step(11, 1)[$b_i arrow.l$ sample index size in bytes $times (N slash n)$]
#step(12, 1)[$G_i arrow.l sum_(q in Q_i) f_q N (1 - s_q)$]
#step(13, 1)[$w_i arrow.l$ number of writes affecting $i$]
#step(14, 1)[$r_i arrow.l (G_i - lambda w_i) slash (b_i slash 10^6)$]
#step(15, 0)[$A arrow.l emptyset quad B arrow.l floor(0.20 D)$]
#step(16, 0)[*for each* $i in C$ in descending order of $r_i$ *do*]
#step(17, 1)[*if* $r_i > 0$ *and* $b_i lt.eq B$ *then*]
#step(18, 2)[$A arrow.l A union {i} quad B arrow.l B - b_i$]
#step(19, 0)[*return* $A$]
#v(4pt)
#rule(0.95pt)
#v(4pt)
#text(size: 8.5pt)[$Q_i$ denotes the shapes assigned to candidate $i$. Break score ties by smaller size, then by query identifier.]
