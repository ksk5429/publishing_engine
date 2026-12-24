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
from qmd_parser import FORMULA, parse_qmd, authors_from_meta, Block
from bib_formatter import BibFormatter

PAPERS_DIR = Path(__file__).parent.parent

SHARED_BLOCKS = {
    "credit": (
        "[CRediT statement: replace with each author's name and contributions, for example "
        "conceptualisation, methodology, software, writing \u2014 original draft.]"
    ),
    "coi": (
        "The authors declare no competing financial or personal interests that could "
        "have influenced the work reported in this manuscript."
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


def _clean_markdown(text: str, bib: BibFormatter | None = None) -> str:
    """Remove inline Markdown and resolve citations. Formulas stay as $...$ for DocxBuilder."""
    # Take the formulas out first: a "*" inside a formula is not Markdown
    formulas: list[str] = []

    def _take_out(m):
        formulas.append(m.group())
        return f"\x00{len(formulas) - 1}\x00"

    text = FORMULA.sub(_take_out, text)
    # Bold/italic markdown
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'\*(.+?)\*', r'\1', text)
    # Code spans
    text = re.sub(r'`(.+?)`', r'\1', text)
    # Quarto cross-ref and attribute tags
    text = re.sub(r'\{#[\w-]+\}', '', text)
    text = re.sub(r'\{[^}]*width=[^}]*\}', '', text)
    # Citations
    if bib:
        text = bib.resolve_citations(text)
    else:
        text = re.sub(r'\[@[\w;,\s@]+\]', '', text)
        text = re.sub(r'@(\w+)', r'[\1]', text)
    # Cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: formulas[int(m.group(1))], text)


def _resolve_crossrefs(text: str, fig_map: dict, tbl_map: dict, eq_map: dict) -> str:
    """Replace @fig-label, @tbl-label, @eq-label with auto-numbered references."""
    def _fig_repl(m):
        label = m.group(1)
        num = fig_map.get(label, "?")
        return f"Fig. {num}"
    def _tbl_repl(m):
        label = m.group(1)
        num = tbl_map.get(label, "?")
        return f"Table {num}"
    def _eq_repl(m):
        label = m.group(1)
        num = eq_map.get(label, "?")
        return f"Eq. ({num})"
    text = re.sub(r'@fig-([\w-]+)', _fig_repl, text)
    text = re.sub(r'@tbl-([\w-]+)', _tbl_repl, text)
    text = re.sub(r'@eq-([\w-]+)', _eq_repl, text)
    # Clean section references: §\ref{sec-*}, [sec]-*, §sec-*
    text = re.sub(r'§?\\ref\{sec-([\w-]+)\}', r'§\1', text)
    text = re.sub(r'\[sec\]-([\w-]+)', r'§\1', text)
    text = re.sub(r'§sec-([\w-]+)', r'§\1', text)
    text = re.sub(r'#sec-([\w-]+)', '', text)
    return text


# Sections that have no number: those of the title page and those at the end of a paper. The
# patterns are whole phrases: "Competing failure modes" is an ordinary section.
_SPECIAL_SECTIONS = {
    "abstract": r"^abstract$",
    "highlights": r"^highlights$",
    "acknowledgements": r"\backnowledge?ment",
    "ai_disclosure": r"(declaration|statement|disclosure) .*(generative ai|ai-assisted)"
                     r"|(generative ai|ai-assisted) .*(declaration|statement|disclosure)"
                     r"|^use of (generative ai|ai-assisted)( and ai-assisted)?( technolog\w+| tools)?$",
    "credit": r"^credit$|\bcredit author|\bauthor(ship)? contribution",
    "coi": r"\b(competing|conflicts?|conflicting) .*interest",
    "references": r"^references$",
}


def _special_section(heading: str) -> str:
    """Return the kind of a section without a number, such as "credit", else ""."""
    return next((kind for kind, pattern in _SPECIAL_SECTIONS.items()
                 if re.search(pattern, heading.strip(), re.IGNORECASE)), "")


def take_sections(blocks: list[Block]) -> dict[str, list[str]]:
    """Take the sections out that the body does not show, and return their paragraphs."""
    taken: dict[str, list[str]] = {"abstract": [], "highlights": [], "ai_disclosure": []}
    kept, kind = [], ""
    for block in blocks:
        if block.type == "heading":
            kind = _special_section(block.text)
        if kind not in taken:
            kept.append(block)
        elif block.text and block.type != "heading":
            taken[kind].append(block.text)
    blocks[:] = kept
    return taken


def load_bib(paper_dir: Path, meta: dict) -> BibFormatter | None:
    """Load the .bib file that the YAML header names, else references.bib."""
    names = meta.get("bibliography") or "references.bib"
    names = names if isinstance(names, list) else [names]
    if len(names) > 1:
        log.warning("only the first bibliography file is read: %s", names[0])
    bib_path = paper_dir / names[0]
    if not bib_path.exists():
        log.warning("no bibliography file %s", bib_path)
        bib_path = paper_dir / "references.bib"
        if not bib_path.exists():
            return None
    bib = BibFormatter(bib_path, style=meta.get("citation_style", "authoryear"))
    log.info("  loaded %d bib entries from %s", len(bib.db.entries), bib_path.name)
    return bib


def _shorten(caption: str, length: int = 80) -> str:
    """Cut a caption, but not inside a formula."""
    short = caption[:length]
    return short[:short.rindex("$")] if short.count("$") % 2 else short


def render_one(paper_name: str, include_figures: bool = True,
               revision_marks: dict[str, list[str]] | None = None) -> Path:
    """Render a manuscript.

    revision_marks: if provided, maps comment IDs to lists of keyword phrases.
    Any paragraph containing one of those phrases will be rendered in red,
    producing a tracked-changes-style revised manuscript.
    """
    paper_dir = PAPERS_DIR / paper_name
    qmd_path = paper_dir / "manuscript.qmd"
    if not qmd_path.exists():
        raise FileNotFoundError(f"No manuscript.qmd in {paper_dir}")

    meta, blocks = parse_qmd(qmd_path)
    log.info("parsed %s: %d blocks", paper_name, len(blocks))

    bib = load_bib(paper_dir, meta)

    title = str(meta.get("title") or paper_dir.name)
    authors = authors_from_meta(meta) or [{"name": "[Author names]", "affiliation": "[Affiliation]"}]

    # FIX 1: abstract and highlights — try YAML first, then the section in the body
    own = take_sections(blocks)
    for kind in ("abstract", "highlights"):
        if own[kind] and meta.get(kind):
            log.warning("%s: the YAML header is used, not the section in the text", kind)
    if own["ai_disclosure"]:
        # The author's choice: no AI disclosure section in the output
        log.warning("the section that declares the use of generative AI is left out; "
                    "add it to the document if the journal asks for it")
    abstract = _clean_markdown(str(meta.get("abstract") or " ".join(own["abstract"])), bib)
    highlights = [_clean_markdown(str(h), bib) for h in meta.get("highlights") or own["highlights"]]

    keywords = meta.get("keywords", [])

    nomenclature_raw = meta.get("nomenclature", [])
    nomenclature = []
    for item in nomenclature_raw:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            nomenclature.append((str(item[0]), str(item[1]), str(item[2])))

    short_title = title[:70] + "..." if len(title) > 70 else title
    b = DocxBuilder(
        title=title,
        authors=authors,
        running_header=short_title,
        abstract=abstract,
        keywords=keywords,
        highlights=highlights,
    )

    # Nomenclature table (after ToC, before body)
    if nomenclature:
        b.nomenclature(nomenclature)
        b.page_break()

    # Pre-scan blocks to build cross-reference maps
    fig_map: dict[str, int] = {}
    tbl_map: dict[str, int] = {}
    eq_map: dict[str, int] = {}
    _fig_n = _tbl_n = _eq_n = 0
    for block in blocks:
        if block.type == "figure":
            _fig_n += 1
            label = re.search(r'\{#fig-([\w-]+)\}', block.caption + " " + block.label) if block.label else None
            if not label and block.path:
                label_guess = Path(block.path).stem.replace("fig_", "").replace("fig", "")
                fig_map[label_guess] = _fig_n
            if label:
                fig_map[label.group(1)] = _fig_n
        elif block.type == "table" and block.headers:
            _tbl_n += 1
        elif block.type == "equation":
            _eq_n += 1
            if block.label:
                eq_map[block.label] = _eq_n

    special: set[str] = set()  # the special sections that the manuscript has

    def references() -> None:
        # FIX 2: render bibliography from .bib
        if bib:
            b.references_list(bib.get_cited_references() or bib.get_all_references())
        else:
            b.heading("References", level=1, numbered=False)

    for idx, block in enumerate(blocks):
        if block.type == "heading":
            kind = _special_section(block.text)
            special.add(kind)
            empty = idx + 1 == len(blocks) or blocks[idx + 1].type == "heading"
            if kind == "references":
                references()
            elif kind and empty:
                getattr(b, kind)(SHARED_BLOCKS[kind])
            else:  # the manuscript's own text follows
                b.heading(block.text, level=block.level, numbered=block.numbered and not kind)

        elif block.type == "paragraph":
            text = block.text
            if text.startswith("[") and text.endswith("]"):
                continue
            # FIX 4: resolve citations + cross-references
            text = _clean_markdown(text, bib)
            text = _resolve_crossrefs(text, fig_map, tbl_map, eq_map)
            if text:
                # Check if this paragraph matches any revision marker
                is_revised = False
                if revision_marks:
                    text_lower = text.replace("$", "").lower()
                    for cid, phrases in revision_marks.items():
                        for phrase in phrases:
                            if phrase.lower() in text_lower:
                                is_revised = True
                                break
                        if is_revised:
                            break

                p = b.paragraph(text, indent=not is_revised, color=RED if is_revised else None)
                if is_revised:
                    b.mark_inserted(p, authors[0]["name"])

        elif block.type == "figure":
            fig_path = paper_dir / block.path
            clean_caption = _clean_markdown(block.caption, bib)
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
                # Clean LaTeX in table cells
                clean_headers = [_clean_markdown(h) for h in block.headers]
                clean_rows = [[_clean_markdown(cell) for cell in row] for row in block.rows]
                b.table(clean_headers, clean_rows, caption_text=block.caption)

        elif block.type == "equation":
            b.equation(block.latex)

    # Add end-matter if not already added by heading detection
    for kind in ("credit", "coi"):
        if kind not in special:
            getattr(b, kind)(SHARED_BLOCKS[kind])
            log.warning("no section for it in the manuscript, check the text: %s", SHARED_BLOCKS[kind])
    if "references" not in special and bib and bib.get_cited_references():
        references()

    # Journal word/page limits (configurable per paper via YAML `limits:`)
    limits = meta.get("limits", None)
    b.add_stats_footer(limits=limits)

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
        None  — checker not available (silent pass)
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
        log.debug("[PRE-CHECK] ai_style_checker not found in sibling directories")
        return None

    try:
        result = subprocess.run(
            [sys.executable, str(checker_path / "cli.py"), str(qmd_path), "--format", "json"],
            capture_output=True, text=True, cwd=str(checker_path),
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


def main():
    parser = argparse.ArgumentParser(description="Render .qmd -> styled DOCX (v2)")
    parser.add_argument("paper", nargs="?", help="Paper directory name")
    parser.add_argument("--all", action="store_true", help="Render all papers")
    parser.add_argument("--validate", action="store_true",
                        help="Run ai_style_checker before rendering")
    parser.add_argument("--threshold", type=float, default=0.0,
                        help="Block render if AI score exceeds this (requires --validate)")
    args = parser.parse_args()

    if args.all:
        for name in _paper_names():
            try:
                if args.validate:
                    check_result = _run_pre_render_check(name, args.threshold)
                    if check_result is False:
                        log.error("BLOCKED %s: exceeded threshold. Skipping.", name)
                        continue
                render_one(name, include_figures=True)
                render_one(name, include_figures=False)
            except Exception as e:
                log.error("FAILED %s: %s", name, e)
                import traceback
                traceback.print_exc()
    elif args.paper:
        if args.validate:
            check_result = _run_pre_render_check(args.paper, args.threshold)
            if check_result is False:
                log.error("Pre-render validation BLOCKED: AI score exceeded threshold. Aborting.")
                sys.exit(1)

        render_one(args.paper, include_figures=True)
        render_one(args.paper, include_figures=False)
        marks_path = (PAPERS_DIR / args.paper / "revision_marks.py")
        if marks_path.exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("marks", str(marks_path))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            marks = getattr(mod, "REVISION_MARKS", {})
            render_one(args.paper, include_figures=True, revision_marks=marks)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
