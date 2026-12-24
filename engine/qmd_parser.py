"""
Parse a Quarto manuscript.qmd into structured content blocks.

Returns a list of blocks that the DocxBuilder can consume directly.
The .qmd file remains the single source of truth for content;
this parser extracts structure without depending on Quarto.

Block types: 'heading', 'paragraph', 'list_item', 'table', 'equation', 'figure'
"""
from __future__ import annotations

import re
import yaml
from dataclasses import dataclass, field
from pathlib import Path

# YAML header: from a "---" on the first line to the next line that is only "---" or "..."
_FRONTMATTER = re.compile(r"---[ \t]*\n((?:.*\n)*?)(?:---|\.\.\.)[ \t]*(?:\n|$)")
_LIST_ITEM = re.compile(r"([-*+]|\d+[.)])\s+(.+)")

# Inline formula, with the rules of Pandoc: no space inside the dollar signs and no digit after
# them, so that "between $5 and $10" stays text. Only a single command or sign, as in "$\pm$5",
# may stand before a digit. A dollar sign can also be written as \$.
FORMULA = re.compile(r"(?<!\\)\$(?=\S)((?:\\[A-Za-z]+|[<>=~])(?=\$\d)|(?:\\.|[^$\\])+?(?<=\S)(?=\$(?!\d)))\$")


@dataclass
class Block:
    type: str
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    path: str = ""
    caption: str = ""
    label: str = ""
    latex: str = ""
    numbered: bool = True


def authors_from_meta(meta: dict) -> list[dict]:
    """Author dicts for DocxBuilder from the YAML `author:` entry, a list or a single author."""
    authors = []
    listed = meta.get("author") or []
    for a in listed if isinstance(listed, list) else [listed]:
        if isinstance(a, dict):
            email = a.get("email", "")
            authors.append({"name": a.get("name", ""), "affiliation": a.get("affiliation", ""),
                            "email": email, "corresponding": bool(email)})
        elif isinstance(a, str):
            authors.append({"name": a, "affiliation": ""})
    return authors


def _label(text: str, prefix: str) -> str:
    """Return the name of a Quarto label: "energy" for "{#eq-energy}"."""
    match = re.search(r"\{#" + prefix + r"-([\w-]+)", text)
    return match.group(1) if match else ""


def split_frontmatter(path: Path) -> tuple[dict, str]:
    """Read a file and split it into its YAML header and the text below."""
    text = path.read_text(encoding="utf-8-sig")
    header = _FRONTMATTER.match(text)
    if not header:
        return {}, text
    try:
        # "\n" stands for the first line, so that an error message names the line of the file
        return yaml.safe_load("\n" + header.group(1)) or {}, text[header.end():]
    except yaml.YAMLError as e:
        raise ValueError(f"The YAML header of {path} is not valid: {e}") from e


def parse_qmd(qmd_path: Path) -> tuple[dict, list[Block]]:
    meta, body = split_frontmatter(qmd_path)

    # Comments are notes for the author, not part of the paper
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)

    blocks: list[Block] = []
    lines = body.split("\n")
    i = 0
    table_lines: list[str] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Any other line ends a table
        if table_lines and not stripped.startswith("|"):
            blocks.append(_parse_table(table_lines))
            table_lines = []

        # Blank line
        if not stripped:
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
            while i < len(lines):
                if lines[i].strip().startswith("```"):
                    break
                i += 1
            i += 1
            continue

        # Display equation: $$...$$ on one line or over several, then optionally {#eq-label}
        if stripped.startswith("$$"):
            first = stripped
            latex, closing, after = stripped[2:].partition("$$")
            while not closing:
                i += 1
                if i == len(lines):
                    raise ValueError(f'{qmd_path}: no closing "$$" for the equation "{first}"')
                more, closing, after = lines[i].strip().partition("$$")
                latex += " " + more
            blocks.append(Block(type="equation", latex=latex.strip(), label=_label(after, "eq")))
            # Words behind the closing "$$" start the next paragraph
            after = re.sub(r"\{[^}]*\}", "", after)
            if re.search(r"\w", after):
                lines.insert(i + 1, after)
            i += 1
            continue

        # Figure: ![caption](path){#fig-label}
        m = re.match(r'^!\[(.*?)\]\((.+?)\)(?:\{.*\})?\s*$', stripped)
        if m:
            blocks.append(Block(
                type="figure",
                caption=m.group(1),
                path=m.group(2),
                label=_label(stripped, "fig"),
            ))
            i += 1
            continue

        # Table row
        if stripped.startswith("|"):
            table_lines.append(stripped)
            i += 1
            continue

        # Table caption (: text {#tbl-label}), directly below the table or after a blank line
        if (re.match(r":(?!:)", stripped) and blocks and blocks[-1].type == "table"
                and not blocks[-1].caption):
            blocks[-1].caption = re.sub(r"\s*\{[^{}]*\}$", "", stripped[1:].strip())
            blocks[-1].label = _label(stripped, "tbl")
            i += 1
            continue

        # ::: refs block (skip)
        if stripped.startswith(":::"):
            i += 1
            continue

        # Paragraph or list item (accumulate consecutive non-blank lines)
        item = _LIST_ITEM.match(stripped)
        para_lines = [item.group(2) if item else stripped]
        i += 1
        while i < len(lines):
            s = lines[i].strip()
            if not s or s.startswith(("#", "|", "$$", "![", ":::", "```")):
                break
            if item and _LIST_ITEM.match(s):
                break
            para_lines.append(s)
            i += 1
        if item:
            marker = item.group(1) if item.group(1)[0].isdigit() else "\u2022"
            blocks.append(Block(type="list_item", text=" ".join(para_lines), label=marker))
        else:
            blocks.append(Block(type="paragraph", text=" ".join(para_lines)))

    if table_lines:
        blocks.append(_parse_table(table_lines))

    return meta, blocks


def _cells(row: str) -> list[str]:
    """Split a table row. A "|" in a formula or behind a backslash does not end the cell."""
    row = FORMULA.sub(lambda m: m.group().replace("|", "\x00"), row.strip("|"))
    return [c.strip().replace("\x00", "|") for c in row.replace("\\|", "\x00").split("|")]


def _parse_table(lines: list[str]) -> Block:
    data_rows = []
    headers = []
    for line in lines:
        cells = _cells(line)
        if all(set(c) <= {"-", ":", " "} for c in cells):
            continue
        if not headers:
            headers = cells
        elif len(cells) > len(headers):
            raise ValueError(f'more cells than columns in the table row "{line}"')
        else:
            data_rows.append(cells)
    return Block(type="table", headers=headers, rows=data_rows)
