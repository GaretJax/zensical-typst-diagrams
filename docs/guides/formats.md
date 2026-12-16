# Output formats

| Format | Result |
| --- | --- |
| `svg-outlined` | Default. Typst SVG with outlined labels; it needs no viewer fonts. |
| `svg` | Native SVG geometry and selectable labels. Use the label helpers below. |
| `pdf` | Single-page Typst PDF. As the primary format it appears as a download link. |
| `png` | Native Typst raster at 36–600 DPI (default 192). |
| `webp` | Lossless, transparent WebP converted from the PNG. |
| `jpeg` | JPEG on white, quality 95. `jpg` is also accepted. |

Add `downloads="pdf"` to an image for a printable version. Increasing DPI
changes raster detail, not the intended CSS width. Vector exports ignore DPI.

## Editable SVG

```typst src="diagrams/queue.typ" preamble="" format="svg" alt="Producer sends a job through a queue to a worker" downloads="svg-outlined,pdf"
```

Use the bundled helpers from `@local/diagram:0.1.0` for **every** label.
A plain Typst text element renders as glyph outlines that the editable
geometry pass cannot recover as text.

````markdown
```typst format="svg" preamble="" alt="Sensor sends a reading"
#import "@local/diagram:0.1.0": sheet, txt, wire
#set page(width: auto, height: auto, margin: 0pt)
#sheet(420, 100, {
  txt(20, 58, "Sensor", bold: true)
  wire("direct", (130, 50), (290, 50))
  txt(310, 58, "Dashboard")
})
```
````

`sheet` uses a top-left origin with positive y down; one drawing unit is
0.5 pt. `txt` positions an absolute baseline and accepts `align: "start"`,
`"middle"` or `"end"`. Give `txt` or `caption` an `angle` to rotate a label
about that baseline anchor (positive angles are counterclockwise).
The first label provides the title of the editable SVG.

Native Typst exports use fonts embedded in the pinned compiler. The helpers
default to Libertinus Serif for labels and DejaVu Sans Mono for code. Editable
SVG uses the viewer's generic `serif` and `monospace` instead, with no embedded
font files. Text remains selectable, but its appearance and metrics can vary
between viewers. Use outlined SVG for a consistent appearance.

Keep labels single-line and geometry independent of the label measurements.
Use the explicit angle option rather than enclosing transforms or clipping.
Rich text, math and arbitrary positioned glyphs aren't supported as editable
labels. If the editable render rejects a figure, request outlined SVG instead.

## Raster output

```typst src="diagrams/sensor.typ" format="webp" alt="Sensor sends readings to a dashboard (WebP)"
```

```typst src="diagrams/sensor.typ" format="png" downloads="jpeg" alt="Sensor sends readings to a dashboard (PNG)"
```

## Standalone exports

The CLI and Python API also work without a Zensical config. From this
checkout, render the queue diagram with:

```sh
uv run --locked zensical-typst-diagrams render diagrams/queue.typ --mode all --out build
```

This produces `build/diagrams/queue.svg`, `queue-outlined.svg` and `queue.pdf`.
`all` means the three vector modes. Otherwise choose one format; omitting
`--mode` selects outlined SVG. Pass `--root` to select another project
directory, and repeat `--preamble` to set an ordered list of preambles.

```python
from pathlib import Path
from zensical_typst_diagrams.render import render

svg = render(
    "diagrams/queue.typ",
    root=Path("."),
    runtime=Path(".artifacts/runtime"),
    mode="svg",
)
```

The one-off function returns bytes; provision that runtime directory using
`setup` first (see [runtime setup](runtime.md)). For multiple exports, reuse
`Runtime` and `Renderer(root, runtime, cache)`. `Renderer.render()` returns
a cached path, and `renderer.dependencies` lists project files for watching.
