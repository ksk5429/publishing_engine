"""
Shared DOCX rendering engine for all PhD papers.

Replicates Paper A's publication-grade styling with full control over
every element. No Quarto dependency — builds DOCX from scratch using
python-docx.

Features:
  - Times New Roman 11pt body, 14/12/11pt headings (navy #003366)
  - Proper title page with author, affiliation, email, ORCID
  - Abstract block (italic, reduced margins)
  - Keywords and Highlights
  - Section numbering (1, 1.1, 2, 2.1, ...)
  - Figures embedded with numbered captions
  - Booktabs tables (header shading, no vertical borders)
  - Native Word equations: display equations, and $...$ inside any text
  - Running header + page numbers in footer
  - CRediT, COI, AI disclosure, Acknowledgements blocks
  - Hanging-indent reference list

Usage by per-paper renderers:
    from docx_engine import DocxBuilder
    b = DocxBuilder(title="...", authors=[...], running_header="...")
    b.heading("Introduction", level=1)
    b.paragraph("Body text...")
    b.figure("figures/fig1.png", "Caption text.")
    b.save("manuscript_styled.docx")
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt, Inches, RGBColor

from equation_handler import add_equation, inline_equation
from qmd_parser import FORMULA, as_list

BODY_FONT = "Times New Roman"
BODY_SIZE = Pt(11)
H1_SIZE = Pt(14)
H2_SIZE = Pt(12)
H3_SIZE = Pt(11)
CAP_SIZE = Pt(10)
SMALL_SIZE = Pt(9)

NAVY = RGBColor(0x00, 0x33, 0x66)
DARK_NAVY = RGBColor(0x1F, 0x38, 0x64)
INK = RGBColor(0x20, 0x20, 0x20)
GREY = RGBColor(0x55, 0x55, 0x55)
RED = RGBColor(0xC6, 0x28, 0x28)
HEADER_FILL = "D9E1F2"
ALT_ROW_FILL = "F5F7FB"

MAX_FIGURE_HEIGHT = 8.0  # inches. The page has 9 between its margins, and the caption needs some of them
_UNITS = {"in": 1, "cm": 1 / 2.54, "mm": 1 / 25.4, "pt": 1 / 72, "pc": 1 / 6, "px": 1 / 96, "": 1 / 96}

log = logging.getLogger("docx_engine")


def find_picture(folder: Path, typed: str) -> Path:
    """The file of a picture. As in Quarto its path may have "%20" for a space, stand between "<" and ">", or have a
    title in quotes behind it."""
    typed = re.sub(r"""\s+(["']).*\1$""", "", typed.strip())
    typed = re.sub(r"^<(.*)>$", r"\1", typed)
    path = Path(folder) / typed
    return path if os.path.exists(path) else Path(folder) / unquote(typed)


def _picture(path: Path) -> str | BytesIO:
    """A picture for Word. A PDF is drawn as a PNG, if there is none of the same name that is as new."""
    if path.suffix.lower() != ".pdf":
        return str(path)
    png = path.with_suffix(".png")
    if png.exists() and png.stat().st_mtime > path.stat().st_mtime - 60:  # one script may write both
        return str(png)
    import pymupdf
    with pymupdf.open(str(path)) as doc:
        return BytesIO(doc[0].get_pixmap(dpi=200).tobytes("png"))


def _inches(size: str, whole: float) -> float:
    """A size such as "80%", "4in" or "300px" in inches, 0 if it is none. `whole` is 100 %."""
    m = re.fullmatch(r"([\d.]+)\s*(%|[a-z]*)", size.strip().lower())
    if not m or m[2] not in ("%", *_UNITS) or m[1].count(".") > 1 or m[1] == ".":
        return 0
    return float(m[1]) * (whole / 100 if m[2] == "%" else _UNITS[m[2]])


def _add_text(p, text: str, size, italic: bool | None = None, bold: bool | None = None,
              color: RGBColor | None = None) -> None:
    """Add text to a paragraph. A formula in $...$ becomes a native Word formula."""
    for i, part in enumerate(FORMULA.split(text)):
        if i % 2:
            omml = inline_equation(part, size, color)
            if omml is not None:
                p._p.append(omml)
                continue
            log.warning("formula written as plain text: %s", part)
        if part:
            r = p.add_run(part.replace(r"\$", "$"))
            r.font.name = BODY_FONT
            r.font.size = size
            r.font.italic = italic
            r.font.bold = bold
            if color is not None:
                r.font.color.rgb = color


# The file format fixes the order of the properties of a table cell
_CELL_PROPERTIES = ("w:tcBorders", "w:shd", "w:noWrap", "w:tcMar", "w:textDirection",
                    "w:tcFitText", "w:vAlign", "w:hideMark")


def _shade(cell, fill_hex: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:shd"))
    if existing is not None:
        tc_pr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.insert_element_before(shd, *_CELL_PROPERTIES[2:])


def _remove_borders(tbl):
    tbl_pr = tbl._tbl.tblPr
    if tbl_pr is None:
        return
    existing = tbl_pr.find(qn("w:tblBorders"))
    if existing is not None:
        tbl_pr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        borders.append(el)
    tbl_pr.insert_element_before(borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")


def _add_rule(row, edge="bottom", color="003366", sz="6"):
    for cell in row.cells:
        tc_pr = cell._tc.get_or_add_tcPr()
        borders = tc_pr.find(qn("w:tcBorders"))
        if borders is None:
            borders = OxmlElement("w:tcBorders")
            tc_pr.insert_element_before(borders, *_CELL_PROPERTIES[1:])
        for old in borders.findall(qn(f"w:{edge}")):
            borders.remove(old)
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:color"), color)
        borders.append(el)


def _page_number(paragraph):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


class DocxBuilder:
    def __init__(
        self,
        title: str,
        authors: list[dict],
        running_header: str,
        abstract: str = "",
        keywords: list[str] | None = None,
        highlights: list[str] | None = None,
        abstract_revised_by: str = "",
        contents: bool = True,
    ):
        self.doc = Document()
        self.title = title
        self.authors = authors
        self.running_header = running_header
        self.abstract_text = abstract
        self.abstract_revised_by = abstract_revised_by
        self.keywords = keywords or []
        self.highlights = highlights or []
        self._section_counters = [0, 0, 0]
        self._fig_num = 0
        self._tbl_num = 0
        self._eq_num = 0
        self._ins_num = 0
        self._configure()
        self._title_page()
        if contents:
            self._table_of_contents()

    def _configure(self):
        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

        style = self.doc.styles["Normal"]
        style.font.name = BODY_FONT
        style.font.size = BODY_SIZE
        style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        style.paragraph_format.first_line_indent = Inches(0.25)
        style.paragraph_format.space_after = Pt(4)

        header = section.header
        p = header.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(self.running_header)
        r.font.name = BODY_FONT
        r.font.size = SMALL_SIZE
        r.font.italic = True
        r.font.color.rgb = GREY

        footer = section.footer
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _page_number(fp)

    def _title_page(self):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.space_before = Pt(48)
        _add_text(p, self.title, Pt(16), bold=True, color=NAVY)

        self.doc.add_paragraph()  # spacer

        # Build affiliation map: unique affiliations → letter labels (a, b, c... and aa, bb... behind z)
        affil_map: dict[str, str] = {}
        for au in self.authors:
            for aff in as_list(au.get("affiliation")):
                n = len(affil_map)
                affil_map.setdefault(aff, chr(ord("a") + n % 26) * (n // 26 + 1))

        # Author names in single line: "Name^a, Name^a,*"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.space_after = Pt(4)
        for i, au in enumerate(self.authors):
            if i > 0:
                r = p.add_run(", ")
                r.font.name = BODY_FONT
                r.font.size = Pt(11)
            r = p.add_run(au["name"])
            r.font.name = BODY_FONT
            r.font.size = Pt(11)
            r.font.bold = True
            # Superscript affiliation label
            label = ",".join(affil_map[aff] for aff in as_list(au.get("affiliation")))
            sup_text = label
            if au.get("corresponding"):
                sup_text += ",*" if label else "*"
            if sup_text:
                r2 = p.add_run(f" {sup_text}")
                r2.font.name = BODY_FONT
                r2.font.size = Pt(8)
                r2.font.superscript = True

        # Affiliation lines with letter labels
        for aff, label in affil_map.items():
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(f"{label} ")
            r.font.name = BODY_FONT
            r.font.size = Pt(9)
            r.font.superscript = True
            r2 = p.add_run(aff)
            r2.font.name = BODY_FONT
            r2.font.size = Pt(10)
            r2.font.italic = True

        # What the star means, with the address of the corresponding author or of all of them
        corresponding = [a for a in self.authors if a.get("corresponding")]
        emails = [a["email"] for a in corresponding if a.get("email")]
        if corresponding:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_before = Pt(4)
            plural = "s" if len(corresponding) > 1 else ""
            r = p.add_run(f"* Corresponding author{plural}{': ' if emails else ''}")
            r.font.name = BODY_FONT
            r.font.size = SMALL_SIZE
            r.font.color.rgb = GREY
            r2 = p.add_run(", ".join(emails))
            r2.font.name = BODY_FONT
            r2.font.size = SMALL_SIZE
            r2.font.color.rgb = NAVY

        # ── Abstract block (italic, indented, reduced size) ──
        if self.abstract_text:
            self.doc.add_paragraph()
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run("Abstract")
            r.font.name = BODY_FONT
            r.font.size = H2_SIZE
            r.font.bold = True
            r.font.color.rgb = NAVY

            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.left_indent = Inches(0.4)
            p.paragraph_format.right_indent = Inches(0.4)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _add_text(p, self.abstract_text.strip(), Pt(10), italic=True,
                      color=RED if self.abstract_revised_by else None)
            if self.abstract_revised_by:
                self.mark_inserted(p, self.abstract_revised_by)

        # ── Keywords ──
        if self.keywords:
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.left_indent = Inches(0.4)
            p.paragraph_format.space_before = Pt(6)
            r = p.add_run("Keywords: ")
            r.font.name = BODY_FONT
            r.font.size = Pt(10)
            r.font.bold = True
            r2 = p.add_run("; ".join(self.keywords))
            r2.font.name = BODY_FONT
            r2.font.size = Pt(10)

        # ── Highlights ──
        if self.highlights:
            self.doc.add_paragraph()
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            r = p.add_run("Highlights")
            r.font.name = BODY_FONT
            r.font.size = H2_SIZE
            r.font.bold = True
            r.font.color.rgb = NAVY
            for h in self.highlights:
                p = self.doc.add_paragraph()
                p.paragraph_format.first_line_indent = Pt(0)
                p.paragraph_format.left_indent = Inches(0.5)
                p.paragraph_format.first_line_indent = Inches(-0.2)
                p.paragraph_format.space_after = Pt(2)
                _add_text(p, f"\u2022  {h}", Pt(10))

        self.doc.add_page_break()

    def _table_of_contents(self):
        """A field that the user updates in Word (F9). The contents then stand in the place of the hint."""
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        r = p.add_run("Table of Contents")
        r.font.name = BODY_FONT
        r.font.size = H1_SIZE
        r.font.bold = True
        r.font.color.rgb = NAVY

        toc_para = self.doc.add_paragraph()
        toc_para.paragraph_format.first_line_indent = Pt(0)
        r = toc_para.add_run()
        fld_begin = OxmlElement("w:fldChar")
        fld_begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = r'TOC \o "1-3" \h \z \u'
        fld_sep = OxmlElement("w:fldChar")
        fld_sep.set(qn("w:fldCharType"), "separate")
        placeholder_r = OxmlElement("w:r")
        placeholder_t = OxmlElement("w:t")
        placeholder_t.text = "Right-click → Update Field to populate (Word: References → Update Table)."
        placeholder_r.append(placeholder_t)
        fld_end = OxmlElement("w:fldChar")
        fld_end.set(qn("w:fldCharType"), "end")
        r._r.append(fld_begin)
        r._r.append(instr)
        r._r.append(fld_sep)
        toc_para._p.append(placeholder_r)
        toc_para.add_run()._r.append(fld_end)

        self.doc.add_page_break()

    def heading(self, text: str, level: int = 1, numbered: bool = True, number: str | None = None) -> str:
        """Add a heading. It has the given number, such as "2.1", else the next one of its level."""
        if number and numbered and level <= 3:
            display = f"{number}. {text}"
        elif numbered and level <= 3:
            if level == 1:
                self._section_counters[0] += 1
                self._section_counters[1] = 0
                self._section_counters[2] = 0
                num = f"{self._section_counters[0]}. "
            elif level == 2:
                self._section_counters[1] += 1
                self._section_counters[2] = 0
                num = f"{self._section_counters[0]}.{self._section_counters[1]}. "
            else:
                self._section_counters[2] += 1
                num = f"{self._section_counters[0]}.{self._section_counters[1]}.{self._section_counters[2]}. "
            display = f"{num}{text}"
        else:
            display = text

        style_name = {1: "Heading 1", 2: "Heading 2", 3: "Heading 3"}.get(level, "Heading 3")
        try:
            p = self.doc.add_paragraph(style=style_name)
        except KeyError:
            p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(14 if level == 1 else 10)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.first_line_indent = Pt(0)
        if level <= 2:
            _add_text(p, display, H1_SIZE if level == 1 else H2_SIZE, bold=True, color=NAVY)
        else:
            _add_text(p, display, H3_SIZE, bold=True, italic=True)
        return display

    def paragraph(self, text: str, indent: bool = True, italic: bool = False,
                  center: bool = False, bold: bool = False, color: RGBColor | None = None):
        p = self.doc.add_paragraph()
        if not indent:
            p.paragraph_format.first_line_indent = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_text(p, text, BODY_SIZE, italic=italic, bold=bold, color=color)
        return p

    def list_item(self, text: str, marker: str = "\u2022", color: RGBColor | None = None):
        p = self.doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.5)
        p.paragraph_format.first_line_indent = Inches(-0.25)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_text(p, f"{marker}\t{text}", BODY_SIZE, color=color)
        return p

    def mark_inserted(self, p, author: str) -> None:
        """Mark the text of a paragraph as a tracked insertion by this author."""
        date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for r in p.runs:
            self._ins_num += 1
            ins = OxmlElement("w:ins")
            ins.set(qn("w:id"), str(self._ins_num))
            ins.set(qn("w:author"), author)
            ins.set(qn("w:date"), date)
            r._r.addprevious(ins)
            ins.append(r._r)

    def figure(self, path: str | Path, caption_text: str,
               width: float = 6.5, size: dict[str, str] | None = None, numbered: bool = True) -> str:
        """Add a picture, and its caption if it has a number. `size` is what the author wrote: {"width": "80%"}."""
        self._fig_num += numbered
        label = f"Fig. {self._fig_num}" if numbered else ""
        path, size = Path(path), size or {}
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.keep_with_next = numbered  # the caption does not go to the next page alone
        problem = "" if os.path.exists(path) else "there is no such file"  # Path.exists() stops at a long name
        try:
            picture = problem or p.add_run().add_picture(_picture(path))
        except ImportError:
            problem = "a PDF picture needs the package PyMuPDF, or a PNG of the same name that is not older"
        except Exception as e:  # python-docx has no common class for the faults of a file
            problem = f"it is damaged or no PNG, JPEG or PDF file ({type(e).__name__})"
        if problem:
            p._p.getparent().remove(p._p)
            log.warning("a placeholder stands for %s: %s", path, problem)
            self.paragraph(f"[{label} placeholder: {path.name}]".replace("[ ", "["), indent=False, italic=True)
        else:
            shape = picture.height / picture.width
            high = _inches(size.get("height", ""), MAX_FIGURE_HEIGHT)
            wide = _inches(size.get("width", ""), width) or high / shape or width
            high = high or wide * shape
            smaller = min(1, width / wide, MAX_FIGURE_HEIGHT / high)
            picture.width, picture.height = Inches(wide * smaller), Inches(high * smaller)
        if not numbered:
            return label
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(12)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_text(p, f"{label}. {caption_text}", CAP_SIZE, italic=True)
        return label

    def table(self, headers: list[str], rows: list[list[str]],
              caption_text: str = "", numbered: bool = True) -> str:
        label = ""
        if numbered:
            self._tbl_num += 1
            label = f"Table {self._tbl_num}"

            # Caption ABOVE the table
            p = self.doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_with_next = True
            _add_text(p, f"{label}.", CAP_SIZE, bold=True)
            if caption_text:
                _add_text(p, f" {caption_text}", CAP_SIZE, italic=True)

        tbl = self.doc.add_table(rows=1 + len(rows), cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _remove_borders(tbl)
        _add_rule(tbl.rows[0], "top", "003366", "12")
        _add_rule(tbl.rows[0], "bottom", "003366", "6")

        for j, h in enumerate(headers):
            cell = tbl.rows[0].cells[j]
            cell.text = ""
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            _add_text(p, h, Pt(9), bold=True)
            _shade(cell, HEADER_FILL)

        for i, row_data in enumerate(rows):
            for j, val in enumerate(row_data):
                cell = tbl.rows[i + 1].cells[j]
                cell.text = ""
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.paragraph_format.first_line_indent = Pt(0)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _add_text(p, str(val), Pt(9))
                if i % 2 == 1:
                    _shade(cell, ALT_ROW_FILL)

        _add_rule(tbl.rows[-1], "bottom", "003366", "8")
        self.doc.add_paragraph()
        return label

    def equation(self, latex: str) -> str:
        self._eq_num += 1
        add_equation(self.doc, latex, self._eq_num)
        return f"Eq. ({self._eq_num})"

    def nomenclature(self, items: list[tuple[str, str, str]]) -> None:
        """Add a nomenclature table, without a table number. Items: [(symbol, units, meaning), ...]"""
        self.heading("Nomenclature", level=1, numbered=False)
        headers = ["Symbol", "Units", "Description"]
        rows = [[s, u, m] for s, u, m in items]
        self.table(headers, rows, numbered=False)

    def get_stats(self) -> dict:
        """Return word count, paragraph count, figure count, table count, equation count."""
        word_count = 0
        para_count = 0
        for p in self.doc.paragraphs:
            text = "".join(t.text or "" for t in p._p.iter(qn("w:t"))).strip()
            if text:
                para_count += 1
                word_count += len(text.split())
        return {
            "words": word_count,
            "paragraphs": para_count,
            "figures": self._fig_num,
            "tables": self._tbl_num,
            "equations": self._eq_num,
            "pages_estimate": max(1, word_count // 300),
        }

    def add_stats_footer(self, limits: dict | None = None) -> None:
        """Add a word/page count summary at the end. Optionally check against limits."""
        stats = self.get_stats()
        self.doc.add_paragraph()
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        parts = [
            f"Words: {stats['words']:,}",
            f"Paragraphs: {stats['paragraphs']}",
            f"Figures: {stats['figures']}",
            f"Tables: {stats['tables']}",
            f"Equations: {stats['equations']}",
            f"Est. pages: {stats['pages_estimate']}",
        ]
        r = p.add_run(" | ".join(parts))
        r.font.name = BODY_FONT
        r.font.size = Pt(8)
        r.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        if limits:
            violations = []
            if "max_words" in limits and stats["words"] > limits["max_words"]:
                violations.append(f"OVER word limit: {stats['words']:,} > {limits['max_words']:,}")
            if "max_pages" in limits and stats["pages_estimate"] > limits["max_pages"]:
                violations.append(f"OVER page limit: ~{stats['pages_estimate']} > {limits['max_pages']}")
            if "max_figures" in limits and stats["figures"] > limits["max_figures"]:
                violations.append(f"OVER figure limit: {stats['figures']} > {limits['max_figures']}")
            if violations:
                log.warning("the document says it in red below its last line: %s%s", "; ".join(violations),
                            ". Its title page, headings, captions and references count as well" if re.search("word|page", violations[0]) else "")
                p2 = self.doc.add_paragraph()
                p2.paragraph_format.first_line_indent = Pt(0)
                r2 = p2.add_run("WARNING: " + "; ".join(violations))
                r2.font.name = BODY_FONT
                r2.font.size = Pt(9)
                r2.font.bold = True
                r2.font.color.rgb = RGBColor(0xC6, 0x28, 0x28)

    def credit(self, text: str):
        self.heading("CRediT Authorship Contribution Statement", level=1, numbered=False)
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        # Bold author names, regular contribution text
        names = [a["name"] for a in self.authors if a.get("name")]
        pattern = "(" + "|".join(re.escape(n) for n in names) + ")" if names else r"(?!x)x"
        parts = re.split(pattern, text)
        for part in parts:
            if part in names:
                r = p.add_run(part)
                r.font.name = BODY_FONT
                r.font.size = BODY_SIZE
                r.font.bold = True
            else:
                r = p.add_run(part)
                r.font.name = BODY_FONT
                r.font.size = BODY_SIZE

    def coi(self, text: str):
        self.heading("Declaration of Competing Interests", level=1, numbered=False)
        self.paragraph(text, indent=False)

    def ai_disclosure(self, text: str):
        self.heading("Declaration of Generative AI and AI-Assisted Technologies", level=1, numbered=False)
        self.paragraph(text, indent=False)

    def acknowledgements(self, text: str):
        self.heading("Acknowledgements", level=1, numbered=False)
        self.paragraph(text, indent=False)

    def references_list(self, refs: list[str]):
        for ref in refs:
            p = self.doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.5)
            p.paragraph_format.first_line_indent = Inches(-0.5)
            p.paragraph_format.space_after = Pt(3)
            _add_text(p, ref, Pt(10))

    def page_break(self):
        self.doc.add_page_break()

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        self.doc.save(str(path))
        log.info("saved %s (%d bytes)", path.name, path.stat().st_size)
        return path
