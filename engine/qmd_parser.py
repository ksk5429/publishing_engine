"""
Parse a Quarto manuscript.qmd into structured content blocks.

Returns a list of blocks that the DocxBuilder can consume directly.
The .qmd file remains the single source of truth for content;
this parser extracts structure without depending on Quarto.

Block types: 'yaml', 'heading', 'paragraph', 'table', 'equation',
             'figure', 'list_item', 'blank'
"""
from __future__ import annotations

import re
import yaml
from dataclasses import dataclass, field
from pathlib import Path

# YAML header: from a "---" on the first line to the next line that is only "---" or "..."
_FRONTMATTER = re.compile(r"---[ \t]*\n((?:.*\n)*?)(?:---|\.\.\.)[ \t]*(?:\n|$)")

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

    blocks: list[Block] = []
    lines = body.split("\n")
    i = 0
    in_table = False
    table_lines: list[str] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Blank line
        if not stripped:
            if in_table and table_lines:
                blocks.append(_parse_table(table_lines))
                table_lines = []
                in_table = False
            i += 1
            continue

        # Heading
        m = re.match(r'^(#{1,3})\s+(.+?)(?:\s*\{.*\})?\s*$', line)
        if m:
            if in_table and table_lines:
                blocks.append(_parse_table(table_lines))
                table_lines = []
                in_table = False
            level = len(m.group(1))
            text_h = m.group(2).strip()
            numbered = "{.unnumbered}" not in line
            blocks.append(Block(type="heading", text=text_h, level=level, numbered=numbered))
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

        # Display equation ($$...$$)
        if stripped.startswith("$$"):
            # Check for single-line equation: $$equation$$ or $$equation$$ {#eq-label}
            rest = stripped[2:]
            close_idx = rest.find("$$")
            if close_idx >= 0:
                # Single-line: $$content$$ optionally followed by {#eq-label}
                latex = rest[:close_idx].strip()
                after = rest[close_idx + 2:].strip()
                label_match = re.search(r'\{#eq-(\w+)\}', after)
                label = label_match.group(1) if label_match else ""
                blocks.append(Block(type="equation", latex=latex, label=label))
                i += 1
                continue
            # Multi-line: opening $$ on its own line
            eq_lines = [rest] if rest.strip() else []
            i += 1
            while i < len(lines):
                line_s = lines[i].strip()
                if line_s.startswith("$$") or line_s.endswith("$$"):
                    # Found closing $$
                    before_close = line_s.replace("$$", "").strip()
                    if before_close:
                        eq_lines.append(before_close)
                    label_match = re.search(r'\{#eq-(\w+)\}', lines[i])
                    label = label_match.group(1) if label_match else ""
                    break
                eq_lines.append(line_s)
                i += 1
            latex = " ".join(eq_lines).strip()
            # Safety: if latex is too long, it captured prose — truncate
            if len(latex) > 500:
                latex = latex[:200]
            blocks.append(Block(type="equation", latex=latex, label=label))
            i += 1
            continue

        # Figure: ![caption](path){#fig-label}
        m = re.match(r'^!\[(.+?)\]\((.+?)\)(?:\{.*\})?\s*$', stripped)
        if m:
            blocks.append(Block(
                type="figure",
                caption=m.group(1),
                path=m.group(2),
            ))
            i += 1
            continue

        # Table row
        if stripped.startswith("|"):
            in_table = True
            table_lines.append(stripped)
            i += 1
            continue

        # Table caption (: text {#tbl-label})
        if stripped.startswith(":") and not stripped.startswith(":::"):
            if in_table and table_lines:
                tbl_block = _parse_table(table_lines)
                tbl_block.caption = stripped.lstrip(": ").split("{")[0].strip()
                blocks.append(tbl_block)
                table_lines = []
                in_table = False
            i += 1
            continue

        # ::: refs block (skip)
        if stripped.startswith(":::"):
            i += 1
            continue

        # Regular paragraph (accumulate consecutive non-blank lines)
        if in_table and table_lines:
            blocks.append(_parse_table(table_lines))
            table_lines = []
            in_table = False

        para_lines = [stripped]
        i += 1
        while i < len(lines):
            s = lines[i].strip()
            if not s or s.startswith("#") or s.startswith("|") or s.startswith("$$") or s.startswith("!["):
                break
            para_lines.append(s)
            i += 1
        blocks.append(Block(type="paragraph", text=" ".join(para_lines)))

    if in_table and table_lines:
        blocks.append(_parse_table(table_lines))

    return meta, blocks


def _parse_table(lines: list[str]) -> Block:
    data_rows = []
    headers = []
    for line in lines:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= {"-", ":", " "} for c in cells):
            continue
        if not headers:
            headers = cells
        else:
            data_rows.append(cells)
    return Block(type="table", headers=headers, rows=data_rows)
