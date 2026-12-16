"""Assemble instrumented geometry and native, selectable SVG labels."""

import math
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

SVG = "{http://www.w3.org/2000/svg}"
LABEL_SCHEMA = "zensical.typst-diagrams.label.v1"
QUERY = (
    "query(metadata).map(it => it.value).filter(v => type(v) == dictionary "
    f'and v.at("schema", default: none) == "{LABEL_SCHEMA}")'
)


def text_element(item):
    s = item["label"]
    if not isinstance(s, str) or not s.strip() or any(c in s for c in "\n\r\t"):
        raise ValueError("Expected a nonempty single-line label")
    if item["anchor"] not in ("start", "middle", "end"):
        raise ValueError("Unsupported SVG text anchor")
    if (
        not all(
            type(item[k]) in (int, float) and math.isfinite(item[k])
            for k in ("x", "y", "size", "weight")
        )
        or item["size"] <= 0
    ):
        raise ValueError("Invalid label coordinates or typography")
    if not re.fullmatch(r"#[a-fA-F0-9]{6}(?:[a-fA-F0-9]{2})?", item["fill"]):
        raise ValueError("Expected RGB or RGBA label fill")
    if type(item["mono"]) is not bool:
        raise ValueError("Expected a boolean for monospace labels")
    attrs = {
        "x": item["x"],
        "y": item["y"],
        "text-anchor": item["anchor"],
        "font-family": "monospace" if item["mono"] else "serif",
        "font-size": item["size"],
        "font-weight": item["weight"],
        "fill": item["fill"],
    }
    angle = item.get("angle", 0)
    if type(angle) not in (int, float) or not math.isfinite(angle):
        raise ValueError("Expected a finite label angle in degrees")
    if angle:
        # CeTZ uses positive counterclockwise angles; SVG's y-axis points down.
        attrs["transform"] = f"rotate({-angle} {item['x']} {item['y']})"
    params = " ".join(f"{k}={quoteattr(str(v))}" for k, v in attrs.items())
    return f"<text {params}>{escape(s)}</text>"


def compose(geometry, items):
    if not items:
        raise ValueError(
            f"No {LABEL_SCHEMA} metadata. Use txt() or request svg-outlined."
        )
    base = ET.fromstring(geometry)
    if base.tag != SVG + "svg" or not geometry.rstrip().endswith(b"</svg>"):
        raise ValueError("Expected a single SVG document")
    # With the pinned CLI, leftover glyphs mean a label bypassed txt().
    if any(el.tag in (SVG + "text", SVG + "use") for el in base.iter()):
        raise ValueError(
            "Unexpected text or glyph in geometry. Use txt() for all labels."
        )
    try:
        labels = "\n".join(text_element(item) for item in items)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"Invalid {LABEL_SCHEMA} metadata: {exc}. Use txt() or svg-outlined."
        ) from exc
    title = escape(items[0]["label"])
    result = (
        geometry.rsplit(b"</svg>", 1)[0]
        + (
            f'\n<title>{title}</title>\n<g id="labels" xml:space="preserve">\n'
            f"{labels}\n</g>\n</svg>\n"
        ).encode()
    )
    if [t.text for t in ET.fromstring(result).iter(SVG + "text")] != [
        i["label"] for i in items
    ]:
        raise ValueError("SVG label verification failed")
    return result
