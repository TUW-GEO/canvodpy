// Distributed runs on one store (ADR 0029): the checks at start, the claim
// branches, and each unit's session that commits onto main.
// Shown in docs/guides/s3.md. Render both SVGs with `just diagrams`.
// Fonts: Space Grotesk and Fira Mono, as on the docs site; the fallbacks
// keep it renderable without them.

#let dark = sys.inputs.at("theme", default: "light") == "dark"
#let pick(l, d) = if dark { d } else { l }

#let ink = pick(rgb("#183128"), rgb("#E1E6B9"))
#let muted = pick(rgb("#4b5f50"), rgb("#a9b59a"))
#let bg = pick(rgb("#E1E6B9"), rgb("#0d0d0d"))  // the docs page (canvod-nordic.css --bg)
#let panel = pick(rgb("#f3f5e6"), rgb("#1c1f1c"))
#let main-c = pick(rgb("#375D3B"), rgb("#ABC8A4"))
#let wall-c = pick(rgb("#5D7D5B"), rgb("#4a6449"))
#let lane-c = pick(rgb("#b9c2b0"), rgb("#3d443d"))
// Muted, colorblind-distinct hues that sit with the docs' green.
#let c-ws = pick(rgb("#3B7EA1"), rgb("#7FB8D6"))
#let c-lap = pick(rgb("#B07A1E"), rgb("#E0B25A"))
#let c-srv = pick(rgb("#8E5B8C"), rgb("#C79AC5"))
#let c-no = pick(rgb("#B5482F"), rgb("#E07A5F"))

#let preview = sys.inputs.at("preview", default: "") != ""
#set page(width: 960pt, height: 372pt, margin: 0pt,
  fill: if preview { bg } else { none })
#set text(font: ("Space Grotesk", "DejaVu Sans"), size: 10pt, fill: ink)
#show raw: set text(font: ("Fira Mono", "DejaVu Sans Mono"), size: 0.95em)

#let at(x, y, body) = place(top + left, dx: x, dy: y, body)
#let mid(x, y, body) = context {
  let s = measure(body)
  place(top + left, dx: x - s.width / 2, dy: y - s.height / 2, body)
}
#let seg(x0, y0, x1, y1, stroke) = place(top + left,
  line(start: (x0, y0), end: (x1, y1), stroke: stroke))
#let arrow(x0, x1, y, color) = {
  seg(x0, y, x1 - 6pt, y, 1.3pt + color)
  place(top + left, polygon(fill: color,
    (x1, y), (x1 - 7pt, y - 4pt), (x1 - 7pt, y + 4pt)))
}
#let dot(x, y, fill, r: 5pt, stroke: none) = place(top + left,
  dx: x - r, dy: y - r, circle(radius: r, fill: fill, stroke: stroke))
#let ring(x, y, color) = dot(x, y, panel, r: 5.5pt, stroke: 2pt + color)
#let beat(x, y, color) = mid(x, y, text(fill: color, size: 10pt)[♥])
#let cross(x, y, color, size: 14pt) = mid(x, y,
  text(font: "DejaVu Sans", fill: color, size: size, weight: "bold")[✕])

// ---------------------------------------------------------------- layout
#let lane = (ws: 58pt, lap: 106pt, srv: 154pt)
#let y-main = 236pt
#let row-up = 204pt     // data writes above main
#let row-dn1 = 270pt    // data writes below main
#let row-dn2 = 302pt
#let y-old = 238pt
#let y-lab = 290pt
#let wall-x = 172pt
#let wall-w = 26pt
#let store-x = 300pt

// ---------------------------------------------------------------- the store
#at(store-x, 12pt, rect(width: 960pt - store-x - 12pt, height: 314pt,
  radius: 6pt, fill: panel, stroke: 1pt + muted.transparentize(50%)))
#at(store-x + 10pt, 18pt, text(weight: "bold", size: 11pt)[store])

// main
#seg(store-x + 14pt, y-main, 936pt, y-main, 4pt + main-c)
#place(top + left, polygon(fill: main-c,
  (944pt, y-main), (934pt, y-main - 6pt), (934pt, y-main + 6pt)))
#dot(store-x + 26pt, y-main, main-c, r: 6pt)
#at(store-x + 14pt, y-main + 10pt, text(weight: "bold")[`main`])

// claim branches: created once from main's first snapshot, never merged
#for (i, y) in (lane.ws, lane.lap, lane.srv).enumerate() {
  let x0 = store-x + 26pt
  let x1 = store-x + 60pt + i * 8pt
  place(top + left, curve(stroke: 2pt + lane-c,
    curve.move((x0, y-main)),
    curve.cubic((x0 + 4pt, y-main - 40pt), (x1 - 24pt, y), (x1, y))))
  seg(x1, y, 936pt, y, 2pt + lane-c)
}
#let lane-label(y, body) = at(store-x + 100pt, y + 7pt, text(size: 8pt, fill: muted, body))
#lane-label(lane.ws, [`claims/beech_01`])
#lane-label(lane.lap, [`claims/spruce_01`])
#lane-label(lane.srv, [`claims/open_sky_01`])

// a machine's hold of a claim: only empty commits (claim, heartbeats, release)
#let hold(x0, x1, y, color, beats, released: true) = {
  dot(x0, y, color, r: 6pt)
  for b in beats { beat(b, y - 11pt, color) }
  if released { ring(x1, y, color) }
}
#let shield(x, y) = {
  place(top + left, dx: x - 7pt, dy: y - 8pt, polygon(fill: main-c,
    (0pt, 0pt), (14pt, 0pt), (14pt, 8pt), (7pt, 16pt), (0pt, 8pt)))
  mid(x, y - 1.5pt, text(fill: bg, size: 7.5pt, weight: "bold")[✓])
}
// a unit's data write: an Icechunk session, not a branch. It reads the tip of
// main and commits onto it after the checks.
#let write(x0, x1, row, color, merged: true) = {
  let bend = 22pt
  let st = (paint: color, thickness: 2.4pt, dash: (6pt, 3.5pt))
  place(top + left, curve(stroke: st,
    curve.move((x0, y-main)),
    curve.cubic((x0 + 8pt, y-main), (x0 + bend - 8pt, row), (x0 + bend, row))))
  if merged {
    seg(x0 + bend, row, x1 - bend, row, st)
    place(top + left, curve(stroke: st,
      curve.move((x1 - bend, row)),
      curve.cubic((x1 - bend + 8pt, row), (x1 - 8pt, y-main), (x1, y-main))))
    shield(x1 - bend - 6pt, row)
    dot(x1, y-main, main-c, r: 6pt)
    dot(x1, y-main, color, r: 2.8pt)
  } else {
    seg(x0 + bend, row, x1, row, st)
    cross(x1 + 8pt, row, color, size: 11pt)
  }
  dot(x0, y-main, main-c, r: 3.5pt)
}

// workstation on beech_01: dies; its write is lost
#hold(400pt, 470pt, lane.ws, c-ws, (425pt, 450pt), released: false)
#cross(482pt, lane.ws, c-ws)
#write(400pt, 466pt, row-dn2, c-ws, merged: false)
#seg(494pt, lane.ws, 700pt, lane.ws, (paint: muted, thickness: 1.2pt, dash: "dotted"))
#mid(597pt, lane.ws - 11pt, text(size: 8.5pt, fill: muted)[no heartbeat: stale])

// laptop on spruce_01: two units on the same claim branch
#hold(414pt, 498pt, lane.lap, c-lap, (440pt, 470pt))
#write(414pt, 498pt, row-up, c-lap)
#hold(580pt, 640pt, lane.lap, c-lap, (610pt,))
#write(580pt, 640pt, row-up, c-lap)

// server on open_sky_01, then takes over beech_01
#hold(430pt, 560pt, lane.srv, c-srv, (465pt, 500pt, 535pt))
#write(430pt, 560pt, row-dn1, c-srv)
#place(top + left, curve(stroke: (paint: c-srv, thickness: 1.2pt, dash: "dotted"),
  curve.move((568pt, lane.srv)),
  curve.cubic((690pt, lane.srv), (660pt, lane.ws + 30pt), (704pt, lane.ws + 4pt))))
#hold(712pt, 836pt, lane.ws, c-srv, (752pt, 794pt))
#write(712pt, 836pt, row-dn1, c-srv)

// ---------------------------------------------------------------- machines
#let machine(y, name, ver, color) = at(14pt, y - 17pt, box(width: 106pt,
  height: 34pt, radius: 4pt, fill: panel, stroke: 1.4pt + color, inset: (x: 8pt),
  align(horizon, stack(spacing: 3pt,
    text(weight: "bold")[#raw(name)], text(size: 8.5pt, fill: muted)[#ver]))))
#at(14pt, 14pt, text(weight: "bold", size: 11pt)[machines])
#machine(lane.ws, "workstation", "canvodpy 2.0.0", c-ws)
#machine(lane.lap, "laptop", "canvodpy 2.0.0", c-lap)
#machine(lane.srv, "server", "canvodpy 2.0.0", c-srv)
#machine(y-old, "old-laptop", "canvodpy 1.1.0", c-no)
#machine(y-lab, "lab-pc", "2.0.0, other grid", c-no)

// ---------------------------------------------------------------- the wall
#let doors = (lane.ws, lane.lap, lane.srv)
#let brick-h = 10pt
#{
  let y = 34pt
  let row = 0
  while y < 322pt {
    let open = doors.any(d => y + brick-h > d - 9pt and y < d + 9pt)
    if not open {
      let off = if calc.rem(row, 2) == 0 { 0pt } else { wall-w / 2 }
      for x0 in (wall-x - off, wall-x - off + wall-w, wall-x - off + 2 * wall-w) {
        let a = calc.max(x0, wall-x)
        let b = calc.min(x0 + wall-w, wall-x + wall-w)
        if b > a {
          at(a, y, rect(width: b - a, height: brick-h, fill: wall-c, stroke: 0.8pt + bg))
        }
      }
    }
    y += brick-h
    row += 1
  }
}
#mid(wall-x + wall-w / 2, 22pt, text(weight: "bold", size: 11pt)[gate])

// through the doors, straight to the claim
#for (y, c, x) in ((lane.ws, c-ws, 394pt), (lane.lap, c-lap, 408pt), (lane.srv, c-srv, 424pt)) {
  arrow(120pt, x, y, c)
  mid(wall-x + wall-w + 12pt, y - 9pt, text(fill: c, weight: "bold", size: 10pt)[✓])
}
// rejected at the wall
#for (y, why) in ((y-old, [wrong version]), (y-lab, [wrong grid])) {
  arrow(120pt, wall-x - 2pt, y, c-no)
  dot(wall-x + wall-w / 2, y, bg, r: 8pt)
  cross(wall-x + wall-w / 2, y, c-no)
  at(wall-x + wall-w + 10pt, y - 12pt, text(size: 9pt, fill: c-no)[*rejected* \ #why])
}

// ---------------------------------------------------------------- legend
#let mini-shield = box(width: 10pt, height: 11pt, polygon(fill: main-c,
  (0pt, 0pt), (10pt, 0pt), (10pt, 6pt), (5pt, 11pt), (0pt, 6pt)))
#let key(sym, label) = box(height: 12pt, align(horizon,
  stack(dir: ltr, spacing: 5pt, sym, text(size: 8.5pt, fill: muted)[#label])))
#at(14pt, 346pt, stack(dir: ltr, spacing: 15pt,
  key(box(width: 16pt, height: 3pt, fill: lane-c), [claim branch, never merged]),
  key(text(fill: ink)[●], [claim]),
  key(text(fill: ink)[♥], [heartbeat]),
  key(text(fill: ink)[○], [release]),
  key(box(width: 18pt, height: 3pt, line(length: 18pt, stroke: (paint: ink, thickness: 2.4pt, dash: (6pt, 3.5pt)))), [session: data write, not a branch]),
  key(mini-shield, [store checks, then commit]),
  key(text(font: "DejaVu Sans", fill: ink)[✕], [machine dies, write lost]),
))
