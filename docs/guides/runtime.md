# Runtime and CI

The runtime lock pins Typst 0.15.1, CeTZ 0.5.3 and oxifmt 1.0.0. The wheel does
not ship the compiler, registry packages or separate fonts. Typst uses the
fonts embedded in the pinned compiler, not fonts installed on the host.

## Provision a runtime

A build provisions a fresh temporary runtime by default, reusing
SHA-256-verified archives from
`~/.cache/zensical-typst-diagrams/archives`. To share a runtime across
commands, choose a **fresh private directory**:

```sh
export ZENSICAL_TYPST_DIAGRAMS_CACHE="$PWD/.artifacts/archives"
export ZENSICAL_TYPST_DIAGRAMS_RUNTIME="$PWD/.artifacts/runtime"
uv run --locked zensical-typst-diagrams setup
uv run --locked zensical-typst-diagrams build --offline --strict
```

`--cache` and `--runtime` override the environment variables. For a
disconnected job, restore the exact archives and Python dependencies, then
run `zensical-typst-diagrams setup --offline` into a new directory. Key the
archive cache by OS, architecture and runtime-lock hash. Never restore a
previously extracted executable from a shared cache. Remove a bad archive
and fetch it again on a connected runner. Provision a new runtime after
the lock or packaged drawing library changes.

`--offline` prevents installer downloads; it is **not** a network sandbox.
For disconnected builds, restrict egress and avoid registry imports outside
the lock. Build untrusted inputs only in disposable jobs without secrets
or deployment access.

## Building and previewing

- Use the wrapper for `build` and `serve`; bare `zensical` won't render the
  original fences. `prepare` stages the processed pages and warms the cache
  but doesn't build the site. Extra options such as `--dev-addr` are forwarded.
- The wrapper keeps staged pages and the render cache under
  `.artifacts/docs/typst/` by default. To relocate them, set `build_dir` in
  `[project.extra.typst]` to a dedicated project-relative directory. Keep
  `docs_dir`, `site_dir` and `build_dir` separate and non-nested.
- Publish only `site_dir`; for this project it is `.artifacts/docs/site/`.
  The wrapper omits `.typ` files from staging and reserves `assets/typst/`.
  Treat other files under `docs_dir` as public.
- The config directory and directories with inline sources or preambles must
  be writable for temporary files. The wrapper removes them on exit. Set
  `project.edit_uri` explicitly if the site offers source edit links.
- Use `-v` to see rendering and cache hits. `--clean` cleans Zensical's cache,
  not the diagram cache. To reset it, remove `docs/` and
  `.docs-typst-cache/` **inside `build_dir`**, never your source `docs/`.
- Preview watches the original config, pages, drawings, preambles and discovered
  dependencies. It retains the last successful preview on a compile error and
  retries on edit. Fix a reported build error before publishing. Restart the
  preview after changing the runtime packages or directory layout.
