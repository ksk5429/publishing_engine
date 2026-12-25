"""
LaTeX → native Word OMML equation handler.

Two methods available (in priority order):
  1. markdocx's math_renderer: LaTeX → MathML → OMML (pure Python, no external deps)
  2. pandoc subprocess: LaTeX → .docx → extract OMML (fallback)

Both produce EDITABLE native Word equations — not images.
"""
from __future__ import annotations

import copy
import logging
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from lxml import etree

sys.path.insert(0, str(Path(__file__).parent))

log = logging.getLogger("equation_handler")

OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _fill_gaps(omml: etree._Element | None) -> etree._Element | None:
    """Fill the parts that math_renderer leaves empty: Word shows an empty part as a dotted box.

    What follows a sum or an integral becomes its operand. A base that is not there, as in
    "m$^2$", becomes a space without a width.
    """
    if omml is not None:
        for nary in reversed(list(omml.iter(f"{{{OMML_NS}}}nary"))):  # the inner sum first
            operand = nary.find(f"{{{OMML_NS}}}e")
            following = nary.getnext()
            if len(operand) == 0 and following is not None:
                operand.append(following)
        for part in reversed(list(omml.iter(f"{{{OMML_NS}}}e"))):  # the inner part first
            if not any(text.text for text in part.iter(f"{{{OMML_NS}}}t")):
                for child in list(part):
                    part.remove(child)
                run = etree.SubElement(part, f"{{{OMML_NS}}}r")
                etree.SubElement(run, f"{{{OMML_NS}}}t").text = "\u200b"
    return omml


def _name_unknown_commands(latex: str, omml: etree._Element) -> None:
    """Warn about commands such as \\SI: math_renderer prints what it does not know as typed."""
    shown = "".join(omml.itertext())
    unknown = [command for command in re.findall(r"\\(?:[A-Za-z]+|.)", latex) if command in shown]
    if unknown:
        log.warning("not known, printed as typed: %s in the formula %s", " ".join(unknown), latex)


def _try_markdocx(latex: str) -> etree._Element | None:
    """Use markdocx's MathML→OMML converter (pure Python)."""
    try:
        from math_renderer import latex_to_omml_para, latex_to_omml
        result = latex_to_omml_para(latex)
        if result is not None:
            return _fill_gaps(result)
        result = latex_to_omml(latex)
        return _fill_gaps(result)
    except Exception as e:
        log.debug("markdocx math_renderer failed: %s", e)
        return None


def inline_equation(latex: str, size, color=None) -> etree._Element | None:
    """Return a formula inside a line of text as native OMML, in the size of that text."""
    try:
        from math_renderer import latex_to_omml
        omml = _fill_gaps(latex_to_omml(latex))
    except Exception as e:
        log.debug("markdocx math_renderer failed: %s", e)
        return None
    if omml is None:
        return None
    _name_unknown_commands(latex, omml)

    def run_props():
        props = OxmlElement("w:rPr")
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:ascii"), "Cambria Math")
        fonts.set(qn("w:hAnsi"), "Cambria Math")
        props.append(fonts)
        if color is not None:
            el = OxmlElement("w:color")
            el.set(qn("w:val"), str(color))
            props.append(el)
        el = OxmlElement("w:sz")
        el.set(qn("w:val"), str(int(size.pt * 2)))
        props.append(el)
        return props

    for text in omml.iter(f"{{{OMML_NS}}}t"):
        text.addprevious(run_props())
    # Word draws bars, roots, brackets and sum signs itself, in the color and size given here
    for name in ("acc", "bar", "borderBox", "d", "f", "nary", "rad"):
        for part in omml.iter(f"{{{OMML_NS}}}{name}"):
            props = part.find(f"{{{OMML_NS}}}{name}Pr")
            if props is None:
                props = etree.Element(f"{{{OMML_NS}}}{name}Pr")
                part.insert(0, props)
            etree.SubElement(props, f"{{{OMML_NS}}}ctrlPr").append(run_props())
    return omml


def _try_pandoc(latex: str) -> etree._Element | None:
    """Use pandoc subprocess to convert LaTeX → OMML."""
    pandoc = shutil.which("pandoc")
    if pandoc is None and Path(r"C:/Program Files/Pandoc/pandoc.exe").exists():
        pandoc = r"C:/Program Files/Pandoc/pandoc.exe"
    if pandoc is None:
        return None

    with tempfile.TemporaryDirectory() as tmp:
        md_path = Path(tmp) / "eq.md"
        docx_path = Path(tmp) / "eq.docx"
        md_path.write_text(f"$${latex}$$", encoding="utf-8")
        result = subprocess.run(
            [pandoc, str(md_path), "-o", str(docx_path)],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode != 0 or not docx_path.exists():
            return None
        try:
            doc = Document(str(docx_path))
        except Exception:
            return None
        ns = {"m": OMML_NS}
        for p in doc.paragraphs:
            found = p._p.findall(f".//{{{OMML_NS}}}oMathPara")
            if found:
                return copy.deepcopy(found[0])
            found = p._p.findall(f".//{{{OMML_NS}}}oMath")
            if found:
                return copy.deepcopy(found[0])
    return None


def add_equation(doc: Document, latex: str, eq_num: int) -> bool:
    """Add a display equation with native OMML and equation number.
    Returns True if native rendering succeeded."""
    clean = latex.strip()
    if not clean:
        return False

    # Try markdocx first (fast, pure Python), then pandoc (subprocess).
    # markdocx does not know "aligned"; inside one equation "split" means the same.
    omml = _try_markdocx(clean.replace("{aligned}", "{split}"))
    if omml is None:
        log.debug("markdocx failed for eq %d, trying pandoc...", eq_num)
        omml = _try_pandoc(clean)

    if omml is not None:
        _name_unknown_commands(clean, omml)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True  # the number does not go to the next page alone
        p._p.append(omml)

        p2 = doc.add_paragraph()
        p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p2.paragraph_format.first_line_indent = Pt(0)
        p2.paragraph_format.space_before = Pt(0)
        p2.paragraph_format.space_after = Pt(6)
        r = p2.add_run(f"({eq_num})")
        r.font.name = "Times New Roman"
        r.font.size = Pt(11)
        return True

    # Fallback: italic text
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(f"  {clean}    ({eq_num})")
    r.font.name = "Times New Roman"
    r.font.size = Pt(11)
    r.font.italic = True
    log.warning("equation %d: fallback italic text", eq_num)
    return False
