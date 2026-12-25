"""
BibTeX parser + citation resolver for the DOCX engine.

Reads a .bib file, provides:
  - format_citation(key) → "[Author, Year]" for inline text
  - format_reference(key) → full hanging-indent reference string
  - resolve_citations(text) → text with @citekey replaced by (Author, Year)
"""
from __future__ import annotations

import codecs
import functools
import logging
import re
import unicodedata
from pathlib import Path

import latexcodec  # noqa: F401  (comes with pybtex and brings the decoder "ulatex")
from pybtex.database import Person, parse_file as parse_bib_file

from qmd_parser import FORMULA

log = logging.getLogger("bib_formatter")

# Signs that the decoder does not know. Zotero writes the quotation marks this way
_SIGNS = {"textquoteright": "\u2019", "textquoteleft": "\u2018",
          "textquotedblright": "\u201d", "textquotedblleft": "\u201c", "textquotesingle": "'",
          "textbar": "|", "textless": "<", "textgreater": ">", "dots": "\u2026", "textmu": "\u00b5",
          "texttimes": "\u00d7", "textminus": "\u2212", "texteuro": "\u20ac", "euro": "\u20ac",
          "textbraceleft": r"\{", "textbraceright": r"\}", "textasciicircum": "^", "uu": "\u016f"}
# Accents that the decoder leaves as they are, such as those on {\i} and on a letter that has one
# already. Unicode writes them behind the letter
_ACCENTS = dict(zip("'`^~\"=.uvHrdbck", "\u0301\u0300\u0302\u0303\u0308\u0304\u0307\u0306\u030c\u030b"
                                        "\u030a\u0323\u0331\u0327\u0328"))
_ACCENT = re.compile(r"\\+(['`^~\"=.]|[uvHrdbck](?![A-Za-z]))[\s{]*(\\j\b|[^\W\d_])")

# A citation key as in Pandoc: "Doe2020", "doe-2020", "DBLP:conf/x". Not a key: the
# cross-references of Quarto (@fig-x), and an "@" inside a word, as in an e-mail address.
_KEY = r"(?<!\w)@(?!(?:fig|tbl|eq|sec)-)(\w(?:[\w:./+-]*\w)?)"
_GROUP = re.compile(r"\[([^\[\]]*" + _KEY + r"[^\[\]]*)\]")
_GROUP_PART = re.compile(r"\s*(.*?)\s*(-?)" + _KEY + r"(.*)")


def _accented(m) -> str:
    letter = {"\u0131": "i", "\\j": "j"}.get(m[2], m[2])  # a dotless i or j
    return unicodedata.normalize("NFC", letter + _ACCENTS[m[1]])


@functools.lru_cache(maxsize=None)
def _plain(latex: str) -> str:
    """Return a text of a .bib file without its LaTeX: M{\\"u}ller is Müller, and {DNV} is DNV.

    For DocxBuilder a formula stays as $...$, and any other dollar sign as \\$.
    """
    parts = FORMULA.split(latex)  # every second part is a formula
    text = "".join(f"\x00{i}\x00" if i % 2 else part for i, part in enumerate(parts))
    # A "%" without a backslash starts a comment in LaTeX: the decoder would leave out the rest
    text = codecs.decode(re.sub(r"(?<!\\)%", r"\\%", text), "ulatex", "ignore")
    text = _ACCENT.sub(_accented, _ACCENT.sub(_accented, text))  # a letter can have two
    text = re.sub(r"\\([A-Za-z]+) ?", lambda m: _SIGNS.get(m[1], m[0]), text)
    # Commands around a text, as in \emph{x} and {\it x}, and spaces such as "\,"
    text = re.sub(r"\\[A-Za-z]+\s*(?=\{[^}])|\\(?:it|em|bf|sc|rm|tt|sl|sf|relax)\b", "", text)
    text = re.sub(r"\\[\\,;:]", " ", text)
    text = re.sub(r"(?<!\\)[{}]|\\[/!]|\xad", "", text)
    text = re.sub(r"\\([^\w\s$])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if command := re.search(r"\\[A-Za-z]+", text):
        log.warning("a command in the .bib file is printed as typed: %s", command[0])
    return re.sub(r"\x00(\d+)\x00", lambda m: f"${parts[int(m[1])]}$", text)


def _last_name(person) -> str:
    """The family name with its particle, such as "van der Berg"."""
    return _plain(" ".join(person.prelast_names + person.last_names))


def _full_name(person) -> str:
    """The family name and all initials: "Cross, E. J."."""
    given = re.sub(r"\.(?=\w)", ". ", _plain(" ".join(person.first_names + person.middle_names)))
    # Jean-Pierre is J.-P. A particle behind the first name, as in "Berg, Jan van den", stays
    initials = re.sub(r"(?<= )[a-z]\w+|(\w)[\w'\u2019]*\.?", lambda m: f"{m[1]}." if m[1] else m[0], given)
    lineage = _plain(" ".join(person.lineage_names))
    return ", ".join(part for part in (_last_name(person), initials, lineage) if part)


def _whole(person) -> Person:
    """A name that biblatex writes in parts: "family=Vries, given=Jan, prefix=de, useprefix=true"."""
    parts = dict(re.findall(r"([\w-]+)=(.*?)(?=,? [\w-]+=|$)", str(person)))
    if "family" not in parts:
        return person
    prefix, family, given = parts.get("prefix", ""), "{" + parts["family"] + "}", parts.get("given", "")
    if parts.get("useprefix") == "true":  # the prefix belongs to the family name
        return Person(f"{prefix} {family}, {given}")
    return Person(f"{family}, {given} {prefix}")


def _authors(entry) -> list[Person]:
    """The authors of a source. If it names none: its editors, else the institution behind it."""
    for role in ("author", "editor"):
        if entry.persons.get(role):
            return [_whole(person) for person in entry.persons[role]]
    body = entry.fields.get("institution") or entry.fields.get("organization")
    return [Person("{" + body + "}")] if body else []


def _year(entry) -> str:
    """The year of a source. In a file for biblatex it stands at the beginning of the date."""
    date = re.search(r"\d{4}", entry.fields.get("date", ""))
    return _plain(entry.fields.get("year", "")) or (date[0] if date else "?")


def _join(names: list[str], most: int, sign: str) -> str:
    """Join names. More than `most`, and "and others" in the .bib file, are "et al."."""
    if len(names) > most or "others" in names[1:]:
        return f"{names[0]} et al."
    return sign.join(names)


class BibFormatter:
    def __init__(self, bib_path: Path, style: str = "authoryear"):
        """style: 'authoryear' → (Author, Year) or 'numbered' → [1]"""
        from pybtex import errors as _pybtex_errors
        _pybtex_errors.set_strict_mode(False)
        self.db = parse_bib_file(str(bib_path))
        self.style = style
        self._cited: list[str] = []
        self._cited_set: set[str] = set()

    def add_file(self, bib_path: Path) -> None:
        """Add the entries of another file. A key that is there already keeps its entry."""
        for key, entry in parse_bib_file(str(bib_path)).entries.items():
            if key not in self.db.entries:
                self.db.entries[key] = entry

    def _author_str(self, persons) -> str:
        return _join([_full_name(p) for p in persons], 3, ", ")

    def _short_author(self, persons) -> str:
        return _join([_last_name(p) for p in persons], 2, " and ") or "?"

    def format_citation(self, key: str) -> str:
        entry = self.db.entries.get(key)
        if key not in self._cited_set:
            self._cited_set.add(key)
            self._cited.append(key)
            if not entry:
                log.warning("no entry for the citation @%s", key)
        if not entry:
            return f"[{key}]"
        if self.style == "numbered":
            idx = self._cited.index(key) + 1
            return f"[{idx}]"
        return f"({self._short_author(_authors(entry))}, {_year(entry)})"

    def format_reference(self, key: str) -> str:
        entry = self.db.entries.get(key)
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
        if journal:
            journal = ", ".join(filter(None, (journal, field("volume"), field("pages"))))
        # Who published a book or a report. "DNV (2021)" does not need the name a second time
        publisher = "" if field("journal", "journaltitle") else field(
            "publisher", "institution", "school", "organization")
        if publisher == author:
            publisher = ""
        doi = entry.fields.get("doi", "").replace("\\", "")
        doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi)

        parts = [author, f"({_year(entry)})."]
        for text in (field("title"), journal, publisher):
            parts.append(text if text.endswith((".", "?", "!")) else text and f"{text}.")
        parts.append(f"https://doi.org/{doi}" if doi else field("note"))
        return " ".join(part for part in parts if part)

    def _cite_part(self, part: str) -> str:
        """Format one part of a group: "see @Doe2020, p. 3" → "(see Doe, 2020, p. 3)"."""
        match = _GROUP_PART.fullmatch(part)
        if not match:
            return part.strip()
        before, no_author, key, after = match.groups()
        cite = self.format_citation(key)
        if no_author and cite.startswith("("):
            cite = f"({cite.rsplit(', ', 1)[1]}"
        before = f"{before} " if before else ""
        return f"{cite[0]}{before}{cite[1:-1]}{after.rstrip()}{cite[-1]}"

    def resolve_citations(self, text: str) -> str:
        """Replace all citations in the order in which they stand there: that is their number."""
        def _one(m):
            text = "; ".join(self._cite_part(part) for part in m[1].split(";")) if m[1] else m[0]
            # A part may hold a second key, as in [@a, @b]
            return re.sub(_KEY, lambda k: self.format_citation(k[1]), text)

        return re.sub(f"{_GROUP.pattern}|{_KEY}", _one, text)

    def get_cited_references(self) -> list[str]:
        refs = []
        for i, key in enumerate(self._cited):
            ref_text = self.format_reference(key)
            if self.style == "numbered":
                refs.append(f"[{i+1}] {ref_text}")
            else:
                refs.append(ref_text)
        return refs

    def get_all_references(self) -> list[str]:
        refs = []
        for key in sorted(self.db.entries.keys()):
            refs.append(self.format_reference(key))
        return refs
