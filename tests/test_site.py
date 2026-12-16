"""End-to-end Markdown and static site checks, run outside the project."""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from zensical_typst_diagrams.cli import snapshot
from zensical_typst_diagrams.project import Project
from zensical_typst_diagrams.render import DiagramError
from zensical_typst_diagrams.runtime import Runtime

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLI = Path(sys.executable).with_name("zensical-typst-diagrams")


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = Runtime(Path(os.environ["ZENSICAL_TYPST_DIAGRAMS_RUNTIME"]))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="test docset ")
        self.addCleanup(tmp.cleanup)
        # Match the canonical paths returned by project dependency discovery.
        self.root = Path(tmp.name).resolve() / "project"
        self.config = self.root / "zensical.toml"
        self.page = self.root / "docs/index.md"
        self.page.parent.mkdir(parents=True)
        self.config.write_text(
            '[project]\nsite_name = "Test"\n'
            '[project.extra.typst]\npreamble = "common.typ"\n'
        )
        self.preamble = self.root / "common.typ"
        self.preamble.write_text(
            '#set page(width:100pt,height:48pt,margin:1pt)\n#let word = "Hello"'
        )
        self.page.write_text('# Test\n\n```typst alt="One & two"\n#word\n```\n')

    def project(self):
        return Project(self.config, self.runtime)

    def build(self, *flags):
        return subprocess.run(
            [CLI, "build", "--offline", "--strict", "-f", self.config, *flags],
            check=True,
            capture_output=True,
            text=True,
            cwd=self.root.parent,
            timeout=40,
        )

    def test_prepare_defaults_leave_sources_alone(self):
        project = self.project()
        self.assertEqual(project.source, self.root / "docs")
        self.assertEqual(project.build_dir, self.root / ".artifacts/docs/typst")
        before = {p: p.read_bytes() for p in (self.config, self.page)}
        subprocess.run(
            [CLI, "prepare", "--offline", "-f", self.config],
            cwd=self.root.parent,
            check=True,
            capture_output=True,
            timeout=20,
        )
        self.assertIn(
            '<figure class="typst">', (project.stage / "index.md").read_text()
        )
        self.assertFalse(project.site.exists())
        self.assertEqual(list(project.source.iterdir()), [self.page])
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertFalse(list(self.root.glob(".zensical-typst-diagrams-*")))

    def test_custom_directories_and_temporary_config(self):
        self.page.parent.rename(self.root / "user guide")
        self.config = self.root / "alternate config.toml"
        original = """\
# docs_dir = "leave this alone"
project.site_name = "A test"
project."docs_dir" = 'user guide'
project.site_dir = "output/web"
project.nav = [{ "A → B" = [{ "Page" = "index.md" }] }]

[project.extra]
docs_dir = "unrelated"
[project.extra.typst]
build_dir = "generated files/figures"
preamble = "common.typ"
"""
        self.config.write_text(original)
        project = self.project()
        expected = tomllib.loads(original)
        expected["project"]["docs_dir"] = "generated files/figures/docs"
        self.assertEqual(tomllib.loads(project.zensical_config.decode()), expected)
        self.build("--clean")
        self.assertTrue((self.root / "generated files/figures/docs/index.md").is_file())
        self.assertIn(
            "assets/typst/", (self.root / "output/web/index.html").read_text()
        )
        self.assertFalse((self.root / ".artifacts").exists())
        self.assertEqual(self.config.read_text(), original)
        self.assertFalse(list(self.root.glob(".zensical-typst-diagrams-*")))

    def test_failed_zensical_build_removes_temporary_config(self):
        original = self.config.read_text()
        with self.assertRaises(subprocess.CalledProcessError) as error:
            self.build("--not-a-zensical-option")
        self.assertIn("No such option", error.exception.stderr)
        self.assertEqual(self.config.read_text(), original)
        self.assertFalse(list(self.root.glob(".zensical-typst-diagrams-*")))

    def test_installed_documentation_site(self):
        shutil.copyfile(PROJECT_ROOT / "zensical.toml", self.config)
        for directory in ("docs", "diagrams"):
            shutil.copytree(
                PROJECT_ROOT / directory, self.root / directory, dirs_exist_ok=True
            )
        self.build("--clean")
        site = self.root / ".artifacts/docs/site"
        nested = (site / "guides/formats/index.html").read_text()
        files = list((site / "assets/typst").iterdir())
        self.assertEqual(len(files), 9)
        self.assertIn('alt="Producer sends a job through a queue to a worker"', nested)
        self.assertNotIn("<figcaption", nested)
        self.assertEqual(nested.count('<div class="typst-downloads">'), 2)
        index = (site / "index.html").read_text()
        self.assertEqual(index.count("<figcaption>"), 2)
        self.assertIn("<figcaption>Measurement path</figcaption>", index)
        self.assertIn("<figcaption>Sensor to dashboard ", index)
        self.assertEqual(nested.count(" download>"), 3)
        self.assertIn("Download JPEG", nested)
        links = re.findall(r'(?:href|src)="([^"]*assets/typst/[^"]+)"', nested)
        self.assertEqual(len(links), 6)
        for relative in links:
            self.assertTrue(relative.startswith("../../assets/typst/"))
            self.assertTrue((site / "guides/formats" / relative).is_file())
        self.assertFalse(
            [p for p in site.rglob("*") if p.suffix in {".typ", ".ttf", ".lock"}]
        )
        second = self.build("-v")
        self.assertEqual(second.stderr.count("Reused "), 9)
        self.assertTrue(all(f.is_file() for f in files))
        self.assertFalse(list(self.root.rglob(".zensical-typst-diagrams-*")))

    def test_inline_and_file_defaults(self):
        self.config.write_text(
            self.config.read_text() + 'format="webp"\nparams={kind="test"}\n'
        )
        sub = self.root / "docs/sub"
        sub.mkdir()
        (sub / "label.txt").write_text("Value")
        (sub / "test.md").write_text(
            '```typst caption="A < B"\n#read("label.txt") #sys.inputs.kind\n```\n'
        )
        (self.root / "source file.typ").write_text("#word")
        self.page.write_text(
            '```typst src="source file.typ" format="svg-outlined" alt="A & B" downloads="pdf"\n```\n\n'
            "````markdown\n```typst\nnot valid #)\n```\n````\n"
        )
        project = self.project()
        project.prepare()
        nested = (project.stage / "sub/test.md").read_text()
        self.assertIn(".webp", nested)
        self.assertIn("<figcaption>A &lt; B</figcaption>", nested)
        self.assertIn(sub / "label.txt", snapshot(project))
        html = (project.stage / "index.md").read_text()
        self.assertIn("not valid #)", html)
        self.assertIn('alt="A &amp; B"', html)
        self.assertIn("-outlined.svg", html)
        self.assertIn("Download PDF", html)
        self.assertNotIn("<figcaption", html)
        self.assertIn('<div class="typst-downloads">', html)
        self.assertNotIn(
            "<text", next((project.stage / "assets/typst").glob("*.svg")).read_text()
        )

    def test_source_change_failure_recovery_and_cleanup(self):
        project = self.project()
        project.prepare()
        article = project.stage / "index.md"
        original = article.read_bytes()
        self.preamble.write_text(self.preamble.read_text().replace("Hello", "New"))
        self.project().prepare()
        changed = article.read_bytes()
        self.assertNotEqual(changed, original)
        self.page.write_text("# Test\n\n```typst\n#let invalid = )\n```")
        with self.assertRaisesRegex(
            DiagramError,
            r"index.md:3:.*\[svg-outlined\].*compile.*index.md:4:\d+",
        ):
            self.project().prepare()
        self.assertEqual(article.read_bytes(), changed)
        self.page.write_text("# No figures\n")
        self.project().prepare()
        self.assertEqual(article.read_text(), "# No figures\n")
        self.assertFalse(list((project.stage / "assets/typst").iterdir()))

    def test_options_and_paths(self):
        for path in ("../outside.typ", "missing.typ"):
            with (
                self.subTest(source=path),
                self.assertRaisesRegex(DiagramError, "outside project|Missing input"),
            ):
                self.page.write_text(f'```typst src="{path}"\n```')
                self.project().prepare()
        for field in (
            'format="unknown"',
            'theme="missing"',
            'unknown="x"',
            'alt="a" alt="b"',
            'src="common.typ"',
        ):
            with self.subTest(field=field), self.assertRaises(DiagramError):
                self.page.write_text(f"```typst {field}\n#word\n```")
                self.project().prepare()
        project = self.project()
        project.stage.mkdir(parents=True)
        original = project.stage / "keep.md"
        original.write_text("untouched")
        with self.assertRaisesRegex(DiagramError, "unmanaged"):
            project.prepare()
        self.assertEqual(original.read_text(), "untouched")
        with self.assertRaisesRegex(DiagramError, "outside"):
            project.local("../outside.typ")

    def test_implicit_and_explicit_inputs(self):
        extra = self.root / "extra data.json"
        extra.write_text("[]")
        self.config.write_text(
            self.config.read_text()
            + 'inputs=["extra data.json"]\nparams={prefix="A"}\n'
            + 'downloads=["pdf", "pdf"]\n'
        )
        self.page.write_text("```typst\n#sys.inputs.prefix #word\n```\n" * 2)
        project = self.project()
        project.prepare()
        self.assertEqual(len(project.images), 2)
        self.assertIn(extra, snapshot(project))
        self.assertEqual(
            (project.stage / "index.md").read_text().count("Download PDF"), 2
        )
        with patch("subprocess.run", side_effect=AssertionError("Unexpected compile")):
            self.project().prepare()
        extra.write_text("[1]")
        with self.assertLogs("zensical_typst_diagrams", level="INFO") as logs:
            self.project().prepare()
        self.assertEqual(sum("Rendered " in s for s in logs.output), 2)
        self.config.write_text(
            self.config.read_text().replace('prefix="A"', 'prefix="B"')
        )
        next_project = self.project()
        next_project.prepare()
        self.assertFalse(set(project.images).intersection(next_project.images))

    def test_ordered_package_preamble(self):
        pkg = self.root / "example_styles"
        pkg.mkdir()
        (pkg / "__init__.py").touch()
        (pkg / "style.typ").write_text('#let greeting = "Hello"')
        self.config.write_text(
            self.config.read_text().replace(
                '"common.typ"', '["package:example_styles/style.typ","common.typ"]'
            )
        )
        self.preamble.write_text('#let word = greeting + "!"')
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            project = self.project()
            project.prepare()
        self.assertIn(pkg / "style.typ", snapshot(project))
        self.assertFalse(list(project.stage.rglob("*.typ")))

    def test_replacement_opt_out_and_selective_cache(self):
        # All three figures have the same source. Only their preambles differ.
        src = self.root / "one.typ"
        src.write_text("Example")
        custom = self.root / "new style.typ"
        custom.write_text("#let paper = 80pt")
        sizes = self.root / "size.typ"
        sizes.write_text("#set page(width: paper, height: 48pt, margin: 1pt)")
        self.page.write_text(
            '```typst src="one.typ"\n```\n\n'
            '```typst src="one.typ" preamble="new style.typ, size.typ" downloads="pdf"\n```\n\n'
            '```typst src="one.typ" preamble=""\n```\n'
        )
        project = self.project()
        project.prepare()
        self.assertEqual(len(project.images), 4)
        self.assertTrue({custom, sizes, self.preamble} <= snapshot(project).keys())
        article = project.stage / "index.md"

        def urls():
            return re.findall(r'<img src="([^"]+)"', article.read_text())

        default, overridden, bare = urls()
        self.assertIn('width="100pt"', (project.stage / default).read_text())
        self.assertIn('width="80pt"', (project.stage / overridden).read_text())
        self.assertNotIn('width="100pt"', (project.stage / bare).read_text())
        custom.write_text("#let paper = 90pt")
        with self.assertLogs("zensical_typst_diagrams", level="INFO") as logs:
            self.project().prepare()
        self.assertEqual(sum("Rendered " in msg for msg in logs.output), 2)
        self.assertEqual(sum("Reused " in msg for msg in logs.output), 2)
        self.assertEqual(urls()[::2], [default, bare])
        self.assertNotEqual(urls()[1], overridden)
        self.assertIn('width="90pt"', (project.stage / urls()[1]).read_text())

    def test_inline_override_uses_only_selected_package_and_local_files(self):
        self.preamble.write_text('#panic("default should be replaced")')
        self.page.write_text(
            '```typst preamble="package:zensical_typst_diagrams/library/icons.typ, label.typ"\n'
            '#word\n```\n\n```typst preamble=""\nUnstyled\n```\n'
        )
        label = self.root / "label.typ"
        label.write_text("#let word = str(icons.len())")
        project = self.project()
        project.prepare()
        self.assertNotIn(self.preamble, snapshot(project))
        self.assertIn(label, snapshot(project))
        self.assertTrue(any(p.name == "icons.typ" for p in snapshot(project)))
        label.write_text("// line one\n#let bad = )")
        with self.assertRaisesRegex(DiagramError, r"index.md:1:.*label.typ:2:"):
            self.project().prepare()

    def test_invalid_overrides_and_removed_theme_option(self):
        for name in (
            "missing.typ",
            "../outside.typ",
            "common.typ,,common.typ",
            "package:zensical_typst_diagrams/../outside.typ",
            "package:/style.typ",
            "package:no_such_package_zt/style.typ",
        ):
            self.page.write_text(f'```typst preamble="{name}"\nHello\n```')
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(DiagramError, "index.md:1:"),
            ):
                self.project().prepare()
        self.config.write_text(self.config.read_text() + 'theme="technical"\n')
        with self.assertRaisesRegex(DiagramError, "theme"):
            self.project()

    def test_unsafe_source_and_output_layouts(self):
        config = self.config.read_text()
        self.config.write_text(config + 'source_dir = "docs"\n')
        with self.assertRaisesRegex(DiagramError, "source_dir.*project.docs_dir"):
            self.project()
        for target in (
            "docs",
            "docs/nested",
            "site",
            "site/nested",
            "other/../docs",
            "",
            ".",
            "../outside",
            "/tmp/output",
        ):
            with self.subTest(target=target), self.assertRaises(DiagramError):
                self.config.write_text(config + f'build_dir = "{target}"\n')
                self.project()
        for line in (
            'site_dir = "docs"',
            'site_dir = ".artifacts"',
            'docs_dir = ".artifacts"',
        ):
            with (
                self.subTest(line=line),
                self.assertRaisesRegex(DiagramError, "separate"),
            ):
                self.config.write_text(
                    config.replace("[project]", f"[project]\n{line}")
                )
                self.project()
        self.config.write_text(config)
        project = self.project()
        project.build_dir.mkdir(parents=True)
        for directory in (project.stage, project.cache):
            directory.symlink_to(self.page.parent, target_is_directory=True)
            with self.assertRaisesRegex(DiagramError, "(?i)symlink"):
                self.project().prepare()
            directory.unlink()
        project.prepare()
        keep = self.root / "keep"
        keep.write_text("untouched")
        for directory in (project.source, project.stage):
            link = directory / "link"
            link.symlink_to(keep)
            with self.assertRaisesRegex(DiagramError, "(?i)symlink"):
                self.project().prepare()
            link.unlink()
        self.assertEqual(keep.read_text(), "untouched")

    def test_public_bytes_and_cli_exports(self):
        from zensical_typst_diagrams.render import render

        src = self.root / "one.typ"
        src.write_text(
            '#import "@local/diagram:0.1.0": sheet, txt\n'
            "#set page(width:auto,height:auto,margin:0pt)\n"
            "#sheet(120,80,{txt(15,42,greeting)})"
        )
        (self.root / "second.typ").write_text('#let greeting = word + "!"')
        target = self.root / "export"
        subprocess.run(
            [
                CLI,
                "render",
                src.name,
                "--mode",
                "all",
                "--preamble",
                "common.typ",
                "--preamble",
                "second.typ",
                "--root",
                self.root,
                "--out",
                target,
            ],
            cwd=self.root.parent,
            check=True,
            capture_output=True,
            timeout=20,
        )
        self.assertIn(b">Hello!</text>", (target / "one.svg").read_bytes())
        self.assertEqual(
            {p.name for p in target.iterdir() if p.is_file()},
            {"one.svg", "one-outlined.svg", "one.pdf"},
        )
        self.assertEqual(
            render(
                src,
                root=self.root,
                runtime=self.runtime,
                preamble=["common.typ", "second.typ"],
            ),
            (target / "one-outlined.svg").read_bytes(),
        )
        src.write_text("Plain")
        blocked = self.root / "file"
        blocked.write_text("unchanged")
        failed = subprocess.run(
            [CLI, "render", src.name, "--root", self.root, "--out", blocked],
            check=False,
            capture_output=True,
            timeout=20,
        )
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(blocked.read_text(), "unchanged")

    def test_live_import_and_recovery(self):
        shared = self.root / "shared.typ"
        shared.write_text('#let label = "One"')
        override = self.root / "override.typ"
        override.write_text('#import "/shared.typ": label')
        self.page.write_text('# Test\n\n```typst preamble="override.typ"\n#label\n```')
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            address = f"127.0.0.1:{sock.getsockname()[1]}"
        log = self.root / "serve.log"
        with (
            log.open("w") as writer,
            subprocess.Popen(
                [CLI, "serve", "--offline", "-f", self.config, "-a", address],
                stdout=writer,
                stderr=subprocess.STDOUT,
                cwd=self.root.parent,
            ) as server,
        ):

            def wait_for(waiting, contains=""):
                deadline = time.monotonic() + 15
                while server.poll() is None and time.monotonic() < deadline:
                    if "Serving " in log.read_text():
                        try:
                            with urlopen(
                                "http://" + address + "/", timeout=1
                            ) as response:
                                html = response.read().decode()
                            match = re.search('assets/typst/[^"]+svg', html)
                            if match and contains in html and waiting(match.group()):
                                return match.group()
                        except HTTPError as exc:
                            exc.close()  # A 404 is possible during the initial build.
                        except OSError:
                            pass
                    time.sleep(0.15)
                self.fail(log.read_text()[-800:])

            try:
                initial = wait_for(bool)
                shared.write_text("#let broken = )")
                wait_for(lambda asset: asset == initial and "error:" in log.read_text())
                shared.write_text('#import "new label.typ": label')
                wait_for(
                    lambda asset: (
                        asset == initial and "new label.typ" in log.read_text()
                    )
                )
                (self.root / "new label.typ").write_text('#let label = "Two"')
                new = wait_for(lambda asset: asset != initial)
                override.write_text('#let label = "Three"')
                final = wait_for(lambda asset: asset not in (initial, new))
                time.sleep(0.9)
                self.assertEqual(final, wait_for(bool))
                self.assertEqual(log.read_text().count("No issues found"), 3)

                original = self.config.read_text()
                self.config.write_text(original + 'format = "bad-format"\n')
                wait_for(
                    lambda asset: asset == final and "bad-format" in log.read_text()
                )
                self.config.write_text(original.replace('"Test"', '"Renamed manual"'))
                self.assertEqual(final, wait_for(bool, contains="Renamed manual"))
                self.assertEqual(
                    len(list(self.root.glob(".zensical-typst-diagrams-*.toml"))), 1
                )
                self.assertIn("Renamed manual", self.config.read_text())
            finally:
                server.terminate()
                server.wait(timeout=6)
        self.assertFalse(list(self.root.glob(".zensical-typst-diagrams-*")))
