"""One Typst compiler path for the Markdown adapter and standalone exports."""

import hashlib
import io
import json
import logging
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from PIL import Image, features
from PIL import __version__ as pillow_version
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from . import editable_svg
from .runtime import Runtime

LOG = logging.getLogger(__name__)
VECTORS = ("svg", "svg-outlined", "pdf")
RASTERS = ("png", "webp", "jpeg")
SUFFIX = {
    "svg-outlined": "-outlined.svg",
    **{f: f".{f}" for f in (*RASTERS, "svg", "pdf")},
}


# Include the actual implementation for editable installs between releases.
CACHE_SCHEMA = "typst-v3"
RENDERER = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
EDITABLE = hashlib.sha256(Path(editable_svg.__file__).read_bytes()).hexdigest()


class DiagramError(ValueError):
    """An author-facing configuration, source or rendering error."""


def image_format(value: str) -> str:
    if value == "jpg":
        return "jpeg"
    if not isinstance(value, str) or value not in SUFFIX:
        raise DiagramError(f"Unsupported format {value!r}; use {', '.join(SUFFIX)}")
    return value


def resolution(value: int | str) -> int:
    if not str(value).isdigit() or not 36 <= int(value) <= 600:
        raise DiagramError("dpi must be an integer between 36 and 600")
    return int(value)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def publish(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        file = Path(tmp) / "result"
        file.write_bytes(data)
        file.replace(path)


@contextmanager
def entrypoint(path: Path, text: str | None, preamble: str):
    if text is None and not preamble:
        yield path
        return
    # Typst resolves stdin imports at the project root, not the Markdown page.
    # Use a unique sibling so ../ imports have normal file semantics.
    body = path.read_text(encoding="utf-8") if text is None else text
    with NamedTemporaryFile(
        dir=path.parent,
        prefix=".zensical-typst-diagrams-",
        suffix=".typ",
        mode="w",
        encoding="utf-8",
    ) as fp:
        fp.write(preamble + body)
        fp.flush()
        yield Path(fp.name)


def render(
    source: str | Path,
    *,
    root: Path,
    runtime: Path | Runtime,
    mode="svg-outlined",
    preamble=(),
    dpi=192,
    inputs=None,
    timeout=60,
) -> bytes:
    """One-off byte export. Use Renderer for a persistent cache and dependencies."""
    rt = runtime if isinstance(runtime, Runtime) else Runtime(Path(runtime))
    with TemporaryDirectory() as tmp:
        engine = Renderer(Path(root), rt, Path(tmp), timeout=timeout)
        return engine.render(
            Path(source), mode=mode, preamble=preamble, dpi=dpi, inputs=inputs
        ).read_bytes()


class Renderer:
    def __init__(
        self,
        root: Path,
        runtime: Runtime,
        cache: Path,
        *,
        timeout=60,
        outputs: tuple[Path, ...] = (),
    ):
        self.root = root.resolve(strict=True)
        self.runtime = runtime
        self.cache = cache.resolve()
        self.outputs = (self.cache, *outputs)
        self.timeout = timeout
        self.extra_inputs: list[Path] = []
        self.dependencies: set[Path] = set()

    def _source(self, path: Path) -> Path:
        raw = self.root / path
        resolved = raw.resolve()
        if not resolved.is_relative_to(self.root) or any(
            resolved.is_relative_to(folder) for folder in self.outputs
        ):
            raise DiagramError(f"Input outside the allowed source tree: {path}")
        if Path(os.path.abspath(raw)) != resolved:
            raise DiagramError(f"Use an input path without symlinks: {path}")
        return resolved

    def _preambles(self, names) -> list[tuple[str, str]]:
        if isinstance(names, str):
            names = [names] if names else []
        if not isinstance(names, (list, tuple)):
            raise DiagramError("Expected a preamble file or list of files")
        return [(name, self._preamble(name)) for name in names]

    def _preamble(self, name: str) -> str:
        """Read a project or installed resource without expanding the compiler root."""
        if not isinstance(name, str) or not name:
            raise DiagramError("Expected a nonempty preamble file name")
        if name.startswith("package:"):
            package, _, resource = name.removeprefix("package:").partition("/")
            if (
                not all(part.isidentifier() for part in package.split("."))
                or not resource
                or Path(resource).is_absolute()
                or ".." in Path(resource).parts
            ):
                raise DiagramError("Use package:module/path.typ for packaged preambles")
            try:
                directory = files(package)
            except (ImportError, TypeError) as exc:
                raise DiagramError(f"Cannot load preamble {name}: {exc}") from exc
            path = directory.joinpath(resource)
            if (
                isinstance(directory, Path)
                and isinstance(path, Path)
                and not path.resolve().is_relative_to(directory.resolve())
            ):
                raise DiagramError(f"Preamble outside its package: {name}")
        else:
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise DiagramError(f"Expected a project-relative preamble: {name}")
            path = self._source(Path(name))
        if isinstance(path, Path):
            self.dependencies.add(path)
        if not path.is_file():
            raise DiagramError(f"Missing preamble: {name}")
        return path.read_text(encoding="utf-8") + "\n"

    def _cached(self, index: Path, mode: str) -> Path | None:
        try:
            record = json.loads(index.read_bytes())
            if not isinstance(record["inputs"], dict):
                return None
            for name, sha in record["inputs"].items():
                path = self._source(Path(name))
                self.dependencies.add(path)
                if digest(path.read_bytes()) != sha:
                    return None
            sha = record["sha256"]
            if not re.fullmatch("[0-9a-f]{64}", sha):
                return None
            artifact = self.cache / (sha[:24] + SUFFIX[mode])
            if not artifact.is_symlink() and digest(artifact.read_bytes()) == sha:
                return artifact
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def render(
        self,
        source: Path,
        *,
        mode="svg-outlined",
        preamble=(),
        dpi=192,
        text=None,
        inputs=None,
        line_offset=0,
    ) -> Path:
        mode = image_format(mode)
        dpi = resolution(dpi)
        path = self._source(source)
        if text is None and path.suffix != ".typ":
            raise DiagramError(f"Expected a .typ source: {source}")
        if text is None:
            self.dependencies.add(path)
        started = time.time_ns()
        body = path.read_bytes() if text is None else text.encode()
        identity = path.relative_to(self.root).as_posix()
        parts = self._preambles(preamble)
        prefix = "".join(content for _, content in parts)
        params = [
            CACHE_SCHEMA,
            RENDERER,
            EDITABLE if mode == "svg" else None,
            self.runtime.fingerprint,
            identity,
            digest(body),
            parts,
            {
                str(p.relative_to(self.root)): digest(p.read_bytes())
                for p in self.extra_inputs
            },
            inputs or {},
            mode,
            (dpi, pillow_version) if mode in RASTERS else None,
        ]
        key = digest(json.dumps(params, sort_keys=True).encode())
        index = self.cache / f"{key}.json"
        cached = self._cached(index, mode)
        if cached:
            LOG.info("Reused %s [%s]", identity, mode)
            return cached

        try:
            with (
                entrypoint(path, text, prefix) as entry,
                TemporaryDirectory() as tmp,
            ):
                job = Compile(
                    self, entry, identity, parts, inputs or {}, Path(tmp), line_offset
                )
                try:
                    data = job.export(mode, dpi)
                finally:
                    # Missing and broken imports must also trigger preview recovery.
                    self.dependencies.update(job.dependencies)
            fingerprints = {}
            for dep in job.dependencies:
                fingerprints[dep.relative_to(self.root).as_posix()] = digest(
                    dep.read_bytes()
                )
                if dep.stat().st_ctime_ns > started:
                    raise DiagramError(
                        f"Input changed during compilation: {dep}; retry"
                    )
            if text is None and path.read_bytes() != body:
                raise DiagramError("Source changed during compilation; retry")
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            ET.ParseError,
            PdfReadError,
        ) as exc:
            raise DiagramError(f"{identity} [{mode}]: {exc}") from exc
        sha = digest(data)
        artifact = self.cache / (sha[:24] + SUFFIX[mode])
        publish(artifact, data)
        publish(
            index,
            json.dumps(
                {"inputs": fingerprints, "sha256": sha}, sort_keys=True
            ).encode(),
        )
        LOG.info("Rendered %s [%s]", identity, mode)
        return artifact


class Compile:
    """Use identical project, font and package settings across all passes."""

    def __init__(
        self,
        renderer: Renderer,
        entry: Path,
        identity: str,
        preambles: list[tuple[str, str]],
        inputs: dict,
        work: Path,
        line_offset: int,
    ):
        self.preambles = [(name, text.count("\n")) for name, text in preambles]
        self.line_offset = line_offset
        self.renderer = renderer
        self.entry = entry
        self.identity = identity
        self.work = work
        self.dependencies: set[Path] = set()
        rt = renderer.runtime.path
        self.flags = [
            "--root",
            renderer.root,
            "--ignore-system-fonts",
            "--package-path",
            rt / "local",
            "--package-cache-path",
            rt / "packages",
            "--diagnostic-format",
            "short",
        ]
        for name, value in sorted(inputs.items()):
            if name == "layer" or "=" in name or not isinstance(value, str):
                raise DiagramError(f"Invalid or reserved Typst input: {name}")
            self.flags.extend(["--input", f"{name}={value}"])

    def run(self, command, *args) -> bytes:
        env = {k: v for k, v in os.environ.items() if not k.startswith("TYPST_")}
        env["SOURCE_DATE_EPOCH"] = "0"
        try:
            result = subprocess.run(
                [self.renderer.runtime.exe, command, *self.flags, *args],
                cwd=self.renderer.root,
                env=env,
                capture_output=True,
                timeout=self.renderer.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DiagramError(
                f"typst {command} timed out after {self.renderer.timeout}s"
            ) from exc
        diag = result.stderr.decode("utf-8", "replace").strip()
        # Map generated wrapper diagnostics back to the .typ file or Markdown line.
        relative = str(self.entry.relative_to(self.renderer.root))

        def location(match):
            line = int(match[1])
            for name, length in self.preambles:
                if line <= length:
                    return f"{name}:{line}:"
                line -= length
            return f"{self.identity}:{line + self.line_offset}:"

        diag = re.sub(re.escape(relative) + r":(\d+):", location, diag)
        if result.returncode or "unknown font family" in diag:
            raise DiagramError(f"typst {command}: {diag}")
        if diag:
            LOG.warning("%s: typst %s: %s", self.identity, command, diag)
        return result.stdout

    def compile(self, fmt, *args):
        deps = self.work / "deps.json"
        deps.unlink(missing_ok=True)
        try:
            data = self.run(
                "compile",
                "--deps",
                deps,
                "--deps-format",
                "json",
                "--format",
                fmt,
                *args,
                self.entry,
                "-",
            )
        except DiagramError:
            if deps.exists():
                self.track(deps)
            raise
        self.track(deps)
        return data

    def track(self, report: Path) -> None:
        try:
            inputs = json.loads(report.read_bytes())["inputs"]
        except (OSError, ValueError, KeyError) as exc:
            raise DiagramError(
                f"typst compile: invalid dependency report: {exc}"
            ) from exc
        rt = self.renderer.runtime
        for name in inputs:
            path = self.renderer.root / name
            if path == self.entry:
                continue
            if path.is_relative_to(rt.path):
                if path.relative_to(rt.path).as_posix() not in rt.files:
                    raise DiagramError(f"typst compile: unpinned runtime input: {path}")
            else:
                self.dependencies.add(self.renderer._source(path))

    def export(self, mode: str, dpi: int) -> bytes:
        if mode == "svg":
            geometry = self.compile("svg", "--input", "layer=geometry")
            # eval has no --deps. Compile the full pass to capture label-only imports.
            self.compile("svg")
            payload = self.run(
                "eval", "--in", self.entry, "--format", "json", editable_svg.QUERY
            )
            try:
                records = json.loads(payload)
            except ValueError as exc:
                raise DiagramError(
                    f"typst eval: invalid label metadata: {exc}"
                ) from exc
            return editable_svg.compose(geometry, records)
        if mode == "svg-outlined":
            data = self.compile("svg")
            doc = ET.fromstring(data)
            if doc.tag != editable_svg.SVG + "svg" or doc.findall(".//{*}text"):
                raise DiagramError("Invalid outlined SVG")
            return data
        if mode == "pdf":
            data = self.compile("pdf")
            if (
                not data.startswith(b"%PDF-")
                or len(PdfReader(io.BytesIO(data)).pages) != 1
            ):
                raise DiagramError("Expected a single-page PDF")
            return data
        png = self.compile("png", "--ppi", str(dpi))
        if mode == "png":
            return png
        out = io.BytesIO()
        with Image.open(io.BytesIO(png)) as image:
            if mode == "webp":
                if not features.check("webp"):
                    raise DiagramError("Pillow lacks WebP support")
                image.save(out, "WEBP", lossless=True)
            else:
                canvas = Image.new("RGB", image.size, "white")
                canvas.paste(image, mask=image.convert("RGBA").getchannel("A"))
                canvas.save(out, "JPEG", quality=95)
        return out.getvalue()
