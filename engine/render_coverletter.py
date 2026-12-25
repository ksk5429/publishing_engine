"""
Generate a cover letter DOCX for journal submission.

Reads cover_letter.md from the paper's folder: the text of the letter, below a YAML header
with `to:` and, if wanted, `subject:`. The date, `to:` (else "Dear Editor,") and the subject (else "Re:" and
the title) stand above the text, unless it has a date, a salutation or a subject of its own. "{title}" in the
text stands for the title of the paper, and "{name}" for any other field of the header. What stands below a
closing line such as "Kind regards," is the signature. If nothing stands there, the corresponding author, else
the first one, signs. A letter without a closing line is signed if the name of an author stands in a line of
its own at its end. The log says who signs.
A blank line or a marker such as "- " begins a paragraph, "\\", "<br>" or two spaces at the end of a line a new
line. Short lines as in an address stay lines.

Usage:
    python engine/render_coverletter.py sample
"""
from __future__ import annotations
import argparse, logging, sys, re
from datetime import date
from pathlib import Path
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
_NOTE = re.compile(r"(?:This letter (?:was|is|has been) )?(?:[Ss]igned (?:electronic|digital)|(?:[Ee]lectronic|[Dd]igital)ly signed)")
_SALUTATION = re.compile(r"(?:Dear|Respected|Esteemed|Hello|Hi|To [Ww]hom|To the (?:\w+ )?[Ee]ditor(?:s|ial \w+|-in-[Cc]hief)?)(?![\w'\u2019-]).{0,60}[,:!]"
                         r"|To [Ww]hom [Ii]t [Mm]ay [Cc]oncern|(?:Dear|Respected|Esteemed)(?:\s(?:[^\W\d_a-z]\S*|and|or|sir|madam|editors?|colleagues?))+")
# A line that holds a date and nothing else but a place: "Boston, MA, December 20, 2026", "2026-12-20", "2026. 12. 20."
_DATE = re.compile(r"(?:[Dd]ate:\s*|(?:[^\d,:]{2,30},\s){0,2})"
                   r"(?:(?:(?:the|den|le)\s)?\d{1,2}(?:st|nd|rd|th|er|\.)?[\s-](?:(?:of|de)\s)?[^\W\d_]+\.?,?(?:\sde)?[\s-]\d{4}|[^\W\d_]+\.?\s\d{1,2}(?:st|nd|rd|th)?(?:,\s?|\s)\d{4}"
                   r"|(?:19|20)\d\d\D{1,3}[01]?\d\D{1,3}[0-3]?\d\D{0,2}|\d{1,2}[./-]\d{1,2}[./-]\d{4})")
_MARKER = re.compile(r"(?:[-*+\u2022\u2610-\u2612\u2713]|\[[ xX]\]|\(?(\d+|[ivx]+|[a-z])\)|(\d+)\.)\s")
# The first word of a sentence, which hardly ever has a capital letter inside of one
_BEGINS = re.compile(r"(?:The|This|These|Those|It|He|She|They|His|Her|We|Our|Their|There|All|Both)\s")
_LABEL = re.compile(r"[^\W\d_a-z][\w/&-]*(?:\s[\w/&-]+){0,4}:(?:\s|$)")  # "Article type: ..."
# How a line of an address begins that has no capital letter: "e-mail: ...", "tel. 12", "www.x.org"
_CONTACT = re.compile(r"(?:e-?mail|tel|phone|fax|mobile|orcid|web(?:site)?|https?)\s*[.:+\d(]|\w{2,}\.\w|\S*@", re.IGNORECASE)
_IN_NAMES = set("and of for in the al bin da das de del den der di dos du e el en et i la le och og ten ter und van von y zu".split())
# What can stand directly in front of a name: "Signed by", "Assoc. Prof. Dr.-Ing.", "PhD student"
_TITLES = re.compile(r"(?:(?:(?:electronically |digitally )?signed(?: electronically| digitally)?|signature)(?: by)?\s*:?|(?:the )?corresponding author"
                     r"|/s/|[-\u2013\u2014])?\s*"
                     r"(?:(?:[^\W\d_][\w.-]*\.|professor|prof|doctor|dr|pd|mrs?|ms|miss|sir|associate|assistant|adjunct"
                     r"|phd|doctoral|postdoctoral|senior|student|candidate|researcher|lecturer|scientist|engineer)(?:\s+|$))*", re.IGNORECASE)
_CO_AUTHORS = re.compile(r",?\s*(?:\bon behalf of\b(?:\s+(?:\w+\s+){0,3}(?:co-?)?authors?\b)?|\b(?:and|for|with)\s+(?:\w+\s+){0,2}(?:co-?)?authors?\b"
                         r"|\bet al\b)\.?", re.IGNORECASE)
# A line that is full, or that ends in the middle of a sentence
_GOES_ON = re.compile(r".{50,}[^.,;:!?]|.*\b(?:to|is|are|was|by|and|or|of|with|from|for|the|at|in|as|author)", re.IGNORECASE)


def _words(text: str) -> list[str]:
    """The words of a text without those of an address ("tel. +82 42 350"), in parentheses and in "on behalf of all authors"."""
    text = re.sub(r"\([^()]*\)|\{[^{}]*\}|\S*@\S*|\S*\w\w\.\w\S*|\b(?:e-?mail|tel|phone|fax|mobile|orcid|web(?:site)?)\b", " ", text, flags=re.IGNORECASE)
    return re.findall(r"[^\W\d_]+", _CO_AUTHORS.sub(" ", text))


def _small_words(text: str) -> int:
    """How many words in small letters a text has that are no part of a name or a title: "Professor of Geotechnics" none."""
    return sum(word[0].islower() and word not in _IN_NAMES for word in _words(text))


def _has_small_words(text: str) -> bool:
    """Whether nearly a third of the words begin with a small letter, as in a sentence, and not only one in "Jane Roe, author"."""
    return _small_words(text) > max(1, 0.3 * len(_words(text)))


def _ends_sentence(line: str) -> bool:
    """Whether a sentence ends at the end of a line, and not only an abbreviation, as in "Jane Roe, Ph.D." or "We thank Prof."."""
    word = re.search(r"([^\W\d_]+)\.$", line)
    is_short = word and (len(word[1]) < 6 and " " in line and not _small_words(line) or re.fullmatch(r"[DM]r|M?rs|Ms|Prof|Eng|Fig|Eq|Ref|No|vs", word[1]))
    return line.endswith((".", "!", "?", "\u3002")) and not is_short and (_words(line) != [] or not _CONTACT.match(line))


def _is_name(line: str, authors: list[dict]) -> bool:
    """Whether a line is the name of an author with no more than a greeting, titles, a job or an address beside it.

    "Dr. Jane Roe", "Thank you, Jane Roe" and "Jane Roe, PhD student (jane@...)" are, "Authors: Jane Roe" and "- Jane Roe" not.
    """
    # Without a picture of the signature, "jane.roe@..." and the raised numbers of affiliations
    line = re.sub(r"!\[[^\[\]]*\]\([^()]*\)|[\w.+-]+@[\w.-]+|[\u00b9\u00b2\u00b3\u2070-\u2079]", "", line).strip()
    for name in (a["name"] for a in authors):
        if line.strip(" ,.").lower() == name.split()[0].lower():
            return True
        for m in (m for way in ways_to_name(name) for m in re.finditer(way, line, re.IGNORECASE)):
            greeting, _, titles = re.sub(r"[()]", "", line[:m.start()]).rpartition(", ")
            behind = _CO_AUTHORS.sub("", re.sub(r"\([^()]*\)", "", line[m.end():])).lstrip()
            beside = _small_words(re.split(r"[,;|\u2013\u2014]|- ", behind)[0])  # "Jane Roe has written it", but "Jane Roe PhD student"
            if (not behind.startswith(":") and beside < 2 - _ends_sentence(line) and not _MARKER.match(line) and _TITLES.fullmatch(titles.strip())
                    and re.fullmatch(r"(?:[^\W\d_a-z][^:]*)?(?<!author)(?<!authors)(?<!\bI)(?<!\bme)", _CO_AUTHORS.sub("", greeting))):
                return True
    return False


def _end_of_text(lines: list[str], authors: list[dict]) -> int:
    """The line behind the text of a letter: that of a P.S., of copies or enclosures if nothing else follows them."""
    end = len(lines)
    for i in reversed(range(len(lines))):
        if (_BELOW.match(lines[i]) or _NOTE.match(lines[i])) and not _is_name(lines[i], authors):
            end = i
        elif lines[i] and not lines[i - 1] and not _MARKER.match(lines[i]):
            break  # another paragraph, and no list below "Enclosures:"
    return end


def _find_signature(lines: list[str], authors: list[dict]) -> tuple[int, int, int]:
    """The line that closes the letter, the first one of its signature (-1 for what is not there), and the one behind both.

    What stands below the closing line is the signature, whoever signs. In a letter without such a line it is the name of an
    author that stands in a line of its own below the last sentence. The first of the lines is empty, and so is the last one.
    """
    plain = [line.strip(" \t\\*_") for line in lines]

    def closes(i: int) -> re.Match | None:
        m = _CLOSING.fullmatch(plain[i])
        is_line = plain[i][:1].isupper() or not plain[i - 1]  # "we thank you / very sincerely / for it"
        return m if m and is_line and not _small_words(m["name"] or "") else None

    closing = next((i for i in reversed(range(len(lines))) if closes(i)), -1)
    if closing >= 0:
        end = next((i for i in range(closing + 1, len(lines)) if _BELOW.match(plain[i]) and not _is_name(plain[i], authors)), len(lines))
        return closing, closing if closes(closing)["name"] else next((i for i in range(closing + 1, end) if plain[i]), -1), end
    end, width = _end_of_text(plain, authors), max(60, *map(len, plain))
    for i in reversed(range(1, end)):
        above, begin = plain[i - 1], i
        while plain[begin] and plain[begin - 1] and not _ends_sentence(plain[begin - 1]) and not _has_room(*plain[begin - 1:begin + 1], width):
            begin -= 1
        sentence = " ".join(plain[begin:plain.index("", i)])  # the one that the line is a part of, if it is one
        if _SALUTATION.match(plain[i]) or sentence and _ends_sentence(sentence) and _has_small_words(sentence) and not _NOTE.match(plain[i]):
            break
        # and not in the last line of a sentence: "The corresponding author is / Jane Roe."
        is_last = _small_words(above) > 2 and not _ends_sentence(above) and (
            _GOES_ON.fullmatch(above) or re.search(r"(?:[^\W_]{3}|\d|[^\w\s.])\.$", _CO_AUTHORS.sub("", plain[i])))
        if _is_name(plain[i], authors) and not is_last:
            while plain[i - 1] and (_is_name(plain[i - 1], authors) or _TITLES.fullmatch(plain[i - 1].rstrip(":"))):  # "Corresponding author:"
                i -= 1
            return -1, i, end
    return -1, -1, end


def _has_room(line: str, below: str, width: int) -> bool:
    return len(line) + len(below.split()[0]) < width - 5


def _is_line(above: str, below: str, width: int) -> bool:
    """Whether a line of a paragraph was meant as one, as in "University of X, tel. 12 / He knows the topic."

    The rows of a table are, and so is a line above an e-mail address or a phone number. Others have room for the next word and end
    no sentence. They are a name or an address, or a sentence begins below them.
    """
    def is_contact(line: str) -> bool:
        return _CONTACT.match(line) is not None and not _words(line) and line[-1] != "."

    has_room = _has_room(above, below, 0.9 * width)
    if above[0] == below[0] == "|" or is_contact(below) and (has_room or above[-1] == "."):
        return True
    return has_room and not _ends_sentence(above) and (
        above[-1] not in ".,;:" and _BEGINS.match(below) is not None or not _small_words(above) and (not below[0].islower() or is_contact(above)))


def _is_text(lines: list[str]) -> bool:
    """Whether lines are a text that goes on from one to the next, and not the lines of an address, of names or of a list.

    They are if two of these are true: a third of the words begin with a small letter, a sentence ends in them, and all lines
    but the last one are full, or long with a sentence that goes on in most of them.
    """
    text = " ".join(lines)
    has_small = sum(map(_small_words, lines)) > 0.3 * len(re.findall(r"[^\W\d_]+", text))
    has_sentence = text.endswith(":") or any(map(_ends_sentence, lines)) or re.search(r"(?:\b[a-z]\w\w+|\w{6}|\))[.!?] [^\W\d_a-z]", text) is not None
    is_full = len(lines) > 1 and (not any(_has_room(*two, max(60, *map(len, lines))) for two in zip(lines, lines[1:])) or (
        min(map(len, lines[:-1])) > 35 and 2 * sum(below[0].islower() for below in lines[1:]) >= len(lines) - 1))
    return has_small + has_sentence + is_full > 1


def _ends(lines: list[str], closing: int, signed: int) -> list[str]:
    """How each line ends: with "\\" if it was meant as a line, with "\\n" in front of a point of a list, and with "" if the text goes on.

    From the line that closes the letter, and from the name of an author who signs it, each line is one up to the next blank line.
    So are the lines below a sentence, or a line below "We suggest:", if they are no text.
    """
    lines = [re.sub(r"[\s\\]+$", "", line).lstrip() for line in lines]
    bare = [re.sub(r"[*_]", "", line) for line in lines]
    ends = [""] * len(lines)
    for begin in (i for i, line in enumerate(lines) if line and not lines[i - 1]):  # of a paragraph
        end = lines.index("", begin)
        width = max(45, *map(len, lines[begin:end]))
        points = [m for m in map(_MARKER.match, lines[begin:end]) if m]
        first = next((m for m in points if (m[1] or m[2]) in (None, "1", "a", "i")), None)
        # and not only "(Doe 2020, / 2021) shows" or "are / (1) old and (2) new"
        has_points = _MARKER.match(lines[begin]) or first and (first[1] is None or len(points) > 1)
        has_labels = sum(bool(_LABEL.match(line)) and not _SALUTATION.match(line) for line in bare[begin:end]) > 1
        parts = [begin]
        for i in range(begin + 1, end):
            if _MARKER.match(lines[i]) and has_points:
                ends[i - 1] = "\n"
                parts.append(i)
            elif (i in (closing, signed) or _BELOW.match(bare[i]) or any(map(_SALUTATION.fullmatch, bare[i - 1:i + 1]))
                    or has_labels and _LABEL.match(bare[i]) or _is_line(lines[i - 1], lines[i], width)):
                ends[i - 1] = "\\"
                parts.append(i)
        for i, j in zip([*parts], [*parts[1:], end]):
            for n in range(i + 1, j):
                above = lines[n - 1]
                if not lines[n][0].islower() and not _is_text(lines[n:j]) and (above[-1] == ":" or _ends_sentence(above) and lines[n + 1]):
                    ends[n - 1] = "\\"
                    parts.append(n)
        parts.sort()
        for i, j in zip(parts, [*parts[1:], end]):
            for line, below, n in zip(lines[i:j], lines[i + 1:j], range(i, j) if not _is_text(lines[i:j]) else ()):
                goes_on = below[0].islower() and not _CONTACT.match(below) and not re.match(r"[\w-]+:(?:\s|$)", below)
                if not goes_on or _has_room(line, below, max(60, *map(len, lines[i:j]))) and not _MARKER.match(lines[i]):
                    ends[n] = "\\"
    for i in (closing, signed):
        while i > 0 and lines[i + 1] and not _BELOW.match(lines[i + 1]):
            ends[i] = ends[i] or "\\"
            i += 1
    return ends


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
    typed = re.sub(r"(?m)^[ \t]*-{3,}[ \t]*$", "", f"\n{COMMENT.sub('', cl_body)}\n")  # without a line between two parts
    typed = re.sub(r"[ \t]*<br\s*/?>[ \t]*\n?", r"\\\n", typed)
    typed = [line if re.search(r"[^\s\\]", line) else "" for line in typed.split("\n")]  # a line of spaces that nobody sees is empty
    filled = [fill(line).split("\n") for line in typed]
    lines = [line for part in filled for line in part]
    # The lines are measured as they are typed, or as they stand in a field with several lines
    typed = [line for one, part in zip(typed, filled) for line in (part if part[1:] else [one])]
    for name in sorted(unused):
        log.warning('"%s:" in cover_letter.md is not in the letter: write {%s} where it belongs', name, name)
    # The date, the salutation and the subject that the letter has itself are not put in front of it once more
    plain = [line.strip(" \t\\*_") for line in lines]
    greets = min((i for i, line in enumerate(plain) if _SALUTATION.match(line)), key=lambda i: (plain[i].startswith("To "), i), default=None)
    authors = authors_from_meta(meta)
    closing, signed, end = _find_signature(lines, authors)
    head = plain[:greets] if greets is not None else [*filter(None, plain)][:1]
    own_date = next(filter(_DATE.fullmatch, [*head, *(plain[signed:end] if signed >= 0 else [])]), None)
    has_subject = not fields.get("subject") and any(re.match(r"(?:re|subject)\s*:", line, re.IGNORECASE) for line in plain)
    is_greeted = greets is not None and not fields.get("to")
    if is_greeted and not has_subject:
        lines[greets:greets] = typed[greets:greets] = ["", "\x01", ""]  # the subject stands in front of "Dear Dr. Miller,"
        closing, signed, end = _find_signature(lines, authors)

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

    def write_head(text: str, bold: bool | None = None) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(0)
        r = p.add_run(text)
        r.font.name = BODY_FONT
        r.font.size = Pt(11)
        r.font.bold = bold
        doc.add_paragraph()

    if own_date:
        log.info("the letter has a date of its own: %s", own_date)
    else:
        write_head(date.today().strftime("%B %d, %Y"))
    if not is_greeted:
        write_head(to)
        if not has_subject:
            write_head(subject, bold=True)

    # Body
    is_known = closing < 0 or _is_name(lines[signed].strip(" \t\\*_"), authors)  # and no sentence below "Sincerely,"
    ends = _ends(typed, closing, signed if is_known else -1)
    lines = [line.rstrip("\\ \t") + how if how else line for line, how in zip(lines, ends)]
    if signed >= 0:
        own = " ".join(" ".join(lines[signed:end]).replace("\\", " ").split())
        log.info("the letter has a signature of its own: %s", own[:80])
        names = {word.lower() for a in authors for word in re.findall(r"[^\W\d_]{2,}", a["name"])}
        if names and not names & {*re.findall(r"[^\W\d_]{2,}", own.lower())}:
            log.warning('the signature of the letter names no author of the paper: "%s"', own[:80])
    else:
        signer = next((a for a in authors if a.get("corresponding")), authors[0] if authors else {})
        log.info("the letter has no signature, %s signs it", signer.get("name") or "a placeholder")
        begin, end = (closing, closing + 1) if closing >= 0 else (end, end)
        close = "".join(lines[begin:end]).strip(" \t\\*_") or "Sincerely,"
        lines[begin:end] = ["", "\x00", ""]
    for para_text in re.split(r"\n[ \t]*\n", "\n".join(lines)):
        para_text = re.sub(r"[ \t]*?(\\|[ \t]{2,})?[ \t]*\n[ \t]*", lambda m: "\n" if m[1] else " ", para_text.strip(" \t\n\\"))
        if not para_text:
            continue
        if para_text == "\x00":
            _sign(doc, signer, close)
            continue
        if para_text == "\x01":
            write_head(subject, bold=True)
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


def _sign(doc, signer: dict, closing: str) -> None:
    """Sign with the corresponding (else first) author of the manuscript."""
    doc.add_paragraph()
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Pt(0)
    r = p.add_run(closing)
    r.font.name = BODY_FONT
    r.font.size = Pt(11)

    doc.add_paragraph()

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
