"""Prepare Typst figures, then use Zensical's own builder or preview server."""

import argparse
import logging
import os
import signal
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .project import Project
from .render import SUFFIX, VECTORS, Renderer, publish
from .runtime import Runtime, install

ERRORS = (
    OSError,
    ValueError,
    ImportError,
    tarfile.TarError,
    subprocess.SubprocessError,
)


def snapshot(project: Project) -> dict[Path, tuple[int, int]]:
    stamps = {}
    for path in project.dependencies.union(project.source.rglob("*")):
        if path.name.startswith(".zensical-typst-diagrams-"):
            continue
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        if not path.is_dir():
            stamps[path] = (stat.st_mtime_ns, stat.st_size)
    return stamps


def serve(project: Project, command: list[str]) -> int | Project:
    """Return the child exit code or a new project when the config changes."""
    # Zensical owns the server and browser reloads. Only change staged files
    # after a successful render, and continue watching on a source error.
    last = snapshot(project)
    with subprocess.Popen(command) as server:
        try:
            while True:
                try:
                    return server.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    pass
                current = snapshot(project)
                if current == last:
                    continue
                watched: set[Path] = set()
                try:
                    updated = Project(
                        project.config, project.renderer.runtime, watched=watched
                    )
                    updated.prepare()
                except ERRORS as exc:
                    project.dependencies.update(watched)
                    print(f"Typst: {exc}", file=sys.stderr, flush=True)
                else:
                    if updated.zensical_config != project.zensical_config:
                        return updated
                    project = updated
                # Keep the pre-compile stamp for known inputs: changes during a
                # slow export must trigger another pass. Start tracking new ones.
                last = {
                    p: current.get(p, stamp) for p, stamp in snapshot(project).items()
                }
        finally:
            if server.poll() is None:
                server.terminate()


def run(args, extra, runtime: Runtime) -> int:
    if args.action == "render":
        root = args.root.resolve(strict=True)
        source = (root / args.source).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"Source must be inside {root}")
        if (args.out / ".cache").is_symlink():
            raise ValueError("Refusing a symlinked export cache")
        renderer = Renderer(root, runtime, args.out / ".cache")
        modes = VECTORS if args.mode == "all" else (args.mode,)
        folder = args.out / source.relative_to(root).parent
        if not folder.resolve().is_relative_to(args.out.resolve()):
            raise ValueError("Output outside export folder")
        exports = {
            folder / (source.stem + SUFFIX[mode]): renderer.render(
                source, mode=mode, preamble=args.preamble, dpi=args.dpi
            )
            for mode in modes
        }
        for dest, artifact in exports.items():
            publish(dest, artifact.read_bytes())
            print(dest)
        return 0

    project = Project(args.config_file, runtime)
    project.prepare()
    if args.action == "prepare":
        return 0
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    while True:
        # Zensical resolves paths relative to its config, not the working directory.
        with NamedTemporaryFile(
            dir=project.root, prefix=".zensical-typst-diagrams-", suffix=".toml"
        ) as config:
            config.write(project.zensical_config)
            config.flush()
            command = [
                sys.executable,
                "-m",
                "zensical",
                args.action,
                "-f",
                config.name,
                *extra,
            ]
            if args.action == "build":
                return subprocess.run(command, check=False).returncode
            result = serve(project, command)
        if isinstance(result, int):
            return result
        # Wait for the old listener to close before applying the new config.
        project = result
        extra = [arg for arg in extra if arg not in ("-o", "--open")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    common = argparse.ArgumentParser(add_help=False)
    cache = Path.home() / ".cache/zensical-typst-diagrams/archives"
    common.add_argument(
        "--cache",
        type=Path,
        default=os.getenv("ZENSICAL_TYPST_DIAGRAMS_CACHE", str(cache)),
    )
    common.add_argument(
        "--runtime", type=Path, default=os.getenv("ZENSICAL_TYPST_DIAGRAMS_RUNTIME")
    )
    common.add_argument(
        "--offline", action="store_true", help="Only use cached archives"
    )
    common.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("setup", parents=[common], help="Install a private runtime")
    export = sub.add_parser(
        "render", parents=[common], help="Export a standalone .typ figure"
    )
    export.add_argument("source", type=Path)
    export.add_argument("--root", type=Path, default=Path.cwd())
    export.add_argument("--out", type=Path, default=Path("build"))
    export.add_argument(
        "--preamble",
        action="append",
        default=[],
        metavar="FILE",
        help="Prepend a project file or package:module/path.typ (repeat in order)",
    )
    export.add_argument("--mode", choices=(*SUFFIX, "all"), default="svg-outlined")
    export.add_argument("--dpi", type=int, default=192)
    for action in ("prepare", "build", "serve"):
        cmd = sub.add_parser(action, parents=[common], allow_abbrev=False)
        cmd.add_argument(
            "-f", "--config-file", type=Path, default=Path("zensical.toml")
        )
    args, extra = parser.parse_known_args()
    if args.action not in {"build", "serve"} and extra:
        parser.error(f"unexpected arguments: {' '.join(extra)}")
    if args.verbose:
        logging.basicConfig(level=logging.WARNING)
        logging.getLogger("zensical_typst_diagrams").setLevel(logging.INFO)
    try:
        if args.action == "setup":
            if not args.runtime:
                parser.error("setup requires --runtime PATH")
            install(args.runtime.resolve(), args.cache.resolve(), args.offline)
            return 0
        with TemporaryDirectory() as tmp:
            if not args.runtime:
                args.runtime = Path(tmp) / "runtime"
                install(args.runtime, args.cache.resolve(), args.offline)
            return run(args, extra, Runtime(args.runtime))
    except ERRORS as exc:
        parser.exit(1, f"Typst: {exc}\n")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
