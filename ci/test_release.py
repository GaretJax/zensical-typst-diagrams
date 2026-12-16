"""Exercise the release verifier using disposable Git histories."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("release.py")


class ReleaseCandidate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Release test")
        self.git("config", "user.email", "release@example.invalid")
        self.git(
            "config", "commit.gpgsign", "false"
        )  # This disposable repo has no signer.
        (self.root / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n")
        self.git("add", ".")
        self.git("commit", "-qm", "chore: base")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, text=True, capture_output=True, check=True
        )

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def candidate(self, *extra_files, base=None, text=None):
        (self.root / "CHANGELOG.md").write_text(
            text or "# Changelog\n\n## v0.1.0\n\nReviewed.\n"
        )
        (self.root / ".release.json").write_text(
            f'{{"base":"{base or self.base}","version":"0.1.0","generated_sha256":"{"a" * 64}"}}\n'
        )
        for path in extra_files:
            (self.root / path).write_text("Not part of a release PR\n")
        self.git("add", ".")
        self.git("commit", "-qm", "chore(release): v0.1.0")

    def test_reviewed_candidate_and_local_tag(self):
        self.candidate(
            text="# Changelog\n\n## v0.1.0\n\nReviewed.\n\n## v0.0.1\n\nOld.\n"
        )
        result = self.invoke("verify", "--notes", "notes.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "0.1.0\n")
        self.assertEqual((self.root / "notes.md").read_text(), "Reviewed.\n")
        self.assertFalse(self.git("tag", "--list").stdout)
        for _ in range(2):
            result = self.invoke("local-tag", "0.1.0")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.git("rev-parse", "v0.1.0").stdout, self.git("rev-parse", "HEAD").stdout
        )

    def test_refuses_stale_base_unrelated_files_and_wrong_heading(self):
        for args, kwargs, message in [
            ((), {"base": "b" * 40}, "Release PR is stale"),
            (("extra.txt",), {}, "must change only"),
            (
                (),
                {"text": "# Changelog\n\n## v0.2.0\n\nDifferent.\n"},
                "top changelog section",
            ),
        ]:
            with self.subTest(message=message):
                self.git("reset", "--hard", self.base)
                self.candidate(*args, **kwargs)
                result = self.invoke("verify", "--notes", "notes.md")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse((self.root / "notes.md").exists())
                self.assertFalse(self.git("tag", "--list").stdout)

    def test_refuses_moving_tag_or_passing_non_release_version(self):
        self.git("tag", "v0.1.0")
        self.candidate()
        for version, message in [
            ("0.1.0", "points to another commit"),
            ("0.1.0.dev1", "Expected a stable SemVer version"),
        ]:
            with self.subTest(version=version):
                result = self.invoke("local-tag", version)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertEqual(
                    self.git("rev-parse", "v0.1.0").stdout.strip(), self.base
                )
