"""Pinned Typst + CeTZ installer. Cache archives only. Use a fresh private destination."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
try:
    LOCK = json.loads((ROOT / "runtime.lock.json").read_text())
except (OSError, ValueError) as exc:
    raise RuntimeError(f"Cannot load packaged Typst runtime lock: {exc}") from exc


def archive_name():
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    os_tag = {"Linux": "unknown-linux-musl", "Darwin": "apple-darwin"}.get(
        platform.system()
    )
    name = f"typst-{arch}-{os_tag}.tar.xz"
    if name not in LOCK["archives"]:
        raise ValueError(f"No pinned runtime for {platform.system()} {arch}")
    return name


def check(path, sha):
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(
            f"Missing or incorrect SHA-256 for {path}. Remove a bad cache entry and retry."
        )


def acquire(cache, name, spec, offline):
    path = cache / name
    if not path.exists():
        if offline:
            raise ValueError(f"Offline cache miss for {name} in {cache}")
        print(f"Fetching {name}", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as td:
            part = Path(td) / name
            with urlopen(spec["url"], timeout=90) as response, part.open("wb") as out:
                shutil.copyfileobj(response, out)
            check(part, spec["sha256"])
            os.replace(part, path)
    check(path, spec["sha256"])
    return path


def unpack(archive, dest, strip=None):
    # Never install archive links, device files or permissions.
    with tarfile.open(archive) as tf:
        for member in tf:
            if member.isdir():
                continue
            path = Path(member.name)
            if not member.isfile() or path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unexpected archive member {path}")
            if strip:
                path = path.relative_to(strip)
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                raise ValueError(f"Missing archive member data for {path}")
            with src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def install(dest, cache, offline):
    if dest.exists():
        raise ValueError(f"Choose a fresh runtime directory. Already exists at {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    name = archive_name()
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        stage = Path(td) / "runtime"
        archive = acquire(cache, name, LOCK["archives"][name], offline)
        unpack(archive, stage / "bin", name.removesuffix(".tar.xz"))
        exe = stage / "bin/typst"
        exe.chmod(0o755)
        for pkg, spec in LOCK["packages"].items():
            archive = acquire(cache, pkg, spec, offline)
            unpack(archive, stage / "packages" / spec["target"])
        version = subprocess.check_output(
            [exe, "--version"], text=True, timeout=15
        ).split()
        if version[:2] != ["typst", LOCK["version"]]:
            raise ValueError(f"Unexpected compiler version {version}")
        shutil.copytree(ROOT / "library", stage / "local/local/diagram/0.1.0")
        (stage / "checksums.json").write_text(json.dumps(inventory(stage)))
        shutil.copyfile(ROOT / "runtime.lock.json", stage / "runtime.lock.json")
        stage.rename(dest)
    print(f"Installed Typst {LOCK['version']} and locked packages in {dest}")


def inventory(runtime: Path) -> dict[str, str]:
    paths = [runtime / "bin/typst"]
    for directory in ("local", "packages"):
        paths.extend(p for p in (runtime / directory).rglob("*") if p.is_file())
    return {
        str(p.relative_to(runtime)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in paths
    }


class Runtime:
    """Check the private installation once, before any compiler invocation."""

    def __init__(self, directory: Path):
        self.path = directory.resolve()
        self.exe = self.path / "bin/typst"
        if not self.exe.is_file():
            raise ValueError(
                f"Missing compiler: {self.exe}. Run zensical-typst-diagrams setup."
            )
        try:
            lock = json.loads((self.path / "runtime.lock.json").read_text())
            manifest = json.loads((self.path / "checksums.json").read_text())
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot read runtime metadata: {exc}") from exc
        if lock != LOCK:
            raise ValueError("Runtime lock changed; provision a fresh runtime")
        if inventory(self.path) != manifest:
            raise ValueError(
                "Compiler or package checksum mismatch; provision a fresh runtime"
            )
        for path in (ROOT / "library").glob("*"):
            if path.is_file():
                check(path, manifest.get(f"local/local/diagram/0.1.0/{path.name}"))
        self.files = frozenset(manifest)
        self.fingerprint = hashlib.sha256(
            json.dumps([LOCK, manifest], sort_keys=True).encode()
        ).hexdigest()
