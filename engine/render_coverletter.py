"""
Generate a cover letter DOCX for journal submission.

Reads cover_letter.md from the paper's folder: the text of the letter, below a YAML header
with `to:` and, if wanted, `subject:`. "{title}" in the text stands for the title of the paper,
and "{name}" for any other field of the header. The signature comes from the manuscript, but not
if the letter has a closing of its own, such as "Sincerely,".
A blank line or a marker such as "- " begins a paragraph, "\\" or two spaces at the end of a line a new line.

Usage:
    python engine/render_coverletter.py sample
"""
from __future__ import annotations
import argparse, logging, sys, re
from pathlib import Path
from datetime import date
sys.path.insert(0, str(Path(__file__).parent))
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.shared import Pt, Inches, RGBColor
from qmd_parser import COMMENT, as_text, authors_from_meta, parse_qmd, split_frontmatter, title_from_meta

PAPERS_DIR = Path(__file__).parent.parent
BODY_FONT = "Times New Roman"
NAVY = RGBColor(0x00, 0x33, 0x66)
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("coverletter")

# Used where a paper has no cover_letter.md. It says nothing about the paper but its title.
PLACEHOLDER = """We submit the enclosed manuscript entitled "{title}" for consideration in [journal].

[What the paper adds: the gap that it closes and its main contributions.]

[Statements that the journal asks for, such as the approval of all authors, no submission elsewhere, and the use of generative AI.]

We look forward to hearing from you.
"""


# The line above the signature
_CLOSING = re.compile(r"^[ \t]*(?:(?:yours|very|most|with|and|many|thanks|best|kind|warm|kindest|warmest)[ ]+){0,4}"
                      r"(?:sincerely|faithfully|truly|respectfully|cordially|regards|wishes)(?:[ ]+(?:yours|submitted))?"
                      r"[ \t]*[,.]?[ \t\\]*$", re.IGNORECASE | re.MULTILINE)


def render_coverletter(paper_name: str) -> Path:
    paper_dir = PAPERS_DIR / paper_name
    meta, _ = parse_qmd(paper_dir / "manuscript.qmd")
    title = title_from_meta(meta, paper_dir.name)

    if (paper_dir / "cover_letter.md").exists():
        cl_meta, cl_body = split_frontmatter(paper_dir / "cover_letter.md")
    else:
        log.warning("no cover_letter.md in %s: the letter holds placeholders", paper_dir)
        cl_meta, cl_body = {"to": "[Editor, journal]"}, PLACEHOLDER
    fields = {str(name).lower(): as_text(value) for name, value in cl_meta.items()}
    unused = {name for name in fields if name not in ("to", "subject", "title")}

    def fill(text: str, inside: tuple[str, ...] = ()) -> str:
        """Put the fields of the header into a text. A field can name another one: "subject: On {title}"."""
        def value(m) -> str:
            name = m[1].lower()
            unused.discard(name)
            if name == "title":
                return title
            if name in inside or not fields.get(name):
                log.warning("no value for %s in cover_letter.md", m[0])
                return m[0]
            return fill(fields[name], (*inside, name))
        return re.sub(r"(?<![_^])\{([\w-]+)\}", value, text)  # "x_{max}" names no field

    to, subject = fill(fields.get("to") or "Dear Editor,"), fill(fields.get("subject") or "Re: {title}")
    cl_body = fill(COMMENT.sub("", cl_body))
    for name in sorted(unused):
        log.warning('"%s:" in cover_letter.md is not in the letter: write {%s} where it belongs', name, name)

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = BODY_FONT
    style.font.size = Pt(11)
    style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.2)
        section.right_margin = Inches(1.2)

    # Date
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(date.today().strftime("%B %d, %Y"))
    r.font.name = BODY_FONT
    r.font.size = Pt(11)

    doc.add_paragraph()

    # Addressee
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(to)
    r.font.name = BODY_FONT
    r.font.size = Pt(11)

    doc.add_paragraph()

    # Subject
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(subject)
    r.font.name = BODY_FONT
    r.font.size = Pt(11)
    r.font.bold = True

    doc.add_paragraph()

    # Body
    cl_body = re.sub(r"(?m)^[ \t]*-{3,}[ \t]*$", "", cl_body)  # a line between two parts
    closing = _CLOSING.search(cl_body)
    if closing and not cl_body[closing.end():].strip():  # without a name below it
        cl_body, closing = cl_body[:closing.start()], None
    if closing:  # the lines of a signature stay lines
        log.info('the letter has a closing of its own: "%s"', closing[0].strip())
        cl_body = cl_body[:closing.start()] + re.sub(r"(?<=[^\s\\])[ \t\\]*\n(?=[ \t]*\S)", r"\\\n", cl_body[closing.start():])
    for para_text in re.split(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t])", cl_body):
        para_text = re.sub(r"[ \t]*?(\\|[ \t]{2,})?[ \t]*\n[ \t]*", lambda m: "\n" if m[1] else " ", para_text.strip(" \t\n\\"))
        if not para_text:
            continue
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        # Word would stretch a line in front of a line break
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if "\n" in para_text else WD_ALIGN_PARAGRAPH.JUSTIFY
        r = p.add_run(para_text)
        r.font.name = BODY_FONT
        r.font.size = Pt(11)

    if not closing:
        _sign(doc, authors_from_meta(meta))

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "cover_letter.docx"
    doc.save(str(out_path))
    log.info("wrote %s (%d bytes)", out_path, out_path.stat().st_size)
    return out_path


def _sign(doc, authors: list[dict]) -> None:
    """Sign with the corresponding (else first) author of the manuscript."""
    doc.add_paragraph()
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run("Sincerely,")
    r.font.name = BODY_FONT
    r.font.size = Pt(11)

    doc.add_paragraph()

    signer = next((a for a in authors if a.get("corresponding")), authors[0] if authors else {})
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(signer.get("name") or "[Corresponding author]")
    r.font.name = BODY_FONT
    r.font.size = Pt(11)
    r.font.bold = True

    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run("\n".join(x for x in (*signer.get("affiliation", []), signer.get("email")) if x))
    r.font.name = BODY_FONT
    r.font.size = Pt(10)
    r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("paper")
    args = parser.parse_args()
    try:
        render_coverletter(args.paper)
    except (FileNotFoundError, ValueError) as e:
        sys.exit(str(e))

if __name__ == "__main__":
    main()
