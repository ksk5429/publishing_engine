"""
BibTeX parser + citation resolver for the DOCX engine.

Reads a .bib file, provides:
  - format_citation(key) → "(Author, Year)" or "[1]"
  - format_reference(key) → full hanging-indent reference string
  - resolve_citations(text) → text with the sources in the place of their keys: [@key] is (Author, Year)
    and @key in the sentence is Author (Year)
"""
from __future__ import annotations

import codecs
import functools
import logging
import re
import unicodedata
from pathlib import Path

import latexcodec  # noqa: F401  (comes with pybtex and brings the decoder "ulatex")
from pybtex import errors
from pybtex.database import Person
from pybtex.database.input.bibtex import Parser, UndefinedMacro

from qmd_parser import FORMULA, KEY, read_text

log = logging.getLogger("bib_formatter")

# Signs that the decoder does not know. Zotero writes the quotation marks this way
_SIGNS = {"textquoteright": "\u2019", "textquoteleft": "\u2018",
          "textquotedblright": "\u201d", "textquotedblleft": "\u201c", "textquotesingle": "'",
          "textbar": "|", "textless": "<", "textgreater": ">", "dots": "\u2026", "textmu": "\u00b5",
          "texttimes": "\u00d7", "textminus": "\u2212", "texteuro": "\u20ac", "euro": "\u20ac",
          "textbraceleft": r"\{", "textbraceright": r"\}", "textasciicircum": "^", "uu": "\u016f",
          "textasciitilde": "~", "textunderscore": "_", "textsection": "\u00a7", "ast": "*", "newline": " ",
          "textquestiondown": "\u00bf", "textexclamdown": "\u00a1",
          "LaTeX": "LaTeX", "TeX": "TeX", "BibTeX": "BibTeX",
          **{f"text{name}": letter for name, letter in zip(
              "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda nu xi omicron pi rho sigma "
              "tau upsilon phi chi psi omega".split(), "\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03b9\u03ba"
              "\u03bb\u03bd\u03be\u03bf\u03c0\u03c1\u03c3\u03c4\u03c5\u03c6\u03c7\u03c8\u03c9")}}
# Accents that the decoder leaves as they are, such as those on {\i} and on a letter that has one
# already. Unicode writes them behind the letter
_ACCENTS = dict(zip("'`^~\"=.uvHrdbck", "\u0301\u0300\u0302\u0303\u0308\u0304\u0307\u0306\u030c\u030b"
                                        "\u030a\u0323\u0331\u0327\u0328"))
_ACCENT = re.compile(r"\\+(['`^~\"=.]|[uvHrdbck](?![A-Za-z]))[\s{]*(\\j\b|[^\W\d_])")

_INNER = r"((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)"  # what stands in a pair of braces, with other pairs in it
_FORMULA = re.compile(r"\\\((.+?)\\\)|\\ensuremath\s*\{" + _INNER + r"\}")  # a formula without dollar signs
# A web address, alone or in \url{...}: "~" and "--" are signs of it, not LaTeX
_ADDRESS = re.compile(r"\\url\s*\{" + _INNER + r"\}"
                      r"|(?:https?://|\bwww\.)(?:\\textasciitilde ?|\$\\sim\$|\\[^\w\s]|\{[^{}\s$]*\}|[^\s{}\\$])+")
# Commands around a text that is printed without them, as in \emph{x} and {\it x}
_AROUND = re.compile(r"\\(?:emph|text(?:it|bf|rm|sf|tt|sc|sl|up|md|normal|subscript|superscript)|mkbib\w+|pkg|CRANpkg"
                     r"|proglang|code|ce|[mhf]box|Make(?:Upper|Lower)case|(?:text)?(?:upper|lower)case|NoCaseChange)\s*(?=\{)"
                     r"|\\(?:it|em|bf|sc|rm|tt|sl|sf|(?:it|sl|sc|up)shape|bfseries|normalfont|relax|protect)\b")

# A citation key as in Pandoc: "Doe2020", "doe-2020", "DBLP:conf/x", or any other one in braces, "@{10.1000/a(1)}".
# A sign in it stands alone: the "--" in "@Doe2020--and" is a dash. Not a key: the cross-references of Quarto
# (@fig-x), and an "@" inside a word, as in an e-mail address. A "-" in front asks for the year alone.
_KEY = r"(?:(?<![\w-])-)?(?<!\w)@(?!(?i:fig|tbl|eq|sec)-)(?:\{[^{}\s]+\}|\w(?:[:.#%&+?<>~/-]?\w)*)"
IS_KEY = re.compile(_KEY)
# A "^" in front of a bracket makes a footnote of it, but not the second one of "m^3^" or "R^2^", which becomes CLOSING
CLOSING = "\x03"
_RAISED = re.compile(r"(?<!\[)\^([^\s^\[\]]+)\^")
_CITATION = re.compile(
    rf"(?<!\^)\[(?P<group>[^\[\]]*{_KEY}[^\[\]]*)\](?!\([^()\s]*[./#\x00])"  # the words of a link are no group
    rf"|\((?P<round>\s*{_KEY}(?:\s*(?:[;,]|and|&)\s*{_KEY})*\s*)\)"
    rf"|(?P<key>{_KEY})(?:[ ]?\[[ ,]*(?P<place>[^\[\]@^ ,][^\[\]@]*)\](?![(\[{{:]))?")
# A cross-reference beside a source, as in "[@doe2020; @fig-pile]"
_CROSS_REFERENCE = re.compile(r"@(?i:fig|tbl|eq|sec)-")
# Kinds of cross-references in Quarto that the documents have no numbers for
OTHER_KIND = re.compile(r"(?i:lst|thm|lem|cor|prp|cnj|def|exm|exr|rem|sol|alg|nte|tip|wrn|imp|cau|apx|supp(?:fig|tbl)?)-")


def _accented(m) -> str:
    letter = {"\u0131": "i", "\\j": "j"}.get(m[2], m[2])  # a dotless i or j
    return unicodedata.normalize("NFC", letter + _ACCENTS[m[1]])


def _address(typed: str) -> str:
    """A web address or DOI without the LaTeX around its signs, as in \\~{} and {\\_}."""
    signs = {"textasciitilde": "~", "$\\sim$": "~", "textunderscore": "_", "textless": "<", "textgreater": ">"}
    typed = re.sub(r"\\(text\w+)\s*|\$\\sim\$", lambda m: signs.get(m[1] or m[0], m[0]), typed)
    return re.sub(r"[{}\\\s]", "", typed)


@functools.lru_cache(maxsize=None)
def _plain(latex: str) -> str:
    """Return a text of a .bib file without its LaTeX: M{\\"u}ller is Müller, and {DNV} is DNV.

    For DocxBuilder a formula stays as $...$, and any other dollar sign as \\$.
    """
    kept: list[str] = []  # formulas and web addresses, in which nothing is decoded

    def keep(text: str) -> str:
        kept.append(text)
        return f"\x00{len(kept) - 1}\x00"

    text = _FORMULA.sub(lambda m: f"${(m[1] or m[2]).strip()}$", latex)
    text = _ADDRESS.sub(lambda m: keep(_address(m[1] or m[0]).replace("$", r"\$")), text)
    text = FORMULA.sub(lambda m: keep(m[0]), text)
    # Zotero writes a backslash in this way: "\x01" stands for it. In front of a sign it is LaTeX again
    text = re.sub(r"\{\\textbackslash\s*\}|\\textbackslash(?:\{\}| |\b)", "\x01", text)
    text = re.sub(r"\x01\\?(?=[&%_#$])", r"\\", text)
    # Commands with a first argument that is not printed, and those that do more than mark a text
    text = re.sub(r"\\(?:textcolor|href|foreignlanguage)\s*\{[^{}]*\}(?=\s*\{)|\\noopsort\s*\{[^{}]*\}", "", text)
    text = re.sub(r"\\[hv]space\*?\s*\{[^{}]*\}", " ", text)
    text = re.sub(r"\\enquote\*?\s*\{" + _INNER + r"\}", "\u201c\\1\u201d", text)
    # A "%" without a backslash starts a comment in LaTeX: the decoder would leave out the rest
    text = codecs.decode(re.sub(r"(?<!\\)%", r"\\%", text), "ulatex", "ignore")
    text = _ACCENT.sub(_accented, _ACCENT.sub(_accented, text))  # a letter can have two
    text = re.sub(r"\\([A-Za-z]+) ?", lambda m: _SIGNS.get(m[1], m[0]), text)
    text = _AROUND.sub("", text)
    text = re.sub(r"(\\[A-Za-z]+) ?\{" + _INNER + r"\}", r"\1\\{\2\\}", text)  # any other stays as it is typed
    text = re.sub(r"\\[\\,;:]", " ", text)
    text = re.sub(r"(?<!\\)[{}]|\\[/!]|\xad", "", text)
    text = re.sub(r"\\([^\w\s$])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip().replace("\x01", "\\")
    if command := re.search(r"\\[A-Za-z]+", text):
        log.warning("a command in the .bib file is printed as typed: %s", command[0])
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], unicodedata.normalize("NFC", text))


def _last_name(person) -> str:
    """The family name with its particle, such as "van der Berg" or "d'Errico"."""
    particle, family = _plain(" ".join(person.prelast_names)), _plain(" ".join(person.last_names))
    return particle + ("" if not particle or particle.endswith(("'", "\u2019", "-")) else " ") + family


def _full_name(person) -> str:
    """The family name and all initials: "Cross, E. J."."""
    family, given = _last_name(person), _plain(" ".join(person.first_names + person.middle_names))
    if given and unicodedata.category(given[0]) == "Lo":  # a script without capitals has no initials
        together = re.match(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", given) and len(family) < 3
        return f"{family}{'' if together else ', '}{given}"
    given = re.sub(r"\.(?=\w)", ". ", given)
    if not family.isupper():  # "Smith, JA" is Smith, J. A.
        given = re.sub(r"\b[^\W\d_]{2,3}\b", lambda m: ". ".join(m[0]) + "." if m[0].isupper() else m[0], given)
    # Jean-Pierre is J.-P. A particle behind the first name, as in "Berg, Jan van den", stays
    initials = re.sub(r"(?<= )[a-z](?:\w+-?|['\u2019])(?!\w)|(\w)[\w'\u2019]*\.?",
                      lambda m: f"{m[1]}." if m[1] else m[0], given)
    lineage = _plain(" ".join(person.lineage_names))
    return ", ".join(part for part in (family, initials, lineage) if part)


def _whole(person) -> Person:
    """A name that biblatex writes in parts: "family=Vries, given=Jan, prefix=de, useprefix=true".

    One without a family name, as in "{, R Core Team}", is a whole.
    """
    if not person.prelast_names + person.last_names:
        return Person("{" + str(person) + "}")
    parts = dict(re.findall(r"([\w-]+)=(.*?)(?=,? [\w-]+=|$)", str(person)))
    if "family" not in parts:
        return person
    prefix, given = parts.get("prefix", ""), parts.get("given", "")
    if parts.get("useprefix") != "true":  # the prefix does not belong to the family name
        prefix, given = "", f"{given} {prefix}"
    return Person(first=given, prelast=prefix, last="{" + parts["family"] + "}", lineage=parts.get("suffix", ""))


def _authors(entry) -> list[Person]:
    """The authors of a source. If it names none: its editors, else the institution behind it."""
    for role in ("author", "editor"):
        if persons := [_whole(person) for person in entry.persons.get(role, []) if str(person)]:
            return persons
    body = entry.fields.get("institution") or entry.fields.get("organization")
    return [Person("{" + body + "}")] if body else []


def _year(entry) -> str:
    """The year of a source. In a file for biblatex it stands at the beginning of the date."""
    date = re.search(r"\d{4}(?:[a-z](?![a-z\d]))?", entry.fields.get("date", ""))
    return _plain(entry.fields.get("year", "")) or (date[0] if date else "?")


def _link(doi: str) -> str:
    """The web address of a DOI. It can stand there as 10.1000/x, as doi:10.1000/x or as a whole address."""
    typed = _address(doi)
    if number := re.search(r"10\.\d{4,9}/\S+", typed):
        return f"https://doi.org/{number[0]}"
    if typed and not typed.startswith("http"):
        log.warning("not printed, it is no DOI: %s", doi)
        return ""
    return typed


def _is_other(a, b) -> bool:
    """Whether two entries are different sources, and not one with other braces, initials or fields."""
    def plain(entry) -> list[str]:
        words = [entry.fields.get("title", ""), _year(entry), *map(_last_name, _authors(entry)[:1])]
        return [re.sub(r"[\W_]", "", _plain(word)).lower() for word in words]
    return plain(a) != plain(b)


def close_raised(text: str) -> str:
    """The text with the sign CLOSING for each "^" that ends a raised sign. Every other "^" can begin a footnote."""
    return _RAISED.sub(rf"^\1{CLOSING}", text)


def _end_of_group(text: str, i: int) -> int:
    """The place behind the "}" that closes the "{" in front of the place i. -1 without one."""
    depth = 1
    for m in re.compile(r"[{}]").finditer(text, i):
        depth += 1 if m[0] == "{" else -1
        if not depth:
            return m.end()
    return -1


def _without_comments(text: str) -> str:
    """A .bib file without "@comment{...}" and the lines that begin with "%", for pybtex would read the entries in them.

    Empty lines stand for them, so that a message names the right line. A line in the text of a field is no comment.
    """
    kept, end = [], 0  # `end`: up to there the text is read
    depth, in_quotes = 0, False  # the open braces, and whether a text in quotes is open
    for m in re.finditer(r'(?im)^[ \t]*(?:%|@\w+\s*\{)|@comment\s*\{|[{}"]', text):
        if m.start() < end:
            continue
        sign, behind = m[0].strip(), -1  # where a comment that begins here ends
        if re.match(r"@comment\s*\{", sign, re.IGNORECASE):
            if depth == 0 or text[m.start() - 1] == "\n":
                behind = _end_of_group(text, m.end())
            else:
                depth += 1
        elif sign[0] == "@":  # an entry, also if the one above it has no end
            depth, in_quotes = 1, False
        elif sign == "%":
            if depth < 2 and not in_quotes:
                behind = text.find("\n", m.end())
                behind = len(text) if behind < 0 else behind
        elif sign == '"':
            in_quotes ^= depth == 1
        else:
            depth = max(depth + (-1 if sign == "}" else 1), 0)
            in_quotes &= depth > 0
        if behind >= 0:
            kept += [text[end:m.start()], "\n" * text.count("\n", m.start(), behind)]
            end = behind
    return "".join(kept) + text[end:]


def _load(path: Path):
    """Read a .bib file. A warning names the file and the entry with a fault."""
    text = _without_comments(read_text(path))
    parser = Parser()
    entries = parser.data.entries = {}  # as in Quarto, "doe" and "Doe" are two sources. The dictionary of pybtex takes one
    parser.data.doubtful = set()

    def add_entry(key: str, entry) -> None:
        """Of several entries with one key the last one counts, as in Quarto. pybtex takes the first one."""
        entry.key = key
        if key in entries and _is_other(entries[key], entry):
            parser.data.doubtful.add(key)
        entries[key] = entry

    parser.data.add_entry = add_entry
    with errors.capture() as faults:
        data = parser.parse_string(text)
    for fault in faults:
        if "family=" in str(fault) or "given=" in str(fault):  # see _whole
            continue
        behind = ""
        begin, *_ = getattr(fault, "error_context_info", None) or [len(text)]  # where the entry with the fault begins
        if entry := re.match(r"@\w+\s*[{(]\s*([^\s,]+)", text[begin:]):
            behind = (f", in the entry {entry[1]}" if isinstance(fault, UndefinedMacro)
                      else f". Look at the reference of {entry[1]}, a part of it can be missing")
        log.warning("%s: %s%s", path.name, fault, behind)
    return data


# The fields that a paper has from the proceedings or the book that its `crossref` names
_INHERITED = ("volume", "publisher", "institution", "school", "organization", "journal", "journaltitle")


def _join(names: list[str], most: int, sign: str) -> str:
    """Join names. More than `most` are the first one and "et al.", which also stands for "and others"."""
    others = "others" in names[1:]
    names = names[:names.index("others", 1)] if others else names
    if len(names) > most:
        return f"{names[0]} et al."
    return sign.join(names) + " et al." * others


class BibFormatter:
    def __init__(self, bib_path: Path, style: str = "authoryear"):
        """style: 'authoryear' → (Author, Year) or 'numbered' → [1]"""
        self.db = _load(bib_path)
        self.style = style
        self._cited: list[str] = []
        self._cited_set: set[str] = set()
        self._shown: dict[str, str] = {}  # the source behind each "(Author, Year)"
        self._as_typed: set[str] = set()  # cross-references of a kind that is not known

    def add_file(self, bib_path: Path) -> None:
        """Add the entries of another file. Of several entries with one key the last one counts."""
        data = _load(bib_path)
        self.db.doubtful |= data.doubtful | {key for key, entry in data.entries.items()
                                             if key in self.db.entries and _is_other(self.db.entries[key], entry)}
        self.db.entries.update(data.entries)

    def _find(self, key: str):
        """The entry with this key, else one whose key differs only in capital letters, else None."""
        entries = self.db.entries
        return entries.get(key) or next((entries[k] for k in entries if k.lower() == key.lower()), None)

    def _entry(self, key: str, above: tuple[str, ...] = ()):
        """The entry with this key, else None. What it does not say itself comes from the entry in its `crossref`."""
        entry = self._find(key)
        named = entry and entry.fields.get("crossref")
        parent = named and self._find(named)
        if parent and parent.key not in (*above, entry.key):  # else two entries would name each other
            parent = self._entry(parent.key, (*above, entry.key))
            dated = "year" in entry.fields or "date" in entry.fields
            for name in _INHERITED + (() if dated else ("year", "date")):
                if name in parent.fields and name not in entry.fields:
                    entry.fields[name] = parent.fields[name]
            if "booktitle" not in entry.fields and entry.type.lower() not in ("proceedings", "collection"):
                entry.fields["booktitle"] = parent.fields.get("booktitle") or parent.fields.get("title", "")
        return entry

    def _author_str(self, persons) -> str:
        return _join([_full_name(p) for p in persons], 3, ", ")

    def _short_author(self, persons) -> str:
        names = [_last_name(p) for p in persons]
        return f"{names[0]} et al." if "others" in names[1:] else _join(names, 2, " and ") or "?"

    def _cite(self, key: str) -> tuple[str, str]:
        """Note that a source is cited, and return its authors and its year, or "" and its number."""
        entry = self._entry(key)
        if entry:
            key = entry.key  # as in the .bib file
        if key not in self._cited_set:
            self._cited_set.add(key)
            self._cited.append(key)
            if not entry:
                log.warning("no entry for the citation @%s", key)
            elif key in self.db.doubtful:
                log.warning("different sources have the key @%s in the .bib files, the last one is used, as in Quarto: %s", key,
                            _plain(entry.fields.get("title", ""))[:80])
        if not entry:
            return "", f"[{key}]"
        if self.style == "numbered":
            return "", str(self._cited.index(key) + 1)
        authors, year = self._short_author(_authors(entry)), _year(entry)
        cite = f"({authors}, {year})"
        if self._shown.setdefault(cite, key) != key and (cite, key) not in self._shown:
            self._shown[cite, key] = key
            log.warning('%s stands for two sources, @%s and @%s: write the years as "2020a" and "2020b" in the '
                        ".bib file", cite, self._shown[cite], key)
        return authors, year

    def _in_brackets(self, text: str) -> str:
        if re.fullmatch(r"\[[^\[\]]*\]", text):  # a key that is not in the .bib file
            return text
        if self.style == "numbered":  # the brackets around a cross-reference are taken away later
            return f"[[{text}]]" if _CROSS_REFERENCE.search(text) and "[" not in text else f"[{text}]"
        return f"({text})"

    def format_citation(self, key: str) -> str:
        return self._in_brackets(", ".join(filter(None, self._cite(key))))

    def format_reference(self, key: str) -> str:
        entry = self._entry(key)
        if not entry:
            return f"[{key}] — entry not found in .bib"

        def field(*names: str) -> str:
            """The first of these fields that the entry has."""
            return next((_plain(entry.fields[name]) for name in names if entry.fields.get(name)), "")

        author = self._author_str(_authors(entry))
        editors = [] if entry.persons.get("author") else entry.persons.get("editor", [])
        if editors:
            author += " (Eds.)" if len(editors) > 1 else " (Ed.)"
        journal = field("journal", "journaltitle", "booktitle")
        title, volume, pages = field("title"), field("volume"), field("pages")
        if journal:
            journal = ", ".join(filter(None, (journal, volume, pages)))
        else:  # a single number is that of all pages of a book
            pages = f"pp. {pages}" if re.search(r"\d\W+\d", pages) else ""
            title = ", ".join(filter(None, (title, volume and f"vol. {volume}", pages)))
        # Who published a book or a report. "DNV (2021)" does not need the name a second time
        publisher = "" if field("journal", "journaltitle") else field(
            "publisher", "institution", "school", "organization")
        if publisher == author:
            publisher = ""
        parts = [author, f"({_year(entry)})."]
        for text in (title, journal, publisher):
            parts.append(text if text.endswith((".", "?", "!")) else text and f"{text}.")
        parts.append(_link(entry.fields.get("doi", "")) or field("note"))
        return " ".join(part for part in parts if part)

    def _key(self, typed: str) -> tuple[str, str]:
        """The key behind an "@", and what stands directly behind it. "" if it is no source but another kind of label.

        "." or "~" and, as in Korean, letters without a space behind a key are no part of it.
        """
        typed = typed.partition("@")[2]
        if typed[0] == "{":
            return typed[1:-1], ""
        ends = [m.start() for m in re.finditer(r"[^\w:-]|(?<=[!-~])[^\x00-\x7f]", typed)]
        for end in (len(typed), *reversed(ends)):
            if self._find(typed[:end]):
                return typed[:end], typed[end:]
        if OTHER_KIND.match(typed):
            if typed not in self._as_typed:
                self._as_typed.add(typed)
                log.warning("printed as typed, only figures, tables, equations and sections have numbers: @%s", typed)
            return "", ""
        end = re.match(KEY, typed).end()
        return typed[:end], typed[end:]

    def _group(self, text: str) -> str:
        """The citations in a bracket: "see @doe2020, p. 3; @roe2021" → "(see Doe, 2020, p. 3; Roe, 2021)".

        As in Pandoc it is a text with its own brackets if one of the parts names no source, nor a figure of the paper.
        """
        pieces = []
        for piece in re.split(r"\s*;\s*", re.sub(r"^\s*\((.*)\)\s*$", r"\1", text)):  # "[(@a)]" needs one pair
            begin = 0
            for comma in re.finditer(rf"\s*,\s*(?={_KEY})", piece):  # [@a, @b] are two, [version 2, @a] is one
                if IS_KEY.search(piece, begin, comma.start()):
                    pieces.append(piece[begin:comma.start()])
                    begin = comma.end()
            pieces.append(piece[begin:])
        parts = [(part, next((m for m in IS_KEY.finditer(part) if self._key(m[0])[0]), None)) for part in pieces]
        if not all(m or _CROSS_REFERENCE.search(part) for part, m in parts) or not any(m for _, m in parts):
            return f"[{self.resolve_citations(text)}]"
        cites, alone = [], True
        for part, m in parts:
            if not m:
                cites.append(part)
                alone = False
                continue
            def cite(m) -> str:
                key, behind = self._key(m[0])
                authors, year = self._cite(key) if key else ("", m[0])
                return (f"{authors}, " if authors and m[0][0] != "-" else "") + year + behind
            before, first, after = part[:m.start()].strip(), cite(m), IS_KEY.sub(cite, part[m.end():]).rstrip()
            after = re.sub(r"^\s+(?=(?:pp?|ch(?:ap)?|sec|fig|eq)s?\.\s*\d)", ", ", after)
            cites.append(f"{before} {first}{after}".lstrip())
            alone = alone and not before and not after
        if all(cite.startswith("[") for cite in cites):
            return "; ".join(cites)
        return self._in_brackets((", " if alone and self.style == "numbered" else "; ").join(cites))

    def resolve_citations(self, text: str) -> str:
        """Replace all citations in the order in which they stand there: that is their number."""
        def one(m) -> str:
            if m["group"]:
                return self._group(m["group"])
            if m["round"]:  # (@a) in round brackets, not (Doe (2020))
                return self._group(re.sub(rf"\s*(?:[;,]|\band\b|&)\s*(?={_KEY})", ";", m["round"]))
            key, behind = self._key(m["key"])
            if not key:
                return m[0]
            authors, year = self._cite(key)
            place = m["place"] if not behind else None
            cite = self._in_brackets(f"{year}, {place}" if place else year)
            if authors and m["key"][0] != "-":
                cite = f"{authors} {cite}"
            return cite + behind + (f" [{m['place']}]" if m["place"] and not place else "")

        return _CITATION.sub(one, close_raised(text)).replace(CLOSING, "^")

    def get_cited_references(self) -> list[str]:
        refs = []
        for i, key in enumerate(self._cited):
            ref_text = self.format_reference(key)
            if self.style == "numbered":
                refs.append(f"[{i+1}] {ref_text}")
            else:
                refs.append(ref_text)
        return refs
