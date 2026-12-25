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
line. The lines of a text are joined, those of an address, a table or a signature are not.

Usage:
    python engine/render_coverletter.py sample
"""
from __future__ import annotations
import argparse, logging, sys, re
from datetime import date
from pathlib import Path
from unicodedata import east_asian_width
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
    r"|(?:best|yours|(?:many\s+)?thanks)(?=,)|\u656c\u5177|(?:\u6b64\u81f4)?\u656c\u793c[!\uff01]?)"
    r"(?:\s*[,.]?|\s*,?\s+on\s+behalf\s+of\b.{1,80}|\s*,\s+(?P<name>.{2,60}))", re.IGNORECASE)
# The same in Korean, Chinese and Japanese, where the word stands behind the name
_YOURS = re.compile(r"(?P<name>.{2,60}?)\s(?:\ub4dc\ub9bc|\uc62c\ub9bc|\ubc30\uc0c1|\u656c\u4e0a|\u62dd)[.\u3002]?(?:\s?\((?:\uc11c\uba85|\uc778)\))?")
# What can stand below a signature: "P.S. ...", "cc: ..." and "Enclosures:", but not "attachment. We" inside a sentence
_BELOW = re.compile(r"(?:[Pp]\.?\s?[Ss]|CC|[Cc]c|[Ee]ncl?)(?:[.:)]|$)"
                    r"|(?:Enclosures?|ENCLOSURES?|Enclosed|Attachments?|ATTACHMENTS?|Attached)(?:\s*\(\d+\))?(?:[:)]|\.?$)"
                    r"|(?:\ucca8\ubd80|\ubd99\uc784|\ubcc4\ucca8|\ucd94\uc2e0|\u9644\u4ef6|\u540c\u5c01|\u8ffd\u4f38)(?:\s?[:.\uff1a\d]|$)")
_NOTE = re.compile(r"[(\[]?(?:This letter (?:was|is|has been) )?(?:[Ss]igned (?:electronic|digital)|(?:[Ee]lectronical|[Dd]igital)ly signed)")
_SALUTATION = re.compile(r"(?:Dear|Respected|Esteemed|Hello|Hi|To [Ww]hom|To the (?:\w+ )?[Ee]ditor(?:s|ial \w+|[- ][Ii]n[- ][Cc]hief)?)(?![\w'\u2019-]).{0,60}[,:!]"
                         r"|To [Ww]hom [Ii]t [Mm]ay [Cc]oncern|(?:Dear|Respected|Esteemed)(?:\s(?:[^\W\d_a-z]\S*|and|or|sir|madam|editors?|colleagues?))+")
# A line that holds a date and nothing else but a place: "Boston, MA, December 20, 2026", "Date: 2026-12-20", "2026. 12. 20."
_MONTH = r"(?:jan|feb|f\u00e9v|fev|m[a\u00e4]r|mrt|apr|avr|abr|ma[iyjg]|mei|ju[inl]|giu|lug|aug|ago|ao[u\u00fb]|sep|set|o[ckt]t|out|nov|d[e\u00e9i][czs]|ene|gen)[^\W\d_]*\.?"
_YEAR = r"(?:19|20)\d\d"
_DATE = re.compile(r"(?:dated?\s*[:-]?\s*)?(?:[^\d,;:]{2,40}(?:[,;]|\s[-\u2013])\s){0,3}(?:(?:the|on|den|am|le|a)\s)?"
                   rf"(?:\d{{1,2}}(?:st|nd|rd|th|er|\.)?[\s./-](?:(?:of|de)\s)?[^\W\d_]{{3,}}\.?,?(?:\sde)?[\s./-]{_YEAR}|{_MONTH}\s\d{{1,2}}(?:st|nd|rd|th)?(?:,\s?|\s){_YEAR}"
                   rf"|{_YEAR}[./\u5e74\ub144-]\s?\d{{1,2}}[./\u6708\uc6d4-]\s?\d{{1,2}}[.\u65e5\uc77c]?|\d{{1,2}}[./-]\s?\d{{1,2}}[./-]\s?{_YEAR})"
                   r"(?:,\s[^\d,;:]{2,40}){0,2}\.?", re.IGNORECASE)
# How a point of a list begins. The signs of the group can also stand at the beginning of a line of a text
_MARKER = re.compile(r"[\u2460-\u2473]|(?:[-*+\u00b7\u2022\u2023\u2192\u25a0-\u25ff\u2610-\u2612\u2713\u2714\u27a2]|\[[ xX]\]|\d{1,2}\."
                     r"|(\(?(?:\d{1,2}|[ivxIVX]+|[a-zA-Z])\)|(?:[ivx]+|[a-z])\.|[\u2013\u2014]))\s")
# The first word of a sentence, which hardly ever has a capital letter inside of one
_BEGINS = re.compile(r"(?:The|This|These|Those|It|He|She|They|His|Her|We|Our|Their|There|All|Both)\s")
_LABEL = re.compile(r"[^\W\d_a-z][\w/&-]*(?:\s[\w/&-]+){0,4}:(?:\s|$)")  # "Article type: ..."
_HEADING = re.compile(r"(\*\*|__)[^*_]+\1:?|#+ .*")
# How a line of an address begins that has no capital letter: "e-mail: ...", "tel. 12", "www.x.org"
_CONTACT = re.compile(r"(?:e-?mail|tel|phone|fax|mobile|orcid|web(?:site)?|https?)\s*[.:+\d(]|\w{2,}\.\w|\S*@", re.IGNORECASE)
_IN_NAMES = set("and of for in the al bin da das de del den der di dos du e el en et i la le och og ten ter und van von y zu".split())
# What can stand directly in front of a name: "Signed by", "Assoc. Prof. Dr.-Ing.", "PhD student"
_TITLES = re.compile(r"(?:(?:(?:electronically |digitally )?signed(?: electronically| digitally)?|signature)(?: by)?\s*:?|(?:the )?corresponding author"
                     r"|/s/|[-\u2013\u2014]|[\u3040-\u9fff\uac00-\ud7a3]+(?:\s[\u3040-\u9fff\uac00-\ud7a3]+)?)?\s*"
                     r"(?:(?:[^\W\d_][\w.-]*\.|professor|prof|doctor|dr|pd|mrs?|ms|miss|sir|associate|assistant|adjunct"
                     r"|phd|doctoral|postdoctoral|senior|student|candidate|researcher|lecturer|scientist|engineer)(?:\s+|$))*", re.IGNORECASE)
# What makes a sentence of a line that begins with a name: "Jane Roe, our corresponding author, can be reached at ..."
_VERB = re.compile(r"\b(?:is|are|was|were|has|have|had|can|will|would|may|must)\b")
# "on behalf of all authors", or of anybody else up to the next comma or the end of the line
_CO_AUTHORS = re.compile(r",?\s*(?:\bon behalf of\b(?:(?:\s+(?!(?:that|I|we)\b)[\w'\u2019-]+){1,8}(?=\s*(?:[,.)\]]|$))|\s+(?:\w+\s+){0,3}(?:co-?)?authors?\b)?"
                         r"|\b(?:and|for|with)\s+(?:\w+\s+){0,2}(?:co-?)?authors?\b|\bet al\b)\.?", re.IGNORECASE)
# A line that is full, or that ends in the middle of a sentence
_GOES_ON = re.compile(r".{50,}[^.,;:!?]|.*\b(?:to|is|are|was|by|and|or|of|with|from|for|the|at|in|as|author)", re.IGNORECASE)


def _words(text: str) -> list[str]:
    """The words of a text without those of an address ("tel. +82 42 350"), in parentheses and in "on behalf of all authors"."""
    text = re.sub(r"\([^()]*\)|\{[^{}]*\}|\S*@\S*|\S*\w\w\.\w\S*|\b(?:e-?mail|tel|phone|fax|mobile|orcid|web(?:site)?)\b", " ", text, flags=re.IGNORECASE)
    return re.findall(r"[^\W\d_]+", _CO_AUTHORS.sub(" ", text))


def _small_words(text: str) -> int:
    """How many words in small letters a text has that are no part of a name or a title: "Professor of Geotechnics" none."""
    return sum(word[0].islower() and word not in _IN_NAMES for word in _words(text))


def _text_words(text: str) -> int:
    """The same with all words of a language without capital letters, such as Korean."""
    return sum(not word[0].isupper() and word not in _IN_NAMES for word in _words(text))


def _ends_sentence(line: str) -> bool:
    """Whether a sentence ends at the end of a line, and not only an abbreviation, as in "We thank Prof." or "by Jane M.".

    A Korean one ends with a verb, so a full stop behind another syllable is that of an address or of a greeting.
    """
    return line.endswith((".", "!", "?", "\u3002")) and not re.search(
        r"\b(?:[DM]r|Mrs|Ms|Prof|Eng|Fig|Eq|Ref|[Nn]o|vs|[A-Z][^\W\d_]+ [A-Z])\.$|[\uac00-\ud7a3](?<![\ub2e4\uc694\uae4c\uc624\ud568\ub428\uc784\uc74c])\.$", line)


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
            beside = re.split(r"[,;|\u2013\u2014]|- ", behind)[0]  # "Jane Roe has written it", but "Jane Roe PhD student"
            is_short = _small_words(beside) < 2 and _text_words(beside) < (1 if _ends_sentence(line) else 4)
            if (not behind.startswith(":") and not _VERB.search(behind) and is_short and not _MARKER.match(line.lstrip("\u2013\u2014 ")) and _TITLES.fullmatch(titles.strip())
                    and re.fullmatch(r"(?:[^\W\d_a-z][^:]*)?(?<!author)(?<!authors)(?<!\bI)(?<!\bme)", _CO_AUTHORS.sub("", greeting))):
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
    author that stands in a line of its own below the last sentence. The first of the lines is empty, and so is the last one.
    """
    plain = [line.strip(" \t\\*_") for line in lines]

    def names(text: str) -> bool:
        return any(re.search(way, text, re.IGNORECASE) for a in authors for way in ways_to_name(a["name"]))

    def closes(i: int) -> re.Match | None:
        if (m := _YOURS.fullmatch(plain[i])) and names(m["name"]):
            return m
        m = _CLOSING.fullmatch(plain[i])
        is_line = not plain[i][:1].islower() or not plain[i - 1]  # "we thank you / very sincerely / for it"
        return m if m and is_line and not _small_words(m["name"] or "") else None

    def signs(i: int) -> bool:
        """Whether a note such as "signed electronically" says by which author."""
        return _NOTE.match(plain[i]) is not None and names(plain[i])

    closing = next((i for i in reversed(range(len(lines))) if closes(i)), -1)
    if closing >= 0:
        end = next((i for i in range(closing + 1, len(lines)) if _BELOW.match(plain[i]) and not _is_name(plain[i], authors)), len(lines))
        own = (i for i in range(closing + 1, end) if plain[i] and (not _NOTE.match(plain[i]) or signs(i)))
        return closing, closing if closes(closing)["name"] else next(own, -1), end
    end = _end_of_text(plain, authors)

    def goes_on(i: int) -> bool:
        """Whether a sentence goes on from a line to the next one."""
        return not _ends_sentence(plain[i]) and not _has_room(plain[i], plain[i + 1], 60)

    for i in reversed(range(1, end)):
        above, first, last = plain[i - 1], i, i
        while goes_on(first - 1):
            first -= 1
        while last + 1 < end and goes_on(last):
            last += 1
        sentence = " ".join(plain[first:last + 1])  # the one that the line is a part of, if it is one
        if _SALUTATION.match(plain[i]) or _ends_sentence(sentence) and _text_words(sentence) > 1 and not _NOTE.match(plain[i]):
            break
        # and not in the last line of a sentence: "The corresponding author is / Jane Roe."
        is_last = _small_words(above) > 2 and not _ends_sentence(above) and (
            _GOES_ON.fullmatch(above) or re.search(r"(?:[^\W_]{3}|\d|[^\w\s.])\.$", _CO_AUTHORS.sub("", plain[i])))
        if (_is_name(plain[i], authors) or signs(i)) and not is_last:
            while plain[i - 1] and (_is_name(plain[i - 1], authors) or _TITLES.fullmatch(plain[i - 1].rstrip(":"))):  # "Corresponding author:"
                i -= 1
            return -1, i, end
    return -1, -1, end


def _width(text: str) -> int:
    """How many columns a text takes: a Korean, Chinese or Japanese letter takes two."""
    return len(text) + sum(east_asian_width(letter) in "WF" for letter in text)


def _has_room(line: str, below: str, width: int) -> bool:
    return _width(line) + _width((below.split() or [""])[0]) < width - 5


def _is_open(text: str, below: str) -> bool:
    """Whether a bracket or a quotation begins in a text and ends in the lines below it."""
    return text.count('"') % 2 == 1 and '"' in below or any(
        text.count(sign) > text.count(end) and end in below for sign, end in ("()", "[]", "\u201c\u201d", "\u201e\u201c", "\u00ab\u00bb"))


def _is_line(above: str, below: str, width: int) -> bool:
    """Whether a line of a paragraph was meant as one, as in "University of X, tel. 12 / He knows the topic."

    The rows of a table are, and so are a heading in bold, a line with a full stop above an e-mail address or a phone number, and
    all lines in Chinese or Japanese, which have no space where a line ends. Others have room for the next word and end no
    sentence. They are a name or an address, or a sentence begins below them.
    """
    if (above[-1] == "|" or above.count("|") == below.count("|") > 0 or any(map(_HEADING.fullmatch, (above, below)))
            or _CONTACT.match(below) and above[-1] == "."
            or re.search(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]", above[-1] + below[0])):
        return True
    return _has_room(above, below, 0.9 * width) and not _ends_sentence(above) and (
        _BEGINS.match(below) is not None or not _small_words(above) and (not below[0].islower() or _CONTACT.match(above) is not None))


def _is_text(lines: list[str], is_below: bool) -> bool:
    """Whether lines are a text that goes on from one to the next, and not the lines of an address, of names or of a list.

    They are if two of these are true: a third of the words begin with a small letter, a sentence ends in them, and all lines
    but the last one are full, or long with a sentence that goes on in most of them. Full lines count as well behind "Keywords:"
    or "Enclosures:", but not below a line of an address or a name, where also the lines of a list are long. An address has no
    small words, also with a full stop behind it. Korean has none at all: there a text needs both a sentence and full lines.
    """
    text = " ".join(lines)
    small = sum(map(_small_words, lines))
    has_small = small > 0.3 * len(re.findall(r"[^\W\d_]+", text))
    has_sentence = text.endswith(":") or any(map(_ends_sentence, lines)) or re.search(r"(?:\b[a-z]\w\w+|\w{6}|\))[.!?] [^\W\d_a-z]", text) is not None
    is_full = len(lines) > 1 and not is_below and (not any(_has_room(*two, max(60, *map(_width, lines))) for two in zip(lines, lines[1:])) or (
        min(map(_width, lines[:-1])) > 35 and 2 * sum(below[0].islower() for below in lines[1:]) >= len(lines) - 1))
    is_named = re.match(r"(?:key ?words|enclosures?|attachments?):", lines[0], re.IGNORECASE) is not None
    is_korean = re.search(r"\w[\ub2e4\uc694\uae4c\uc624\ud568\ub428\uc784\uc74c][.!?](?:\s|$)", text) is not None  # with a verb at the end of a sentence
    return small > 0 and has_small + has_sentence + is_full > 1 or is_full and (is_named or is_korean)


def _ends(lines: list[str], greets: int, closing: int, signed: int) -> list[str]:
    """How each line ends: with "\\" if it was meant as a line, with "\\n" in front of a point of a list, and with "" if the text goes on.

    From the line that closes the letter, and from the name of an author who signs it, each line is one up to the next blank line.
    So are those above the salutation, but for a long subject. Those below a sentence or below "We suggest:" are if they are
    no text. A text goes on in a bracket and in a quotation.
    """
    lines = [re.sub(r"[\s\\]+$", "", line).lstrip() for line in lines]
    bare = [re.sub(r"[*_]", "", line) for line in lines]
    ends = [""] * len(lines)
    for begin in (i for i, line in enumerate(lines) if line and not lines[i - 1]):  # of a paragraph
        end = lines.index("", begin)
        width = max(45, *map(_width, lines[begin:end]))
        # The lines with one kind of sign are points if it begins the paragraph, or if the first one is there, but not only "are / (1) old"
        kinds: dict[tuple[bool, str], list[int]] = {}
        for i in range(begin, end):
            if m := _MARKER.match(lines[i]):
                kinds.setdefault((m[1] is None, re.sub(r"\w+", "1", m[0].strip())), []).append(i)
        points = {i for (is_sure, _), found in kinds.items() for i in found if found[0] == begin or (is_sure or len(found) > 1) and any(
            re.match(r"\u2460|\(?(?:[1aAiI]\b|[^\w(])", lines[n]) for n in found)}
        has_labels = sum(bool(_LABEL.match(line)) and not _SALUTATION.match(line) for line in bare[begin:end]) > 1
        inside = {i for i in range(begin + 1, end) if _is_open(" ".join(lines[begin:i]), " ".join(lines[i:end]))}
        parts, cut = [begin], set()
        for i in range(begin + 1, end):
            if i in points:
                ends[i - 1] = "\n"
            elif (i in (closing, signed) or _BELOW.match(bare[i]) or any(map(_SALUTATION.fullmatch, bare[i - 1:i + 1]))
                    or has_labels and _LABEL.match(bare[i])):
                ends[i - 1] = "\\"
            elif i not in inside and _is_line(lines[i - 1], lines[i], width):
                ends[i - 1] = "\\"
                cut.add(i)
            else:
                continue
            parts.append(i)
        for i, j in zip([*parts], [*parts[1:], end]):
            for n in range(i + 1, j):
                above = lines[n - 1]
                if (not lines[n][0].islower() and n not in inside and (above[-1] == ":" or _ends_sentence(above) and lines[n + 1])
                        and not _is_text(lines[n:j], n in cut)):
                    ends[n - 1] = "\\"
                    parts.append(n)
        parts.sort()
        for i, j in zip(parts, [*parts[1:], end]):
            if i >= greets and _is_text(lines[i:j], i in cut):
                continue
            for n, line, below in zip(range(i, j), lines[i:j], lines[i + 1:j]):
                goes_on = below[0].islower() and not re.match(rf"{_CONTACT.pattern}|[\w-]+:\s", below, re.IGNORECASE) and (
                    n >= greets or _LABEL.match(bare[begin]))
                if n + 1 not in inside and (
                        not goes_on or _has_room(line, below, max(60, *map(_width, lines[i:j]))) and not _MARKER.match(lines[i])):
                    ends[n] = "\\"
    for i in (closing, signed):
        while lines[i + 1] and not _BELOW.match(lines[i + 1]):
            ends[i] = "\\"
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
    greets = min((i for i, line in enumerate(plain) if _SALUTATION.match(line) and (
        not plain[i - 1] or _LABEL.match(plain[i - 1]) or _SALUTATION.fullmatch(line))), key=lambda i: (plain[i].startswith("To "), i), default=None)
    authors = authors_from_meta(meta)
    closing, signed, end = _find_signature(lines, authors)
    # Without a salutation, the head is what stands above the first text that has no label such as "Subject:"
    begins = [i for i, line in enumerate(plain) if line and not plain[i - 1]]  # of the paragraphs
    head = greets if greets is not None else next((i for i in begins if not _LABEL.match(plain[i]) and _is_text(
        plain[i:plain.index("", i)], False)), len(plain))
    top = max((i for i in begins if i <= signed), default=end)  # of the paragraph with the signature
    own_date = next((line for i, line in enumerate(plain) if _DATE.fullmatch(re.sub(r"[*_]", "", line))
                     and not re.search(r"\b(?:of|on|from|dated)$", plain[i - 1])
                     and (i < head or top <= i < end or not plain[i - 1] and not plain[i + 1])), None)
    has_subject = not fields.get("subject") and any(re.match(r"(?:re|subject)\s*:", line, re.IGNORECASE) for line in plain)
    is_greeted = greets is not None and not fields.get("to")
    if is_greeted and not has_subject:
        lines[greets:greets] = typed[greets:greets] = ["", "\x01", ""]  # the subject stands in front of "Dear Dr. Miller,"
        closing, signed, end = _find_signature(lines, authors)
        greets += 3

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
    ends = _ends(typed, greets or 0, closing, signed)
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
