"""Exercise the installed distribution with real Typst and pinned fixtures."""

import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

from zensical_typst_diagrams import editable_svg, runtime
from zensical_typst_diagrams.render import VECTORS, DiagramError, Renderer

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Exports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = runtime.Runtime(
            Path(os.environ["ZENSICAL_TYPST_DIAGRAMS_RUNTIME"])
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Typst check ")
        self.addCleanup(tmp.cleanup)
        # macOS exposes its temporary directory through a symlink.
        self.root = Path(tmp.name).resolve() / "project"
        self.root.mkdir()
        self.cache = self.root / "cache"
        self.engine = Renderer(self.root, self.runtime, self.cache)

    def test_documented_queue_exports(self):
        engine = Renderer(PROJECT_ROOT, self.runtime, self.cache)
        source = Path("diagrams/queue.typ")

        with ThreadPoolExecutor(max_workers=2) as pool:
            paths = dict(
                zip(
                    VECTORS,
                    pool.map(lambda mode: engine.render(source, mode=mode), VECTORS),
                    strict=True,
                )
            )
        self.assertEqual(len(set(paths.values())), 3)

        pdf = PdfReader(paths["pdf"])
        self.assertEqual(len(pdf.pages), 1)
        page = pdf.pages[0]
        self.assertEqual((page.mediabox.width, page.mediabox.height), (240, 80))
        self.assertIn("Job queue", page.extract_text())
        resources = page["/Resources"]
        assert isinstance(resources, dict)
        fonts = resources["/Font"]
        self.assertTrue(fonts)
        for font in fonts.values():
            face = font.get_object()["/DescendantFonts"][0].get_object()
            self.assertTrue(
                {"/FontFile2", "/FontFile3"} & face["/FontDescriptor"].keys()
            )

        outlined = ET.parse(paths["svg-outlined"]).getroot()
        self.assertEqual(outlined.get("viewBox"), "0 0 240 80")
        self.assertFalse(outlined.findall(".//{*}text"))
        self.assertTrue(outlined.findall(".//{*}path"))

        raw = paths["svg"].read_bytes()
        svg = ET.fromstring(raw)
        self.assertEqual(svg.get("viewBox"), "0 0 240 80")
        texts = svg.findall(".//{*}text")
        self.assertEqual(
            [t.text for t in texts],
            ["Job queue", "Producer", "Queue", "Worker", "jobs.enqueue()"],
        )
        self.assertEqual(
            [t.get("font-family") for t in texts], ["serif"] * 4 + ["monospace"]
        )
        self.assertEqual(texts[0].get("font-weight"), "700")
        self.assertFalse(svg.findall(".//{*}use"))
        self.assertNotIn(b"@font-face", raw)
        self.assertNotIn(b"data:font/", raw)

    def test_rasters_and_resolution(self):
        source = self.root / "drawing.typ"
        source.write_text(
            "#set page(width: 72pt, height: 72pt, margin: 0pt, fill: none)\nHello"
        )
        for mode, dpi in [("png", 96), ("webp", 144), ("jpeg", 192)]:
            path = self.engine.render(source, mode=mode, dpi=dpi)
            with Image.open(path) as image:
                self.assertEqual(image.size, (dpi, dpi))
                self.assertEqual(image.format, mode.upper())
                if mode == "jpeg":
                    self.assertEqual(image.getpixel((0, dpi - 1)), (255, 255, 255))
                else:
                    self.assertEqual(image.getchannel("A").getpixel((0, dpi - 1)), 0)

    def test_label_protocol(self):
        item = {
            "label": 'A & B < C  ·  "θ"',
            "x": 17,
            "y": 33,
            "anchor": "middle",
            "weight": 400,
            "fill": "#151b21",
            "size": 11,
            "mono": False,
        }
        geometry = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        data = editable_svg.compose(geometry, [item])
        self.assertEqual(ET.fromstring(data).findtext(".//{*}text"), item["label"])
        self.assertNotIn(b"transform=", data)
        for override in [
            {"label": "a\nb"},
            {"anchor": "top"},
            {"x": float("nan")},
            {"angle": float("inf")},
            {"angle": True},
            {"angle": "90"},
            {"mono": "yes"},
        ]:
            with self.assertRaises(ValueError):
                editable_svg.compose(geometry, [item | override])
        with self.assertRaisesRegex(ValueError, r"label\.v1.*svg-outlined"):
            editable_svg.compose(geometry, [{"label": "Missing position"}])
        with self.assertRaisesRegex(ValueError, "glyph"):
            editable_svg.compose(geometry.replace(b"</svg>", b"<use/></svg>"), [item])

    def test_rotated_caption(self):
        source = self.root / "rotated.typ"
        source.write_text("""#import "@local/diagram:0.1.0": sheet, caption
#set page(width: auto, height: auto, margin: 0pt)
#sheet(160, 220, { caption(80, 110, "RC / sim", angle: 90deg) })
""")
        svg = ET.parse(self.engine.render(source, mode="svg"))
        (label,) = svg.findall(".//{*}text")
        self.assertEqual(label.text, "RC / sim")
        self.assertEqual(label.get("text-anchor"), "middle")
        self.assertEqual(label.get("transform"), "rotate(-90.0 40.0 55.0)")

        outlined = ET.parse(self.engine.render(source, mode="svg-outlined"))
        self.assertFalse(outlined.findall(".//{*}text"))
        self.assertTrue(outlined.findall(".//{*}use"))
        pdf = PdfReader(self.engine.render(source, mode="pdf"))
        self.assertEqual(pdf.pages[0].extract_text(orientations=90).strip(), "RC / sim")

    def test_cache_and_label_only_dependency(self):
        source = self.root / "diagram.typ"
        label = self.root / "label.txt"
        label.write_text("One")
        source.write_text("""#import "@local/diagram:0.1.0": sheet, txt
#set page(width:auto, height:auto, margin:0pt)
#sheet(200,100, {
  if sys.inputs.at("layer", default: "full") == "full" {
    txt(10,50,read("label.txt"))
  }
  txt(10,80,"Two")
})""")
        original = self.engine.render(source, mode="svg")
        self.assertIn(label, self.engine.dependencies)
        other = self.root / "other.typ"
        other.write_text("Hello")
        untouched = self.engine.render(other)
        label.write_text("Three")
        changed = self.engine.render(source, mode="svg")
        self.assertNotEqual(changed, original)
        self.assertIn(b">Three</text>", changed.read_bytes())
        with patch("subprocess.run", side_effect=AssertionError("unexpected compile")):
            self.assertEqual(self.engine.render(other), untouched)
            self.assertEqual(self.engine.render(source, mode="svg"), changed)
        label.unlink()
        with self.assertRaisesRegex(DiagramError, "label.txt"):
            self.engine.render(source, mode="svg")
        label.write_text("Three")
        self.assertEqual(self.engine.render(source, mode="svg"), changed)

    def test_cache_integrity_and_renderer_changes(self):
        source = self.root / "one.typ"
        source.write_text("One")
        path = self.engine.render(source)
        data = path.read_bytes()
        (index,) = self.cache.glob("*.json")
        for invalid in ("unreadable", '{"inputs": [], "sha256": "wrong"}'):
            index.write_text(invalid)
            with self.assertLogs("zensical_typst_diagrams", level="INFO") as logs:
                self.engine.render(source)
            self.assertIn("Rendered", logs.output[0])
        path.write_bytes(b"incomplete")
        self.assertEqual(self.engine.render(source).read_bytes(), data)
        path.unlink()
        self.assertEqual(self.engine.render(source).read_bytes(), data)
        with (
            patch("zensical_typst_diagrams.render.RENDERER", "revision"),
            self.assertLogs("zensical_typst_diagrams", level="INFO") as logs,
        ):
            self.engine.render(source)
        self.assertIn("Rendered", logs.output[0])

    def test_transitive_input_invalidates_only_consumers(self):
        shared = self.root / "shared.typ"
        shared.write_text('#let label = "First"')
        (self.root / "middle.typ").write_text('#import "shared.typ": label')
        paths = [self.root / f"{i}.typ" for i in range(3)]
        for path in paths[:2]:
            path.write_text(f'#import "middle.typ": label\n#label {path.stem}')
        paths[2].write_text("Independent")
        first = [self.engine.render(p) for p in paths]
        shared.write_text('#let label = "Second"')
        with self.assertLogs("zensical_typst_diagrams", level="INFO") as logs:
            second = [self.engine.render(p) for p in paths]
        self.assertEqual(
            [p != q for p, q in zip(first, second, strict=True)], [True, True, False]
        )
        self.assertEqual(sum("Reused" in line for line in logs.output), 1)
        shared.unlink()
        for path in paths[:2]:
            with self.assertRaisesRegex(DiagramError, "shared.typ"):
                self.engine.render(path)
        shared.write_text('#let label = "Second"')
        self.assertEqual([self.engine.render(p) for p in paths], second)

    def test_plain_source_and_explicit_parameters(self):
        source = self.root / "input.typ"
        source.write_text('#assert(not ("theme" in sys.inputs))\nPlain')
        self.engine.render(source)
        source.write_text("#sys.inputs.theme")
        self.engine.render(source, inputs={"theme": "author-defined"})
        with self.assertRaisesRegex(DiagramError, "reserved"):
            self.engine.render(source, inputs={"layer": "geometry"})

    def test_invalid_sources_and_modes(self):
        source = self.root / "bad input.typ"
        source.write_text("Hello")
        with self.assertRaisesRegex(DiagramError, "svg-outlined"):
            self.engine.render(source, mode="svg")
        for kwargs in [{"mode": "gif"}, {"preamble": ["../escape.typ"]}, {"dpi": 0}]:
            with self.assertRaises(DiagramError):
                self.engine.render(source, **kwargs)
        source.write_text("#let broken = )")
        with self.assertRaisesRegex(
            DiagramError, r"\[pdf\].*compile.*bad input.typ:1:\d+"
        ):
            self.engine.render(source, mode="pdf")
        source.write_text("First#pagebreak()Second")
        for mode in VECTORS:
            with self.assertRaisesRegex(DiagramError, "multiple images|single-page"):
                self.engine.render(source, mode=mode)
        self.assertFalse(self.cache.exists())
        with (
            patch("subprocess.run", side_effect=subprocess.TimeoutExpired("typst", 1)),
            self.assertRaisesRegex(DiagramError, "compile timed out"),
        ):
            self.engine.render(source)

    def test_roots_and_same_basename(self):
        paths = []
        for title in ("a folder", "another"):
            path = self.root / title / "same.typ"
            path.parent.mkdir()
            (path.parent / "caption.txt").write_text(title)
            path.write_text('#read("caption.txt")')
            paths.append(self.engine.render(path))
        self.assertNotEqual(*paths)
        outside = self.root.parent / "outside.typ"
        outside.write_text("Outside")
        link = self.root / "symlink.typ"
        link.symlink_to(outside)
        for target in (link, outside):
            with self.assertRaisesRegex(DiagramError, "outside"):
                self.engine.render(target)
        path = self.root / "include.typ"
        path.write_text('#include "symlink.typ"')
        with self.assertRaises(DiagramError):
            self.engine.render(path)

    def test_installer_rejects_missing_and_corrupt_runtime(self):
        dest = self.root / "runtime"
        with self.assertRaisesRegex(ValueError, "Missing compiler"):
            runtime.Runtime(dest)
        with self.assertRaisesRegex(ValueError, "Offline cache miss"):
            runtime.install(dest, self.cache, True)
        (self.cache / runtime.archive_name()).write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            runtime.install(dest, self.cache, True)
        self.assertFalse(dest.exists())
        with (
            patch(
                "zensical_typst_diagrams.runtime.urlopen",
                side_effect=OSError("network down"),
            ),
            self.assertRaisesRegex(OSError, "network down"),
        ):
            runtime.install(dest, self.root / "empty", False)
        self.assertFalse(dest.exists())
        shutil.copytree(self.runtime.path, dest)
        library = dest / "local/local/diagram/0.1.0/icons.typ"
        library.write_text("changed")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            runtime.Runtime(dest)
        (dest / "runtime.lock.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "lock changed"):
            runtime.Runtime(dest)
