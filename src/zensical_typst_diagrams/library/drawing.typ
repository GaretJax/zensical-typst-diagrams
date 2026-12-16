#import "@preview/cetz:0.5.3": canvas, draw
#import "icons.typ": icons

// Neutral defaults for standalone drawings. Preambles can bind different
// arguments to the same helpers with Typst's .with(...).
#let unit = 0.5pt
#let serif = "Libertinus Serif"
#let mono = "DejaVu Sans Mono"
#let ink = rgb("#151b21")
#let edge = rgb("#53606a")
#let rule = rgb("#89959c")
#let blue = rgb("#214f73")
#let wire-strokes(
  direct: ink,
  management: ink,
  artifact: ink,
  traffic: blue,
) = (
  direct: (paint: direct, thickness: 1.65pt),
  management: (paint: management, thickness: 1.1pt, dash: (5pt, 3pt)),
  artifact: (paint: artifact, thickness: 1.1pt, dash: (1.1pt, 2pt)),
  traffic: (paint: traffic, thickness: 1.1pt),
)
#let wires = wire-strokes()

// Use a top-left origin. Absolute positions keep the SVG overlay in registration.
#let pt(p) = (p.first(), -p.last())
#let sheet(w, h, body) = canvas(length: unit, {
  draw.rect((0, 0), (w, -h), fill: white, stroke: none)
  body
})
#let bounds(x, y, w, h) = (
  x: x,
  y: y,
  w: w,
  h: h,
  cx: x + w / 2,
  cy: y + h / 2,
  right: x + w,
  bottom: y + h,
)
#let panel(
  b,
  fill: white,
  color: edge,
  width: 0.8pt,
  radius: 0,
  rounded: true,
) = {
  let stroke = if color != none { (paint: color, thickness: width) }
  draw.rect(
    (b.x, -b.y),
    (b.right, -b.bottom),
    fill: fill,
    stroke: stroke,
    radius: if rounded { radius } else { 0 },
  )
}
#let segment(a, b, color: rule, width: 0.6pt) = {
  draw.line(pt(a), pt(b), stroke: (paint: color, thickness: width))
}
#let txt(
  x,
  y,
  s,
  size: 11.5,
  font: serif,
  color: ink,
  bold: false,
  align: "start",
  angle: 0deg,
  code: false,
) = {
  if sys.inputs.at("layer", default: "full") == "geometry" { return () }
  let family = if code { mono } else { font }
  let weight = if bold { 700 } else { 400 }
  let data = (
    schema: "zensical.typst-diagrams.label.v1",
    label: s,
    x: x * unit / 1pt,
    y: y * unit / 1pt,
    anchor: align,
    angle: angle.deg(),
    weight: weight,
    size: size,
    fill: color.to-hex(),
    mono: code,
  )
  let anchor = (start: "base-west", middle: "base", end: "base-east").at(align)
  let label = text(
    font: family,
    weight: weight,
    size: size * 1pt,
    fill: color,
    s,
  )
  draw.content(
    (x, -y),
    metadata(data) + label,
    anchor: anchor,
    angle: angle,
    padding: 0,
  )
}
#let icon(key, x, y, side, color: blue) = {
  let xml = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
  xml += "<path fill='none' stroke='" + color.to-hex() + "' stroke-width='1.8' "
  xml += (
    "stroke-linejoin='round' stroke-linecap='round' d='"
      + icons.at(key)
      + "'/></svg>"
  )
  draw.content(
    (x, -y),
    image(bytes(xml), format: "svg", width: side * unit),
    padding: 0,
    anchor: "center",
  )
}

// Arrowhead orientation follows the terminal segment, including elbow connectors.
#let tip(p, q, open, color) = {
  let (x, y) = p
  let dx = q.first() - x
  let dy = q.last() - y
  let d = calc.sqrt(dx * dx + dy * dy)
  let (u, v) = (dx / d, dy / d)
  let at(a, b) = pt((x + a * u - b * v, y + a * v + b * u))
  let head = draw.line(
    at(if open { 2 } else { 0 }, 0),
    at(12, -5.4),
    at(12, 5.4),
    close: true,
    fill: if open { white } else { color },
    stroke: if open { (paint: color, thickness: 1pt) } else { none },
  )
  ((x + 11 * u, y + 11 * v), head)
}
#let wire(kind, a, b, both: false, via: (), strokes: wires) = {
  let style = strokes.at(kind)
  let points = (a,) + via + (b,)
  let heads = ()
  for i in (if both { (0, -1) } else { (-1,) }) {
    let (stem, head) = tip(
      points.at(i),
      points.at(if i == 0 { 1 } else { -2 }),
      kind == "traffic",
      style.paint,
    )
    points.at(i) = stem
    heads += head
  }
  draw.line(..points.map(pt), stroke: style)
  heads
}
#let caption(
  x,
  y,
  s,
  kind: "management",
  anchor: "middle",
  angle: 0deg,
  strokes: wires,
) = {
  txt(
    x,
    y,
    s,
    size: 9.7,
    color: strokes.at(kind).paint,
    code: true,
    align: anchor,
    angle: angle,
  )
}
#let vertical(
  b,
  lower,
  label,
  kind: "management",
  up: false,
  left: false,
  strokes: wires,
) = {
  let a = (b.cx, b.bottom)
  let z = (b.cx, lower.y)
  if up {
    wire(kind, z, a, strokes: strokes)
  } else {
    wire(kind, a, z, both: true, strokes: strokes)
  }
  caption(
    b.cx + (if left { -10 } else { 10 }),
    (b.bottom + lower.y) / 2 + 6,
    label,
    kind: kind,
    strokes: strokes,
    anchor: if left { "end" } else { "start" },
  )
}
