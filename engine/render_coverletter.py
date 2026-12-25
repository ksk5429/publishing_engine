"""
Generate a cover letter DOCX for journal submission.

Reads cover_letter.md from the paper's folder: the text of the letter, below a YAML header
with `to:` and, if wanted, `subject:`. "{title}" in the text stands for the title of the paper,
and "{name}" for any other field of the header. The corresponding author signs the letter, below a
closing such as "Kind regards," if it has one. If it ends with the name of an author, it is signed.
A blank line or a marker such as "- " begins a paragraph, "\\" or two spaces at the end of a line a new line. Short
lines as in an address stay lines.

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
from qmd_parser import COMMENT, as_text, authors_from_meta, parse_qmd, split_frontmatter, title_from_meta, ways_to_name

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


# A line that closes the letter
_CLOSING = re.compile(r"[ \t]*((?:(?:yours|very|most|with|and|many|thanks|best|kind|warm|kindest|warmest)[ ]+){0,6}"
                      r"(?:sincerely|faithfully|truly|respectfully|cordially|regards|wishes)(?:[ ]+(?:yours|submitted))?"
                      r"[ \t]*[,.]?)[ \t\\]*", re.IGNORECASE)


def _signed_at(lines: list[str], authors: list[dict]) -> int:
    """The line with which the signature of an author begins, -1 if there is none.

    It stands at the end of the letter and has the name and few other words: "Jane Roe, PhD" or "Sincerely, Jane Roe".
    """
    found = -1
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i].strip(" \t\\*_")
        if found >= 0 and _CLOSING.fullmatch(line) or len(line.split()) > 12 and not re.match(r"p\.? ?s\.?\W", line, re.IGNORECASE):
            break
        named = any(re.search(way, line, re.IGNORECASE) for a in authors for way in ways_to_name(a["name"])[:2])
        is_sentence = line.endswith(".") and not re.search(r"(?<!\w)(\w|[A-Z][a-z]|\w\.\s?\w)\.$", line)  # "PhD.", "Ph.D.", "Jr."
        if (named and not is_sentence and not re.match(r"dear\b", line, re.IGNORECASE)
                or line.strip(" ,.").lower() in (a["name"].split()[0].lower() for a in authors)):
            found = i
    return found


def _with_breaks(lines: list[str], signed: int) -> list[str]:
    """Write "\\" at the end of each line that was meant as a line, as in an address and below the closing.

    The others end because they were full. A line was not if it had room for the next word, and if this one begins with a
    capital letter and no sentence ends in front of it.
    """
    lines = [line.rstrip() if line.strip() else "" for line in lines]
    width, out = {}, []
    begin = 0
    for i, line in enumerate([*lines, ""]):
        if not line:
            width.update(dict.fromkeys(range(begin, i), max(60, *map(len, lines[begin:i]), 0)))
            begin = i + 1
    for i, line in enumerate(lines):
        below = lines[i + 1] if i + 1 < len(lines) else ""
        first = (below.split() or [""])[0]
        plain = line.rstrip("\\ \t")
        has_room = first and not first[0].islower() and not plain.endswith((".", "!", "?")) and len(plain) + len(first) < width[i] - 5 \
            if line else False
        closes = _CLOSING.fullmatch(below) and not first[0].islower()
        out.append(plain + "\\" if line and below and (has_room or closes or 0 <= signed < i + 2) else line)
    return out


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
    authors = authors_from_meta(meta)
    lines = cl_body.split("\n")
    signed, closing = _signed_at(lines, authors), "Sincerely,"
    if signed >= 0:
        log.info("the letter has a signature of its own: %s", lines[signed].strip())
        lines = _with_breaks(lines, signed)
    else:  # the name belongs below the closing if there is one in a line of its own
        alone = [i for i, line in enumerate(lines) if _CLOSING.fullmatch(line) and not line.strip()[0].islower()
                 and not "".join(lines[max(i - 1, 0):i]).strip()]
        place = alone[-1] if alone else len(lines)
        closing = _CLOSING.fullmatch(lines[place])[1].strip() if alone else closing
        lines = [*_with_breaks(lines[:place], -1), "", "\x00", "", *_with_breaks(lines[place + 1:], -1)]
    for para_text in re.split(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t])", "\n".join(lines)):
        para_text = re.sub(r"[ \t]*?(\\|[ \t]{2,})?[ \t]*\n[ \t]*", lambda m: "\n" if m[1] else " ", para_text.strip(" \t\n\\"))
        if not para_text:
            continue
        if para_text == "\x00":
            _sign(doc, authors, closing)
            continue
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        # Word would stretch a line in front of a line break
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if "\n" in para_text else WD_ALIGN_PARAGRAPH.JUSTIFY
        r = p.add_run(para_text)
        r.font.name = BODY_FONT
        r.font.size = Pt(11)

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "cover_letter.docx"
    doc.save(str(out_path))
    log.info("wrote %s (%d bytes)", out_path, out_path.stat().st_size)
    return out_path


def _sign(doc, authors: list[dict], closing: str) -> None:
    """Sign with the corresponding (else first) author of the manuscript."""
    doc.add_paragraph()
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(closing)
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
