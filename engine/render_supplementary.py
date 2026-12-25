"""
Generate supplementary material DOCX for a paper.

Reads supplementary content from manuscript.qmd YAML frontmatter
field `supplementary:` or from a separate supplementary.yaml:
`methods:` is a list of paragraphs, `tables:` a list of tables
with `caption:`, `headers:` and `rows:`.

Usage:
    python engine/render_supplementary.py sample
"""
from __future__ import annotations
import argparse, logging, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from docx_engine import DocxBuilder
from qmd_parser import Block, as_cell, as_list, as_text, authors_from_meta, parse_qmd, read_text, read_yaml, title_from_meta
from render_paper import drop_typed_numbers, inline_formatter, load_bib, take_sections, warn_of_code

PAPERS_DIR = Path(__file__).parent.parent
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("supplementary")

# What a paragraph below "methods:" can hold that is no text
_NO_TEXT = {"pictures": r"!\[[^\[\]]*\]\([^()]+\)", "headings": r"(?m)^ {0,3}#{1,6}\s.+", "rows of tables, which belong below tables:": r"(?m)^[ \t]*\|.+\|[ \t]*$"}
# Used where a paper has no content of its own
PLACEHOLDER = {"methods": ["[Supplementary methods and tables: write them in supplementary.yaml.]"]}


def _check(supp, source) -> None:
    """Stop with a message if the content does not have the form that is described above."""
    if not isinstance(supp, dict) or not {*supp} <= {"methods", "tables"}:
        found = "a list" if isinstance(supp, list) else f'"{supp}"'
        if isinstance(supp, dict):
            found = ", ".join(f'"{name}:"' for name in supp if name not in ("methods", "tables"))
        raise ValueError(f'{source}: write "methods:" and a list of paragraphs, "tables:" and a list of tables, '
                         f"not {found}")
    for table in as_list(supp.get("tables")):
        if isinstance(table, dict) and (unknown := {*table} - {"caption", "headers", "rows"}):
            raise ValueError(f'{source}: a table has "caption:", "headers:" and "rows:", not "{min(map(str, unknown))}:"')
        parts = [table.get(name) if isinstance(table, dict) else None for name in ("headers", "rows")]
        if not all(isinstance(part, list) for part in parts):
            raise ValueError(f'{source}: a table needs a list behind "headers:" and one behind "rows:", not {table}')
        for row in parts[1]:
            if not isinstance(row, list) or len(row) > len(parts[0]):
                raise ValueError(f"{source}: the row {row} does not fit the columns {parts[0]}")


def render_supplementary(paper_name: str) -> Path:
    paper_dir = PAPERS_DIR / paper_name
    meta, blocks = parse_qmd(paper_dir / "manuscript.qmd")
    own = take_sections(blocks)
    bib = load_bib(paper_dir, meta)
    inline = inline_formatter(meta, own, blocks, bib)
    in_manuscript = len(bib.get_cited_references()) if bib else 0
    title = title_from_meta(meta, paper_dir.name)

    supp, source = meta.get("supplementary"), paper_dir / "manuscript.qmd"
    if as_text(supp).lower() in ("", "no", "false"):
        source = paper_dir / "supplementary.yaml"
        supp = read_yaml(read_text(source), source) if source.exists() else None
    if supp:
        _check(supp, source)
    parts = {"methods": "extended methods", "tables": "supplementary tables"}
    parts = [words for name, words in parts.items() if supp and as_list(supp.get(name))]
    if not parts:
        log.warning("%s: the document holds a placeholder", f"no methods and no tables in {source}" if source.exists()
                    else f"no supplementary.yaml in {paper_dir}")
        supp = PLACEHOLDER

    b = DocxBuilder(
        title=f"Supplementary Material\n{title}",
        authors=authors_from_meta(meta),
        running_header="Supplementary Material",
        abstract=f"This document contains the {' and '.join(parts)} of the manuscript." if parts else "",
    )
    methods, tables = as_list(supp.get("methods")), as_list(supp.get("tables"))
    warn_of_code([*map(as_text, methods), *(as_text(part) for table in tables for part in table.values())])
    for name, pattern in _NO_TEXT.items():
        if found := [m[0] for text in methods for m in re.finditer(pattern, as_text(text))]:
            log.warning("printed as typed below methods:, which holds paragraphs only: %d %s, the first one is %s", len(found), name, found[0][:80])
    captions = [Block(type="table", caption=as_text(table.get("caption")), headers=table["headers"]) for table in tables]
    drop_typed_numbers(captions)  # "Table S1. ..."

    # Extended methods
    if methods:
        b.heading("Supplementary Methods", level=1)
        for text in methods:  # "$$...$$" is a formula in the line
            b.paragraph(inline(re.sub(r"\$\$\s*(.+?)\s*\$\$", r"$\1$", as_text(text), flags=re.DOTALL)))

    # Extended tables
    for i, tbl_data in enumerate(tables):
        if i or methods:
            b.page_break()
        b.table([inline(h) for h in tbl_data["headers"]],
                [[inline(as_cell(cell)) for cell in row] for row in tbl_data["rows"]],
                caption_text=inline(captions[i].caption))

    # The sources that only the supplement cites are not in the list of the manuscript
    if bib and (more := bib.get_cited_references()[in_manuscript:]):
        b.heading("References", level=1, numbered=False)
        b.references_list(more)

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "supplementary_material.docx"
    b.save(out_path)
    log.info("wrote %s (%d bytes)", out_path, out_path.stat().st_size)
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("paper")
    args = parser.parse_args()
    try:
        render_supplementary(args.paper)
    except (FileNotFoundError, ValueError) as e:
        sys.exit(str(e))

if __name__ == "__main__":
    main()
