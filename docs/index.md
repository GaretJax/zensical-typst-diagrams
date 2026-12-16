# Zensical Typst Diagrams

Render Typst and CeTZ diagrams when you build a Zensical site. Use the
`zensical-typst-diagrams` wrapper for building and live preview. The wrapper
renders figures into static assets and gives Zensical a staged copy of the
Markdown; it does not modify your source pages or configuration.

## A first diagram

```typst alt="A sensor sends readings to a dashboard" caption="Measurement path"
*Sensor* #sym.arrow.r Dashboard
```

The figure above comes from this Markdown:

````markdown
```typst alt="A sensor sends readings to a dashboard" caption="Measurement path"
*Sensor* #sym.arrow.r Dashboard
```
````

This site uses a [shared preamble](guides/authoring.md#shared-preambles) to
set the page size and import CeTZ. For a stand-alone fence without a preamble,
start the fence body with `#set page(width: auto, height: auto, margin: 0pt)`.

## Use it in your docset

Install the package in the Python environment that runs Zensical. After the
first PyPI release you can use `uv add --group docs zensical-typst-diagrams`;
for a checkout, use
`uv add --group docs --editable /path/to/zensical-typst-diagrams` instead.

Use `uv run --group docs zensical-typst-diagrams build --strict` to build, or
`uv run --group docs zensical-typst-diagrams serve` to preview. Pass
`-f path/to/zensical.toml` to select a config from another directory.

## A file-backed diagram

This CeTZ diagram uses an empty fence body with `src="diagrams/sensor.typ"`.
The fence uses outlined SVG for display and adds a PDF download.

```typst src="diagrams/sensor.typ" alt="Sensor sends readings to a dashboard" caption="Sensor to dashboard" downloads="pdf"
```

See [authoring diagrams](guides/authoring.md) for configuration and
[output formats](guides/formats.md) for editable SVG and raster examples.
