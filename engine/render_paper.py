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
import html
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from docx_engine import RED, DocxBuilder, find_picture
from qmd_parser import (ATTRIBUTES, CODE, CORRESPONDING, FORMULA, KEY, LINE_BREAK, LITERAL, Block, as_cell, as_list, as_text,
                        authors_from_meta, formulas_in_line, highlights_from_meta, is_hidden, parse_qmd, title_from_meta)
from bib_formatter import CLOSING, IS_KEY, OTHER_KIND, BibFormatter, close_raised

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


# Text in which nothing is Markdown: a formula, a code span, an environment of LaTeX, a table in HTML, a sign such
# as "&mu;", a sign or a space behind a backslash, the stars of "0.45^***^", and a web address, where an "@" is no
# citation. "\," is the thin space of LaTeX, as in "5\,kN". An address may have brackets in it, as in ".../Spin_(physics)"
_NOT_IN_ADDRESS = r"\s<>()\[\]{}\\*$`\"|\u2014\u3000-\u303f\uff00-\uffef"
_LITERAL = re.compile(LITERAL.pattern + r"|\\begin\{(?P<env>\w+\*?)\}.*?\\end\{(?P=env)\}|<table\b.*?</table>"
                      r"|(?P<entity>&(?:#\d+|#[xX][\da-fA-F]+|[A-Za-z][A-Za-z\d]*);)|\\(?P<sign>[^\w\s]|[_ ])|\^[\w,]*\*+[\w,]*\^"
                      rf"|https?://(?:(?![;,]@)[^{_NOT_IN_ADDRESS}]|\([^\s()]*\))*"
                      rf"(?:[^{_NOT_IN_ADDRESS}.,;:!?_]|\([^\s()]*\))")
_SPAN = re.compile(rf"(?<!!)\[([^\[\]]*)\]({ATTRIBUTES})")  # words with attributes, such as [mice]{.pkg}
# Code for another kind of document, such as `\newline`{=latex}, and what is read of it: `Table~\ref{tbl-a}`{=latex}
_RAW = re.compile(r"(?<!`)(?P<ticks>`+)(?!`)(?P<raw>(?:(?!`).)+)(?P=ticks)(?!`)\{=\w+\}")
_ONLY_REFERS = re.compile(r"[\w\s.~(]*\\(?:eq)?ref\{((?:fig|tbl|eq|sec)-[^{}]+)\}\)?")


def _from_raw(m: re.Match) -> str:
    """The reference in a piece of code for LaTeX, if the authors have not typed it for Word as well, directly beside it."""
    refers = _ONLY_REFERS.fullmatch(m["raw"])
    if not refers:
        return ""
    twin = rf"@{re.escape(refers[1])}(?![\w-])\]?(\{{[^{{}}]*\}})?"
    twins = (re.search(twin + r"\s*$", m.string[:m.start()]), re.match(r"\s*\[?-?" + twin, m.string[m.end():]))
    return "" if any(found and not is_hidden(found[1] or "") for found in twins) else m["raw"].replace("~", " ")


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
        elif m[0].startswith("$") and re.search(CODE, m[0]):  # no formula as long as nobody has run the code
            literals.append(re.sub(f"({CODE})|.", lambda c: c[1][1:-1] if c[1] else c[0], m[0][1:-1]).replace("$", r"\$"))
        elif m["entity"] or m["env"] or m[0].startswith("<"):
            literals.append((html.unescape(m[0]) if m["entity"] else m[0]).replace("$", r"\$"))
        else:
            literals.append(m.group())
        return f"\x00{len(literals) - 1}\x00"

    text = _LITERAL.sub(_take_out, formulas_in_line(LINE_BREAK.sub(r"\1", _RAW.sub(_from_raw, text))))
    # Bold/italic markdown. A star beside a space marks nothing: "5 * 3", "* p < 0.05"
    text = re.sub(r"(?<!\S)\*\*(?![\s*])((?:(?!\*\*).)+)\*\*(?!\S)", r"\1", text)  # also "**Limits: ** We"
    text = re.sub(r"\*\*(?![\s*])(.+?)(?<![\s*])\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?![\s*])(.+?)(?<![\s*])\*(?!\*)", r"\1", text)
    # "Other: ____" is a blank to fill in
    text = re.sub(r"(?<![\w@])(_{1,3})(?![\s_])((?:(?!___).)+?)(?<![\s_])\1(?!\w)", r"\2", text)
    # Quarto cross-ref and attribute tags
    text = re.sub(r"\[([^\[\]]+)\]\((?:#[^()\s]+)?\)", r"\1", text)  # a link to a place in the paper, or to none
    for _ in range(3):  # a span may stand inside another one
        text = _SPAN.sub(_span, text)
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


def _span(m: re.Match) -> str:
    """The words of a span. What Quarto prints in the margin stands in brackets."""
    if is_hidden(m[2]):
        return ""
    return f" ({m[1].strip()})" if re.search(r"\.(aside|sidenote|marginnote|note)\b", m[2]) else m[1]


def _is_note(text: str) -> bool:
    """A paragraph in square brackets as a whole, such as "[TODO: add a figure]", is a note. "[@doe2020]" is a source."""
    if re.match(r"\[-?@", text):
        return False
    depth = 0
    for i, char in enumerate(text):
        depth += (char == "[") - (char == "]")
        if depth <= 0:
            return i > 0 and i == len(text) - 1
    return False


_KIND = r"(?P<kind>[Ff]ig|[Tt]bl|[Ee]q|[Ss]ec)"
_REFERENCE = re.compile(r"(?P<alone>(?<![\w-])-)?(?<![\w@])@+" + _KIND + f"-(?P<label>{KEY})")
_IN_BRACKETS = re.compile(r"(\^?)\[([^\[\]]*@" + _KIND + r"-[^\[\]]*)\]")
_ADDRESS = re.compile(r"\([^()\s]*[./#\x00]|\{")  # behind the words of a link or of a span. "[@fig-a](b)" is Fig. 1(b)
# What stands in front of the number of a reference, and other words for it that the authors may have typed there
_FORMS = {"fig": "Fig. {}", "tbl": "Table {}", "eq": "Eq. ({})", "sec": "Section {}"}
_OWN_WORDS = {"fig": r"fig(ure)?s?|\uadf8\ub9bc|\u56fe|\u5716", "tbl": r"tab(le)?s?|\ud45c|\u8868",
              "eq": r"eqn?s?|equations?|\uc2dd|\u5f0f",
              "sec": r"sec(tion)?s?|appendi(x|ces)|chapters?|\u00a7+|\uc808|\u8282|\u7bc0"}


def _resolve_crossrefs(text: str, maps: dict[str, dict[str, str]]) -> str:
    """Replace @fig-label, @tbl-label, @eq-label and @sec-label with "Fig. 1", "Table 1", ...

    As in Quarto [-@fig-a] is the number alone. So is a reference behind a word of its own: "[Figure @fig-a]".
    """
    def number(kind: str, label: str) -> str:
        if label in maps[kind]:
            return maps[kind][label]
        # Letters without a space behind a label, as in Korean, are no part of it
        if (known := re.match(r"[\x21-\x7e]+", label)) and known[0] in maps[kind]:
            return maps[kind][known[0]] + label[known.end():]
        if (name := f"{kind}-{label}") not in maps["missing"]:
            maps["missing"][name] = "?"
            log.warning("no label for the cross-reference @%s%s", name, ", or its heading has no number" if kind == "sec" else "")
        return "?"

    def one(m, before: str = "") -> str:
        kind = m["kind"].lower()
        before = (before + m.string[:m.start()])[-20:]
        form = _FORMS[kind]
        behind = r"\(?$" if kind == "eq" else "$"  # Eq. (@eq-a)
        if m["alone"] or re.search(rf"(?<![^\W\d_])({_OWN_WORDS[kind]})\.?\s*{behind}", before, re.IGNORECASE):
            form = "({})" if kind == "eq" and not before.endswith("(") else "{}"
        return form.format(number(kind, m["label"]))

    def in_brackets(m) -> str:
        inside = _REFERENCE.sub(lambda reference: one(reference, m.string[:m.start()]), m[2])
        # Those of [@fig-a; @fig-b] are part of the reference, those of a footnote, a link or a span are not
        return f"{m[1]}[{inside}]" if m[1] or _ADDRESS.match(m.string, m.end()) else inside

    text = _REFERENCE.sub(one, _IN_BRACKETS.sub(in_brackets, text))
    text = re.sub(r"\\(eq)?ref\{(fig|tbl|eq|sec)-([^{}]+)\}",
                  lambda m: (f"({number(m[2], m[3])})" if m[1] else number(m[2], m[3])), text)
    return re.sub(rf"\u00a7\s*sec-({KEY})", lambda m: f"\u00a7{number('sec', m[1])}", text)


_INTERESTS = r"(competing|conflicting|conflicts?[ -]of)[ -]((and|or|non|financial|personal|potential|commercial)[ -]+)*interests?"
# The words that can stand beside the names of a statement: "Funding and conflicts of interest"
_BESIDE = re.compile(
    r"(declarations?|statements?|disclosures?|potential|no|non|none|financial|personal|funding|support|sources?|role"
    r"|authors?|s|authorship|contributorship|contributions?|credit|taxonomy|roles?|ethic\w*|approval|consent|data|code"
    r"|materials?|availability|acknowledge?ments?|interests?|icmje|coi|of|on|by|for|from|among|regarding|about"
    r"|concerning|all|the|any|and|or|use|usage|generative|ai|assisted|assistance|technolog\w+|tools?)", re.IGNORECASE)
_AI = r"(generative ai|ai-assisted)( writing)?( technolog\w+| tools?)?"
# Sections that have no number: those of the title page and those at the end of a paper
_SPECIAL_SECTIONS = {
    "abstract": r"^abstract$",
    "highlights": r"^highlights$",
    "acknowledgements": r"\backnowledge?ments?\b",
    "ai_disclosure": rf"^(?=.*\b(declaration|statement|disclosure|use)\b)((declaration|statement|disclosure|use) (of|on|about) (the )?"
                     rf"(use of )?)?{_AI}( and {_AI})*( use)?( (in|for|during) .*\b(writing|manuscript)\b.*)?"
                     r"( (declaration|statement|disclosure))?$",
    "credit": r"\bcredit\b.*\b(contributions?|statement|roles?|taxonomy|author)\b|\bauthor(ship|s?\W?s?) (contributions?|credit)\b"
              r"|\bcontributions? (of|by) (the |all )?authors|\bcontributorship\b",
    "coi": rf"\b({_INTERESTS}|(declarations?|statements?|disclosures?) of (\w+ )?interests?|interests? statements?)\b"
           r"|^(author |financial )?disclosures? statements?$|^author disclosures?$|^coi( statements?| disclosures?)?$",
    "references": r"^(references( list| cited| and notes)?|reference list|list of references|(literature|works|sources?|references?) cited"
                  r"|cited (literature|references|works)|bibliograph(y|ie)|bibliograf[i\u00ed]a|r\u00e9f\u00e9rences( bibliographiques)?"
                  r"|refer[e\u00ea]nci[ae]s( bibliogr[a\u00e1]ficas)?|riferimenti( bibliografici)?|literaturverzeichnis|quellenverzeichnis"
                  r"|referenties|referenser|\u0441\u043f\u0438\u0441\u043e\u043a (\u0438\u0441\u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u043d\u043d\u043e\u0439 )?\u043b\u0438\u0442\u0435\u0440\u0430\u0442\u0443\u0440\u044b"
                  r"|[\u53c2\u53c3]\u8003\u6587[\u732e\u737b]|\u5f15\u7528\u6587[\u732e\u737b]|(\ucc38\uace0|\uc778\uc6a9) ?\ubb38\ud5cc)$",
}
_STATEMENTS = ("acknowledgements", "credit", "coi")
# Names that can also be an ordinary section, such as "Credit" in economics. They count behind the ordinary
# sections, and so does each heading there that holds the words of a statement
_AT_THE_END = {"credit": r"^(credit|contributions?|contributors)$", "coi": r"^(financial )?disclosures?$",
               "references": r"^(reference|literature?|citations?|sources?|quellen)$"}
_HOLDS_THE_WORDS = {"acknowledgements": r"\backnowledge?ment", "credit": r"\bauthor(ship|s?\W?s?) contribution",
                    "coi": rf"\b{_INTERESTS}\b"}
# Other sections behind the ordinary ones
_BACK_MATTER = re.compile(
    r"\b(appendi\w+|annex\w*|supplement\w*|supporting|fund\w*|financial support|grants?|availability|accessibility|ethic\w*"
    r"|consent|approval|declarations?|statements?|disclosures?|notes?|abbreviations|nomenclature|glossary|orcids?|session"
    r"|licen[cs]e|copyright|about the authors?|correspond\w+|lead contact|tables?|figures?|software|registration"
    r"|colophon|word count|open practices?|generative ai|ai use|use of ai)\b", re.IGNORECASE)


def _name(heading: str) -> str:
    """The words of a heading without a number that is typed in front, brackets, notes and signs."""
    name = re.sub(r"<[^<>]*>|\[\^[^\]]*\]|\([^()]*\)|\s#+\s*$", " ", heading)
    name = re.sub(r"^[\s*_]*(\d+(\.\d+)*[.):]?|[IVX]+[.):]|[A-Z][.):])\s+", "", name)
    return re.sub(r"\s+", " ", name).strip(" *_.:")


def _kinds(heading: str, names: dict[str, str] | None = None) -> list[str]:
    """The kinds of a section without a number. "Contributions of the authors and competing interests" has two.

    A statement is known by its whole name: "Competing failure modes" and "Selective acknowledgements" are
    ordinary sections. With `names`, only these patterns are looked for.
    """
    name = _name(heading)
    kinds = [kind for kind, pattern in (names or _SPECIAL_SECTIONS).items() if re.search(pattern, name, re.IGNORECASE)]
    if names is None and {*kinds} & {*_STATEMENTS}:
        words = re.findall(r"[^\W_]+", re.sub(_INTERESTS, " ", name, flags=re.IGNORECASE))
        if not all(map(_BESIDE.fullmatch, words)):
            kinds = [kind for kind in kinds if kind not in _STATEMENTS]
    return kinds


def _main_part(blocks: list[Block]) -> range:
    """The place of the ordinary sections, from the first heading to the last one.

    What stands behind the references is an appendix, and a heading belongs to the higher one above it.
    """
    found, back = [], 9  # `back` is the level of the section at the end that the next headings can belong to
    for i, block in enumerate(blocks):
        if block.type != "heading" or block.in_box or block.level > back:
            continue
        kinds = _kinds(block.text)
        if kinds == ["references"] and found:
            break
        back = 9
        if {*kinds, *_kinds(block.text, _AT_THE_END), *_kinds(block.text, _HOLDS_THE_WORDS)} & {*_STATEMENTS, "references"} \
                or _BACK_MATTER.search(block.text):
            back = block.level
        elif not kinds:
            found.append(i)
    return range(found[0], found[-1] + 1) if found else range(0)


def _name_sections(blocks: list[Block]) -> None:
    """Write to each heading which special sections it names, in view of its place in the paper."""
    main, above = _main_part(blocks), 9
    top = min((block.level for block in blocks[main.start:main.stop] if block.type == "heading" and not block.in_box), default=1)
    for i, block in enumerate(blocks):
        if block.type != "heading" or block.in_box:
            continue
        block.kinds = _kinds(block.text)
        # "Use of generative AI" below "Results" is a part of the study
        if block.kinds == ["ai_disclosure"] and i in main and block.level > top \
                and not re.search(r"declar|statement|disclos", block.text, re.IGNORECASE):
            block.kinds = []
        if i >= main.stop:
            block.kinds = block.kinds or _kinds(block.text, _AT_THE_END)
        if main and i >= main.stop:
            block.kinds = block.kinds or _kinds(block.text, _HOLDS_THE_WORDS)
            if block.level > above:  # "Funding" below "Acknowledgements", which has no number
                block.numbered = False
            else:
                above = block.level if {*block.kinds} & {*_STATEMENTS} else 9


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
    kinds = {kind for name in names if len(name) < 100 for kind in (*_kinds(name), *_kinds(name, _AT_THE_END))}
    return kinds & {"credit", "coi"} | ({"coi"} if _DECLARED.search(text) else set())


def _begins_statement(text: str) -> bool:
    """Whether a paragraph begins with the name of an author's statement, such as "**Funding:**" or "Funding:"."""
    name = _MARKED.match(text.lstrip("[")) or re.match(r"()([^:*_]{3,60}):\s", text)
    return bool(_statements(text)) or bool(name) and (bool(_kinds(name[2])) or bool(re.search(
        r"\b(fund|financ|support|availab|ethic|consent|data|code|software|supplement|regist|preregist|author|correspond"
        r"|abbreviation|licen[cs]e)", name[2], re.IGNORECASE)))


# The entries of the header that hold a statement of the authors, without the signs in their names
_IN_HEADER = {
    "acknowledgements": r"acknowledge?ments?|acks|gratitude|funding(statement|information)?|financialsupport|grants?|sponsors?",
    "credit": r"(credit)?(authors?|authorship)?contributions?(statement)?|credit(authors?)?(statement|roles?|taxonomy)?",
    "coi": r"(declarationof)?(conflicts?of|conflicting|competing)interests?(statement|disclosure)?|declarationofinterests?|conflicts?"
           r"|coi(statement)?",
}
_OTHER_TEXTS = re.compile(r"thank|fund|financ|support|acknowledg|gratitude|contribut|interest|conflict|declar|disclos|ethic|consent"
                          r"|availab|sharing|agreement|statement|registration|related.report|note(?!book)|significance|correspond"
                          r"|abstract|highlight|summary|key.?(point|message|finding)|impact|relevance|implication|novelty"
                          r"|repo$|replicat|additional|disclaimer|dedicat|epigraph|present.?address|sponsor|grant")


def _header_texts(entry: dict, above: str = "") -> list[tuple[str, str, str]]:
    """The statements of the authors in the header, also those below `author-note:` as in apaquarto.

    Return for each of them its kind, "" if the document has no place for it, its name and its text.
    """
    found = []
    for given, value in entry.items():
        name = str(given).lower()
        plain = re.sub(r"[\W_]", "", name)
        kind = next((kind for kind, pattern in _IN_HEADER.items() if re.fullmatch(pattern, plain)), "")
        if (above and re.fullmatch(r"credit|grants?|sponsors?|conflicts?", plain)  # cover: {credit: Photo by Jane Roe}
                and not re.search(r"author|statement|declaration|disclosure", above, re.IGNORECASE)):
            kind = ""
        if re.fullmatch(r"declarations?|disclosures?", plain) and re.search(_INTERESTS, as_text(value), re.IGNORECASE) \
                and not isinstance(value, dict):
            kind = "coi"
        if above == "" and (given in ("abstract", "highlights") or CORRESPONDING.fullmatch(plain)):
            continue  # they are read
        if isinstance(value, dict) and "statement" in value:  # funding: {statement: ...}
            value = value["statement"]
        if kind and isinstance(value, list):  # funding: [{statement: ...}, {source: ...}]
            value = [part["statement"] if isinstance(part, dict) and "statement" in part else part for part in value]
        if not value or as_text(value).lower() in ("true", "false") or name in ("format", "params", "execute"):
            continue
        if isinstance(value, str):  # without pictures and the lines ":::". Nothing but a link is no statement
            value = re.sub(r"(?m)^\s*:::.*$|!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?", "", value)
            kind = kind if re.search(r"\w{2}", re.sub(r"\[\]\([^)]*\)", "", value)) else ""
        if kind and above.startswith("author") and kind != "acknowledgements" and not above.startswith("author-note"):
            found.append(("", above + name, as_text(value)))  # it says something about this author only
        elif kind:
            lines = [line.strip() for line in as_text(value).splitlines() if line.strip()]
            if not isinstance(value, str):  # a line for each author
                lines = [line if line.endswith((".", ";", "?", "!")) else f"{line}." for line in lines]
            found.append((kind, above + name, " ".join(lines)))
        elif isinstance(value, dict) or isinstance(value, list) and all(isinstance(part, dict) for part in value):
            for part in as_list(value):
                found += _header_texts(part, f"{name}: ")
        elif _OTHER_TEXTS.search(name) and not re.search(r"prefix|suppress|title", name) and re.search(r"\s", as_text(value).strip()) \
                and not re.match(r"\W*corresponding author\b", as_text(value), re.IGNORECASE):
            found.append(("", above + name, as_text(value)))
    return found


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
    return block.type == "heading" and block.numbered and not block.kinds


# The names of the parts that an abstract can have, also several of them: "Design, setting, and participants"
_PART_OF_ABSTRACT = (
    r"(introduction|background|context|motivation|importance|summary|rationale|research questions?|hypothes[ie]s|funding|contact"
    r"|key ?words|((main|primary|secondary) )?(objectives?|aims?|goals?|purpose|outcomes?|outcome measures?|results|findings|measures"
    r"|endpoints?)|methods?|methodology|approach|materials?|(study |research )?(design|setting|population|participants|patients"
    r"|subjects|sample|selection)|data( sources?| extraction| synthesis| collection| analysis)?|exposures?|interventions?"
    r"|measurements?|conclusions?|discussion|interpretation|implications|significance|limitations|strengths|novelty|originality"
    r"|relevance|(trial )?registration|availability|implementation|supplementary information)")
_PARTS_OF_ABSTRACT = re.compile(rf"{_PART_OF_ABSTRACT}((, and |, | and | ?[&/] ?){_PART_OF_ABSTRACT})*", re.IGNORECASE)


def _join_abstract(blocks: list[Block]) -> None:
    """Make the headings below "Abstract" a part of its text: "Background: We know little. Methods: ...".

    They are its parts if they have such names, one level and short texts, and if an ordinary section follows that stands
    not below "Abstract" or has one of these names again. In doubt they stay the sections that they are, and so does an
    "Introduction" that stands alone or behind a text of the abstract.
    """
    headings = [i for i, block in enumerate(blocks) if block.type == "heading" and not block.in_box]
    start = next((i for i in headings if _kinds(blocks[i].text) == ["abstract"]), len(blocks))
    parts: dict[str, int] = {}
    level, end = 0, None  # of the parts, and the heading behind them
    for i in (i for i in headings if i > start):
        name = _name(blocks[i].text)
        if blocks[i].level <= blocks[start].level or name.lower() in parts and blocks[i].level == level:
            end = i
            break
        if parts and blocks[i].level != level:
            return
        if not _PARTS_OF_ABSTRACT.fullmatch(name):
            if parts and not _kinds(blocks[i].text):
                log.warning('the headings below "Abstract" stay sections of the paper, because "%s" is no usual part of an abstract',
                            blocks[i].text)
                return
            end = i  # "Highlights"
            break
        level = blocks[i].level
        parts[name.lower()] = i
    if not parts or end is None:
        return
    introduction = next((blocks[i].text for name, i in parts.items() if "introduction" in name), "")
    if introduction and (len(parts) == 1 or any(block.type != "page_break" for block in blocks[start + 1:min(parts.values())])):
        log.warning('the heading "%s" below the abstract begins a section of the paper', introduction)
        return
    others = [blocks[i] for i in headings if i >= end and blocks[i].level <= blocks[start].level]
    if blocks[end].level <= blocks[start].level and all(_kinds(block.text) or _BACK_MATTER.search(block.text) for block in others):
        return  # they are the sections of the paper themselves
    end = next((i for i in range(start, end) if blocks[i].in_box), end)  # a box with a title ends the abstract
    if end < max(parts.values()):
        log.warning('the headings below "Abstract" stay sections of the paper, because the box "%s" stands between them', blocks[end].text)
        return
    inside = blocks[start:end]
    while inside[-1].type == "page_break":
        inside.pop()
    if sum(len(block.text.split()) for block in inside) > 800 or {"figure", "table", "page_break"} & {block.type for block in inside}:
        return
    # An introduction without a heading can stand behind the keywords
    for name, i in parts.items():
        texts = [block for block in blocks[i + 1:min((n for n in (*parts.values(), end) if n > i))] if block.type == "paragraph"]
        if re.match("key ?words", name) and len(texts) > 1:
            return
    for i in parts.values():
        blocks[i].type, blocks[i].text, blocks[i].label = "paragraph", f"{_name(blocks[i].text)}:", ""


def _abstract(meta: dict, own: dict[str, list[str]]) -> str:
    """The source of the abstract, from the header or from its section. "## Methods" in the header is "Methods:"."""
    given = as_text(meta.get("abstract"))
    return re.sub(r"(?m)^[ \t]*#{1,6}[ \t]+(.+?)[ \t#:.]*$", r"\1:", given) or " ".join(own["abstract"])


# The title of a box that belongs to the statement on the use of AI above it: "Prompts used in this study", but not "Data and prompts"
_AI_WORDS = r"prompts?|chats?|transcripts?|conversations?|AI|LLMs?|(?:chat)?gpt|claude|copilot|gemini|generative"
_ON_AI = re.compile(rf"(?=.*\b(?:{_AI_WORDS})\b)(?:\W*\b(?:{_AI_WORDS}|artificial|intelligence|\d+|an?|the|of|on|in|for|with|by|to|and|we|our|that|this|used?|using"
                    r"|examples?|full|list|logs?|history|tools?|models?|statement|declaration|disclosure|study|paper|manuscript)\b)+\W*", re.IGNORECASE)


def take_sections(blocks: list[Block]) -> dict[str, list[str]]:
    """Find the special sections. Take those out that the body does not show, and return their paragraphs.

    If all sections begin with "##", they move to the first level.
    """
    _join_abstract(blocks)
    _name_sections(blocks)
    for idx, block in enumerate(blocks):  # what stands below the next heading is no text of this one, if that heading is taken out
        block.empty = _is_empty(blocks, idx)
    taken: dict[str, list[str]] = {"abstract": [], "highlights": [], "ai_disclosure": []}
    kept, kind, box = [], "", 0  # the number of a box that is left out
    for block in blocks:
        if block.type == "heading" and not block.in_box:
            if kind in ("abstract", "highlights") and not taken[kind]:
                log.warning('no text directly below the heading "%s", what follows stays in the paper', kind)
            kind = block.kinds[0] if len(block.kinds) == 1 else ""
            if kind in ("abstract", "highlights") and taken[kind]:
                log.warning('a second section "%s" stays in the paper', block.text)
                kind = ""
        elif block.in_box and (kind in ("abstract", "highlights") or kind == "ai_disclosure" and not _ON_AI.fullmatch(block.text)
                               and (taken[kind] and block.in_box != box or _begins_statement(f"{block.text}: "))):
            log.warning('the box "%s" stays in the paper, with the text below it: it ends the section "%s"', block.text, kind.replace("_", " "))
            kind = ""
        elif block.type == "references" or kind == "ai_disclosure" and _begins_statement(block.text) \
                or block.type == "page_break" and kind in ("abstract", "highlights") and taken[kind]:
            kind = ""  # another statement below the one on the use of AI, or an introduction without a heading
        if kind not in taken:
            kept.append(block)
        elif kind == "ai_disclosure" and block.type != "heading":
            taken[kind].append(block.text or block.caption or block.type)
        elif block.in_box:  # any other one ends the section
            log.warning('the box "%s" is left out, it belongs to the section that declares the use of generative AI', block.text)
            box = block.in_box
        elif block.text and block.type != "heading":  # an abstract can have numbered points
            in_front = f"{block.label} " if kind == "abstract" and block.label not in ("", "\u2022") else ""
            taken[kind].append(in_front + block.text)
        elif block.type == "equation" and kind == "abstract":
            taken[kind].append(f"${block.latex}$")
        elif block.type in ("figure", "table", "equation"):
            log.warning('the %s below the heading "%s" stands behind the title page: %s', block.type, kind,
                        (block.caption or block.latex)[:60])
            kept.append(block)
    # A file name can stand for the label of a figure, unless another one has it
    named = ({m["label"] for block in kept for m in _REFERENCE.finditer(block.text) if m["kind"].lower() == "fig"}
             - {block.label for block in kept if block.type == "figure"})
    top = min((block.level for block in kept if block.type == "heading" and not block.kinds), default=1)
    for block in kept:
        if block.type == "heading":
            block.level = max(1, block.level - top + 1)
        elif block.type in ("figure", "table"):  # a logo has no number
            block.numbered = bool(block.caption.strip() or block.label or _file_label(block) in named)
    drop_typed_numbers(kept)
    # A section that is taken out can leave two page breaks behind each other, or one in front of the first section
    blocks[:] = [block for above, block in zip([None, *kept], kept)
                 if block.type != "page_break" or above and above.type != "page_break"]
    return taken


# A number that the authors typed in front of a heading or a caption: "2.1 Site", "**Figure 3:** The pile", "Table S2.1. *E. coli*"
_TYPED_HEADING = re.compile(r"([\s*_]*)(\d{1,2}(?:\.\d{1,2})*)([.):]?)\s+(?=\S)")
_TYPED_CAPTION = re.compile(r"([*_]+)?(?:(?:suppl?(?:ement(?:ary|al)?)?\.?|supporting|appendix|extended data|SI)\s+)?(?:fig(?:ure)?|tab(?:le)?|\uadf8\ub9bc|\ud45c)\.?\s*"
                            r"((?:[A-Z]{1,2}[.-]?)?\d{1,3}(?:[.-]\d{1,3})*[a-z]?)(\1|(?(1)[*_]*))"
                            r"(?:\s*[.:|](?!\d)(\1|(?(1)[*_]*))|\s+[\u2013\u2014-]\s|\s*$|(?<=[\d*_])(?=\s+(?-i:[^\W\d_a-z]|\()))\s*", re.IGNORECASE)


def drop_typed_numbers(blocks: list[Block]) -> None:
    """Leave out the numbers that the authors typed in front of headings and captions: the document has its own.

    One without a sign behind it, as in "2 Methods", counts only if most headings have a number.
    """
    numbered = _numbered(blocks)
    headings = [block for block, _ in numbered if block.type == "heading" and block.level <= 3]
    most = 2 * sum(bool(_TYPED_HEADING.match(block.text)) for block in headings) > len(headings)
    for block in blocks:
        if block.type == "heading" and block.kinds and (m := _TYPED_HEADING.match(block.text)) and (m[3] or most):
            block.text = m[1] + block.text[m.end():]  # "7. References", which has no number in the document
    differ = []
    for block, number in numbered:
        if block.type == "heading":
            m = _TYPED_HEADING.match(block.text) if block.level <= 3 else None
            # "12 piles in sand" as the title of a subsection begins with no number of a section
            if not m or not (m[3] or most and m[2].count(".") == number.count(".")):
                continue
            block.text = m[1] + block.text[m.end():]
        elif m := _TYPED_CAPTION.match(block.caption) if block.type != "equation" else None:
            closed = (m[3] + (m[4] or ""))[::-1]  # "***Figure 1.** The pile*": of three stars one goes on
            block.caption = (m[1] or "").removesuffix(closed) + block.caption[m.end():]
        else:
            continue
        if m[2] != number:
            differ.append(f'"{re.sub("[*_]", "", m[0]).strip()}" is {number}')
    if differ:
        log.warning("%d numbers that are typed in front of headings or captions are other ones in the document, "
                    "look for them in the text: %s", len(differ), ", ".join(differ[:5]) + (" ..." if differ[5:] else ""))


def _place_of_references(blocks: list[Block]) -> tuple[Block | None, bool]:
    """The block below which the reference list stands, and whether the authors gave the list a heading.

    This is "::: {#refs}", else the last heading "References", else None: the list is the end of the paper.
    """
    named = [block for block in blocks if block.kinds == ["references"]
             or block.type != "heading" and len(block.text) < 100 and _kinds(block.text) == ["references"]]
    marker = next((idx for idx, block in enumerate(blocks) if block.type == "references"), None)
    if marker is None:
        headings = [block for block in named if block.type == "heading" or block is blocks[-1]]
        return headings[-1] if headings else None, bool(headings)
    before = [block.type for block in blocks[:marker] if block.type != "page_break"]
    return blocks[marker], bool(named) or before[-1:] == ["heading"]


def _file_label(block: Block) -> str:
    """The label of a figure that has none: @fig-setup is figures/fig_setup.png."""
    return Path(block.path).stem.replace("fig_", "").replace("fig", "") if block.type == "figure" else ""


def _numbered(blocks: list[Block]) -> list[tuple[Block, str]]:
    """The headings, figures, tables and equations that have a number, each with its number.

    If the main headings have none, as in "# Methods {-}", the sections below them are 1, 2, 3, not 0.1.
    """
    found = []
    counts = {"figure": 0, "table": 0, "equation": 0}
    first = min((block.level for block in blocks if _has_number(block)), default=1)
    section = [0, 0, 0]
    for block in blocks:
        if _has_number(block):
            if block.level <= 3:
                section[block.level - first] += 1
                section[block.level - first + 1:] = [0] * (first + 2 - block.level)
                number = section[:block.level - first + 1]
            else:  # it has no number: a reference names the section that it stands in
                number = [n for n in section if n]
            found.append((block, ".".join(map(str, number))))
        elif block.type in counts and block.numbered and (block.type != "table" or block.headers):
            counts[block.type] += 1
            found.append((block, str(counts[block.type])))
    return found


def _number_blocks(blocks: list[Block]) -> dict[str, dict[str, str]]:
    """Map the labels of figures, tables, equations and sections to the numbers in the document."""
    maps: dict[str, dict[str, str]] = {"fig": {}, "tbl": {}, "eq": {}, "sec": {}, "missing": {}}
    kinds = {"figure": "fig", "table": "tbl", "equation": "eq", "heading": "sec"}
    files = {}
    for block, number in _numbered(blocks):
        if block.label and number:
            maps[kinds[block.type]][block.label] = number
        elif block.type == "figure":
            files[_file_label(block)] = number
    maps["fig"] = {**files, **maps["fig"]}
    return maps


def _is_empty(blocks: list[Block], idx: int) -> bool:
    """Whether no text stands below a heading, or in a box."""
    if blocks[idx].empty:
        return True
    below = next((block for block in blocks[idx + 1:] if block.type not in ("page_break", "references")), None)
    return not below or below.type == "heading" and below.level <= blocks[idx].level


def _printed(meta: dict, own: dict[str, list[str]], blocks: list[Block]) -> list[str]:
    """The texts of the paper in their order, as they stand in the source."""
    texts = [_abstract(meta, own), *(highlights_from_meta(meta) or own["highlights"])]
    sections = set()  # the kinds of statements for which the paper has a section with a text
    for idx, block in enumerate(blocks):
        if block.kinds and not _is_empty(blocks, idx):
            sections.update(block.kinds)
        if not (block.type == "paragraph" and _is_note(block.text)):
            texts += [block.text, block.caption, *block.headers, *(cell for row in block.rows for cell in row)]
    texts += [text for kind, _, text in _header_texts(meta) if kind and kind not in sections]
    return [as_text(text) for text in texts if text]


# What the engine does not read and prints as it is typed
_AS_TYPED = {
    "shortcodes": r"\{\{<.*?>\}\}",
    "LaTeX commands outside of formulas": r"\\(?!(?:eq)?ref\{(?:fig|tbl|eq|sec)-)[A-Za-z]+",
    "words that are struck out": r"~~[^~\s][^~]*~~",
    "labels without an @ in front": r"(?<![\w&{(/])#(?:fig|tbl|eq|sec)-\w+",
    "HTML tags": r"</?[A-Za-z][A-Za-z0-9]*(?=[\s/>])[^<>]*>",
    "links": r"(?<!!)\[[^\[\]]+\]\((?!#)[^()\s]+[^()]*\)|<https?://[^\s<>]+>|\[[^\[\]^@]+\]:\s*<?https?://\S+"
             r"|(?<![!\w])\[(?!\d+\])[^\[\]@]+\]\[[^\[\]@\s]*\]",
    "footnotes": r"\[\^[^\]\s]+\]|(?<=\^)\[[^\[\]]{0,60}",
    "raised or lowered signs": rf"\^[^\s^\[\]]+{CLOSING}|(?<!~)~[^\s~]+~(?!~)",
    "block quotes": r"\A>.*",
}


def warn_of_code(texts: list[str]) -> None:
    """Name what is printed as typed: whoever sends the paper has to find it before.

    Code for another kind of document is left out, and is named if it has words: "Fig~\\ref{fig1}", but not "\\newline".
    """
    if raw := [m[0] for text in texts for m in _RAW.finditer(text)
               if not _from_raw(m) and re.search(r"[^\W\d_]{2}", re.sub(r"\\[A-Za-z]+|<[^<>]*>", "", m["raw"]))]:
        log.warning("left out: %d pieces of code for another format, the first one is %s", len(raw), raw[0][:80])
    found = {"pieces of inline code": [piece for text in texts for m in LITERAL.finditer(text)
                                       for piece in re.findall(CODE, m[0])]}
    for name, pattern in _AS_TYPED.items():
        found[name] = [m[0].replace(CLOSING, "^") for text in texts
                       for m in re.finditer(pattern, close_raised(LITERAL.sub(" ", formulas_in_line(text))))]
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
        # Sources that the header names without a citation in the text, "@*" for all of them
        if "@*" in (named := as_text(meta.get("nocite"))):
            named = " ".join(f"@{{{key}}}" for key in bib.db.entries)
        bib.resolve_citations(named)
    elif not meta.get("bibliography"):
        cited = [m[0] for text in _printed(meta, own, blocks) for m in IS_KEY.finditer(LITERAL.sub(" ", text))
                 if not OTHER_KIND.match(m[0].partition("@")[2])]
        if cited:
            log.warning("no file references.bib for %d citations, they are printed as typed, such as %s", len(cited), cited[0])
    return lambda text: _clean_markdown(as_text(text), bib, maps)


def load_bib(paper_dir: Path, meta: dict) -> BibFormatter | None:
    """Load the .bib file or files that the YAML header names, else references.bib."""
    given = meta.get("bibliography")
    if isinstance(given, dict):  # {main: a.bib, supplement: [b.bib, c.bib]}
        given = [name for names in given.values() for name in as_list(names)]
    default = paper_dir / "references.bib"
    paths = [paper_dir / as_text(name) for name in as_list(given)]
    for path in paths:
        if not path.is_file():
            log.warning("no bibliography file %s", path)
        elif path.suffix.lower() in (".json", ".yaml", ".yml", ".ris", ".xml"):
            log.warning("not read, because only .bib files are: %s", path)
    paths = [path for path in paths if path.is_file() and path.suffix.lower() not in (".json", ".yaml", ".yml", ".ris", ".xml")]
    if not paths and default.exists():
        paths = [default]
    if not paths:
        return None
    if meta.get("csl") and not meta.get("citation_style"):
        log.warning('csl: %s is not read. Write "citation_style: numbered" for numbers in brackets', as_text(meta["csl"]))
    style = re.sub(r"[\W_]", "", as_text(meta.get("citation_style") or "authoryear")).lower()
    if style not in ("authoryear", "numbered"):
        log.warning('citation_style: write "authoryear" or "numbered", not "%s"', meta["citation_style"])
    bib = BibFormatter(paths[0], style=style)
    for path in paths[1:]:
        bib.add_file(path)
    log.info("  loaded %d bib entries from %s", len(bib.db.entries), ", ".join(p.name for p in paths))
    return bib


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
            start = ""
            if re.fullmatch(r"\w{1,3}", form):  # "AI" is no part of "again", but "CI" finds "CIs"
                start, end = r"(?<!\w)", r"s?(?!\w)"
            patterns.append((dollars, re.compile(start + re.escape(_comparable(form, dollars)) + end)))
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
    authors = authors_from_meta(meta)
    if odd := [a["name"] for a in authors if re.search(r"[$^*\\`\[\]{}<>]", a["name"])]:
        log.warning("printed as typed: signs in the names of the authors, the first one is %s", odd[0])
    if not authors:
        log.warning('no "author:" in the header, the title page has a placeholder')
        authors = [{"name": "[Author names]", "affiliation": "[Affiliation]"}]

    # FIX 1: abstract and highlights — try YAML first, then the section in the body
    own = take_sections(blocks)
    for kind in ("abstract", "highlights"):
        if own[kind] and meta.get(kind):
            log.warning("%s: the YAML header is used, not the section in the text", kind)
    if own["ai_disclosure"]:
        # The author's choice: no AI disclosure section in the output
        log.warning('the section that declares the use of generative AI is left out: "%s..."%s; '
                    "add it to the document if the journal asks for it", own["ai_disclosure"][0][:80],
                    f' and {len(own["ai_disclosure"]) - 1} more paragraphs, pictures or tables' if own["ai_disclosure"][1:] else "")
    if notes := [block.text for block in blocks if block.type == "paragraph" and _is_note(block.text)]:
        log.warning("left out as notes, because they stand in square brackets as a whole: %d paragraphs, the first one is %s",
                    len(notes), notes[0][:100])
    warn_of_code([title, *_printed(meta, own, blocks)])
    inline = inline_formatter(meta, own, blocks, bib)
    abstract_source = _abstract(meta, own)
    abstract = inline(abstract_source)
    highlights = [inline(h) for h in highlights_from_meta(meta) or own["highlights"]]

    keywords = meta.get("keywords")
    if isinstance(keywords, str):
        keywords = re.split(r"\s*[;\n]\s*" if ";" in keywords else r"\s*[,\n]\s*", keywords.strip(" ,;\n"))
    keywords = [as_text(keyword) for keyword in as_list(keywords) if keyword]

    nomenclature = []
    for item in as_list(meta.get("nomenclature")):
        if isinstance(item, list) and len(item) >= 2:
            entries = [as_cell(entry) for entry in item]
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
        abstract_revised_by=authors[0]["name"] if marks.stand_in(abstract, abstract_source) else "",
    )

    # Nomenclature table (after ToC, before body)
    if nomenclature:
        b.nomenclature(nomenclature)
        b.page_break()

    special: dict[str, str] = {}  # the statements that the document has: a "section", or a "text" in another one
    in_header = _header_texts(meta)

    def statement(kind: str) -> str:
        """What stands in a section without a text of its own: the entries of the header, else a placeholder."""
        given = " ".join(text for its_kind, _, text in in_header if its_kind == kind)
        if kind == "credit" and not given:
            given = " ".join(f"{a['name']}: {a['roles']}." for a in authors if a.get("roles"))
        if not given:
            log.warning("not found in the manuscript, the document has a placeholder: %s", SHARED_BLOCKS[kind])
        return inline(given) or SHARED_BLOCKS[kind]

    def references(has_heading: bool, empty: bool = False) -> None:
        # FIX 2: render bibliography from .bib
        refs = bib.get_cited_references() if bib else []
        if refs and not has_heading:
            b.heading(as_text(meta.get("reference-section-title")) or "References", level=1, numbered=False)
        elif bib and not refs and empty:
            log.warning("the paper cites nothing, its reference list is empty. `nocite: \"@*\"` in the header prints "
                        "all %d entries of the .bib file", len(bib.db.entries))
        b.references_list(refs)

    numbers = {id(block): number for block, number in _numbered(blocks)}
    place, has_heading = _place_of_references(blocks)
    main, declared = _main_part(blocks), False  # `declared`: below a heading such as "Declarations"

    for idx, block in enumerate(blocks):
        if block.type == "heading":
            if block.in_box:  # a callout "Conflict of interest", or "Declarations" with several statements
                if (declared or idx not in main) and not _is_empty(blocks, idx):
                    special.update(dict.fromkeys({*_kinds(block.text)} & {"credit", "coi"} - {*special}, "text"))
                declared = declared or bool(_kinds(block.text) or re.search("declaration|disclosure|statement", block.text, re.IGNORECASE))
            else:
                declared = bool(block.kinds or _BACK_MATTER.search(block.text))
            kind = next((kind for kind in block.kinds if kind in _STATEMENTS), "")
            if kind and _is_empty(blocks, idx):
                getattr(b, kind)(statement(kind))
                special[kind] = "text"
                in_header = [entry for entry in in_header if entry[0] != kind]
            else:  # the manuscript's own text follows
                special.update(dict.fromkeys(block.kinds, "section"))
                b.heading(inline(block.text), level=block.level, numbered=_has_number(block), number=numbers.get(id(block)))

        elif block.type in ("paragraph", "list_item"):
            text = block.text
            if block.type == "paragraph" and _is_note(text):
                continue
            for kind in _statements(text) - {*special} if declared or idx not in main else ():
                special[kind] = "text"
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
            clean_caption = inline(block.caption)
            if include_figures:
                b.figure(find_picture(paper_dir, block.path), clean_caption, size=block.size, numbered=block.numbered)
            else:
                b._fig_num += block.numbered
                name = f"Fig. {b._fig_num}. {clean_caption}".strip() if block.numbered else Path(block.path).name
                b.paragraph(f"[{name} — see companion figures document]", indent=False, italic=True)

        elif block.type == "table":
            if block.headers:
                b.table([inline(h) for h in block.headers],
                        [[inline(cell) for cell in row] for row in block.rows],
                        caption_text=inline(block.caption), numbered=block.numbered)

        elif block.type == "equation":
            b.equation(block.latex)

        elif block.type == "page_break" and 0 < idx < len(blocks) - 1:
            b.page_break()

        if block is place:
            references(has_heading, empty=_is_empty(blocks, idx))

    # Add end-matter if not already added by heading detection
    for kind in _STATEMENTS:
        given = [entry for entry in in_header if entry[0] == kind]
        if special.get(kind) == "section":
            in_header = [("" if entry in given else entry[0], *entry[1:]) for entry in in_header]
        elif given or kind not in special and kind != "acknowledgements":
            getattr(b, kind)(statement(kind))
    if names := [name for kind, name, _ in in_header if not kind]:
        log.warning("in the header, but not in the document: %s", ", ".join(names))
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
