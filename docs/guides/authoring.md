# Authoring diagrams

## Source and configuration

Put Typst code in a Markdown fence, or leave the fence body empty and point
`src` at a `.typ` file:

````markdown
```typst src="diagrams/sensor.typ" alt="Sensor sends readings to a dashboard" downloads="pdf"
```
````

In `zensical.toml`, add the optional settings under `[project.extra.typst]`:

```toml
[project.extra.typst]
preamble = "diagrams/preamble.typ"
format = "svg-outlined"
dpi = 192
# downloads = ["pdf"]
# params = { deployment = "bench" }
# inputs = ["diagrams/calibration.json"]
```

- In config and fence attributes, paths are relative to the config's
  directory, even on nested pages. Inside Typst, `import`, `read` and `image`
  resolve relative to the entry file (the Markdown file for an inline fence);
  a leading `/` inside Typst means the project root.
- Fence attributes `format`, `preamble`, `dpi` and `downloads` override
  project settings. Quote values containing spaces. Use a TOML array for
  default downloads, a comma-separated list on a fence, or `downloads=""`
  to suppress inherited downloads. Only requested variants are built.
- `caption` and `alt` are plain text. Alt text defaults to the caption or
  “Typst diagram”. Use `alt=""` for a decorative image. Each result is a
  `<figure class="typst">`; a nonblank caption adds a `<figcaption>`. Download
  links appear in the caption or, without one, in `<div class="typst-downloads">`.
- `params` passes string values to `sys.inputs`. The key `layer` is reserved
  for editable SVG. Use `inputs` to watch and hash additional files for every
  diagram. Typst imports, images and files read by Typst are also discovered
  automatically.
- Keep figures to a single page, usually with automatic page size. Use a
  longer outer Markdown fence when showing a literal Typst fence.

## Shared preambles

Preambles are ordinary Typst files, prepended in the order given to each
figure's entry point, not to its imports. Use project-rooted or package
imports in a shared preamble so it works on pages at any depth.

This site's preamble sets automatic page size and imports CeTZ:

```text
#set page(width: auto, height: auto, margin: 0pt)
#import "@preview/cetz:0.5.3": canvas, draw
#let accent = rgb("#185875")
```

Set `preamble` to one file, an ordered list of files, or `[]` (no preamble).
You can also load Python package resources, for example
`preamble = ["package:my_styles/base.typ", "diagrams/preamble.typ"]`.

- Omit `preamble` on a fence to inherit the project default.
- Set a file or a comma-separated list on the fence to replace the whole
  default list.
- Set `preamble=""` on a fence to opt out entirely.

Preambles apply to inline and file-backed figures, including their downloads.
Set diagram styles in Typst; the Zensical theme is independent.
