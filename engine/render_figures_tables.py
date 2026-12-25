"""
Generate a companion figures_and_tables.docx for each paper.

Each figure gets a full page with:
  - Figure number (bold, centered)
  - Image (full width)
  - Caption (italic)

Each table gets a full page with:
  - Table number (bold)
  - Booktabs-styled table
  - Caption (italic)

Usage:
    python engine/render_figures_tables.py sample
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from docx_engine import DocxBuilder, find_picture
from qmd_parser import authors_from_meta, parse_qmd, title_from_meta
from render_paper import inline_formatter, load_bib, take_sections

PAPERS_DIR = Path(__file__).parent.parent

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("fig_tables")


def render_figures_tables(paper_name: str) -> Path:
    paper_dir = PAPERS_DIR / paper_name
    qmd_path = paper_dir / "manuscript.qmd"
    meta, blocks = parse_qmd(qmd_path)
    own = take_sections(blocks)
    inline = inline_formatter(meta, own, blocks, load_bib(paper_dir, meta))

    title = title_from_meta(meta, paper_dir.name)
    found = {"figures": any(block.type == "figure" for block in blocks),
             "tables": any(block.type == "table" and block.headers for block in blocks)}
    found = " and ".join(name for name, there in found.items() if there)
    if not found:
        log.warning("%s: no figures and no tables, the document is empty", paper_name)
    b = DocxBuilder(
        title=f"Figures and Tables — {title}",
        authors=authors_from_meta(meta),
        running_header=f"Figures & Tables — {title[:55] + '...' if len(title) > 55 else title}",
        abstract=f"This companion document contains the {found} of the manuscript, presented at full page "
                 "width for review. Their numbers correspond to those cited in the main text." if found else "",
        contents=False,  # it would list headings, and there are none
    )

    fig_count = 0
    tbl_count = 0

    for block in blocks:
        if block.type == "figure":
            fig_count += 1
            if fig_count + tbl_count > 1:  # the first one stands on the page behind the title
                b.page_break()
            b.figure(find_picture(paper_dir, block.path), inline(block.caption), width=6.3,
                     numbered=block.numbered)

        elif block.type == "table" and block.headers:
            tbl_count += 1
            if fig_count + tbl_count > 1:
                b.page_break()
            b.table([inline(h) for h in block.headers],
                    [[inline(cell) for cell in row] for row in block.rows],
                    caption_text=inline(block.caption), numbered=block.numbered)

    out_dir = paper_dir / "_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "figures_and_tables.docx"
    b.save(out_path)
    log.info("%s: %d figures, %d tables → %s (%d bytes)",
             paper_name, fig_count, tbl_count, out_path.name, out_path.stat().st_size)
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("paper", nargs="?")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    if args.all:
        failed = 0
        for name in sorted(p.parent.name for p in PAPERS_DIR.glob("*/manuscript.qmd")):
            try:
                render_figures_tables(name)
            except Exception as e:
                log.error("FAILED %s: %s", name, e)
                failed += 1
        if failed:
            sys.exit(1)
    elif args.paper:
        try:
            render_figures_tables(args.paper)
        except (FileNotFoundError, ValueError) as e:
            sys.exit(str(e))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
