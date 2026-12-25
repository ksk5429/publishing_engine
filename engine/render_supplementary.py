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
import argparse, logging, sys
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).parent))
from docx_engine import DocxBuilder
from qmd_parser import authors_from_meta, parse_qmd, title_from_meta
from render_paper import inline_formatter, load_bib, take_sections

PAPERS_DIR = Path(__file__).parent.parent
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("supplementary")

# Used where a paper has no content of its own
PLACEHOLDER = {"methods": ["[Supplementary methods and tables: write them in supplementary.yaml.]"]}


def render_supplementary(paper_name: str) -> Path:
    paper_dir = PAPERS_DIR / paper_name
    meta, blocks = parse_qmd(paper_dir / "manuscript.qmd")
    own = take_sections(blocks)
    bib = load_bib(paper_dir, meta)
    inline = inline_formatter(meta, own, blocks, bib)
    in_manuscript = len(bib.get_cited_references()) if bib else 0
    title = title_from_meta(meta, paper_dir.name)

    supp = meta.get("supplementary")
    if not supp and (paper_dir / "supplementary.yaml").exists():
        supp = yaml.safe_load((paper_dir / "supplementary.yaml").read_text(encoding="utf-8"))
    if not supp:
        log.warning("no supplementary.yaml in %s: the document holds a placeholder", paper_dir)
        supp = PLACEHOLDER

    b = DocxBuilder(
        title=f"Supplementary Material\n{title[:80]}",
        authors=authors_from_meta(meta),
        running_header="Supplementary Material",
        abstract="This document contains supplementary tables, extended methods, "
                 "and additional data supporting the main manuscript.",
    )

    # Extended methods
    methods = supp.get("methods") or []
    methods = [methods] if isinstance(methods, str) else methods
    if methods:
        b.heading("Supplementary Methods", level=1)
        for m in methods:
            b.paragraph(inline(m))

    # Extended tables
    tables = supp.get("tables") or []
    for i, tbl_data in enumerate(tables):
        if i or methods:
            b.page_break()
        b.table([inline(h) for h in tbl_data["headers"]],
                [[inline(cell) for cell in row] for row in tbl_data["rows"]],
                caption_text=inline(tbl_data.get("caption", "")))

    # The sources that only the supplement cites are not in the list of the manuscript
    if bib and (more := bib.get_cited_references()[in_manuscript:]):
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
    render_supplementary(args.paper)

if __name__ == "__main__":
    main()
