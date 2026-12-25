"""
Parse a Quarto manuscript.qmd into structured content blocks.

Returns a list of blocks that the DocxBuilder can consume directly.
The .qmd file remains the single source of truth for content;
this parser extracts structure without depending on Quarto.

Block types: 'heading', 'paragraph', 'list_item', 'table', 'equation', 'figure', 'page_break', 'references'
"""
from __future__ import annotations

import logging
import re
import string
import unicodedata
import yaml
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("qmd_parser")

# YAML header: from a "---" on the first line to the next line that is only "---" or "..."
_FRONTMATTER = re.compile(r"---[ \t]*\n((?:.*\n)*?)(?:---|\.\.\.)[ \t]*(?:\n|$)")
# What can stand above it: empty lines, notes and code
_ABOVE_HEADER = re.compile(r"(?:[ \t]*\n|<!--.*?-->|```.*?\n[ \t]*```[ \t]*(?=\n|$))*", re.DOTALL)
_LIST_ITEM = re.compile(r"([-*+]|\d+[.)])\s+(.+)")
_TABLE_CAPTION = re.compile(r"(?:[Tt]able)?:(?!:)\s*")
# The line below the headings of a table, such as "|---|:-:|"
_BELOW_HEADINGS = re.compile(r"\|?(?:\s*:?-+:?\s*[|+])*\s*:?-+:?\s*\|?")
# A line that stands for the text of another file
_INCLUDE = re.compile(r"\{\{<\s*include\s+([\"']?)(.+?)\1\s*>\}\}")
_TEXT_FILES = (".qmd", ".md", ".rmd", ".markdown", ".txt")
# A note for the author, not part of the paper
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# The "\" at the end of a line that asks for a line break. "\\" is the sign "\"
LINE_BREAK = re.compile(r"(?<!\\)((?:\\\\)*)\\[ \t]*(?=\n|$)")
# The first line of a code block. Behind three backticks no other one can follow, else it is code inside a line.
# Only the options of a chunk may hold one: ```{r, fig.cap="The `boys` data"}
_FENCE = re.compile(r"(`{3,})(?:[^`\n]*|[ \t]*\{[A-Za-z].*\}[ \t]*)|(~{3,}).*")
_LINK_NOTE = r"\[[^\[\]\n]*\]:[ \t]*(?:#|<>)[ \t]*(?:\([^\n]*\)|\"[^\n]*\"|'[^\n]*')"
# A note, with its line if it has one of its own. In code "<!--" is no note. A link without an address hides one,
# "[//]: # (text)", and a note between two lists parts them
_NOTE = re.compile(rf"(?P<code>^[ \t]*(?=(?:{_FENCE.pattern})$)(?P<fence>`{{3,}}|~{{3,}})(?s:.*?)"
                   r"(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)"
                   r"|(?<!`)(?P<ticks>`+)(?!`)(?s:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`))"
                   rf"|(?<=\n\n)(?P<between>(?:<!--(?s:(?!-->).)*-->|{_LINK_NOTE})[ \t]*\n)(?=(?:[ \t]*\n)*\d+[.)][ \t])"
                   rf"|^[ \t]*<!--(?s:(?!-->).)*-->[ \t]*\n|<!--(?s:.*?)-->|^ {{0,3}}{_LINK_NOTE}[ \t]*$", re.MULTILINE)
_CODE = "\x01"  # begins the line that stands for a code block, in front of the figure or table that its code makes
_END_OF_LIST = "\x02"
# Blocks ":::" with headings that are no sections: callouts, tabs, theorems
_NO_SECTIONS = re.compile(r"\.callout-|\.panel-tabset|#(?:thm|lem|cor|prp|cnj|def|exm|exr|rem|sol|nte|tip|wrn|imp|cau)-")
# Attributes in braces, such as {#sec-a .unnumbered key="x"}. "{E. coli}" is a text
ATTRIBUTES = r"\{\s*(?:-|[#.][\w-]|[\w-]+\s*=)[^{}]*\}"
_HEADING = re.compile(r"(#{1,6})(?:\s+(.*?))??(?:\s+#+)?\s*(" + ATTRIBUTES + r")?\s*")
# Alone in a line: a page break, and what Pandoc prints as a line or as an empty line
_PAGE_BREAK = re.compile(r"\\(?:newpage|pagebreak|clearpage)(?:\{\}|\[\d\])?|\{\{<\s*pagebreak\s*>\}\}")
_RULE = re.compile(r"([-*_])(?: *\1){2,}|\\")
_DASHES = re.compile(r"-{3,}")  # the same directly below a text, or below a heading
# A figure stands alone: behind its path there is nothing but its label. The path may hold "(1)", and what stands
# in the braces a formula with braces of its own
_FIGURE = re.compile(r"!\[((?:\[[^\[\]]*\]\([^()]*\)|(?!!\[|\]\().)*)\]\(((?:[^()]|\([^()]*\))+)\)"
                     r"(\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})?\s*")
_SIZE = re.compile(r"""(?<![\w-])(width|height)\s*=\s*["']?\s*([\d.]+\s*(?:%|[A-Za-z]*))""")

# A label or a citation key: a sign in it stands alone, so that the "--" in "@fig-a--and" is a dash
KEY = r"\w(?:[:./+-]?\w)*"

# Inline formula, with the rules of Pandoc: no space inside the dollar signs and no digit after
# them, so that "between $5 and $10" stays text. Only a single command or sign, as in "$\pm$5" and "$-$5",
# may stand before a digit. A dollar sign can also be written as \$, and \text{if $x$ is 1} holds formulas of its own.
_IN_TEXT = r"\\text\{(?:[^{}]|\{[^{}]*\})*\}"
# R or Python code in a line. Only Quarto runs it, and a "$" in it ends no formula: "$t = `r model$t`$"
CODE = r"`(?:r|python|julia|\{(?:r|python|julia)\})\s[^`]*`"
FORMULA = re.compile(rf"(?<!\\)\$(?=\S)((?:\\[A-Za-z]+|[<>=~+\u2212-])(?=\$\d)|(?:{CODE}|{_IN_TEXT}|(?!{_IN_TEXT})\\.|(?!{CODE})[^$\\])+?"
                     r"(?:(?<=\S)|(?<=\\ ))(?=\$(?!\d)))\$")
# A formula or a code span: a "|" does not end a table cell in it, and a "*" is no Markdown
LITERAL = re.compile(FORMULA.pattern + r"|(?<!`)(?P<ticks>`+)(?!`)(?P<code>.+?)(?<!`)(?P=ticks)(?!`)")
# The same, or the "$$" of a display equation where it is no part of them
_DISPLAY = re.compile(LITERAL.pattern + r"|\\.|(?P<display>\$\$)")
# Directly behind the closing "$$": its label, and in front of it or behind it a sign such as a full stop
_BEHIND_EQUATION = re.compile(r"\s*([.,;:](?=\s|\{|$))?\s*(\{[^{}]*\})?\s*([.,;:](?!\S))?")
# In an equation of several lines: a comment up to the end of its line
_TEX_COMMENT = re.compile(r"(?<!\\)%.*")
# An equation without a formula: definitions of commands, as in the guide of Quarto, or nothing at all
_DEFINITIONS = re.compile(r"\s*(?:\\(?:(?:re|provide)?newcommand|def|let|DeclareMathOperator)\b.*)?", re.DOTALL)


@dataclass
class Block:
    type: str
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    path: str = ""
    size: dict[str, str] = field(default_factory=dict)  # of a picture, such as {"width": "80%"}
    caption: str = ""
    label: str = ""
    latex: str = ""
    numbered: bool = True
    in_box: int = 0  # the number of the callout, the tabs or the theorem that a heading stands in: no section
    empty: bool = False  # a heading without a text below it
    kinds: list[str] = field(default_factory=list)  # the special sections that a heading names, see render_paper.py


def as_list(value) -> list:
    """An entry of a YAML header as a list. A single value may stand there without a list."""
    if value is None or value == "":
        return []
    return list(value) if isinstance(value, (list, tuple, set)) else [value]


def as_text(value) -> str:
    """A value of a YAML file as a text: a list as its lines, and an empty value as "".

    YAML takes an entry such as "- Setup: the pile was driven" for a mapping. It is a text again.
    """
    if isinstance(value, dict):
        return "\n".join(f"{key}: {as_text(entry)}" for key, entry in value.items())
    if isinstance(value, (list, tuple)):
        return "\n".join(map(as_text, value))
    return "" if value is None else str(value)


def as_cell(value) -> str:
    """A value in a row of a table as a text. A list such as [0.12, 0.45] is an interval."""
    return f"[{', '.join(map(as_cell, value))}]" if isinstance(value, (list, tuple)) else as_text(value)


def title_from_meta(meta: dict, default: str) -> str:
    """The title of the paper, with its subtitle behind a colon."""
    # In one line, without the signs of a line break: "\" at the end of a line or "| " in front of it
    title = ": ".join(re.sub(r"(^|\\?[ \t]*\n)[ \t]*(\|[ \t]+)?|[ \t]+", " ", as_text(meta[key])).strip()
                      for key in ("title", "subtitle") if meta.get(key))
    if not title:
        log.warning('no "title:" in the header of the manuscript, "%s" stands for it', default)
    return title or default


def highlights_from_meta(meta: dict) -> list[str]:
    """The points of the YAML `highlights:` entry. In a text, each line is a point, or each line with a marker."""
    given = meta.get("highlights")
    if isinstance(given, str):
        lines = [line.strip() for line in given.splitlines() if line.strip()]
        marker = re.compile(r"^(?:[-*+\u2022]|\d+[.)])\s+")
        given = []
        for line in lines:
            if given and not marker.match(line) and any(map(marker.match, lines)):
                given[-1] += f" {line}"  # it goes on with the point above
            else:
                given.append(marker.sub("", line))
    return [as_text(point) for point in as_list(given) if point]


# The parts of a name and of an affiliation in Quarto, in the order in which they are printed
_NAME = ("given", "dropping-particle", "non-dropping-particle", "family")
_AFFILIATION = ("department", "group", "name", "institution", "address", "city", "region", "state",
                "postal-code", "country")
# Other names for them, written without a hyphen, the names of an id, and entries that are not to be printed
_OTHER_NAMES = {**dict.fromkeys(("zip", "zipcode", "postcode", "postalcode"), "postal-code"),
                **dict.fromkeys(("adress", "street"), "address"),
                **dict.fromkeys(("organization", "organisation", "university"), "institution")}
_IDS = ("id", "index", "number", "code")
_BESIDE_PLACE = (*_IDS, "ref", "url", "affiliation-url", "ror", "isni", "grid", "ringgold", "attributes")
# Entries that name an affiliation: "affiliation", "affiliations", "affil-id", "institute" and misspelt ones
_PLACES = re.compile(r"affil(?!iated)[a-z]*(-ids?)?|institut(e|ion)s?")
# What an author did for the paper, in the words of CRediT or in others, and what a person is: "Professor of Data Analysis"
_CREDIT_ROLE = re.compile(r"conceptuali|curation|analys[ei]s|acquisition|collection|investigat|methodolog|administrat|resources"
                          r"|software|coding|supervis|validat|visuali|writing|draft|edit(ing)?\b|review|revision|design"
                          r"|interpretation", re.IGNORECASE)
_JOB = re.compile(r"\b(prof(essor)?|engineer|manager|editor|director|student|candidate|lecturer|researcher|scientist|analyst"
                  r"|developer|designer|fellow|postdoc\w*|assistant|associate|head|chair\w*|leader|investigator|officer|consultant"
                  r"|technician|coordinator|reader|chief|president|curator|architect|programmer|statistician|reviewer|specialist"
                  r"|expert|intern|founder|supervisor|advis[eo]r|mentor|tutor|dean|owner|member|department|institute|university|school|faculty|ph\.?d|m\.?sc|dr)s?\b"
                  r"|\blead\W*$", re.IGNORECASE)
# The entry of the header or of an author that names the corresponding one, without the signs in its name
CORRESPONDING = re.compile(r"(is)?correspond(ing|ence)(authors?)?(e?mails?)?")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _line(value) -> str:
    """A value in one line, with commas between its lines or entries."""
    return ", ".join(line.strip(" \t,") for line in as_text(value).splitlines() if line.strip(" \t,"))


def _part(key) -> str:
    """The name of an entry as Quarto writes it, "postal-code" for "Postal Code" or "zip"."""
    name = re.sub(r"[\W_]+", "-", str(key)).lower()
    return _OTHER_NAMES.get(name.replace("-", ""), name)


def _author(entry) -> dict:
    """An author as a mapping. "Jane Doe: {email: ...}" and "Jane Doe: Lab A" have the name in front."""
    if not isinstance(entry, dict):
        return {"name": entry}
    if len(entry) == 1:
        (key, value), = entry.items()
        if key not in ("name", *_NAME, "email", "orcid", "url", "role", "roles") and not _PLACES.fullmatch(str(key)):
            if not isinstance(value, dict):
                value = {"email" if "@" in as_text(value) else "affiliation": value}
            return {"name": key, **value}
    return entry


def _place(entry) -> dict | str:
    """An affiliation with the names of _AFFILIATION. A text stays a text, because it can be an id."""
    if not isinstance(entry, dict):
        return _line(entry)
    if len(entry) == 1:
        (key, value), = entry.items()
        if _part(key) not in (*_AFFILIATION, *_BESIDE_PLACE):
            if isinstance(value, dict):
                entry = {"id": key, **value}
            elif re.fullmatch(r"[\w.-]+", str(key)):  # {lab: Example Lab} has the id "lab"
                entry = {"id": key, "name": value}
            else:  # "School of Law: Lab A"
                entry = {"name": as_text(entry)}
    place: dict = {}
    for key, value in entry.items():
        place.setdefault(_part(key), value)
    return place


def _places(entry: dict) -> list:
    """The affiliations that an author or the header names."""
    return [_place(place) for key in entry if _PLACES.fullmatch(str(key)) for place in as_list(entry[key])]


def _one_line(place) -> str:
    return ", ".join(line for key in _AFFILIATION if (line := _line(place.get(key))))


def _has_name(place: dict) -> bool:
    return bool(place.get("name") or place.get("institution"))


def _corresponding(author: dict) -> tuple[bool | None, str]:
    """Whether an author is the corresponding one, None if the header does not say it, and the address behind it."""
    attributes = author.get("attributes")
    marks = attributes if isinstance(attributes, dict) else dict.fromkeys(map(str, as_list(attributes)), "true")
    for name, value in (*author.items(), *marks.items()):
        name, value = re.sub(r"[\W_]", "", str(name)).lower(), _line(value)
        if value and CORRESPONDING.fullmatch(name):
            return value.lower() not in ("false", "no", "off", "0"), value if "@" in value else ""
    noted = re.match(r"\W*corresponding author\b", as_text(author.get("note")), re.IGNORECASE)
    return (True if noted else None), ""


def _roles(author: dict) -> tuple[list[str], list[str]]:
    """What an author did for the paper, such as ["software", "writing (lead)"], and the entries that name a job."""
    done, jobs = [], []
    for role in as_list(author.get("roles") or author.get("role")):
        for name, degree in role.items() if isinstance(role, dict) else [(role, "")]:
            if name := _line(name):
                is_job = _JOB.search(re.sub(r"\([^()]*\)", "", name))
                (jobs if is_job else done).append(f"{name} ({_line(degree)})" if degree else name)
    return done, jobs


# Behind a name, "Jane Doe, PhD", and in front of it
_TITLE = re.compile(r",?\s+(Ph\.?\s?D|M\.?\s?D|M\.?Sc|B\.?Sc|Dr|Jr|Sr|I{2,3})\b.*$|^(?:(?:Prof|Dr|Mr|Mrs|Ms)\b\.?\s*)+|\s*\([^()]*\)")
# Words beside a name that need not be printed: "Correspondence: Prof. Jane Doe, PhD. E-mail: ..."
_BESIDE_NAME = set("corresponding correspondence author authors lead contact address email mail name all the to for please send direct and "
                   "ph phd md sc msc bsc mph mbbs pharmd drph dr ing prof professor mr mrs ms jr sr ii iii \uad50\uc2e0\uc800\uc790".split())


def _bare(name: str) -> str:
    """A name without titles, brackets and degrees: "Jane Doe" for "Dr. Jane Doe, PharmD, MPH (Lab A)"."""
    name = _TITLE.sub("", name).strip() or name
    while m := re.fullmatch(r"(\S+[\s,].*\S),\s*(?=(?:[a-z]*[A-Z]){2})[A-Za-z]{3,}", name):
        name = m[1]
    return name


def _is_several(name: str) -> bool:
    """Whether a text names several persons, as "Jane Doe and Bo Roe" or "Jane Doe, Bo Roe", but not as "Doe, Jane"."""
    parts = [re.findall(r"[^\W\d_]+", part) for part in _bare(name).split(",")]
    whole = [words for words in parts if len(words) > 1 and len(max(words, key=len)) > 1]  # and not "L. D."
    return len(parts) > 2 or len(whole) > 1 or bool(re.search(r"[;&]|\s(and|und|et|y)\s", _bare(name)))


def _given_and_family(name: str) -> tuple[list[str], str]:
    name = _bare(name)
    family, _, first = (part.strip() for part in name.partition(","))
    if first:  # "Doe, Jane"
        return [first], family
    *given, family = name.split()
    return given, family


def ways_to_name(name: str) -> tuple[str, str, str]:
    """Patterns that find a person in a text: by the whole name, and by initials in front of the family name or behind it."""
    given, family = _given_and_family(name)
    orders = dict.fromkeys([_bare(name), " ".join([*given, family])])
    whole = "|".join(r"(?:[\s.-]|\([^()]*\))*".join(map(re.escape, re.split(r"[\s.-]+", order))) for order in orders)
    before, behind, family = whole, whole, re.escape(family)
    if given:
        # "J.", "JWY", "J.-W." and "J. W. Y.", or one of the names in front
        front = "|".join([re.escape(given[0][0]) + r"\.?(?:[\s.-]*(?-i:[^\W\d_a-z])\.?){0,3}", *map(re.escape, given)])
        before, behind = rf"(?:{front})[\s.]+(?:\w\.?\s+)?{family}", rf"{family},?\s+(?:{front})"
    return tuple(rf"(?<!\w)(?:{pattern})(?!\w)" for pattern in (whole, before, behind))


# How an address writes a letter that it cannot have: "Mueller", and "Soren" or "Soeren"
_WITHOUT_SIGNS = str.maketrans({"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00e5": "aa", "\u00f8": "oe"})
_WITHOUT_CAPITALS = str.maketrans({"\u00c4": "Ae", "\u00d6": "Oe", "\u00dc": "Ue", "\u00c5": "Aa", "\u00d8": "Oe"})
_PLAIN = str.maketrans({"\u00f8": "o", "\u0142": "l", "\u0131": "i", "\u0111": "d", "\u00f0": "d", "\u00fe": "th", "\u00df": "ss", "\u00e6": "ae", "\u0153": "oe"})


def _is_made_of(address: str, name: str, alone: bool, nearly: int) -> bool:
    """Whether an address holds a name and nothing else: jane.doe@, j.m.doe@, jdoe@, doe.j@, or one name `alone`, doe@ or jane@.

    `nearly`: one part is the family name or a half of it, and another one is a given name (1), as in jane.m.doe@ for Jane Doe-Roe,
    or begins like one (2), as in andy.doe@ for Andrew Doe. With 3 the family name is enough.
    """
    def plain(text: str) -> str:
        return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", text).lower().translate(_PLAIN))

    given, family = _given_and_family(name)
    if given[1:] and re.match(r"[^\W\d_a-z][^\W\d_]{2}", given[-1]) and _is_made_of(address, " ".join(given), alone, nearly):
        return True  # juan.perez@ for Juan Perez Garcia, but not "me@" for Eve M. Roe
    families = {plain(family)}
    while given and given[-1].islower():  # "van der Berg"
        family = given.pop() + family
        families.add(plain(family))
    first = [*filter(None, map(plain, re.split(r"[\s.-]+", " ".join(given))))] or [""]
    initials = "".join(word[0] for word in first if word)
    fronts = {first[0], "".join(first), first[0][:1], initials, first[0] + initials[1:]} - {""}
    local = plain(address.split("@")[0])
    # "li@" is a name, and "ma3210@" the initials of anybody
    if alone and len(local) > 1 + bool(re.search(r"\d", address.split("@")[0])) and local in {first[0], "".join(first), *families}:
        return True
    if nearly:
        parts = {*map(plain, re.split(r"[._+]", address.split("@")[0]))} - {""}
        families.update(map(plain, family.split("-")))
        return not parts.isdisjoint(families) and (nearly == 3 or any(
            part == word or nearly == 2 and (part.startswith(word[:2]) or part == word[:1]) for part in parts - families for word in first if word))
    return any(local in (front + last, last + front) for front in fronts for last in families - {""})


def _owner_of(address: str, authors: list[dict]) -> list[dict]:
    """The author who has this address in the header. If several authors share it, nobody."""
    found = [a for a in authors if address.lower() in a["email"].lower().split(", ")]
    return found if len(found) == 1 else []


def _made_of_one(address: str, authors: list[dict], alone: bool = True) -> list[dict]:
    """The author whose name an address holds, also one name `alone` or a short form. If it can be that of several authors, nobody."""
    def fits(a: dict, alone: bool, nearly: int) -> bool:
        name = a["name"].translate(_WITHOUT_SIGNS)
        return any(_is_made_of(address, way, alone, nearly) for way in (a["name"], name, name.translate(_WITHOUT_CAPITALS)))

    for nearly in range(3 if alone else 2):
        if found := [a for a in authors if not _is_several(a["name"]) and fits(a, True, nearly)]:
            able = [a for a in authors if fits(a, True, 3)] if nearly == 2 else found  # bob.lee@ is not that of Bo Lee beside Robert Lee
            return found if len(able) == 1 and fits(found[0], alone, nearly) else []
    return []


def _named_in(said: str, authors: list[dict]) -> list[tuple[int, dict]]:
    """The authors that a text names, each behind the place where it does: by an address of theirs, by the whole name, or by
    initials and the family name if these fit one author only. If nobody is found, an address that is made of a name counts,
    and at last a family name that stands alone, as in "Prof. Doe (office@...)", but not the "MA" in "Boston, MA 02215"."""
    places = {id(a): m.start() for m in _EMAIL.finditer(said) for a in _owner_of(m[0], authors)}
    rest = _EMAIL.sub(lambda m: " " * len(m[0]), said)
    for way, other in ((0, 0), (1, 2), (2, 2)):  # "LI Yan" can be Yan Li and L. I. Yan
        fits: dict[tuple[int, int], set[int]] = {}  # to each name in the text the authors whom it can mean
        for n, a in ((n, a) for n in (way, other) for a in authors):
            for m in re.finditer(ways_to_name(a["name"])[n], rest, re.IGNORECASE):
                if n == way or m.span() in fits:
                    fits.setdefault(m.span(), set()).add(id(a))
        for (begin, end), found in sorted(fits.items(), key=lambda fit: fit[0][0] - fit[0][1]):  # "Mary Jane Doe" is not Jane Doe
            if "\0" not in rest[begin:end]:
                rest = rest[:begin] + "\0" * (end - begin) + rest[end:]
                if len(found) == 1:
                    a, = found
                    places[a] = min(begin, places.get(a, begin))
    if not places:
        places = {id(a): m.start() for m in _EMAIL.finditer(said) for a in _made_of_one(m[0], authors)}
    if not places:
        for part in re.finditer(r"(?:(?!\s(?:and|und|et|y)\s)[^,;:()<>&/])+", rest):
            words = [word for word in re.findall(r"\w+", part[0]) if word.lower() not in _BESIDE_NAME]
            found = [a for a in authors if words and words == re.findall(r"\w+", _given_and_family(a["name"])[1]) and not _is_several(a["name"])]
            if len(found) == 1:
                places.setdefault(id(found[0]), part.start())
    return sorted(((places[id(a)], a) for a in authors if id(a) in places), key=lambda found: found[0])


def _give_addresses(text: str, authors: list[dict], marked: list[dict]) -> list[str]:
    """Give the addresses in a text to the corresponding authors who have none, and return those that are not printed.

    An address can say whose it is, jane.doe@... Else it belongs to the name that stands behind it in brackets, to the name in
    the same place if there are as many names as addresses, or to the name directly in front of it. What is left is given in
    its order to as many authors.
    """
    places = {m[0]: m.start() for m in reversed([*_EMAIL.finditer(text)])}
    addresses = sorted(places, key=places.__getitem__)
    owners = dict.fromkeys(addresses, authors[0]) if len(authors) == 1 else {}

    def left() -> tuple[list[str], list[dict]]:
        """The addresses whose owner is not known, and the corresponding authors who have none."""
        owning = [*map(id, owners.values())]
        return [x for x in addresses if x not in owners], [a for a in marked if not a["email"] and id(a) not in owning]

    for address in left()[0]:
        owners.update({address: a for a in _owner_of(address, authors) or _made_of_one(address, authors, alone=False)})
    named = _named_in(_EMAIL.sub(lambda m: " " * len(m[0]), text), authors)
    for address in left()[0]:
        inside = re.match(r"\s*[(\[][^()\[\]@]*", text[(behind := places[address] + len(address)):])  # "jane@... (Jane Doe)"
        owners.update({address: a for place, a in named if inside and behind <= place < behind + inside.end()})
    pairs = {address: a for address in addresses for a in _made_of_one(address, [a for _, a in named])}
    if len(pairs) < len(addresses):
        pairs = {address: a for address, (_, a) in zip(addresses, named)}
    if len(named) == len(addresses) and all(owners.get(address, a) is a for address, a in pairs.items()):
        owners.update(pairs)
    for address in left()[0]:
        owners.update({address: a for a in _made_of_one(address, authors) or _made_of_one(address, left()[1])})
    # "Jane Doe (jd12@...), Bo Roe", but not "Jane Doe and Bo Roe (jd12@...)"
    line = sorted([*named, *((place, address) for address, place in places.items())], key=lambda entry: entry[0])
    for (_, above), (_, a), (_, address) in zip([(0, ""), *line], line, line[1:]):
        if isinstance(a, dict) and isinstance(address, str) and not isinstance(above, dict) and id(a) not in map(id, owners.values()):
            owners.setdefault(address, a)
    if len(left()[0]) == len(left()[1]):
        if left()[1][1:]:
            log.warning("the addresses do not say whose they are, the authors get them in their order: %s",
                        ", ".join(f"{a['name']} {address}" for address, a in zip(*left())))
        owners.update(zip(*left()))
    for a in marked:
        a["email"] = a["email"] or ", ".join(address for address in addresses if owners.get(address) is a)
    printed = ", ".join(a["email"] for a in marked).lower().split(", ")
    return [address for address in addresses if address.lower() not in printed]


def _mark_corresponding(meta: dict, authors: list[dict], others: list[dict], is_one: bool, star: str) -> None:
    """Mark the corresponding authors if no entry at an author does: those that an entry of the header names, such as
    `corresponding-author: Jane Doe`, or the `others` if it has no such entry. Give them the addresses there and in `email:`.

    The log names what else stands there. `is_one`: the paper has one author. `star`: what the header says about the star.
    """
    said = " ".join(_line(value) for name, value in meta.items()
                    if CORRESPONDING.fullmatch(re.sub(r"[\W_]", "", str(name)).lower()))
    said = "" if said.lower() in ("true", "false", "yes", "no") else said
    marked = [a for a in authors if a["corresponding"]]
    if not marked:
        marked = ([a for _, a in _named_in(said, authors)] or (authors if is_one and _EMAIL.search(said) else [])) if said else others
        for a in marked:
            a["corresponding"] = True
    text = f"{said} {star}".strip()
    lost = _give_addresses(text, authors, marked)
    rest = _EMAIL.sub(" ", text)
    for pattern in (ways_to_name(a["name"])[way] for way in range(3) for a in marked):
        rest = re.sub(pattern, " ", rest, flags=re.IGNORECASE)
    printed = " ".join(line for a in authors for line in (a["name"] if a["corresponding"] else "", *a["affiliation"]))
    known = {*re.findall(r"\w+", printed.lower()), *_BESIDE_NAME}
    if said and not marked:
        log.warning("nobody has the star, the header does not say which of the authors is the corresponding one: %s", said)
    elif any(not word.islower() and word.lower() not in known for word in re.findall(r"\w{2,}", rest)):  # "Jane Doe, Lab A, tel. 12"
        log.warning("in the header, but not in the document: %s", text)
    elif lost:
        log.warning("in the header, but not in the document: %s", ", ".join(lost))
    if lost := _give_addresses(_line(meta.get("email")), authors, marked):
        log.warning("in the header, but not in the document: %s", ", ".join(lost))


def authors_from_meta(meta: dict) -> list[dict]:
    """Author dicts for DocxBuilder from the YAML `author:` or `authors:` entry, a list or one author.

    An affiliation is a text or, as in Quarto, a mapping such as {name: ..., city: ...} or {ref: id}.
    A text such as "1, 2" can name entries of `affiliations:` by their id, their index or their place.
    """
    listed = [_author(entry) for entry in as_list(meta.get("author") or meta.get("authors"))]
    given, shared = [_places(a) for a in listed], _places(meta)
    beside = [{part: value for key, value in a.items() if value and (part := _part(key)) in (
        "department", "city", "region", "state", "postal-code", "country")} for a in listed]
    given = [places or ([place] if place else []) for places, place in zip(given, beside)]
    if not any(given) and 1 in (len(shared), len(listed)):
        given = [shared] * len(listed)
    by_id: dict[str, list[dict]] = {}  # the affiliations with this id. A second author can have the id alone
    places = [place for places in (shared, *given) for place in places if isinstance(place, dict) and _one_line(place)]
    for place in sorted(places, key=lambda place: not _has_name(place)):  # "ref: uni" with a department is no other one
        for key in (str(place[name]) for name in _IDS if place.get(name)):
            known = by_id.setdefault(key, [place])
            if _has_name(place) and _one_line(place) not in map(_one_line, known):
                known.append(place)
    if not by_id:  # then "affiliation: 2" is the second one
        by_id = {str(i): [place if isinstance(place, dict) else {"name": place}] for i, place in enumerate(shared, 1)}
    wanted = {"*"}  # the ids that authors have. The star is no affiliation

    def named(place) -> list[dict]:
        """The affiliations that an entry names by their ids, else the entry itself."""
        own = {}
        if isinstance(place, dict):
            key = place.get("ref") or place.get("id")
            if _has_name(place) or not key:
                return [place]
            keys, own = [str(key)], {name: value for name, value in place.items() if value}
        else:  # "1,2" or "1,*"
            whole = place.strip(" *")
            keys = [whole] if whole in by_id else [key for key in re.split(r"[\s*]*,[\s*]*", whole) if key]
            if not (all(key in by_id or len(key) < 3 for key in keys) and any(key in by_id for key in keys)
                    or all(key.isdigit() for key in keys)):
                return [{"name": place}]
        wanted.update(keys)
        for key in keys:
            if len(by_id.get(key, [])) > 1:
                log.warning('several affiliations have the id "%s", the first one is printed: %s', key,
                            "; ".join(map(_one_line, by_id[key])))
        return [{**(by_id[key][0] if key in by_id else {"ref": key}), **own} for key in keys]

    authors, starred, is_one = [], [], False
    unknown: dict[str, list[str]] = {}  # entries that are not printed

    def leave_out(entries) -> None:
        for name, value in entries:
            if value and _line(value) not in unknown.setdefault(name, []):
                unknown[name].append(_line(value))

    for a, places, place in zip(listed, given, beside):
        name = a.get("name") or (a if a.get("family") else "")
        if isinstance(name, dict):  # {given: Jane, family: Doe}
            name = name.get("literal") or " ".join(_line(name[key]) for key in _NAME if name.get(key))
        if not (name := _line(name)):
            log.warning('an author without "name:" in the header is not printed: %s', a)
            continue
        entries = [entry for place in places for entry in named(place)]
        if missing := [str(entry.get("ref") or entry.get("id") or entry) for entry in entries
                       if not (_has_name(entry) or _one_line(entry) and str(entry.get("ref", "")) in ("", *by_id))]:
            log.warning("an affiliation of %s is not in the header: %s", name, ", ".join(missing))
        for entry in entries:
            leave_out((key, value) for key, value in entry.items() if key not in (*_AFFILIATION, *_BESIDE_PLACE))
        if place not in (*places, {}):
            leave_out(place.items())
        marks = a["attributes"] if isinstance(a.get("attributes"), dict) else {}
        leave_out((key, value) for key, value in (*a.items(), *marks.items())
                  if re.match(r"equal|deceased", _part(key)) and _line(value).lower() not in ("", "false", "no"))
        roles, jobs = _roles(a)
        leave_out(("role", job) for job in jobs)
        corresponding, address = _corresponding(a)
        is_one = len(listed) == 1 and not _is_several(name)
        email = _line(a.get("email")) or address or (_line(meta.get("email")) if is_one else "")
        authors.append({"name": name, "affiliation": [line for line in map(_one_line, entries) if line],
                        "email": email, "corresponding": corresponding, "roles": roles})
        if any("*" in place and {"name": place} not in entries for place in places):
            starred.append(authors[-1])
    printed = [line for a in authors for line in a["affiliation"]]
    known = [place for key in wanted for place in by_id.get(key, [])]
    if left_out := [line for place in shared if (line := _one_line(place) if isinstance(place, dict) else place)
                    and place not in known and not any(line in other for other in printed)]:
        log.warning("not printed, because no author names them: %d affiliations of the header, the first one is %s",
                    len(left_out), left_out[0])
    # The star can mean something else: the header says it, or several authors have it who are not all to be written to
    meaning = "; ".join(map(_one_line, by_id.get("*", [])))
    in_doubt = not meaning and len(starred) > 1 and (len(starred) == len(authors) or not all(a["email"] for a in starred))
    if in_doubt or meaning and not re.search("correspond", meaning, re.IGNORECASE):
        leave_out([("*", meaning or ", ".join(a["name"] for a in starred))])
        starred, meaning = [], ""
    others = [a for a in starred if a["corresponding"] is None]
    if not starred:  # the first author with an address, in doubt only if no other one has an address
        others = [a for a in authors if a["email"] and a["corresponding"] is None]
        others = [] if in_doubt and len(others) > 1 else others[:1]
    _mark_corresponding(meta, authors, others, is_one, meaning)
    has_credit = any(_CREDIT_ROLE.search(role) for a in authors for role in a["roles"])
    for a in authors:
        if not has_credit:
            leave_out(("role", role) for role in a["roles"])
        a["roles"] = ", ".join(a["roles"]) if has_credit else ""
    if unknown:
        log.warning("entries at an author or an affiliation that are not printed: %s", "; ".join(
            f"{name}: {', '.join(values[:3])}" + (f" and {len(values) - 3} more" if values[3:] else "") for name, values in unknown.items()))
    return authors


def _label(text: str, prefix: str) -> str:
    """Return the name of a Quarto label: "energy" for "{#eq-energy}"."""
    match = re.search(r"\{(?:[^{}]*\s)?#" + prefix + f"-({KEY})", text)
    return match.group(1) if match else ""


def _begins_table(lines: list[str], i: int) -> bool:
    """Whether a table begins with the line i: the line below its headings is "|---|---|"."""
    return lines[i].lstrip().startswith("|") and any(_BELOW_HEADINGS.fullmatch(line.strip()) for line in lines[i:i + 2])


def _goes_on(lines: list[str], i: int) -> bool:
    """Whether the line i goes on with the paragraph above it: it is not blank and starts no other block."""
    line = lines[i].strip()
    return not (not line or line.startswith(("#", "| ", "$$", "![", ":::", _CODE)) or _PAGE_BREAK.fullmatch(line)
                or _DASHES.fullmatch(line) or _begins_table(lines, i))


def _figures(text: str) -> list[Block]:
    """The pictures of a text that holds nothing else, such as two that stand side by side."""
    found, end = [], 0
    while m := _FIGURE.match(text, end):
        found.append(Block(type="figure", caption=m[1], path=m[2], size=dict(_SIZE.findall(m[3] or "")),
                           label=_label(m[3] or "", "fig")))
        end = m.end()
    return found if text[end:] in ("", "\\") else []


def _name_inside(blocks: list[Block], begin: int, parted: int, attributes: str) -> str:
    """Give the label and the caption of "::: {#fig-pile}" or "::: {#tbl-soil}" to what stands in it, and return a label
    that nothing in it can have.

    As in Quarto the last paragraph is the caption, but not the end of a block inside it (`parted`, or a line "</div>"). Pictures
    without captions are one figure, and the last one has its number.
    """
    for kind, prefix, place in (("figure", "fig", -1), ("table", "tbl", 0)):
        if not (label := _label(attributes, prefix)):
            continue
        inside = [block for block in blocks[begin:] if block.type == kind]
        if not inside or inside[place].label or len(inside) > 1 and any(other.caption or other.label for other in inside):
            return "" if label in [other.label for other in inside] else f"{prefix}-{label}"
        block, last = inside[place], blocks[-1]
        block.label = label
        if (not block.caption and last.type == "paragraph" and parted < len(blocks) and not re.fullmatch(r"</\w+>", last.text)
                and (len(inside) == 1 or kind == "table" or blocks[-2] is block)):
            block.caption = re.sub(rf"\s*{ATTRIBUTES}$", "", blocks.pop().text)
    return ""


def _is_open(text: str) -> bool:
    """Whether the braces behind a picture or a caption go on in the next line."""
    return text.count("{") > text.count("}")


def _equation_start(text: str) -> int:
    """Where a display equation begins inside a text, else -1."""
    return next((m.start() for m in _DISPLAY.finditer(text) if m["display"]), -1)


def formulas_in_line(text: str) -> str:
    """A cell, a caption or a paragraph of a YAML file with its "$$...$$" as "$...$": it can hold no equation."""
    signs = [m.start() for m in _DISPLAY.finditer(text) if m["display"]] if "$$" in text else []
    for start, end in reversed(list(zip(signs[::2], signs[1::2]))):
        if latex := text[start + 2:end].strip():
            text = f"{text[:start]}${latex}${text[end + 2:]}"
    return text


def _equation(latex: str, after: str) -> tuple[Block, str]:
    """A display equation, and what follows its closing "$$" and its label.

    A sign that ends or goes on with the sentence stands in the equation, as in a printed paper.
    """
    behind = _BEHIND_EQUATION.match(after)
    latex = latex.strip() + (behind[1] or behind[3] or "")
    after = after[behind.end():].strip()
    return (Block(type="equation", latex=latex, label=_label(behind[2] or "", "eq")),
            "" if after == "\\" else after)  # a backslash at the end of the line is a line break


def _paragraph(first: Block, lines: list[str], i: int, in_list: bool) -> tuple[list[Block], int]:
    """A paragraph or list item that goes on with line i, and the display equations inside it.

    As in Pandoc, an equation ends before a blank line: a "$$" without a second one is text.
    Return the blocks and the number of the line behind them.
    """
    blocks, block, equations = [], first, True
    while True:
        start = _equation_start(block.text) if equations and "$$" in block.text else -1
        if start >= 0:
            text, end = block.text, i
            if "$$" not in text[start + 2:]:
                text = text[:start + 2] + _TEX_COMMENT.sub("", text[start + 2:])
            while ("$$" not in text[start + 2:] and end < len(lines) and lines[end].strip()
                   and not (in_list and _LIST_ITEM.match(lines[end].strip()))):
                more, closing, behind = lines[end].strip().partition("$$")
                text += " " + _TEX_COMMENT.sub("", more) + closing + behind
                end += 1
            latex, closing, after = text[start + 2:].partition("$$")
            if closing and latex.strip():
                block.text, i = text[:start].rstrip(), end
                equation, after = _equation(latex, after)
                blocks += [block, equation] if block.text else [equation]
                block = Block(type="paragraph", text=after)
                if not after:
                    return blocks, i
                continue
            equations = False
        if i == len(lines) or not _goes_on(lines, i) or in_list and _LIST_ITEM.match(lines[i].strip()):
            return [*blocks, block], i
        if block.text.endswith("\\"):
            block.text = LINE_BREAK.sub(r"\1", block.text).rstrip()
        block.text += " " + lines[i].strip()
        i += 1


# Signs that no document can hold. They come with a text that was copied out of a PDF
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f]")


def read_text(path: Path) -> str:
    """Read a text file. It must be saved as UTF-8."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError(f"{path} is not saved as UTF-8. Save it again with this encoding ({e})") from e
    text = re.sub(r"[\x0b\x0c]", " ", text)  # a line break of Word, or the end of a page
    if found := _CONTROL.search(text):
        log.warning("%s: control characters are left out, the first one is in line %d", path,
                    text.count("\n", 0, found.start()) + 1)
    return _CONTROL.sub("", text)


class _Loader(yaml.SafeLoader):
    """Reads every value as the text that stands there: "No", 1:50, 3.10 and 04103 are no numbers for us.

    "!expr ...", the R code that Quarto takes in a header, is a text, too.
    """
    yaml_implicit_resolvers = {}

    @property
    def ESCAPE_REPLACEMENTS(self):
        r"""What a sign behind a backslash means in double quotes. In a formula, "$\theta$" is no tab and "heta"."""
        before = self.buffer[:self.pointer].rpartition("\n")[2].rpartition('"')[2]
        behind = self.buffer[self.pointer:].partition("\n")[0].partition('"')[0]
        if before.count("$") % 2 == 0 or "$" not in behind:
            return yaml.SafeLoader.ESCAPE_REPLACEMENTS
        return {**{sign: "\\" + sign for sign in string.ascii_letters + string.punctuation}, "\\": "\\", '"': '"'}

    def construct_mapping(self, node, deep=False):
        names = set()
        for name, _ in node.value:
            if str(name.value) in names:  # YAML would take the last one and drop the others
                raise yaml.constructor.ConstructorError(None, None, f'"{name.value}" stands there twice', name.start_mark)
            names.add(str(name.value))
        return super().construct_mapping(node, deep)


# "Null" is a text: the name of a model
_Loader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"(~|null|NULL|)$"), ["~", "n", "N", ""])
_Loader.add_implicit_resolver("tag:yaml.org,2002:merge", re.compile(r"<<$"), ["<"])
_Loader.add_constructor("!expr", lambda loader, node: str(node.value))


def read_yaml(text: str, source: str):
    """Read YAML. An error names the source and the line, and so does a warning if a value ends at " #2"."""
    text = COMMENT.sub(lambda m: "\n" * m.group().count("\n"), text)
    # YAML allows a tab between and behind the entries of a line, but PyYAML does not
    text = re.sub(r"(?<=\S)[ \t]*\t[ \t]*", " ", text)
    try:
        value = yaml.load(text, Loader=_Loader) or {}
        values = [token for token in yaml.scan(text, Loader=_Loader) if isinstance(token, yaml.ScalarToken)]
    except yaml.YAMLError as e:
        raise ValueError(f"{source} is not valid: {e}") from e
    for token in values:
        line = token.start_mark.line + 1
        if re.search(r"[\x00-\x08\x0b-\x1f]", token.value):
            raise ValueError(f"{source}, line {line}: a backslash has a meaning of its own in double quotes, "
                             f"write single quotes")
        if not token.style and (cut := re.match(r"[ ]+(#\d.*)", text[token.end_mark.index:])):
            log.warning('%s, line %d: YAML takes "%s" for a comment. Write the value in quotes', source, line, cut[1])
    return value


def split_frontmatter(path: Path) -> tuple[dict, str]:
    """Read a file and split it into its YAML header and the text below."""
    text = read_text(path)
    start = _ABOVE_HEADER.match(text).end()
    header = _FRONTMATTER.match(text, start)
    if not header:
        return {}, text
    # Empty lines stand for those above, so that an error message names the line of the file
    meta = read_yaml("\n" * (text.count("\n", 0, start) + 1) + header.group(1), f"The YAML header of {path}")
    if not isinstance(meta, dict):
        raise ValueError(f'The YAML header of {path} is not valid: write a name and a colon in front of each '
                         f'entry, such as "title: ...", not "{as_text(meta)[:60]}"')
    return meta, text[:start] + text[header.end():]


def _with_includes(text: str, path: Path, folder: Path, above: tuple[Path, ...] = ()) -> str:
    """Return the text of a file, with other files in the place of lines such as {{< include methods.qmd >}}.

    As in Quarto, a path begins in the folder of the manuscript. `above` are the files that led here.
    Notes are left out, and one line stands for each code block, as far to the right as its first line.
    """
    above = (*above, path.resolve())

    def included(name: str, line: str) -> str:
        name = name.lstrip("/")
        file = next((file for file in (folder / name, path.parent / name) if file.is_file()), None)
        if not file:
            raise ValueError(f'{path}: there is no file {folder / name} for the line "{line}"')
        if file.resolve() in above:
            raise ValueError(f'{path}: the line "{line}" leads back to a file that it is a part of')
        text = read_text(file)
        if not re.match(r"\s*---[ \t]*\n[ \t]*\n", text):  # a "---" above an empty line begins no header
            text = split_frontmatter(file)[1]
        return _with_includes(text, file, folder, above).strip("\n")

    lines: list[str] = []
    fence, chunk, indent = "", [], ""  # the signs that opened a code block, its lines and what stands in front of them
    for line in _NOTE.sub(lambda m: m["code"] or ("" if not m["between"] else _END_OF_LIST + "\n"), text).split("\n"):
        stripped = line.strip()
        if fence:
            if set(stripped) != {fence[0]} or len(stripped) < len(fence):
                chunk.append(line.rstrip().removeprefix(indent))
                continue
            fence = ""
            names = _child_documents(chunk)
            lines += [part for name in names for part in ("", included(name, chunk[0]), "")] if names else [
                indent + _CODE + _figure_of_code(chunk)]
        elif m := _FENCE.fullmatch(stripped):
            fence, chunk, indent = m[1] or m[2], [stripped], line[:len(line) - len(line.lstrip())]
        elif (m := _INCLUDE.fullmatch(stripped)) and m[2].lower().endswith(_TEXT_FILES):
            lines.append(included(m[2], stripped))
        else:
            lines.append(line)
    if fence:
        raise ValueError(f'{path}: no closing "{fence}" for the code block "{chunk[0]}"')
    return "\n".join(lines)


def _options(chunk: list[str]) -> str:
    """The options of a code block, such as {r, fig.cap="Loads"} or "#| fig-cap: Loads". "" if its code is not run."""
    options = " ".join([chunk[0], *(line.partition("|")[2] for line in chunk[1:] if line.lstrip().startswith(("#|", "%%|", "//|")))])
    return "" if re.search(r"\beval\s*[=:]\s*(?:FALSE|F|false|no)\b", options) else options


# Code that draws a figure or prints a table, in R and in Python, at the beginning of a line or behind a pipe. What is
# indented can stand in a function. And such code for another kind of document
_PIPE = r"[^\n#]*(?:%>%|\|>)[ \t]*"
_DRAWS = re.compile(rf"(?m)(?:^(?:(?=\S){_PIPE})?|(?:%>%|\|>)[ \t]*\n[ \t]*(?:{_PIPE})?)((?:" r"[\w.]+::)?(?:plot\w*|ggplot|qplot|hist|barplot|boxplot|kable|kbl|gt|flextable|as_flextable|huxtable"
                    r"|modelsummary|datasummary\w*|stargazer|tt|tbl_\w+|gtsummary|reactable|datatable|include_graphics|grViz"
                    r"|wrap_plots|plot_grid|ggarrange|grid\.arrange|pheatmap|Heatmap)\s*\(|plt\.show\(|(?:fig|ax\w*|df)\.(?:show|plot)\()[^\n]*")
_DRAWS_RAW = re.compile(r"\\begin\{(?:long|side)?(?:table|tabular|figure)|\\includegraphics|<(?:table|img|svg|iframe)\b|#figure\(")


def _figure_of_code(chunk: list[str]) -> str:
    """The label of the figure or table that a code block makes, else its first line or the one that draws. "" if none does.

    A block without braces is a text, such as a search string: its first line stands behind a second _CODE.
    """
    if not re.search(r"(?<!\{)\{\s*=?\w", chunk[0]):  # "```r" and "```{.r}"
        return _CODE + next(filter(None, chunk[1:]), "").strip()
    options = _options(chunk)
    label = re.search(r"(?:\blabel\s*[=:]\s*[\"']?|\{\w+[\s,]+)((?:fig|tbl)-[\w.:-]+)", options)
    draws = re.search(r"\b(?:fig|tbl|tab)[.-]cap\s*[=:]|^[`~]+\s*\{(?:mermaid|dot)\b", options)
    if label or draws:
        return label[1] if label else chunk[0]
    if chunk[0].lstrip("`~ ").startswith("{="):
        return chunk[0] if _DRAWS_RAW.search("\n".join(chunk[1:])) else ""
    code = "\n".join(line for line in chunk[1:] if not line.lstrip().startswith("#"))
    hidden = re.search(r"\b(?:include|output)\s*[=:]\s*(?:FALSE|F|false|no)\b|\b(?:results|fig\.show)\s*[=:]\s*[\"']?hide", options)
    line = None if hidden or not options else _DRAWS.search(code)
    return line[0].split("\n")[-1].strip()[:60] if line else ""


def _child_documents(chunk: list[str]) -> list[str]:
    """The files that knitr puts in the place of a code block: {r, child="methods.qmd"} or "#| child: methods.qmd"."""
    found = re.search(r"\bchild\s*[=:](.*)", _options(chunk))
    if not found:
        return []
    names = [first or second or third for first, second, third in re.findall(
        r"""\"([^\"]+)\"|'([^']+)'|([^\s\"'(),\[\]{}]+)""", found[1])]
    return [name for name in names if name.lower().endswith(_TEXT_FILES)]


def is_hidden(attributes: str, meta: dict | None = None) -> bool:
    """Whether a block with these attributes is not meant for a Word document, such as one for the web only.

    `meta` is the header: when-meta="draft.notes" asks whether its entry `notes` below `draft` is true.
    """
    if not re.search(r"\.content-(?:visible|hidden)\b", attributes):
        return bool(re.search(r"\.hidden(?![\w-])", attributes))

    def is_so(kind: str, value: str) -> bool:
        entry = meta
        for name in value.split("."):
            entry = entry.get(name) if isinstance(entry, dict) else None
        # A profile, for which others can ask, is not known here
        return value in ("docx", "word") if kind == "format" else kind == "meta" and entry in ("true", "True", "yes")

    # All conditions must hold
    holds = all(is_so(kind, value) == (word == "when") for word, kind, value in re.findall(
        r"\b(when|unless)-(\w+)\s*=\s*[\"']?([\w.:-]+)", attributes))
    return holds == (".content-hidden" in attributes)


def _for_word(lines: list[str], meta: dict) -> list[str]:
    """Leave out the blocks ":::" that are not meant for a Word document."""
    kept, left_out, depth = [], [], 0
    for line in lines:
        fence = re.match(r"\s*:{3,}\s*(.*?)[\s:]*$", line)
        if depth:
            depth += (1 if fence[1] else -1) if fence else 0
        elif fence and is_hidden(fence[1], meta):
            depth = 1
            left_out.append(line.strip())
        else:
            kept.append(line)
    if asked := [line for line in left_out if re.search(r"\b(when|unless)-(meta|profile)", line)]:
        log.warning("left out, because the header does not ask for them: %d blocks, the first one begins with %s",
                    len(asked), asked[0])
    if left_out:
        log.info("not meant for Word and left out: %d blocks, the first one begins with %s", len(left_out), left_out[0])
    return kept


def _more_header(lines: list[str], i: int) -> tuple[dict, int]:
    """The YAML block that begins with the line i, and the line behind it. {} if it is a text between two rules.

    As in Pandoc, entries of the header can stand anywhere in the text, such as `nocite:` at its end.
    """
    end = next((n for n in range(i + 1, len(lines)) if lines[n].rstrip() in ("---", "...")), 0)
    if not end or not lines[i + 1].strip():
        return {}, i
    try:
        block = read_yaml("\n".join(lines[i + 1:end]), "")
    except ValueError:
        return {}, i
    return (block, end + 1) if isinstance(block, dict) else ({}, i)


def parse_qmd(qmd_path: Path) -> tuple[dict, list[Block]]:
    meta, body = split_frontmatter(qmd_path)
    body = _with_includes(body, qmd_path, qmd_path.parent)
    # The data of a picture that is stored in the text. Word hangs at such a long word
    body = re.sub(r"(?<=;base64,)[A-Za-z0-9+/=]{99,}", "\u2026", body)

    blocks: list[Block] = []
    lines = _for_word(body.split("\n"), meta)
    i = 0
    table_lines: list[str] = []
    above = ("", "")  # the caption and label in front of the next table
    parted = -1  # the number of blocks in front of the last code block or ":::"
    in_list = False  # in a list, the next item needs no blank line in front of it
    counts: dict[int, tuple[str, int]] = {}  # for each indentation in a list the sign and the number of the last item
    blank = True  # whether the line above is blank or ends another block
    open_blocks: list[str] = []  # the first lines of the blocks ":::" that the line stands in
    begins: list[int] = []  # and the number of blocks in front of each
    unnamed: list[str] = []  # their labels that no figure and no table has
    boxes = 0
    drawn: list[str] = []  # the figures and tables that code would make
    typed: list[str] = []  # the first lines of code blocks that are texts

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        blank = blank or bool(table_lines) and not stripped.startswith("|")
        if stripped == _END_OF_LIST:
            in_list, stripped = False, ""
        if blank and stripped == "---":
            more, i = _more_header(lines, i)
            if more:
                log.info("read as entries of the header: %s", ", ".join(map(str, more)))
                if "nocite" in more and "nocite" in meta:
                    meta["nocite"] = f"{as_text(meta['nocite'])} {as_text(more['nocite'])}"
                meta = {**more, **meta}  # what the paper begins with has the last word
                continue
        if _DASHES.fullmatch(stripped) or blank and _RULE.fullmatch(stripped):
            stripped = ""  # nothing of it is printed
        item = _LIST_ITEM.match(stripped)
        if item:
            counts = counts if in_list else {}
            in_list = True
        elif blank and stripped and not line[0].isspace():  # an indented line still belongs to the list
            in_list = False
        underlined = (not "".join(lines[max(i - 1, 0):i]).strip() and not item and len(stripped) < 200 and i + 1 < len(lines)
                      and re.fullmatch(r"={3,}|-{3,}", lines[i + 1].strip()) and _goes_on(lines, i)
                      and not re.search(r"\S {2,}\S", stripped) and not _TABLE_CAPTION.match(stripped))
        blank = not stripped

        # Any other line ends a table
        if table_lines and not stripped.startswith("|"):
            blocks.append(_parse_table(table_lines, above))
            table_lines, above = [], ("", "")

        if stripped.startswith((_CODE, ":::")):
            blank = True

        # Blank line
        if not stripped:
            i += 1
            continue

        if _PAGE_BREAK.fullmatch(stripped):
            if blocks and blocks[-1].type != "page_break":
                blocks.append(Block(type="page_break"))
            i += 1
            continue

        # Heading: "## Text {#sec-label}", or a line with "=====" or "-----" below it
        if underlined:
            line = f"{'#' if lines[i + 1].strip()[0] == '=' else '##'} {stripped}"
        if m := _HEADING.fullmatch(line):
            attributes = m[3] or ""
            if m[2]:
                in_box = boxes if any(map(_NO_SECTIONS.search, open_blocks)) else 0
                numbered = not re.search(r"\.unnumbered\b|\{\s*-|\s-[\s}]", attributes) and not in_box
                blocks.append(Block(type="heading", text=m[2], level=len(m[1]), numbered=numbered, in_box=in_box,
                                    label=_label(attributes, "sec")))
            i += 2 if underlined else 1
            blank = True
            continue

        if stripped.startswith(_CODE):
            (typed if stripped[1:2] == _CODE else drawn).extend(filter(None, [stripped.lstrip(_CODE)]))
            parted = len(blocks)
            i += 1
            continue

        # Display equation: $$...$$ on one line or over several, then optionally {#eq-label}
        if stripped.startswith("$$"):
            first = " ".join([stripped, *filter(None, map(str.strip, lines[i + 1:]))][:1 if stripped[2:] else 2])
            latex, closing, after = stripped[2:].partition("$$")
            if not closing:
                latex, gap = _TEX_COMMENT.sub("", latex), False
            while not closing:
                i += 1
                if i == len(lines):
                    raise ValueError(f'{qmd_path}: no closing "$$" for the equation "{first}"')
                if not lines[i].strip() and not gap:
                    gap = True
                    log.warning('a blank line in the equation "%s": is its closing "$$" missing?', first)
                more, closing, after = lines[i].strip().partition("$$")
                latex += " " + _TEX_COMMENT.sub("", more)
            equation, after = _equation(latex, after)
            if not _DEFINITIONS.fullmatch(equation.latex):
                blocks.append(equation)
            elif equation.latex:
                log.warning("definitions of LaTeX commands are not read: %s", equation.latex)
            i += 1
            if after:  # the words behind it are a paragraph, whatever they begin with
                more_blocks, i = _paragraph(Block(type="paragraph", text=after), lines, i, in_list)
                blocks += more_blocks
            continue

        # Figure: ![caption](path){#fig-label}. A long caption may go over several lines
        if stripped.startswith("!["):
            text, end = stripped, i + 1
            while (not (figures := _figures(text)) and end < len(lines)
                   and (_goes_on(lines, end) or _is_open(text) and lines[end].strip())):
                text += " " + lines[end].strip()
                end += 1
            if figures:
                blocks += figures
                i = end
                continue

        # Table row
        if table_lines and stripped.startswith("|") or _begins_table(lines, i):
            table_lines.append(stripped)
            i += 1
            continue
        if stripped.startswith("| ") and not stripped.endswith("|"):  # a line of its own, as in a verse
            stripped = stripped[2:].strip()

        # Table caption (: text {#tbl-label}), up to its label or a blank line. As in Pandoc, it
        # belongs to the table in front of it. If that one has a caption, or if a code block or
        # ":::" stands between them, it belongs to the table that follows
        if _TABLE_CAPTION.match(stripped):
            text, end = stripped, i + 1
            while end < len(lines) and lines[end].strip() and (_is_open(text) or not _label(text, "tbl") and _goes_on(
                    lines, end) and not _TABLE_CAPTION.match(lines[end].strip())):
                text += " " + lines[end].strip()
                end += 1
            caption = (re.sub(rf"\s*{ATTRIBUTES}$", "", _TABLE_CAPTION.sub("", text, count=1)),
                       _label(text, "tbl"))
            last = blocks[-1] if blocks else Block(type="")
            following = next((n for n in range(end, len(lines)) if lines[n].strip()), None)
            table_next = following is not None and _begins_table(lines, following)
            if (last.type == "table" and not (last.caption or last.label)
                    and not (table_next and parted == len(blocks))):
                last.caption, last.label = caption
                i = end
                continue
            if table_next:
                above = caption
                i = end
                continue

        # The lines ":::" are left out, "::: {#refs}" is the place of the reference list
        if refs := re.fullmatch(r":::+\s*\{[^}]*#refs\b.*|<div\b[^>]*\bid\s*=\s*[\"']?refs\b[^>]*>(\s*</div>)?", stripped):
            blocks.append(Block(type="references"))
            if stripped[0] == "<" and not refs[1] and "".join(lines[i + 1:i + 2]).strip() == "</div>":
                i += 1
        if fence := re.match(r":{3,}\s*(.*?)[\s:]*$", stripped):
            if fence[1]:
                boxes += not any(map(_NO_SECTIONS.search, open_blocks))  # what stands in a box belongs to it
                open_blocks.append(fence[1])
                begins.append(len(blocks))
                if title := re.search(r"\.callout-.*?\btitle\s*=\s*(?:\"([^\"]+)\"|'([^']+)')", fence[1]):
                    blocks.append(Block(type="heading", text=title[1] or title[2], level=4, numbered=False, in_box=boxes))
            elif open_blocks:
                attributes = open_blocks.pop()
                unnamed += filter(None, [_name_inside(blocks, begins.pop(), parted, attributes)])
                if _NO_SECTIONS.search(attributes) and blocks and blocks[-1].in_box:
                    blocks[-1].empty = True
            parted = len(blocks)
        if refs or fence:
            i += 1
            continue

        # Paragraph or list item (accumulate consecutive non-blank lines)
        if item:
            marker, indent = item.group(1), len(line) - len(line.lstrip())
            sign, last = counts.get(indent, ("", 0))
            counts = {n: count for n, count in counts.items() if n < indent}
            if marker[0].isdigit():  # "1. 1. 1." is 1, 2, 3
                number = max(int(marker[:-1]), last + 1 if marker[-1] == sign else 0)
                counts[indent] = (marker[-1], number)
                marker = f"{number}{marker[-1]}"
            else:
                marker = "\u2022"
            block = Block(type="list_item", text=item.group(2), label=marker)
        else:
            block = Block(type="paragraph", text=stripped)
        more_blocks, i = _paragraph(block, lines, i + 1, in_list)
        blocks += more_blocks

    if table_lines:
        blocks.append(_parse_table(table_lines, above))

    if not meta:
        log.warning('%s has no YAML header between two lines "---"', qmd_path)
    if drawn:
        log.warning("left out with the code that makes them: %d figures or tables, the first one is %s. "
                    "Save them as files and put these into the text", len(drawn), drawn[0])
    if unnamed:
        log.warning("%d blocks with a label have no number, so the next numbers differ from Quarto. They hold no picture (#fig-) or no "
                    "table (#tbl-) that can be read, one with a label of its own, or several with captions: %s", len(unnamed), ", ".join(unnamed))
    if typed:
        log.warning("left out: %d code blocks without a program that runs them, the first one begins with %s",
                    len(typed), typed[0][:80])
    if other := [block.text for block in blocks if re.match(r"\|.*\|$|\+[-=+:]+\+(\s|$)", block.text)
                 or re.search(r"(?<![\w-])(:?-{3,}:?(\s*\+\s*|\s+):?-{3,}|(?=[:-]{2}):?-+:?\s*\|\s*(?=[:-]{2}):?-+:?(?![\w-]))",
                              LITERAL.sub("x", block.text))]:
        log.warning('printed as text: %d tables or lines with "|". A table has a "|" at both ends of its rows and a line '
                    'such as "|---|---|" below its headings: %s', len(other), other[0][:80])
    for block in blocks:
        for text in (block.text, *block.headers, *(cell for row in block.rows for cell in row)):
            if picture := re.search(r"!\[.*?\]\(.{0,60}", LITERAL.sub("", text)):
                log.warning("a picture that does not stand alone is printed as text: %s", picture[0])

    return meta, blocks


def _cells(row: str) -> list[str]:
    """Split a table row. A "|" in a formula, in a code span or behind a backslash does not end the cell."""
    row = LITERAL.sub(lambda m: m.group().replace("|", "\x00"), row).replace("\\|", "\x00")
    # One "|" on each side is the border. A second one, as in "|| 2 |", is an empty cell
    return [c.strip().replace("\x00", "|") for c in row.strip().removeprefix("|").removesuffix("|").split("|")]


def _parse_table(lines: list[str], above: tuple[str, str]) -> Block:
    data_rows = []
    headers = []
    below = next(n for n, line in enumerate(lines) if _BELOW_HEADINGS.fullmatch(line))
    columns = len(_cells(lines[below].replace("+", "|")))
    for n, line in enumerate(lines):
        cells = _cells(line)
        if n == below or all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        columns = columns or len(cells)
        while len(cells) > columns and not cells[-1]:
            cells.pop()  # an empty cell too many, which Pandoc leaves out as well
        fault = f'the table has {columns} columns, but {len(cells)} cells in the row "{line}". Write '
        if len(cells) > columns:
            raise ValueError(rf'{fault}\| for a "|" inside a cell')
        if len(cells) < columns and any(" | " in m.group() for m in FORMULA.finditer(line)):
            fault += r"\$ for a dollar sign that is no formula"  # as in "| Cost ($) | More ($) |"
            if not headers:
                raise ValueError(fault)
            log.warning(fault)
        if headers:
            data_rows.append(cells)
        else:
            headers = cells + [""] * (columns - len(cells))
    return Block(type="table", headers=headers, rows=data_rows, caption=above[0], label=above[1])
