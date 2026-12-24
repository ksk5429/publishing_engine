"""
BibTeX parser + citation resolver for the DOCX engine.

Reads a .bib file, provides:
  - format_citation(key) → "[Author, Year]" for inline text
  - format_reference(key) → full hanging-indent reference string
  - resolve_citations(text) → text with @citekey replaced by (Author, Year)
"""
from __future__ import annotations

import codecs
import logging
import re
from pathlib import Path

import latexcodec  # noqa: F401  (comes with pybtex and brings the decoder "ulatex")
from pybtex.database import parse_file as parse_bib_file

from qmd_parser import FORMULA

log = logging.getLogger("bib_formatter")

# Quotation marks that the decoder does not know. Zotero writes them this way
_QUOTES = {"textquoteright": "\u2019", "textquoteleft": "\u2018",
           "textquotedblright": "\u201d", "textquotedblleft": "\u201c"}

# A citation key as in Pandoc: "Doe2020", "doe-2020", "DBLP:conf/x". Not a key: the
# cross-references of Quarto (@fig-x), and an "@" inside a word, as in an e-mail address.
_KEY = r"(?<!\w)@(?!(?:fig|tbl|eq|sec)-)(\w(?:[\w:./+-]*\w)?)"
_GROUP = re.compile(r"\[([^\[\]]*" + _KEY + r"[^\[\]]*)\]")
_GROUP_PART = re.compile(r"\s*(.*?)\s*(-?)" + _KEY + r"(.*)")


def _plain(latex: str) -> str:
    """Return a text of a .bib file without its LaTeX: M{\\"u}ller is Müller, and {DNV} is DNV.

    For DocxBuilder a formula stays as $...$, and any other dollar sign as \\$.
    """
    parts = FORMULA.split(latex)  # every second part is a formula
    text = "".join(f"\x00{i}\x00" if i % 2 else part for i, part in enumerate(parts))
    # A "%" without a backslash starts a comment in LaTeX: the decoder would leave out the rest
    text = codecs.decode(re.sub(r"(?<!\\)%", r"\\%", text), "ulatex", "ignore")
    text = re.sub(r"\\(textquote\w+) ?", lambda m: _QUOTES.get(m[1], m[0]), text)
    # Commands around a text, as in \emph{x} and {\it x}, and spaces such as "\,"
    text = re.sub(r"\\[A-Za-z]+\s*(?=\{[^}])|\\(?:it|em|bf|sc|rm|tt|sl|sf|relax)\b", "", text)
    text = re.sub(r"\\[\\,;:]", " ", text)
    text = re.sub(r"(?<!\\)[{}]|\\[/!]|\xad", "", text)
    text = re.sub(r"\\([{}@])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: f"${parts[int(m[1])]}$", text)


class BibFormatter:
    def __init__(self, bib_path: Path, style: str = "authoryear"):
        """style: 'authoryear' → (Author, Year) or 'numbered' → [1]"""
        from pybtex import errors as _pybtex_errors
        _pybtex_errors.set_strict_mode(False)
        self.db = parse_bib_file(str(bib_path))
        self.style = style
        self._cited: list[str] = []
        self._cited_set: set[str] = set()

    def _author_str(self, persons) -> str:
        if not persons:
            return ""
        names = []
        for p in persons:
            last = _plain(" ".join(p.last_names))
            firsts = " ".join(n[0] + "." for n in _plain(" ".join(p.first_names)).split())
            names.append(f"{last}, {firsts}".strip(", "))
        if len(names) <= 3:
            return ", ".join(names)
        return f"{names[0]} et al."

    def _short_author(self, persons) -> str:
        if not persons:
            return "?"
        last = _plain(" ".join(persons[0].last_names))
        if len(persons) > 2:
            return f"{last} et al."
        elif len(persons) == 2:
            second = _plain(" ".join(persons[1].last_names))
            return f"{last} and {second}"
        return last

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
        persons = entry.persons.get("author", [])
        year = entry.fields.get("year", "?")
        return f"({self._short_author(persons)}, {year})"

    def format_reference(self, key: str) -> str:
        entry = self.db.entries.get(key)
        if not entry:
            return f"[{key}] — entry not found in .bib"
        persons = entry.persons.get("author", [])
        fields = entry.fields
        year = fields.get("year", "?")
        title = _plain(fields.get("title", ""))
        journal = _plain(fields.get("journal", fields.get("booktitle", "")))
        volume = _plain(fields.get("volume", ""))
        pages = _plain(fields.get("pages", ""))
        doi = fields.get("doi", "").replace("\\", "")
        note = _plain(fields.get("note", ""))

        parts = [self._author_str(persons)]
        parts.append(f"({year}).")
        parts.append(f"{title}.")
        if journal:
            j_str = journal
            if volume:
                j_str += f", {volume}"
            if pages:
                j_str += f", {pages}"
            parts.append(f"{j_str}.")
        if doi:
            parts.append(f"https://doi.org/{doi}")
        elif note:
            parts.append(note)
        return " ".join(parts)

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
        text = _GROUP.sub(
            lambda m: "; ".join(self._cite_part(p) for p in m.group(1).split(";")), text)
        return re.sub(_KEY, lambda m: self.format_citation(m.group(1)), text)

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
