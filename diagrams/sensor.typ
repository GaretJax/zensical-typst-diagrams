// This source uses canvas, draw, and accent from preamble.typ.
#canvas({
  import draw: *
  rect((0, 0), (2, 0.8), fill: rgb("#e6f3f7"), stroke: accent)
  content((1, 0.4), [Sensor])
  line((2.18, 0.4), (3.42, 0.4), mark: (end: ">"), stroke: accent)
  rect((3.6, 0), (5.8, 0.8), fill: rgb("#e6f3f7"), stroke: accent)
  content((4.7, 0.4), [Dashboard])
})
