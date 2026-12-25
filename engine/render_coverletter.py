"""
Generate a cover letter DOCX for journal submission.

Reads cover_letter.md from the paper's folder: the text of the letter, below a YAML header
with `to:` and, if wanted, `subject:`. "{title}" in the text stands for the title of the paper,
and "{name}" for any other field of the header. What stands below a closing line such as "Kind regards,"
is the signature. If nothing stands there, the corresponding author signs. A letter without a closing line
is signed if the name of an author stands in a line of its own at its end. The log says who signs.
A blank line or a marker such as "- " begins a paragraph, "\\", "<br>" or two spaces at the end of a line a new
line. Short lines as in an address stay lines.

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


# The words that close a letter, alone in a line, with "on behalf of all authors," or with a name behind them
_CLOSING = re.compile(
    r"(?:(?:(?:yours|very|most|with|and|many|thanks|best|kind|warm|kindest|warmest)\s+){0,6}"
    r"(?:sincerely|faithfully|truly|respectfully|cordially|regards|wishes)(?:\s+(?:yours|submitted))?"
    r"|(?:best|yours|(?:many\s+)?thanks)(?=,))(?:\s*[,.]?|\s*,?\s+on\s+behalf\s+of\b.{1,80}|\s*,\s+(?P<name>.{2,60}))", re.IGNORECASE)
# What can stand below a signature: "P.S. ...", "cc: ..." and "Enclosures:", but not "attachment. We" inside a sentence
_BELOW = re.compile(r"(?:[Pp]\.?\s?[Ss]|CC|[Cc]c|[Ee]ncl?)(?:[.:)]|$)"
                    r"|(?:Enclosures?|ENCLOSURES?|Enclosed|Attachments?|ATTACHMENTS?|Attached)(?:\s*\(\d+\))?(?:[:)]|\.?$)")
_MARKER = re.compile(r"[-*+\u2022]\s|\d+[.)]\s")
_SALUTATION = re.compile(r"dear\b[^,]*,", re.IGNORECASE)
# How a line of an address begins that has no capital letter: "e-mail: ...", "tel. 12", "www.x.org"
_CONTACT = re.compile(r"(?:e-?mail|tel|phone|fax|mobile|orcid|web(?:site)?|https?)\s*[.:+\d(]|\w{2,}\.\w|\S*@", re.IGNORECASE)
_IN_NAMES = set("and of for in the al bin da das de del den der di dos du el la le ten ter van von zu".split())
# What can stand directly in front of a name: "Assoc. Prof. Dr.-Ing."
_TITLES = re.compile(r"(?:signed:|[\u2013\u2014])?\s*(?:(?:[^\W\d_][\w.-]*\.|professor|prof|doctor|dr|pd|mrs?|ms|sir|associate|assistant|adjunct)"
                     r"(?:\s+|$))*", re.IGNORECASE)
# A line that is full, or that ends in the middle of a sentence
_GOES_ON = re.compile(r".{50,}[^.,;:!?]|.*\b(?:to|is|are|was|by|and|or|of|with|from|for|the|at|in|as|author)", re.IGNORECASE)


def _is_sentence(text: str) -> bool:
    """Whether a text has a word in small letters that is no part of a name, a title or an address: "Professor of Geotechnics"."""
    text = re.sub(r"\([^()]*\)|\S*@\S*", " ", text)
    return any(word[0].islower() and word not in _IN_NAMES for word in re.findall(r"[^\W\d_]+", text))


def _ends_sentence(line: str) -> bool:
    """Whether a sentence ends at the end of a line, and not only an abbreviation, as in "Jane Roe, Ph.D." or "Dept. of Civil Eng."."""
    word = re.search(r"([^\W\d_]+)\.$", line)
    is_short = word and len(word[1]) < 6 and word[1][0].isupper() and not _is_sentence(line)
    return line.endswith((".", "!", "?", "\u3002")) and not is_short and (line[0] == "(" or not _CONTACT.match(line))


def _is_name(line: str, authors: list[dict]) -> bool:
    """Whether a line is the name of an author with no more than a greeting, titles, a job or an address beside it.

    "Dr. Jane Roe", "Thank you, Jane Roe" and "Jane Roe, PhD student (jane@...)" are, "Authors: Jane Roe" and "- Jane Roe" not.
    """
    for name in (a["name"] for a in authors):
        if line.strip(" ,.").lower() == name.split()[0].lower():
            return True
        for m in (m for way in ways_to_name(name)[:3] for m in re.finditer(way, line, re.IGNORECASE)):
            greeting, _, titles = line[:m.start()].rpartition(", ")
            behind = re.sub(r"\([^()]*\)|\S*@\S*|,?\s*on behalf of\b.*", "", line[m.end():]).lstrip()
            goes_on = behind.startswith(":") or _is_sentence(re.split(r"[,;|\u2013\u2014]|- ", behind)[0])  # "Jane Roe has written it"
            if not goes_on and _TITLES.fullmatch(titles.strip()) and re.fullmatch(r"(?:[^\W\d_a-z][^:]*)?", greeting):
                return True
    return False


def _end_of_text(lines: list[str], authors: list[dict]) -> int:
    """The line behind the text of a letter: that of a P.S., of copies or enclosures if nothing else follows them."""
    end = len(lines)
    for i in reversed(range(len(lines))):
        if _BELOW.match(lines[i]) and not _is_name(lines[i], authors):
            end = i
        elif lines[i] and not lines[i - 1] and not _MARKER.match(lines[i]):
            break  # another paragraph, and no list below "Enclosures:"
    return end


def _find_signature(lines: list[str], authors: list[dict]) -> tuple[int, int, int]:
    """The line that closes the letter, the first one of its signature (-1 for what is not there), and the one behind both.

    What stands below the closing line is the signature, whoever signs. In a letter without such a line it is the name of an
    author that stands in a line of its own below the last sentence.
    """
    plain = [line.strip(" \t\\*_") for line in lines]

    def closes(i: int) -> re.Match | None:
        m = _CLOSING.fullmatch(plain[i])
        is_line = plain[i][:1].isupper() or not plain[i - 1]  # "we thank you / very sincerely / for it"
        return m if m and is_line and not _is_sentence(m["name"] or "") else None

    closing = next((i for i in reversed(range(len(lines))) if closes(i)), -1)
    if closing >= 0:
        end = next((i for i in range(closing + 1, len(lines)) if _BELOW.match(plain[i]) and not _is_name(plain[i], authors)), len(lines))
        return closing, closing if closes(closing)["name"] else next((i for i in range(closing + 1, end) if plain[i]), -1), end
    end = _end_of_text(plain, authors)
    for i in reversed(range(end)):
        if _ends_sentence(plain[i]) or re.match(r"dear\b", plain[i], re.IGNORECASE):
            break
        above = plain[i - 1] if i else ""
        # and not in the last line of a sentence: "The corresponding author is / Jane Roe."
        if _is_name(plain[i], authors) and not (above and (_GOES_ON.fullmatch(above) or re.search(r"[^\W\d_]{3}\.$", plain[i]))):
            while i and _is_name(plain[i - 1], authors):
                i -= 1
            return -1, i, end
    return -1, -1, end


def _breaks(lines: list[str], begin: int, end: int) -> list[bool]:
    """Whether each line was meant as a line, as in an address, or ended because it was full.

    It was meant as one if it has room for the next word and no sentence ends there. In a text, where lines begin in the middle
    of a sentence with a small letter, none was, and from the line `begin` to the line `end`, in the signature, each one.
    """
    lines = [line.strip("\\ \t") for line in lines]
    meant = [False] * len(lines)
    first = 0
    for i, line in enumerate([*lines, ""]):
        if line and not _MARKER.match(line) and not (i > first and _SALUTATION.fullmatch(lines[i - 1])):
            continue
        part = lines[first:i]  # a paragraph, a point of a list or the salutation
        has_sentence = any(map(_ends_sentence, part))
        small = sum(text[0].islower() and not _CONTACT.match(text) for text in part[1:])
        width = max(60, *map(len, part), 0)
        if small and (has_sentence or 2 * small > len(part) - 1):
            width = 0  # a text, and no address with "the Netherlands"
        for n, (text, below) in enumerate(zip(part, [*part[1:], line]), first):
            is_signed = 0 <= begin <= n + 1 <= end and not (width == 0 and _ends_sentence(part[-1]))
            meant[n] = bool(below) and (is_signed or bool(_SALUTATION.fullmatch(text)) or len(text) + len(below.split()[0]) < width - 5
                                        and not (text.endswith((".", "!", "?")) and has_sentence))
        first = i + (not line)
    return meant


def render_coverletter(paper_name: str) -> Path:
    paper_dir = PAPERS_DIR / paper_name
    meta, _ = parse_qmd(paper_dir / "manuscript.qmd")
    title = title_from_meta(meta, paper_dir.name)

    if (paper_dir / "cover_letter.md").exists():
        cl_meta, cl_body = split_frontmatter(paper_dir / "cover_letter.md")
    else:
        log.warning("no cover_letter.md in %s: the letter holds placeholders", paper_dir)
        cl_meta, cl_body = {"to": "[Editor, journal]"}, PLACEHOLDER
    fields = {str(name).lower(): as_text(value).strip("\n") for name, value in cl_meta.items()}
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
    typed = re.sub(r"(?m)^[ \t]*-{3,}[ \t]*$", "", COMMENT.sub("", cl_body))  # without a line between two parts
    typed = re.sub(r"[ \t]*<br\s*/?>[ \t]*\n?", r"\\\n", typed).split("\n")
    filled = [fill(line).split("\n") for line in typed]
    lines = [line for part in filled for line in part]
    # The lines are measured as they are typed, or as they stand in a field with several lines
    typed = [line for one, part in zip(typed, filled) for line in (part if part[1:] else [one])]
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
    authors = authors_from_meta(meta)
    closing, signed, end = _find_signature(lines, authors)
    breaks = _breaks(typed, closing if closing >= 0 else signed, end)
    lines = [line.rstrip("\\ \t") + "\\" if is_line else line for line, is_line in zip(lines, breaks)]
    if signed >= 0:
        own = " ".join(" ".join(lines[signed:end]).replace("\\", " ").split())
        log.info("the letter has a signature of its own: %s", own[:80])
        names = {word.lower() for a in authors for word in re.findall(r"[^\W\d_]{2,}", a["name"])}
        if names and not names & {*re.findall(r"[^\W\d_]{2,}", own.lower())}:
            log.warning('the signature of the letter names no author of the paper: "%s"', own[:80])
    else:
        log.info("the letter has no signature, the corresponding author signs it")
        begin, end = (closing, closing + 1) if closing >= 0 else (end, end)
        close = "".join(lines[begin:end]).strip(" \t\\*_") or "Sincerely,"
        lines[begin:end] = ["", "\x00", ""]
    for para_text in re.split(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t])", "\n".join(lines)):
        para_text = re.sub(r"[ \t]*?(\\|[ \t]{2,})?[ \t]*\n[ \t]*", lambda m: "\n" if m[1] else " ", para_text.strip(" \t\n\\"))
        if not para_text:
            continue
        if para_text == "\x00":
            _sign(doc, authors, close)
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
