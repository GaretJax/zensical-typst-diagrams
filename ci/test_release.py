"""Exercise the release verifier using disposable Git histories."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release import verify_merged_pr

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
            self.assertEqual(self.git("rev-parse", "v0.1.0").stdout.strip(), self.base)


class MergedReleasePullRequest(unittest.TestCase):
    repository = "GaretJax/zensical-typst-diagrams"
    commit = "a" * 40

    def setUp(self):
        self.pr = {
            "merged_at": "2026-01-01T00:00:00Z",
            "merge_commit_sha": self.commit,
            "base": {"ref": "main"},
            "head": {"ref": "release/next", "repo": {"full_name": self.repository}},
        }

    def test_waits_for_a_matching_release_pr_across_pages(self):
        ordinary = {**self.pr, "head": {**self.pr["head"], "ref": "feature/next"}}
        with (
            patch(
                "release.subprocess.check_output",
                side_effect=[json.dumps([[]]), json.dumps([[ordinary], [self.pr]])],
            ) as query,
            patch("release.sleep") as wait,
        ):
            verify_merged_pr(self.repository, self.commit)
        self.assertEqual(query.call_count, 2)
        query.assert_called_with(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{self.repository}/commits/{self.commit}/pulls",
            ],
            text=True,
        )
        wait.assert_called_once_with(2)

    def test_rejects_prs_that_do_not_identify_the_release_merge(self):
        head = self.pr["head"]
        for overrides in [
            {"merged_at": None},
            {"merge_commit_sha": "b" * 40},
            {"base": {"ref": "maintenance"}},
            {"head": {**head, "ref": "feature/next"}},
            {"head": {**head, "repo": {"full_name": "contributor/fork"}}},
            {"head": {**head, "repo": None}},
        ]:
            with (
                self.subTest(overrides=overrides),
                patch(
                    "release.subprocess.check_output",
                    return_value=json.dumps([[{**self.pr, **overrides}]]),
                ),
                patch("release.sleep"),
                self.assertRaisesRegex(ValueError, "No merged .+:release/next PR"),
            ):
                verify_merged_pr(self.repository, self.commit)
