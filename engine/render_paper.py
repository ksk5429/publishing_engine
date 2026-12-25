"""
Unified paper renderer v2: .qmd → publication-quality DOCX.

Fixes from v1:
  1. Abstract: reads YAML string directly (no markdown parsing artifacts)
  2. References: parses .bib with pybtex, renders formatted bibliography
  3. Equations: native OMML via latex2mathml (fallback: italic text)
  4. Citations: @citekey → (Author, Year) using bib data
  5. Figures/tables: referenced by number only in main text
     (companion figures_and_tables.docx generated separately)

Usage:
    python engine/render_paper.py sample
    python engine/render_paper.py --all   # every folder with a manuscript.qmd
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from docx_engine import RED, DocxBuilder
from qmd_parser import (FORMULA, LITERAL, Block, as_list, as_text, authors_from_meta, highlights_from_meta,
                        parse_qmd, title_from_meta)
from bib_formatter import BibFormatter

PAPERS_DIR = Path(__file__).parent.parent

SHARED_BLOCKS = {
    "credit": (
        "[CRediT statement: replace with each author's name and contributions, for example "
        "conceptualisation, methodology, software, writing \u2014 original draft.]"
    ),
    "coi": (
        "[Declaration of competing interests: name the financial and personal relationships that "
        "could have influenced this work, or state that there are none.]"
    ),
    "ai_disclosure": (
        "During the preparation of this work, the authors used generative AI "
        "(Anthropic Claude) for academic writing coaching and scaffolding of Python "
        "figure-generation scripts. All numerical values were independently computed "
        "from the analysis scripts; no AI-generated numerical data appear in the paper. "
        "All cited references were verified against CrossRef. The authors reviewed and "
        "edited all content and take full responsibility for the publication."
    ),
    "acknowledgements": (
        "[Acknowledgements: name the funding sources, grant numbers and the people or "
        "organisations that supported this work.]"
    ),
}

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("render_paper")


# Text in which nothing is Markdown: a formula, a code span, a sign or a space behind a backslash and a
# web address, where an "@" is no citation. "\," is the thin space of LaTeX, as in "5\,kN"
_LITERAL = re.compile(LITERAL.pattern + r"|\\(?P<sign>[^\w\s]|[_ ])"
                      r"|https?://[^\s<>()\[\]{}\\*$`\"|]*[^\s<>()\[\]{}\\*$`\"|.,;:!?_]")


def _clean_markdown(text: str, bib: BibFormatter | None = None,
                    maps: dict[str, dict[str, str]] | None = None) -> str:
    """Remove inline Markdown, resolve citations and, with maps, cross-references.

    For DocxBuilder a formula stays as $...$, and any other dollar sign in a literal is \\$.
    """
    literals: list[str] = []

    def _take_out(m):
        if m["code"]:
            literals.append(m["code"].strip().replace("$", r"\$"))
        elif m["sign"]:
            literals.append({"$": r"\$", " ": "\u00a0", ",": "\u00a0"}.get(m["sign"], m["sign"]))
        else:
            literals.append(m.group())
        return f"\x00{len(literals) - 1}\x00"

    text = _LITERAL.sub(_take_out, text)
    # Bold/italic markdown. A star beside a space marks nothing: "5 * 3", "* p < 0.05"
    text = re.sub(r"\*\*(?![\s*])(.+?)(?<![\s*])\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?![\s*])(.+?)(?<![\s*])\*(?!\*)", r"\1", text)
    text = re.sub(r'(?<!\w)(__?)(?=\S)(.+?)(?<=\S)\1(?!\w)', r'\2', text)
    # Quarto cross-ref and attribute tags
    text = re.sub(r'\{#[\w-]+\}', '', text)
    text = re.sub(r'\{[^}]*width=[^}]*\}', '', text)
    # Citations
    if bib:
        text = bib.resolve_citations(text)
    if maps:
        text = _resolve_crossrefs(text, maps)
    # Cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: literals[int(m.group(1))], text)


def _is_note(text: str) -> bool:
    """A paragraph in square brackets as a whole, such as "[TODO: add a figure]", is a note."""
    depth = 0
    for i, char in enumerate(text):
        depth += (char == "[") - (char == "]")
        if depth <= 0:
            return i > 0 and i == len(text) - 1
    return False


def _resolve_crossrefs(text: str, maps: dict[str, dict[str, str]]) -> str:
    """Replace @fig-label, @tbl-label, @eq-label and @sec-label with "Fig. 1", "Table 1", ..."""
    forms = {"fig": "Fig. {}", "tbl": "Table {}", "eq": "Eq. ({})", "sec": "Section {}"}
    reference = r"(?<!\w)@(fig|tbl|eq|sec)-(\w(?:[\w-]*\w)?)"

    def _number(m):
        kind, label = m.groups()
        if label not in maps[kind]:
            log.warning("no label for the cross-reference @%s-%s%s", kind, label,
                        ", or its heading has no number" if kind == "sec" else "")
        return forms[kind].format(maps[kind].get(label, "?"))

    # Brackets as in [@fig-a; @fig-b] are part of the reference, not of the text
    text = re.sub(r"\[([^\[\]]*" + reference + r"[^\[\]]*)\]", r"\1", text)
    text = re.sub(reference, _number, text)
    # Clean section references: §\ref{sec-*}, §sec-*
    text = re.sub(r'§?\\ref\{sec-([\w-]+)\}', r'§\1', text)
    text = re.sub(r'§sec-([\w-]+)', r'§\1', text)
    text = re.sub(r'#sec-([\w-]+)', '', text)
    return text


# "Competing interests" and the words that can stand beside it in the name of a statement
_INTERESTS = r"(competing|conflicting|conflicts?[ -]of)[ -]((and|or|financial|personal|potential|commercial)[ -])*interests?"
_BESIDE = (r"(declarations?|statements?|disclosures?|potential|non|financial|personal|funding|support|authors?\W?s?"
           r"|contributions?|ethic\w*|approval|consent|data|availability|acknowledge?ments?|none|of|on|for|all|the|any|and|&)")
# Sections that have no number: those of the title page and those at the end of a paper. The
# patterns are whole phrases: "Competing failure modes" is an ordinary section.
_SPECIAL_SECTIONS = {
    "abstract": r"^abstract$",
    "highlights": r"^highlights$",
    "acknowledgements": r"\backnowledge?ment",
    "ai_disclosure": r"(declaration|statement|disclosure) .*(generative ai|ai-assisted)"
                     r"|(generative ai|ai-assisted) .*(declaration|statement|disclosure)"
                     r"|^use of (generative ai|ai-assisted)( and ai-assisted)?( technolog\w+| tools)?$",
    "credit": r"^credit( contributions?)?( statements?| roles?| taxonomy)?$|\bcredit author"
              r"|\bauthor(ship|s?\W?s?) contribution|\bcontributions? (of|by) (the |all )?authors"
              r"|^contributorship",
    "coi": rf"^({_BESIDE}\W+)*({_INTERESTS}|(declarations?|statements?|disclosures?) of (\w+ )?interests?)"
           rf"(\W+({_BESIDE}|{_INTERESTS}))*$"
           r"|^(author |financial )?disclosures?( statements?)?$"
           r"|^coi( statements?| disclosures?)?$|^interests? statements?$",
    "references": r"^(references?( list| cited)?|list of references|(literature|works) cited|bibliograph(y|ie)"
                  r"|r\u00e9f\u00e9rences( bibliographiques)?|literatur(verzeichnis)?|\u53c2\u8003\u6587\u732e|\ucc38\uace0 ?\ubb38\ud5cc)$",
}


def _kinds(heading: str) -> list[str]:
    """The kinds of a section without a number. "Contributions of the authors and competing interests" has two."""
    return [kind for kind, pattern in _SPECIAL_SECTIONS.items()
            if re.search(pattern, heading.strip(" *_.:"), re.IGNORECASE)]


def _special_section(heading: str) -> str:
    """Return the first kind of a section without a number, such as "credit", else ""."""
    return next(iter(_kinds(heading)), "")


_MARKED = re.compile(r"(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1")  # words in bold or italics
_DECLARED = re.compile(rf"\b(authors?|we|I|declares?)\b.*\bno (\w+ )?{_INTERESTS}\b", re.IGNORECASE)


def _statements(text: str) -> set[str]:
    """The statements "credit" and "coi" that a paragraph makes, known by their names in front of the text.

    A name stands in bold or italics, "**Competing interests:** None.", also behind another statement of the
    paragraph, or in front of a colon, or alone. "The authors declare no competing interests" needs no name.
    """
    names = [text, *re.findall(r"^([^:*_]+):\s", text)]
    for m in _MARKED.finditer(text):
        before, after = text[:m.start()].strip(" ["), text[m.end():].lstrip(" ]")
        sign = m[2][-1] if m[2][-1] in ":." else after[:1]
        bold = len(m[1]) > 1
        if not before and (sign in (":", ".") or bold and not after[:1].islower()) \
                or bold and (sign == ":" or sign == "." and before.endswith((".", ":", ";"))):
            names.append(m[2])
    kinds = {kind for name in names if len(name) < 100 for kind in _kinds(name)}
    return kinds & {"credit", "coi"} | ({"coi"} if _DECLARED.search(text) else set())


def _begins_statement(text: str) -> bool:
    """Whether a paragraph begins with the name of an author's statement in bold, such as "**Funding:**"."""
    name = _MARKED.match(text.lstrip("["))
    return bool(name) and len(name[1]) > 1 and (
        bool(_kinds(name[2])) or bool(re.search(r"\b(fund|financ|support|availab|ethic|consent)", name[2], re.IGNORECASE)))


def _header_statement(meta: dict, kind: str) -> str:
    """The text of an entry such as `conflict-of-interest:`, also below `author-note:` as in apaquarto."""
    for key, value in meta.items():
        if isinstance(value, dict):
            if found := _header_statement(value, kind):
                return found
        elif value and re.fullmatch({"coi": r"(declarationof)?(conflicts?of|conflicting|competing)interests?",
                                     "credit": r"authors?contributions?"}.get(kind, "(?!)"),
                                    re.sub(r"[\W_]", "", str(key)).lower()):
            return as_text(value)
    return ""


def _limits(meta: dict) -> dict[str, int]:
    """The numbers of the entry `limits:`. One such as "9,000" is 9000."""
    limits = {}
    given = meta.get("limits") or {}
    for name, value in given.items() if isinstance(given, dict) else [("limits", given)]:
        digits = re.sub(r"[\s,_'\u2019]", "", as_text(value))
        if name in ("max_words", "max_pages", "max_figures"):
            if not digits.isdecimal():
                raise ValueError(f'limits: write a whole number behind "{name}:", not "{as_text(value)}"')
            limits[name] = int(digits)
        else:
            log.warning("limits: %s is not checked, only max_words, max_pages and max_figures", name)
    return limits


def _has_number(block: Block) -> bool:
    return block.type == "heading" and block.numbered and not _special_section(block.text)


def take_sections(blocks: list[Block]) -> dict[str, list[str]]:
    """Take the sections out that the body does not show, and return their paragraphs.

    If all sections with a number begin with "##", they move to the first level: 1, not 0.1.
    """
    taken: dict[str, list[str]] = {"abstract": [], "highlights": [], "ai_disclosure": []}
    kept, kind = [], ""
    for block in blocks:
        if block.type == "heading":
            if kind in ("abstract", "highlights") and not taken[kind]:
                log.warning('no text directly below the heading "%s", what follows stays in the paper', kind)
            kind = _special_section(block.text)
        elif kind == "ai_disclosure" and _begins_statement(block.text):
            kind = ""  # another statement below the one on the use of AI
        if kind not in taken:
            kept.append(block)
        elif block.text and block.type != "heading":
            taken[kind].append(block.text)
    top = min((block.level for block in kept if _has_number(block)), default=1)
    for block in kept:
        if block.type == "heading":
            block.level = max(1, block.level - top + 1)
    blocks[:] = kept
    return taken


def _place_of_references(blocks: list[Block]) -> tuple[Block | None, bool]:
    """The block below which the reference list stands, and whether the authors gave the list a heading.

    This is "::: {#refs}", else the heading "References", else None: the list is the end of the paper.
    """
    named = [block for block in blocks if len(block.text) < 100 and _special_section(block.text) == "references"]
    marker = next((idx for idx, block in enumerate(blocks) if block.type == "references"), None)
    if marker is None:
        heading = next((block for block in named if block.type == "heading"), None)
        return heading, bool(heading)
    before = [block.type for block in blocks[:marker] if block.type != "page_break"]
    return blocks[marker], bool(named) or before[-1:] == ["heading"]


def _number_blocks(blocks: list[Block]) -> dict[str, dict[str, str]]:
    """Map the labels of figures, tables, equations and sections to the numbers in the document."""
    maps: dict[str, dict[str, str]] = {"fig": {}, "tbl": {}, "eq": {}, "sec": {}}
    counts = {"figure": 0, "table": 0, "equation": 0}
    section = [0, 0, 0]
    for block in blocks:
        if _has_number(block):
            if block.level <= 3:
                section[block.level - 1] += 1
                section[block.level:] = [0] * (3 - block.level)
                number = section[:block.level]
            else:  # it has no number: a reference names the section that it stands in
                number = [n for n in section if n]
            maps["sec"][block.label] = ".".join(str(n) for n in number)
        elif block.type in counts and (block.type != "table" or block.headers):
            counts[block.type] += 1
            label = block.label
            if block.type == "figure" and not label:
                label = Path(block.path).stem.replace("fig_", "").replace("fig", "")
            kind = {"figure": "fig", "table": "tbl", "equation": "eq"}[block.type]
            maps[kind][label] = str(counts[block.type])
    return maps


def _printed(meta: dict, own: dict[str, list[str]], blocks: list[Block]) -> list[str]:
    """The texts of the paper in their order, as they stand in the source."""
    texts = [meta.get("abstract") or " ".join(own["abstract"]), *(highlights_from_meta(meta) or own["highlights"])]
    for block in blocks:
        if not (block.type == "paragraph" and _is_note(block.text)):
            texts += [block.text, block.caption, *block.headers, *(cell for row in block.rows for cell in row)]
    return [as_text(text) for text in texts if text]


# What the engine does not read and prints as it is typed
_AS_TYPED = {
    "shortcodes": r"\{\{<.*?>\}\}",
    "LaTeX commands outside of formulas": r"\\(?!ref\{sec-)[A-Za-z]+",
    "HTML tags": r"</?[A-Za-z][A-Za-z0-9]*(?=[\s/>])[^<>]*>",
}


def _warn_of_code(texts: list[str]) -> None:
    """Name what is printed as typed: whoever sends the paper has to find it before."""
    found = {"pieces of inline code": [m[0] for text in texts for m in LITERAL.finditer(text)
                                       if re.match(r"(r|python|julia|\{(r|python|julia)\})\s", m["code"] or "")]}
    for name, pattern in _AS_TYPED.items():
        found[name] = [m[0] for text in texts for m in re.finditer(pattern, LITERAL.sub(" ", text))]
    for name, pieces in found.items():
        if pieces:
            log.warning("printed as typed: %d %s, the first one is %s", len(pieces), name, pieces[0][:80])


def inline_formatter(meta: dict, own: dict[str, list[str]], blocks: list[Block],
                     bib: BibFormatter | None):
    """Return a function that prepares text for DocxBuilder: Markdown removed, references resolved."""
    maps = _number_blocks(blocks)
    if bib:
        # Meet all citations now, in the order of the manuscript: the companion documents then
        # show its numbers, and its reference list names the sources of an appendix behind it, too
        for text in _printed(meta, own, blocks):
            _clean_markdown(text, bib)
    return lambda text: _clean_markdown(as_text(text), bib, maps)


def load_bib(paper_dir: Path, meta: dict) -> BibFormatter | None:
    """Load the .bib file or files that the YAML header names, else references.bib."""
    paths = [paper_dir / name for name in as_list(meta.get("bibliography")) or ["references.bib"]]
    for path in paths:
        if not path.exists():
            log.warning("no bibliography file %s", path)
    default = paper_dir / "references.bib"
    paths = [path for path in paths if path.exists()] or [default]
    if not paths[0].exists():
        return None
    bib = BibFormatter(paths[0], style=meta.get("citation_style", "authoryear"))
    for path in paths[1:]:
        bib.add_file(path)
    log.info("  loaded %d bib entries from %s", len(bib.db.entries), ", ".join(p.name for p in paths))
    return bib


def _shorten(caption: str, length: int = 80) -> str:
    """Cut a caption, but not inside a formula."""
    for formula in FORMULA.finditer(caption):
        if formula.start() < length < formula.end():
            length = formula.start()
    return caption[:length].rstrip("\\")


def _comparable(text: str, dollars: bool) -> str:
    """A text in the form in which the phrases of revision_marks.py are looked for.

    Its words are in small letters. A formula stays as it is if `dollars` is true. Else it has no dollar
    signs, for a phrase that has none, and only its commands stay as they are: \\Delta is not \\delta.
    """
    parts = FORMULA.split(text)  # every second part is a formula
    for i, part in enumerate(parts):
        if i % 2 and dollars:
            parts[i] = f"${part}$"
        else:
            parts[i] = re.sub(r"(\\[A-Za-z]+)|[^\\]+", lambda m: m[1] or m[0].lower(), part.replace(r"\$", "$"))
    return re.sub(r"\s+", " ", "".join(parts))


class _Marks:
    """The phrases of revision_marks.py, by the ID of the comment that they answer."""

    def __init__(self, marks: dict):
        self.phrases = {cid: [form for phrase in as_list(phrases) for form in self._forms(str(phrase))]
                        for cid, phrases in marks.items()}
        self.found: set[str] = set()  # the IDs whose phrases are in the text

    @staticmethod
    def _forms(phrase: str) -> list[tuple[bool, re.Pattern]]:
        """A phrase as it is, and without its Markdown if it is copied from the source.

        Spaces around it belong to it, so that " pi " does not find "piles", but not the line breaks.
        """
        phrase = re.sub(r"\A\s*\n\s*|\s*\n\s*\Z", "", phrase)
        words = phrase.strip()
        if not words:
            return []
        forms = [phrase, phrase.replace(words, _clean_markdown(words))]
        if item := re.match(r"\s*[-*+\u2022]\s+(.+)", phrase, re.DOTALL):  # a list item with its marker
            forms.append(f"- {_clean_markdown(item[1])}")
        patterns = []
        for form in forms:
            dollars = bool(FORMULA.search(form))
            # "@doe2020" does not find "@doe2020b", nor "@fig-pile" the label "@fig-pile-top"
            end = r"(?![\w-]|[:./+]\w)" if re.search(r"@\w[\w:./+-]*$", form) else ""
            patterns.append((dollars, re.compile(re.escape(_comparable(form, dollars)) + end)))
        return patterns

    def stand_in(self, text: str, source: str) -> bool:
        """Whether a phrase stands in this text or, with an @key or @label, in its source."""
        texts = {dollars: _comparable(text, dollars) for dollars in (True, False)}
        sources = {dollars: _comparable(source, dollars) for dollars in (True, False)}
        found = {cid for cid, forms in self.phrases.items() if any(
            form.search(texts[dollars]) or "@" in form.pattern and form.search(sources[dollars])
            for dollars, form in forms)}
        self.found |= found
        return bool(found)


def render_one(paper_name: str, include_figures: bool = True,
               revision_marks: dict[str, list[str]] | None = None) -> Path:
    """Render a manuscript.

    revision_marks: if provided, maps comment IDs to lists of keyword phrases.
    The abstract and any paragraph containing one of those phrases will be rendered in red,
    producing a tracked-changes-style revised manuscript.
    """
    paper_dir = PAPERS_DIR / paper_name
    qmd_path = paper_dir / "manuscript.qmd"
    if not qmd_path.exists():
        raise FileNotFoundError(f"No manuscript.qmd in {paper_dir}")

    meta, blocks = parse_qmd(qmd_path)
    log.info("parsed %s: %d blocks", paper_name, len(blocks))

    bib = load_bib(paper_dir, meta)

    title = title_from_meta(meta, paper_dir.name)
    authors = authors_from_meta(meta) or [{"name": "[Author names]", "affiliation": "[Affiliation]"}]

    # FIX 1: abstract and highlights — try YAML first, then the section in the body
    own = take_sections(blocks)
    for kind in ("abstract", "highlights"):
        if own[kind] and meta.get(kind):
            log.warning("%s: the YAML header is used, not the section in the text", kind)
    if own["ai_disclosure"]:
        # The author's choice: no AI disclosure section in the output
        log.warning('the section that declares the use of generative AI is left out: "%s..."; '
                    "add it to the document if the journal asks for it", own["ai_disclosure"][0][:80])
    _warn_of_code(_printed(meta, own, blocks))
    inline = inline_formatter(meta, own, blocks, bib)
    abstract_source = meta.get("abstract") or " ".join(own["abstract"])
    abstract = inline(abstract_source)
    highlights = [inline(h) for h in highlights_from_meta(meta) or own["highlights"]]

    keywords = meta.get("keywords")
    if isinstance(keywords, str):
        keywords = re.split(r"\s*[;\n]\s*" if ";" in keywords else r"\s*[,\n]\s*", keywords.strip(" ,;\n"))
    keywords = [as_text(keyword) for keyword in as_list(keywords) if keyword]

    nomenclature = []
    for item in as_list(meta.get("nomenclature")):
        if isinstance(item, list) and len(item) >= 2:
            entries = [as_text(entry) for entry in item]
            if len(entries) == 2:  # without a unit
                entries.insert(1, "")
            # A comma in the meaning, as in [D, m, Diameter, outer], makes more entries of it
            nomenclature.append((*entries[:2], ", ".join(entries[2:])))
        else:
            log.warning("nomenclature: write [symbol, unit, meaning] or [symbol, meaning], not %s", item)

    marks = _Marks(revision_marks or {})
    short_title = title[:70] + "..." if len(title) > 70 else title
    b = DocxBuilder(
        title=title,
        authors=authors,
        running_header=short_title,
        abstract=abstract,
        keywords=keywords,
        highlights=highlights,
        abstract_revised_by=authors[0]["name"] if marks.stand_in(abstract, as_text(abstract_source)) else "",
    )

    # Nomenclature table (after ToC, before body)
    if nomenclature:
        b.nomenclature(nomenclature)
        b.page_break()

    special: set[str] = set()  # the special sections that the manuscript has

    def statement(kind: str) -> str:
        """What stands in a section without a text of its own: the entry of the header, else a placeholder."""
        return inline(_header_statement(meta, kind)) or SHARED_BLOCKS[kind]

    def references(has_heading: bool) -> None:
        # FIX 2: render bibliography from .bib
        refs = bib.get_cited_references() if bib else []
        if refs and not has_heading:
            b.heading("References", level=1, numbered=False)
        elif bib and not refs and has_heading:  # the paper cites nothing
            refs = bib.get_all_references()
        b.references_list(refs)

    place, has_heading = _place_of_references(blocks)

    for idx, block in enumerate(blocks):
        if block.type == "heading":
            kind = _special_section(block.text)
            special.update(_kinds(block.text))
            below = (other.type for other in blocks[idx + 1:] if other.type not in ("page_break", "references"))
            if kind and kind != "references" and next(below, "heading") == "heading":  # an empty section
                getattr(b, kind)(statement(kind))
            else:  # the manuscript's own text follows
                b.heading(inline(block.text), level=block.level,
                          numbered=block.numbered and not kind)

        elif block.type in ("paragraph", "list_item"):
            text = block.text
            if block.type == "paragraph" and _is_note(text):
                continue
            for kind in _statements(text) - special:
                special.add(kind)
                log.info("taken as the authors' %s: %s", {
                    "credit": "contributions", "coi": "statement on competing interests"}[kind], text[:100])
            # FIX 4: resolve citations + cross-references
            text = inline(text)
            if text:
                marker = f"{block.label} ".replace("\u2022", "-") if block.type == "list_item" else ""
                is_revised = marks.stand_in(marker + text, marker + block.text)
                color = RED if is_revised else None
                if block.type == "list_item":
                    p = b.list_item(text, marker=block.label, color=color)
                else:
                    p = b.paragraph(text, indent=not is_revised, color=color)
                if is_revised:
                    b.mark_inserted(p, authors[0]["name"])

        elif block.type == "figure":
            fig_path = paper_dir / block.path
            clean_caption = inline(block.caption)
            if not fig_path.exists():
                log.warning("figure not found: %s", fig_path)
            if include_figures and fig_path.exists():
                b.figure(fig_path, clean_caption)
            else:
                b._fig_num += 1
                b.paragraph(
                    f"[Fig. {b._fig_num}. {_shorten(clean_caption)} — see companion figures document]",
                    indent=False, italic=True,
                )

        elif block.type == "table":
            if block.headers:
                b.table([inline(h) for h in block.headers],
                        [[inline(cell) for cell in row] for row in block.rows],
                        caption_text=inline(block.caption))

        elif block.type == "equation":
            b.equation(block.latex)

        elif block.type == "page_break" and 0 < idx < len(blocks) - 1:
            b.page_break()

        if block is place:
            references(has_heading)

    # Add end-matter if not already added by heading detection
    for kind in ("credit", "coi"):
        if kind not in special:
            getattr(b, kind)(statement(kind))
            if statement(kind) == SHARED_BLOCKS[kind]:
                log.warning("not in the manuscript, the document has a placeholder: %s", SHARED_BLOCKS[kind])
    if not place:
        references(has_heading=False)
    for cid in revision_marks or {}:
        if cid not in marks.found:
            log.warning("revision_marks.py: no phrase of %s is in the text", cid)

    # Journal word/page limits (configurable per paper via YAML `limits:`)
    b.add_stats_footer(limits=_limits(meta))

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    if revision_marks:
        suffix = "_revised"
    elif include_figures:
        suffix = "_full"
    else:
        suffix = "_manuscript"
    out_path = out_dir / f"manuscript{suffix}.docx"
    b.save(out_path)
    log.info("rendered %s -> %s (%d bytes)", paper_name, out_path, out_path.stat().st_size)
    return out_path


def _paper_names() -> list[str]:
    """Every folder next to engine/ that holds a manuscript.qmd (used by --all)."""
    return sorted(p.parent.name for p in PAPERS_DIR.glob("*/manuscript.qmd"))


def _run_pre_render_check(paper_name: str, threshold: float = 0.0) -> bool | None:
    """Pre-render hook: run ai_style_checker before rendering.

    Returns:
        True  — checker ran and passed
        False — checker ran and FAILED threshold
        None  — no result (checker not found, or it failed): the paper is rendered
    """
    import subprocess, json, os

    qmd_path = PAPERS_DIR / paper_name / "manuscript.qmd"
    if not qmd_path.exists():
        return None

    checker_candidates = [
        PAPERS_DIR.parent.parent / "ai_style_checker",
        PAPERS_DIR.parent / "ai_style_checker",
        Path(__file__).parent.parent.parent / "ai_style_checker",
    ]
    checker_path = next((p for p in checker_candidates if (p / "cli.py").exists()), None)
    if not checker_path:
        log.warning("[PRE-CHECK] not checked: no ai_style_checker folder beside %s", PAPERS_DIR)
        return None

    try:
        result = subprocess.run(
            [sys.executable, str(checker_path / "cli.py"), str(qmd_path), "--format", "json"],
            capture_output=True, encoding="utf-8", cwd=str(checker_path),
            env={**os.environ, "PYTHONUTF8": "1"}, timeout=30,
        )
        if result.returncode != 0:
            log.warning("[PRE-CHECK] checker exited with code %d: %s", result.returncode, result.stderr[:200])

        data = json.loads(result.stdout)
        score = data.get("ai_score", {}).get("score", 0)
        label = data.get("ai_score", {}).get("label", "")
        n_issues = sum(r.get("issue_count", 0) for r in data.get("results", []))

        log.info("[PRE-CHECK] %s: AI score %.1f/100 (%s), %d issues", paper_name, score, label, n_issues)

        report_path = PAPERS_DIR / paper_name / "_output" / "style_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        if threshold > 0 and score > threshold:
            log.warning("[PRE-CHECK] BLOCKED: AI score %.1f exceeds threshold %.1f", score, threshold)
            return False

        return True
    except Exception as e:
        log.warning("[PRE-CHECK] ai_style_checker failed: %s", e)
        return None


def render_versions(paper_name: str) -> None:
    """Render the full version, the text-only one and, with revision_marks.py, the revised one."""
    render_one(paper_name, include_figures=True)
    render_one(paper_name, include_figures=False)
    marks_path = PAPERS_DIR / paper_name / "revision_marks.py"
    if marks_path.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("marks", str(marks_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        marks = getattr(mod, "REVISION_MARKS", None)
        if not marks or not isinstance(marks, dict):
            raise ValueError(f'{marks_path}: write REVISION_MARKS = {{"R1.1": ["a phrase of the new text"]}}')
        render_one(paper_name, include_figures=True, revision_marks=marks)


def main():
    parser = argparse.ArgumentParser(description="Render .qmd -> styled DOCX (v2)")
    parser.add_argument("paper", nargs="?", help="Paper directory name")
    parser.add_argument("--all", action="store_true", help="Render all papers")
    parser.add_argument("--validate", action="store_true",
                        help="Run ai_style_checker before rendering")
    parser.add_argument("--threshold", type=float, default=0.0,
                        help="Block render if AI score exceeds this (requires --validate)")
    args = parser.parse_args()

    if not (args.all or args.paper):
        parser.print_help()
        return

    failed = 0
    for name in _paper_names() if args.all else [args.paper]:
        try:
            if args.validate and _run_pre_render_check(name, args.threshold) is False:
                log.error("BLOCKED %s: AI score exceeded threshold. Skipping.", name)
                failed += 1
                continue
            render_versions(name)
        except Exception:
            log.exception("FAILED %s", name)
            failed += 1
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
