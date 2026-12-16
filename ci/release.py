"""Prepare release PR files and verify release inputs without publishing anything."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import zipfile
from email import message_from_bytes
from pathlib import Path
from time import sleep

CHANGELOG = Path("CHANGELOG.md")
PLAN = Path(".release.json")
RELEASE_FILES = {CHANGELOG.name, PLAN.name}
NAME = "zensical-typst-diagrams"
INITIAL = "0.1.0"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
OID = re.compile(r"[0-9a-f]{40}")


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def ref(name):
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", name + "^{commit}"],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode == 1:
        return None
    result.check_returncode()
    return result.stdout.strip()


def stable(version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError(f"Expected a stable SemVer version, got {version!r}")
    return version


def notes_for(version, text):
    version = stable(version)
    headings = list(re.finditer(r"^## +[^\n]+$", text, re.MULTILINE))
    pattern = re.compile(rf"## +v?{re.escape(version)}(?: +\([^\n]+\))? *")
    entries = [i for i, heading in enumerate(headings) if pattern.fullmatch(heading[0])]
    if entries != [0]:
        raise ValueError(
            f"Expected the top changelog section to be the only v{version} section"
        )
    end = headings[1].start() if len(headings) > 1 else len(text)
    notes = text[headings[0].end() : end].strip()
    if not notes:
        raise ValueError(f"No release notes for v{version}")
    return notes + "\n"


def read_plan(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid release PR metadata JSON") from exc
    if not isinstance(data, dict) or set(data) != {
        "base",
        "version",
        "generated_sha256",
    }:
        raise ValueError("Unexpected release PR metadata")
    if not isinstance(data["base"], str) or not OID.fullmatch(data["base"]):
        raise ValueError("Release PR metadata must include the full base commit SHA")
    checksum = data["generated_sha256"]
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError(
            "Release PR metadata must include a SHA-256 of the generated changelog"
        )
    stable(data["version"])
    return data


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def previous_version():
    return subprocess.check_output(
        ["semantic-release", "version", "--print-last-released"], text=True
    ).strip()


def proposed_version():
    return stable(
        subprocess.check_output(
            ["semantic-release", "version", "--print"], text=True
        ).strip()
    )


def prepare(draft_ref):
    if git("status", "--porcelain"):
        raise ValueError("Prepare a release in a clean checkout of main")
    base = git("rev-parse", "HEAD")
    previous = previous_version()
    if PLAN.exists():
        pending = read_plan(PLAN.read_text())["version"]
        if pending != previous:
            raise ValueError(
                f"Release v{pending} is pending; finish it before preparing another release"
            )
    version = proposed_version() if previous else INITIAL
    if version == previous:
        return None

    if draft_ref and ref(draft_ref):
        draft = read_plan(git("show", f"{draft_ref}:{PLAN}"))
        existing = git("show", f"{draft_ref}:{CHANGELOG}") + "\n"
        if (
            draft["version"] != previous
            and digest(existing) != draft["generated_sha256"]
        ):
            raise ValueError(
                "The open release PR has edited notes; refresh it manually without losing the edits"
            )

    if previous:
        subprocess.run(
            [
                "semantic-release",
                "version",
                "--no-commit",
                "--no-tag",
                "--no-push",
                "--no-vcs-release",
                "--skip-build",
            ],
            check=True,
            stdout=sys.stderr,
        )
        text = CHANGELOG.read_text().rstrip() + "\n"
    else:
        text = CHANGELOG.read_text()
        bootstrap = "## Unreleased\n\n### Initial release (0.1.0)"
        if text.count(bootstrap) != 1:
            raise ValueError(
                "Expected the hand-written initial release notes under Unreleased"
            )
        text = text.replace(bootstrap, f"## v{version}")
    notes_for(version, text)
    CHANGELOG.write_text(text)
    PLAN.write_text(
        json.dumps(
            {"base": base, "version": version, "generated_sha256": digest(text)},
            indent=2,
        )
        + "\n"
    )
    return version


def verify():
    """Verify the release change against the actual first parent of the merge."""
    base = git("rev-parse", "HEAD^1")
    plan = read_plan(PLAN.read_text())
    if plan["base"] != base:
        raise ValueError(
            "Release PR is stale; refresh it against the current base branch"
        )
    paths = set(git("diff", "--name-only", "HEAD^1", "HEAD").splitlines())
    if paths != RELEASE_FILES:
        raise ValueError("A release PR must change only CHANGELOG.md and .release.json")
    notes = notes_for(plan["version"], CHANGELOG.read_text())
    return plan["version"], notes


def verify_merged_pr(repository, commit):
    """Require the pushed commit to be the result of merging our release PR."""
    endpoint = f"repos/{repository}/commits/{commit}/pulls"
    # The push can arrive before the PR association appears in the API.
    for delay in (0, 2, 4, 8, 16):
        if delay:
            sleep(delay)
        try:
            pages = json.loads(
                subprocess.check_output(
                    ["gh", "api", "--paginate", "--slurp", endpoint], text=True
                )
            )
        except json.JSONDecodeError as exc:
            raise ValueError("GitHub returned invalid JSON for the release PR") from exc
        for page in pages:
            for pr in page:
                if (
                    pr["merged_at"]
                    and pr["merge_commit_sha"] == commit
                    and pr["base"]["ref"] == "main"
                    and pr["head"]["ref"] == "release/next"
                    and (pr["head"]["repo"] or {}).get("full_name") == repository
                ):
                    return
    raise ValueError(f"No merged {repository}:release/next PR for commit {commit}")


def local_tag(version):
    tag = f"v{stable(version)}"
    current = ref(f"refs/tags/{tag}")
    if current is None:
        git("tag", tag)
    elif current != git("rev-parse", "HEAD"):
        raise ValueError(f"Existing {tag} points to another commit")


def check_artifacts(directory, version=None):
    (wheel,) = directory.glob("*.whl")
    (sdist,) = directory.glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as archive:
        (metadata,) = [
            n for n in archive.namelist() if n.endswith(".dist-info/METADATA")
        ]
        (license_file,) = [
            n for n in archive.namelist() if n.endswith(".dist-info/licenses/LICENSE")
        ]
        wheel_meta = message_from_bytes(archive.read(metadata))
        wheel_license = archive.read(license_file)
    with tarfile.open(sdist) as archive:
        root = f"{sdist.name.removesuffix('.tar.gz')}/"
        info = archive.extractfile(root + "PKG-INFO")
        license_file = archive.extractfile(root + "LICENSE")
        if info is None or license_file is None:
            raise ValueError("The sdist must contain PKG-INFO and LICENSE")
        source_meta = message_from_bytes(info.read())
        source_license = license_file.read()
    expected = (NAME, version or wheel_meta["Version"], "MIT")
    for artifact in (wheel_meta, source_meta):
        if (
            artifact["Name"],
            artifact["Version"],
            artifact["License-Expression"],
        ) != expected:
            raise ValueError(f"Artifact metadata does not match {expected}")
    if wheel_license != source_license or wheel_license != Path("LICENSE").read_bytes():
        raise ValueError("Distribution license does not match the project license")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("prepare")
    draft.add_argument("--draft-ref", default="refs/remotes/origin/release/next")
    verify_command = commands.add_parser("verify")
    verify_command.add_argument("--notes", type=Path, required=True)
    verify_command.add_argument("--merged-in", metavar="OWNER/REPO")
    tag = commands.add_parser("local-tag")
    tag.add_argument("version")
    artifacts = commands.add_parser("artifacts")
    artifacts.add_argument("--dir", type=Path, default=Path("dist"))
    artifacts.add_argument("--version", type=stable)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            version = prepare(args.draft_ref)
            if version:
                print(version)
        elif args.command == "verify":
            version, notes = verify()
            if args.merged_in:
                verify_merged_pr(args.merged_in, git("rev-parse", "HEAD"))
            args.notes.write_text(notes)
            print(version)
        elif args.command == "local-tag":
            local_tag(args.version)
        elif args.command == "artifacts":
            check_artifacts(args.dir, args.version)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
