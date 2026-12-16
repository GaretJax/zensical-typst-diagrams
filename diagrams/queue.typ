// The bundled label helpers keep text selectable in editable SVG.
#import "@local/diagram:0.1.0": bounds, panel, sheet, txt, wire
#set page(width: auto, height: auto, margin: 0pt)

#sheet(480, 160, {
  txt(20, 35, "Job queue", bold: true)
  let row = 60
  for (x, label) in ((20, "Producer"), (190, "Queue"), (360, "Worker")) {
    let box = bounds(x, row, 100, 55)
    panel(box, fill: rgb("#e6f3f7"), radius: 4pt)
    txt(box.cx, 96, label, align: "middle", size: 10)
  }
  wire("direct", (126, 87), (183, 87))
  wire("direct", (296, 87), (353, 87))
  txt(240, 144, "jobs.enqueue()", code: true, align: "middle", size: 9)
})
