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
# A line that stands for the text of another file
_INCLUDE = re.compile(r"\{\{<\s*include\s+([\"']?)(.+?)\1\s*>\}\}")
_TEXT_FILES = (".qmd", ".md", ".rmd", ".markdown", ".txt")
# A note for the author, not part of the paper
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# Alone in a line: a page break, and what Pandoc prints as a line or as an empty line
_PAGE_BREAK = re.compile(r"\\(?:newpage|pagebreak|clearpage)(?:\{\}|\[\d\])?|\{\{<\s*pagebreak\s*>\}\}")
_RULE = re.compile(r"([-*_])(?: *\1){2,}|\\")
# A figure stands alone: behind its path there is nothing but its label. The path may hold "(1)"
_FIGURE = re.compile(r"!\[((?:(?!!\[).)*)\]\(((?:[^()]|\([^()]*\))+)\)(\{.*\})?")
_SIZE = re.compile(r"""(?<![\w-])(width|height)\s*=\s*["']?\s*([\d.]+\s*(?:%|[A-Za-z]*))""")

# Inline formula, with the rules of Pandoc: no space inside the dollar signs and no digit after
# them, so that "between $5 and $10" stays text. Only a single command or sign, as in "$\pm$5",
# may stand before a digit. A dollar sign can also be written as \$.
FORMULA = re.compile(r"(?<!\\)\$(?=\S)((?:\\[A-Za-z]+|[<>=~])(?=\$\d)|(?:\\.|[^$\\])+?(?<=\S)(?=\$(?!\d)))\$")
# A formula or a code span: a "|" does not end a table cell in it, and a "*" is no Markdown
LITERAL = re.compile(FORMULA.pattern + r"|(?<!`)(?P<ticks>`+)(?!`)(?P<code>.+?)(?<!`)(?P=ticks)(?!`)")
# The same, or the "$$" of a display equation where it is no part of them
_DISPLAY = re.compile(LITERAL.pattern + r"|\\.|(?P<display>\$\$)")
# Directly behind the closing "$$": its label, and in front of it or behind it a sign such as a full stop
_BEHIND_EQUATION = re.compile(r"\s*([.,;:](?=\s|\{|$))?\s*(\{[^{}]*\})?\s*([.,;:](?!\S))?")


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
_CREDIT_ROLE = re.compile(r"conceptuali|curation|analys|acquisition|investigat|methodolog|administrat|resources"
                          r"|software|supervis|validat|visuali|writing|draft|edit(ing)?\b|review", re.IGNORECASE)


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
        if value and re.fullmatch(r"(is)?correspond(ing|ence)(author)?", name):
            return value.lower() not in ("false", "no", "off", "0"), value if "@" in value else ""
    noted = re.match(r"\W*corresponding author\b", as_text(author.get("note")), re.IGNORECASE)
    return (True if noted else None), ""


def _roles(author: dict) -> str:
    """The CRediT roles of an author, such as "software, writing (lead)"."""
    roles = []
    for role in as_list(author.get("roles") or author.get("role")):
        for name, degree in role.items() if isinstance(role, dict) else [(role, "")]:
            roles.append(f"{_line(name)} ({_line(degree)})" if degree else _line(name))
    roles = ", ".join(role for role in roles if role)
    return roles if _CREDIT_ROLE.search(roles) else ""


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
    if shared and not any(given):
        if len(shared) == 1 or len(listed) == 1:
            given = [shared] * len(listed)
        else:
            log.warning("no author names one of the affiliations in the header: %s",
                        _one_line(shared[0]) if isinstance(shared[0], dict) else shared[0])
    by_id: dict[str, list[dict]] = {}  # the affiliations with this id. A second author can have the id alone
    places = [place for places in (shared, *given) for place in places if isinstance(place, dict) and _one_line(place)]
    for place in sorted(places, key=lambda place: not _has_name(place)):  # "ref: uni" with a department is no other one
        for key in (str(place[name]) for name in _IDS if place.get(name)):
            known = by_id.setdefault(key, [place])
            if _has_name(place) and _one_line(place) not in map(_one_line, known):
                known.append(place)
    if not by_id:  # then "affiliation: 2" is the second one
        by_id = {str(i): [place if isinstance(place, dict) else {"name": place}] for i, place in enumerate(shared, 1)}

    def named(place) -> list[dict]:
        """The affiliations that an entry names by their ids, else the entry itself."""
        own = {}
        if isinstance(place, dict):
            key = place.get("ref") or place.get("id")
            if _has_name(place) or not key:
                return [place]
            keys, own = [str(key)], {name: value for name, value in place.items() if value}
        else:  # "1,2" or "1,*", where the star means something else
            whole = place.strip(" *")
            keys = [whole] if whole in by_id else [key for key in re.split(r"[\s*]*,[\s*]*", whole) if key]
            if not (all(key in by_id or len(key) < 3 for key in keys) and any(key in by_id for key in keys)
                    or all(key.isdigit() for key in keys)):
                return [{"name": place}]
        for key in keys:
            if len(by_id.get(key, [])) > 1:
                log.warning('several affiliations have the id "%s", the first one is printed: %s', key,
                            "; ".join(map(_one_line, by_id[key])))
        return [{**(by_id[key][0] if key in by_id else {"ref": key}), **own} for key in keys]

    authors = []
    unknown = {}  # entries of an affiliation that are not printed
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
            unknown.update({key: value for key, value in entry.items() if value and key not in (*_AFFILIATION, *_BESIDE_PLACE)})
        if place not in (*places, {}):
            unknown.update(place)
        corresponding, address = _corresponding(a)
        authors.append({"name": name, "affiliation": [line for line in map(_one_line, entries) if line],
                        "email": _line(a.get("email")) or address, "corresponding": corresponding, "roles": _roles(a)})
    if unknown:
        log.warning("entries at an author or an affiliation that are not printed: %s",
                    "; ".join(f"{key}: {_line(value)}" for key, value in unknown.items()))
    # If the header names no corresponding author, it is the first one with an address
    if not any(a["corresponding"] for a in authors):
        for a in authors:
            if a["email"] and a["corresponding"] is None:
                a["corresponding"] = True
                break
    return authors


def _label(text: str, prefix: str) -> str:
    """Return the name of a Quarto label: "energy" for "{#eq-energy}"."""
    match = re.search(r"\{#" + prefix + r"-([\w-]+)", text)
    return match.group(1) if match else ""


def _goes_on(line: str) -> bool:
    """Whether a line goes on with the paragraph above it: it is not blank and starts no other block."""
    line = line.strip()
    return not (line == "" or line.startswith(("#", "|", "$$", "![", ":::", "```")) or _PAGE_BREAK.fullmatch(line))


def _equation_start(text: str) -> int:
    """Where a display equation begins inside a text, else -1."""
    return next((m.start() for m in _DISPLAY.finditer(text) if m["display"]), -1)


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
            while "$$" not in text[start + 2:] and end < len(lines) and lines[end].strip():
                text += " " + lines[end].strip()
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
        if i == len(lines) or not _goes_on(lines[i]) or in_list and _LIST_ITEM.match(lines[i].strip()):
            return [*blocks, block], i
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
    text = _COMMENT.sub(lambda m: "\n" * m.group().count("\n"), text)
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
    """
    text = _COMMENT.sub("", text)
    lines, code, above = [], False, (*above, path.resolve())
    for line in text.split("\n"):
        code = code != line.strip().startswith("```")
        m = None if code else _INCLUDE.fullmatch(line.strip())
        if m and m[2].lower().endswith(_TEXT_FILES):
            name = m[2].lstrip("/")
            file = next((file for file in (folder / name, path.parent / name) if file.is_file()), None)
            if not file:
                raise ValueError(f'{path}: there is no file {folder / name} for the line "{line.strip()}"')
            if file.resolve() in above:
                raise ValueError(f'{path}: the line "{line.strip()}" leads back to a file that it is a part of')
            line = _with_includes(split_frontmatter(file)[1], file, folder, above).strip("\n")
        lines.append(line)
    return "\n".join(lines)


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
    lines = body.split("\n")
    i = 0
    table_lines: list[str] = []
    above = ("", "")  # the caption and label in front of the next table
    parted = -1  # the number of blocks in front of the last code block or ":::"
    in_list = False  # in a list, the next item needs no blank line in front of it
    blank = True  # whether the line above is blank

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if blank and stripped == "---":
            more, i = _more_header(lines, i)
            if more:
                log.info("read as entries of the header: %s", ", ".join(map(str, more)))
                if "nocite" in more and "nocite" in meta:
                    meta["nocite"] = f"{as_text(meta['nocite'])} {as_text(more['nocite'])}"
                meta = {**more, **meta}  # what the paper begins with has the last word
                continue
        if blank and _RULE.fullmatch(stripped) and not "".join(lines[i + 1:i + 2]).strip():
            stripped = ""  # nothing of it is printed
        item = _LIST_ITEM.match(stripped)
        if item:
            in_list = True
        elif blank and stripped and not line[0].isspace():  # an indented line still belongs to the list
            in_list = False
        blank = not stripped

        # Any other line ends a table
        if table_lines and not stripped.startswith("|"):
            blocks.append(_parse_table(table_lines, above))
            table_lines, above = [], ("", "")

        if stripped.startswith(("```", ":::")):
            parted = len(blocks)

        # Blank line
        if not stripped:
            i += 1
            continue

        if _PAGE_BREAK.fullmatch(stripped):
            if blocks and blocks[-1].type != "page_break":
                blocks.append(Block(type="page_break"))
            i += 1
            continue

        # Heading
        m = re.match(r'^(#{1,6})\s+(.+?)(?:\s*\{[^{}]*\})?\s*$', line)
        if m:
            level = len(m.group(1))
            text_h = m.group(2).strip()
            numbered = not re.search(r"\{[^{}]*\.unnumbered\b|\{-\}", line)
            blocks.append(Block(type="heading", text=text_h, level=level, numbered=numbered,
                                label=_label(line, "sec")))
            i += 1
            continue

        # Skip code blocks (```...```)
        if stripped.startswith("```"):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                i += 1
            if i == len(lines):
                raise ValueError(f'{qmd_path}: no closing "```" for the code block "{stripped}"')
            i += 1
            blank = True
            continue

        # Display equation: $$...$$ on one line or over several, then optionally {#eq-label}
        if stripped.startswith("$$"):
            first = stripped
            latex, closing, after = stripped[2:].partition("$$")
            while not closing:
                i += 1
                if i == len(lines):
                    raise ValueError(f'{qmd_path}: no closing "$$" for the equation "{first}"')
                if not lines[i].strip():
                    log.warning('a blank line in the equation "%s": is its closing "$$" missing?', first)
                more, closing, after = lines[i].strip().partition("$$")
                latex += " " + more
            equation, after = _equation(latex, after)
            blocks.append(equation)
            i += 1
            if after:  # the words behind it are a paragraph, whatever they begin with
                more_blocks, i = _paragraph(Block(type="paragraph", text=after), lines, i, in_list)
                blocks += more_blocks
            continue

        # Figure: ![caption](path){#fig-label}. A long caption may go over several lines
        if stripped.startswith("!["):
            text, end = stripped, i + 1
            while not (m := _FIGURE.fullmatch(text)) and end < len(lines) and _goes_on(lines[end]):
                text += " " + lines[end].strip()
                end += 1
            if m:
                blocks.append(Block(
                    type="figure",
                    caption=m.group(1),
                    path=m.group(2),
                    size=dict(_SIZE.findall(m.group(3) or "")),
                    label=_label(text, "fig"),
                ))
                i = end
                continue

        # Table row
        if stripped.startswith("|"):
            table_lines.append(stripped)
            i += 1
            continue

        # Table caption (: text {#tbl-label}), up to its label or a blank line. As in Pandoc, it
        # belongs to the table in front of it. If that one has a caption, or if a code block or
        # ":::" stands between them, it belongs to the table that follows
        if _TABLE_CAPTION.match(stripped):
            text, end = stripped, i + 1
            while (not _label(text, "tbl") and end < len(lines) and _goes_on(lines[end])
                   and not _TABLE_CAPTION.match(lines[end].strip())):
                text += " " + lines[end].strip()
                end += 1
            caption = (re.sub(r"\s*\{[^{}]*\}$", "", _TABLE_CAPTION.sub("", text, count=1)),
                       _label(text, "tbl"))
            last = blocks[-1] if blocks else Block(type="")
            table_next = next((s.strip() for s in lines[end:] if s.strip()), "").startswith("|")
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
        if re.fullmatch(r":::+\s*\{[^}]*#refs\b.*|<div\s+id\s*=\s*[\"']?refs[\"']?\s*>(\s*</div>)?", stripped):
            blocks.append(Block(type="references"))
            i += 1
            continue
        if stripped.startswith(":::"):
            i += 1
            continue

        # Paragraph or list item (accumulate consecutive non-blank lines)
        if item:
            marker = item.group(1) if item.group(1)[0].isdigit() else "\u2022"
            block = Block(type="list_item", text=item.group(2), label=marker)
        else:
            block = Block(type="paragraph", text=stripped)
        more_blocks, i = _paragraph(block, lines, i + 1, in_list)
        blocks += more_blocks

    if table_lines:
        blocks.append(_parse_table(table_lines, above))

    if not meta:
        log.warning('%s has no YAML header between two lines "---"', qmd_path)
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
    columns = len(_cells(lines[1])) if len(lines) > 1 and set(lines[1]) <= set("|-: ") else 0
    for line in lines:
        cells = _cells(line)
        if all(set(c) <= {"-", ":", " "} for c in cells):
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
