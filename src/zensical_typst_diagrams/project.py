"""Stage Markdown and static assets before Zensical inventories its inputs."""

import html
import os
import shlex
import tomllib
from pathlib import Path

import tomli_w
from markdown_it import MarkdownIt
from PIL import Image

from .render import (
    RASTERS,
    DiagramError,
    Renderer,
    image_format,
    publish,
    resolution,
)
from .runtime import Runtime

PARSER = MarkdownIt("commonmark").disable("inline")
FIGURES = Path("assets/typst")
FENCE_KEYS = {"src", "format", "preamble", "dpi", "alt", "caption", "downloads"}


def update(path: Path, data: bytes) -> None:
    """Avoid partial reads and needless notifications in the preview server."""
    if not path.is_file() or path.read_bytes() != data:
        publish(path, data)


def formats(values) -> list[str]:
    if isinstance(values, str):
        values = values.split(",") if values else []
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise DiagramError("downloads must be a list of formats")
    return list(dict.fromkeys(image_format(value.strip()) for value in values))


def options(header: str) -> dict[str, str]:
    values = {}
    for field in shlex.split(header):
        key, sep, value = field.partition("=")
        if not sep or key not in FENCE_KEYS:
            raise DiagramError(f"Unknown Typst option: {field}")
        if key in values:
            raise DiagramError(f"Repeated Typst option: {key}")
        values[key] = value
    return values


def typst_settings(project: dict) -> dict:
    if not isinstance(project, dict) or not isinstance(project.get("extra", {}), dict):
        raise DiagramError("Expected project and project.extra to be tables")
    settings = project.get("extra", {}).get("typst", {})
    if not isinstance(settings, dict):
        raise DiagramError("Expected a [project.extra.typst] table")
    if "source_dir" in settings:
        raise DiagramError(
            "Remove source_dir and set project.docs_dir to your Markdown source "
            "directory (default: docs). Use build_dir for intermediate files."
        )
    unknown = settings.keys() - {
        "build_dir",
        "format",
        "dpi",
        "preamble",
        "inputs",
        "params",
        "downloads",
    }
    if unknown:
        raise DiagramError(f"Unknown Typst settings: {', '.join(sorted(unknown))}")
    return settings


class Project:
    def __init__(
        self, config: Path, runtime: Runtime, *, watched: set[Path] | None = None
    ):
        self.config = config.resolve()
        self.root = self.config.parent
        self.dependencies = watched if watched is not None else set()
        self.dependencies.add(self.config)
        data = tomllib.loads(self.config.read_text(encoding="utf-8"))
        project = data.get("project", data)
        settings = typst_settings(project)
        self.source = self.local(project.get("docs_dir", "docs"))
        self.site = self.local(project.get("site_dir", "site"))
        self.build_dir = self.local(settings.get("build_dir", ".artifacts/docs/typst"))
        self.stage = self.build_dir / "docs"
        self.cache = self.build_dir / ".docs-typst-cache"
        directories = (self.source, self.site, self.build_dir)
        if any(
            path.is_relative_to(other)
            for path in directories
            for other in directories
            if path is not other
        ):
            raise DiagramError("Keep docs_dir, site_dir and build_dir separate")
        if self.stage.is_symlink() or self.cache.is_symlink():
            raise DiagramError(f"Refusing symlinked stage or cache in {self.build_dir}")
        if not self.source.is_dir():
            raise DiagramError(f"Missing Markdown source directory: {self.source}")

        # Only the copy passed to Zensical reads the staged tree.
        project["docs_dir"] = self.stage.relative_to(self.root).as_posix()
        self.zensical_config = tomli_w.dumps(data).encode()
        self.format = image_format(settings.get("format", "svg-outlined"))
        self.downloads = formats(settings.get("downloads", []))
        self.dpi = resolution(settings.get("dpi", 192))
        preambles = settings.get("preamble", [])
        if isinstance(preambles, str):
            preambles = [preambles] if preambles else []
        if not isinstance(preambles, list) or not all(
            isinstance(name, str) and name for name in preambles
        ):
            raise DiagramError("Expected a preamble file or ordered list of files")
        self.preambles = preambles
        inputs = settings.get("inputs", [])
        if not isinstance(inputs, list):
            raise DiagramError("Expected an array of file names for inputs")
        self.renderer = Renderer(
            self.root,
            runtime,
            self.cache,
            outputs=(self.build_dir, self.site),
        )
        self.renderer.dependencies = self.dependencies
        self.params = settings.get("params", {})
        if not isinstance(self.params, dict):
            raise DiagramError("params must be a table of Typst input strings")
        self.renderer.extra_inputs = [self.dependency(name) for name in inputs]
        self.images: dict[Path, Path] = {}

    def local(self, name: str) -> Path:
        if not isinstance(name, str) or not name or Path(name).is_absolute():
            raise DiagramError(f"Expected a project-relative path: {name!r}")
        raw = self.root / name
        path = raw.resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise DiagramError(f"Path outside project: {name}")
        if raw != path:
            raise DiagramError(f"Use a direct path without symlinks or '..': {name}")
        return path

    def dependency(self, name: str) -> Path:
        path = self.local(name)
        if any(path.is_relative_to(out) for out in self.renderer.outputs):
            raise DiagramError(f"Cannot use generated input: {name}")
        self.dependencies.add(path)
        if not path.is_file():
            raise DiagramError(f"Missing input: {name}")
        return path

    def figure(self, page: Path, text: str, attrs: dict[str, str], line: int) -> str:
        if "src" in attrs:
            if text.strip():
                raise DiagramError("Specify either src or inline Typst, not both")
            path = self.dependency(attrs["src"])
            body = None
        elif text.strip():
            path = self.source / page
            body = text
        else:
            raise DiagramError("Empty Typst fragment")
        fmt = image_format(attrs.get("format", self.format))
        preambles = self.preambles
        if "preamble" in attrs:
            override = attrs["preamble"].strip()
            preambles = [s.strip() for s in override.split(",")] if override else []
        dpi = resolution(attrs.get("dpi", self.dpi))

        def asset(mode: str) -> tuple[Path, str]:
            image = self.renderer.render(
                path,
                text=body,
                mode=mode,
                preamble=preambles,
                dpi=dpi,
                inputs=self.params,
                line_offset=line if body is not None else 0,
            )
            target = FIGURES / image.name
            self.images[target] = image
            # Zensical rewrites Markdown-relative paths for directory URLs.
            return image, Path(os.path.relpath(target, page.parent)).as_posix()

        image, src = asset(fmt)
        caption = html.escape(attrs.get("caption", "").strip())
        alt = (
            html.escape(attrs["alt"]) if "alt" in attrs else caption or "Typst diagram"
        )
        width = ""
        if fmt in RASTERS:
            with Image.open(image) as raster:
                width = f' width="{round(raster.width * 96 / dpi)}"'
        if fmt == "pdf":
            tag = f'<a href="{src}" download>{alt} (PDF)</a>'
        else:
            tag = f'<img src="{src}" alt="{alt}"{width}>'
        links = []
        for mode in formats(attrs.get("downloads", self.downloads)):
            if mode == fmt == "pdf":
                continue
            href = src if mode == fmt else asset(mode)[1]
            label = {"svg-outlined": "Outlined SVG", "svg": "Editable SVG"}.get(
                mode, mode.upper()
            )
            links.append(f'<a href="{href}" download>Download {label}</a>')
        if caption:
            tag += f"<figcaption>{' '.join([caption, *links])}</figcaption>"
        elif links:
            # Downloads alone are not a caption (e.g. for figure numbering).
            tag += f'<div class="typst-downloads">{" ".join(links)}</div>'
        return f'<figure class="typst">{tag}</figure>'

    def markdown(self, page: Path, text: str) -> str:
        if "typst" not in text:
            return text
        lines = text.splitlines(keepends=True)
        # Token ranges keep longer example fences and HTML comments literal.
        for token in reversed(PARSER.parse(text)):
            if token.type != "fence" or token.info.split(maxsplit=1)[:1] != ["typst"]:
                continue
            assert token.map is not None
            start, end = token.map
            try:
                prefix = lines[start].split(token.markup, 1)[0]
                if end - start < 2 or not lines[end - 1].strip().endswith(token.markup):
                    raise DiagramError("Unclosed Typst fence")
                attrs = options(token.info.strip()[5:])
                figure = self.figure(page, token.content, attrs, start + 1)
                lines[start:end] = [prefix + figure + "\n"]
            except (ImportError, ValueError, OSError) as exc:
                raise DiagramError(f"{page}:{start + 1}: {exc}") from exc
        return "".join(lines)

    def prepare(self) -> None:
        """Compile first, then publish a complete, up-to-date source snapshot."""
        marker = self.cache / "managed"
        if marker.is_symlink():
            raise DiagramError(f"Refusing symlinked stage marker: {marker}")
        if self.stage.exists() and any(self.stage.iterdir()) and not marker.is_file():
            raise DiagramError(f"Refusing to replace unmanaged directory: {self.stage}")
        if any(p.is_symlink() for p in self.stage.rglob("*")):
            raise DiagramError(
                f"Refusing symlinks in generated directory: {self.stage}"
            )
        self.cache.mkdir(parents=True, exist_ok=True)
        pages = {}
        static = {}
        self.images.clear()
        for path in self.source.rglob("*"):
            rel = path.relative_to(self.source)
            if path.is_symlink() or rel.is_relative_to(FIGURES):
                raise DiagramError(f"Symlink or reserved assets/typst path: {rel}")
            if not path.is_file() or path.suffix == ".typ":
                continue
            if path.suffix in {".md", ".markdown"}:
                pages[rel] = self.markdown(rel, path.read_text(encoding="utf-8"))
            else:
                static[rel] = path

        self.stage.mkdir(parents=True, exist_ok=True)
        marker.touch()
        for rel, source in (self.images | static).items():
            update(self.stage / rel, source.read_bytes())
        for rel, text in pages.items():
            update(self.stage / rel, text.encode())
        keep = self.images.keys() | pages.keys() | static.keys()
        for path in self.stage.rglob("*"):
            if path.is_file() and path.relative_to(self.stage) not in keep:
                path.unlink()
