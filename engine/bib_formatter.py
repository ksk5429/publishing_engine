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
from pybtex.database import Person
from pybtex.database.input.bibtex import Parser

from qmd_parser import FORMULA, read_text

log = logging.getLogger("bib_formatter")

# Signs that the decoder does not know. Zotero writes the quotation marks this way
_SIGNS = {"textquoteright": "\u2019", "textquoteleft": "\u2018",
          "textquotedblright": "\u201d", "textquotedblleft": "\u201c", "textquotesingle": "'",
          "textbar": "|", "textless": "<", "textgreater": ">", "dots": "\u2026", "textmu": "\u00b5",
          "texttimes": "\u00d7", "textminus": "\u2212", "texteuro": "\u20ac", "euro": "\u20ac",
          "textbraceleft": r"\{", "textbraceright": r"\}", "textasciicircum": "^", "uu": "\u016f",
          "textasciitilde": "~", "textunderscore": "_", "textsection": "\u00a7", "ast": "*", "newline": " ",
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
                      r"|https?://(?:\\textasciitilde ?|\$\\sim\$|\\[^\w\s]|\{[^{}\s$]*\}|[^\s{}\\$])+")
# Commands around a text that is printed without them, as in \emph{x} and {\it x}
_AROUND = re.compile(r"\\(?:emph|text(?:it|bf|rm|sf|tt|sc|sl|up|md|normal|subscript|superscript)|mkbib\w+|pkg|CRANpkg"
                     r"|proglang|code|[mhf]box|(?:Make|text)?(?:upper|lower)case|NoCaseChange)\s*(?=\{)"
                     r"|\\(?:it|em|bf|sc|rm|tt|sl|sf|(?:it|sl|sc|up)shape|bfseries|normalfont|relax|protect)\b")

# A citation key as in Pandoc: "Doe2020", "doe-2020", "DBLP:conf/x". A sign in it stands alone: the "--"
# in "@Doe2020--and" is a dash. Not a key: the cross-references of Quarto (@fig-x), and an "@" inside a
# word, as in an e-mail address.
_KEY = r"(?<!\w)@(?!(?:fig|tbl|eq|sec)-)(\w(?:[:./+-]?\w)*)"
_GROUP = re.compile(r"\[([^\[\]]*" + _KEY + r"[^\[\]]*)\]")
_GROUP_PART = re.compile(r"\s*(.*?)\s*(-?)" + _KEY + r"(.*)")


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
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], text)


def _last_name(person) -> str:
    """The family name with its particle, such as "van der Berg" or "d'Errico"."""
    particle, family = _plain(" ".join(person.prelast_names)), _plain(" ".join(person.last_names))
    return particle + ("" if not particle or particle.endswith(("'", "\u2019", "-")) else " ") + family


def _full_name(person) -> str:
    """The family name and all initials: "Cross, E. J."."""
    given = re.sub(r"\.(?=\w)", ". ", _plain(" ".join(person.first_names + person.middle_names)))
    # Jean-Pierre is J.-P. A particle behind the first name, as in "Berg, Jan van den", stays
    initials = re.sub(r"(?<= )[a-z](?:\w+-?|['\u2019])(?!\w)|(\w)[\w'\u2019]*\.?",
                      lambda m: f"{m[1]}." if m[1] else m[0], given)
    lineage = _plain(" ".join(person.lineage_names))
    return ", ".join(part for part in (_last_name(person), initials, lineage) if part)


def _whole(person) -> Person:
    """A name that biblatex writes in parts: "family=Vries, given=Jan, prefix=de, useprefix=true"."""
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
        if entry.persons.get(role):
            return [_whole(person) for person in entry.persons[role]]
    body = entry.fields.get("institution") or entry.fields.get("organization")
    return [Person("{" + body + "}")] if body else []


def _year(entry) -> str:
    """The year of a source. In a file for biblatex it stands at the beginning of the date."""
    date = re.search(r"\d{4}", entry.fields.get("date", ""))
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


def _load(path: Path):
    """Read a .bib file."""
    read_text(path)  # the message of pybtex on a file that is not UTF-8 does not name it
    parser = Parser()
    parser.data.entries = {}  # as in Quarto, "doe" and "Doe" are two sources. The dictionary of pybtex takes one
    return parser.parse_file(str(path))


# The fields that a paper has from the proceedings or the book that its `crossref` names
_INHERITED = ("year", "date", "volume", "publisher", "institution", "school", "organization", "journal", "journaltitle")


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
        self.db = _load(bib_path)
        self.style = style
        self._cited: list[str] = []
        self._cited_set: set[str] = set()
        self._shown: dict[str, str] = {}  # the source behind each "(Author, Year)"

    def add_file(self, bib_path: Path) -> None:
        """Add the entries of another file. A key that is there already keeps its entry."""
        for key, entry in _load(bib_path).entries.items():
            if key not in self.db.entries:
                self.db.entries[key] = entry

    def _find(self, key: str):
        """The entry with this key, else one whose key differs only in capital letters, else None."""
        entries = self.db.entries
        return entries.get(key) or next((entries[k] for k in entries if k.lower() == key.lower()), None)

    def _entry(self, key: str):
        """The entry with this key, else None. What it does not say itself comes from the entry in its `crossref`."""
        entry = self._find(key)
        if entry and (parent := self._find(entry.fields.get("crossref", ""))):
            for name in _INHERITED:
                if name in parent.fields and name not in entry.fields:
                    entry.fields[name] = parent.fields[name]
            if "booktitle" not in entry.fields:
                entry.fields["booktitle"] = parent.fields.get("booktitle") or parent.fields.get("title", "")
        return entry

    def _author_str(self, persons) -> str:
        return _join([_full_name(p) for p in persons], 3, ", ")

    def _short_author(self, persons) -> str:
        return _join([_last_name(p) for p in persons], 2, " and ") or "?"

    def format_citation(self, key: str) -> str:
        entry = self._entry(key)
        if entry:
            key = entry.key  # as in the .bib file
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
        cite = f"({self._short_author(_authors(entry))}, {_year(entry)})"
        if self._shown.setdefault(cite, key) != key and (cite, key) not in self._shown:
            self._shown[cite, key] = key
            log.warning('%s stands for two sources, @%s and @%s: write the years as "2020a" and "2020b" in the '
                        ".bib file", cite, self._shown[cite], key)
        return cite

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
        if journal:
            journal = ", ".join(filter(None, (journal, field("volume"), field("pages"))))
        # Who published a book or a report. "DNV (2021)" does not need the name a second time
        publisher = "" if field("journal", "journaltitle") else field(
            "publisher", "institution", "school", "organization")
        if publisher == author:
            publisher = ""
        parts = [author, f"({_year(entry)})."]
        for text in (field("title"), journal, publisher):
            parts.append(text if text.endswith((".", "?", "!")) else text and f"{text}.")
        parts.append(_link(entry.fields.get("doi", "")) or field("note"))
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
