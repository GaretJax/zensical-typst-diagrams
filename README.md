# Zensical Typst Diagrams

Render Typst diagrams in Zensical. Write an inline `typst` fence or reference a
`.typ` file; the site gets a static image, an optional caption and optional
download links. No browser renderer, system Typst installation or external
image converter is required.

Use **outlined SVG** for consistent appearance. **Editable SVG** keeps labels
selectable; PDF, PNG, lossless WebP and JPEG exports are also available.

## Installation

Python 3.11+ is required. The pinned Typst runtime targets Linux and macOS
on x86-64 and ARM64. The first build downloads and verifies the runtime;
subsequent builds can run offline.

Once the package is published, add it to your docset's Python environment:

```sh
uv add --group docs zensical-typst-diagrams
```

For a local docset before the first release, use
`uv add --group docs --editable /path/to/zensical-typst-diagrams` instead.

Add a fence to a Markdown page in an existing Zensical docset:

````markdown
```typst alt="Sensor reports to a dashboard"
#set page(width: auto, height: auto, margin: 4pt)
*Sensor* #sym.arrow.r Dashboard
```
````

Build or preview with the wrapper in place of the bare `zensical` command:

```sh
uv run --group docs zensical-typst-diagrams build --strict
uv run --group docs zensical-typst-diagrams serve
```

## Documentation and examples

Browse the [live docs and diagram examples][site], or run `make docs` to build
locally and `make serve` to preview the site with live reload.

- [Getting started](docs/index.md) and [authoring diagrams](docs/guides/authoring.md)
- [Format examples and standalone exports](docs/guides/formats.md)
- [Runtime, CI and offline builds](docs/guides/runtime.md)
- [Contributing](CONTRIBUTING.md) and [Changelog](CHANGELOG.md)

[MIT license](LICENSE).

[site]: https://garetjax.github.io/zensical-typst-diagrams/
