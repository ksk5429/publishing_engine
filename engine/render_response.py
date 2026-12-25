"""
Generate a Response to Reviewers DOCX.

Reads Reviewers_Comments.txt and responses.yaml from the paper's folder, produces a
publication-quality point-by-point response document with:
  - Reviewer comment (grey box)
  - Author response (blue text)
  - Action taken (location in revised manuscript)

A comment without an entry in responses.yaml is marked as "Open".

Usage:
    python engine/render_response.py sample
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt, Inches, RGBColor

from docx_engine import _shade
from qmd_parser import as_text, read_text, read_yaml

PAPERS_DIR = Path(__file__).parent.parent
BODY_FONT = "Times New Roman"
NAVY = RGBColor(0x00, 0x33, 0x66)
BLUE = RGBColor(0x15, 0x65, 0xC0)
GREY_BG = "F0F0F0"
RED = RGBColor(0xC6, 0x28, 0x28)

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("response")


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
    tbl_pr.append(borders)


def _add_left_border(cell, color="1565C0", sz="18"):
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), sz)
    left.set(qn("w:color"), color)
    borders.append(left)
    tc_pr.append(borders)


# A line such as "Reviewer #1", "Reviewer 2 (Comments to the Author):" or "Reviewer #1: Major comments"
_REVIEWER = re.compile(r"Reviewer\s*#?\s*\d+(?!\w)(.*)", re.IGNORECASE)
_BESIDE_REVIEWER = re.compile(r"[\s:.\u2013\u2014-]*\(?((general|major|minor|specific|main|further|additional)\s)*"
                              r"((comments?|remarks?|reports?|review)(\s(to|for)\s(the\s)?(authors?|editors?))?)?[\s:.)]*",
                              re.IGNORECASE)
# The ID of a comment, with or without a sign behind it: "R1.2:", "R1.2.", "R1.2 -" or "R1.2a"
_COMMENT_ID = re.compile(r"(R(\d+)\.\d+[a-z]?)(?!\w|\.\d)[\s:.)\u2013\u2014-]*(.*)")


def parse_comments(txt_path: Path) -> list[dict]:
    """Parse reviewer comments from a text file into structured items.

    The number of the reviewer is that in the ID of the comment.
    """
    items: list[dict] = []
    comment = None  # the one that the next line goes on with
    begun = False  # what stands above the first reviewer is a title
    left_out = []

    for line in read_text(txt_path).split("\n"):
        line = line.strip()
        if not line or line.startswith("="):
            continue
        beside = _REVIEWER.match(line)
        begun = begun or bool(beside)
        if beside and _BESIDE_REVIEWER.fullmatch(beside[1]):
            comment = None
        elif m := _COMMENT_ID.match(line):
            comment = {"reviewer": f"Reviewer #{m[2]}", "id": m[1], "comment": m[3]}
            items.append(comment)
        elif beside and beside[1].lstrip().startswith(":"):  # "Reviewer #1: The paper is good."
            comment = None
            left_out.append(line)
        elif comment:  # also a sentence that begins with "Reviewer 2 also says"
            comment["comment"] = f"{comment['comment']} {line}".strip()
        elif begun:
            left_out.append(line)

    if left_out or not items:
        log.warning('%s: text without the ID of a comment, such as "R1.1:", is left out: %s%s', txt_path.name,
                    (left_out or ["all of it"])[0], f" (and {len(left_out) - 1} more lines)" if left_out[1:] else "")
    ids = [item["id"] for item in items]
    if twice := sorted({cid for cid in ids if ids.count(cid) > 1}):
        log.warning("%s: several comments have the ID %s, they get the same answer", txt_path.name, ", ".join(twice))
    return items


def load_responses(path: Path) -> dict:
    """Read responses.yaml: one entry for each comment ID. Without the file there are no answers."""
    if not path.exists():
        return {}
    responses = read_yaml(read_text(path), path)
    if not isinstance(responses, dict) or not all(isinstance(cid, str) for cid in responses):
        raise ValueError(f'{path}: write the ID of the comment before each answer, such as "R1.1:"')
    return responses


def _answer(cid: str, entry) -> dict[str, str]:
    """One entry of responses.yaml. "R1.1: Done." stands for "response: Done."."""
    entry = entry if isinstance(entry, dict) else {"response": entry}
    if unknown := [str(name) for name in entry if name not in ("response", "action", "status", "section")]:
        log.warning('%s: "%s" is not printed, write "response:", "action:", "status:" or "section:"',
                    cid, '", "'.join(unknown))
    return {name: as_text(value) for name, value in entry.items() if as_text(value)}


def build_response(paper_dir: Path, responses: dict[str, dict] | None = None) -> Path:
    """Build the response-to-reviewers DOCX. Without `responses`, read responses.yaml."""
    comments_path = paper_dir / "Reviewers_Comments.txt"
    if not comments_path.exists():
        raise FileNotFoundError(f"No Reviewers_Comments.txt in {paper_dir}")

    items = parse_comments(comments_path)
    log.info("parsed %d reviewer comments from %s", len(items), comments_path.name)

    if responses is None:
        responses = load_responses(paper_dir / "responses.yaml")
    responses = {cid: _answer(cid, entry) for cid, entry in responses.items()}
    ids = [item["id"] for item in items]
    if missing := [i for i in ids if "response" not in responses.get(i, {})]:
        log.warning("no response yet to %s", ", ".join(missing))
    if unknown := [i for i in responses if i not in ids]:
        log.warning("no reviewer comment with the ID %s", ", ".join(unknown))

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = BODY_FONT
    style.font.size = Pt(11)
    style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Title
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run("Response to Reviewers")
    r.font.name = BODY_FONT
    r.font.size = Pt(16)
    r.font.bold = True
    r.font.color.rgb = NAVY

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run("We thank the reviewers for their constructive comments. "
                   "Each comment is addressed below with our response and the "
                   "specific changes made in the revised manuscript.")
    r.font.name = BODY_FONT
    r.font.size = Pt(10)
    r.font.italic = True

    doc.add_paragraph()

    # Summary table
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run("Summary of Changes")
    r.font.name = BODY_FONT
    r.font.size = Pt(12)
    r.font.bold = True
    r.font.color.rgb = NAVY

    tbl = doc.add_table(rows=1 + len(items), cols=4)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    headers = ["ID", "Comment (summary)", "Status", "Section"]
    for j, h in enumerate(headers):
        cell = tbl.rows[0].cells[j]
        cell.text = h
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs:
                r.font.name = BODY_FONT
                r.font.size = Pt(8)
                r.font.bold = True
        _shade(cell, "1F3864")
        for p in cell.paragraphs:
            for r in p.runs:
                r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for i, item in enumerate(items):
        row = tbl.rows[i + 1]
        resp = responses.get(item["id"], {})
        vals = [
            item["id"],
            item["comment"][:60] + ("..." if len(item["comment"]) > 60 else ""),
            resp.get("status", "Addressed" if "response" in resp else "Open"),
            resp.get("section", "—"),
        ]
        for j, val in enumerate(vals):
            cell = row.cells[j]
            cell.text = val
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for r in p.runs:
                    r.font.name = BODY_FONT
                    r.font.size = Pt(8)
            if i % 2 == 1:
                _shade(cell, "F2F6FC")

    doc.add_page_break()

    # Point-by-point responses
    current_reviewer = ""
    for item in items:
        if item["reviewer"] != current_reviewer:
            current_reviewer = item["reviewer"]
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_before = Pt(18)
            r = p.add_run(current_reviewer)
            r.font.name = BODY_FONT
            r.font.size = Pt(14)
            r.font.bold = True
            r.font.color.rgb = NAVY

        # Comment box (grey background, single-cell table)
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.space_before = Pt(12)
        r = p.add_run(f"{item['id']} — Reviewer Comment:")
        r.font.name = BODY_FONT
        r.font.size = Pt(10)
        r.font.bold = True

        tbl = doc.add_table(rows=1, cols=1)
        cell = tbl.rows[0].cells[0]
        cell.text = item["comment"]
        _shade(cell, GREY_BG)
        for p in cell.paragraphs:
            p.paragraph_format.first_line_indent = Pt(0)
            for r in p.runs:
                r.font.name = BODY_FONT
                r.font.size = Pt(10)
                r.font.italic = True

        # Response (blue left-border)
        resp = responses.get(item["id"], {})
        resp_text = resp.get("response", "[Author response to be added]")

        tbl2 = doc.add_table(rows=1, cols=1)
        cell2 = tbl2.rows[0].cells[0]
        _add_left_border(cell2, "1565C0", "18")
        p = cell2.paragraphs[0]
        p.paragraph_format.first_line_indent = Pt(0)
        r = p.add_run("Author Response: ")
        r.font.name = BODY_FONT
        r.font.size = Pt(10)
        r.font.bold = True
        r.font.color.rgb = BLUE
        r = p.add_run(resp_text)
        r.font.name = BODY_FONT
        r.font.size = Pt(10)
        r.font.color.rgb = BLUE

        # Action taken
        action = resp.get("action", "")
        if action:
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            r = p.add_run("Action: ")
            r.font.name = BODY_FONT
            r.font.size = Pt(9)
            r.font.bold = True
            r.font.color.rgb = RED
            r = p.add_run(action)
            r.font.name = BODY_FONT
            r.font.size = Pt(9)
            r.font.color.rgb = RED

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "response_to_reviewers.docx"
    doc.save(str(out_path))
    log.info("wrote %s (%d bytes)", out_path, out_path.stat().st_size)
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("paper", help="Paper directory")
    args = parser.parse_args()
    try:
        build_response(PAPERS_DIR / args.paper)
    except (FileNotFoundError, ValueError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
