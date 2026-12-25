# Publishing Engine

> **Status, 25 December 2026:** paused since April 2026. A new engine is being built and is not public yet. This engine still works for its sample: today the 103 tests pass and all seven documents render from `sample/`, with and without `--validate`. An AI agent opened and read them in Word 2016.
> Checked by an AI agent on Windows with Python 3.10 to 3.15; not checked by a person.

Python-based manuscript rendering pipeline for generating publication-quality DOCX files for SCI journal submission. No Quarto or LaTeX dependency -- builds Word documents entirely from Python.

## Features

- **Native OMML equations** -- editable in Word, rendered via MathML to OMML, also inside text (`$...$`)
- **Booktabs-style tables** -- navy headers, alternating rows, no vertical borders
- **Embedded figures** -- PNG/JPG with auto-numbered captions
- **Bibliography from .bib** -- pybtex parses BibTeX; supports `(Author, Year)` or `[1]` numbered styles
- **Auto cross-references** -- `@fig-label`, `@eq-label`, `@tbl-label`, `@sec-label` to `Fig. 3`, `Eq. (2)`, `Table 1`, `Section 4`
- **Track Changes XML** -- revised paragraphs marked with `w:ins` elements
- **Word/page count validation** -- auto-check against journal limits
- **Pre-render AI validation** -- `--validate` flag runs ai_style_checker before rendering
- **7 output documents** per manuscript:

| Output | Description |
|--------|-------------|
| `manuscript_full.docx` | Complete manuscript with inline figures |
| `manuscript_manuscript.docx` | Text-only with figure placeholders |
| `manuscript_revised.docx` | Revised with red text + Track Changes |
| `figures_and_tables.docx` | Companion document -- full-width figures/tables |
| `response_to_reviewers.docx` | Point-by-point with grey comment boxes |
| `supplementary_material.docx` | Extended tables and methods |
| `cover_letter.docx` | Formal cover letter |

## Quick Start

```bash
git clone https://github.com/ksk5429/publishing_engine
cd publishing_engine
pip install -r requirements.txt

# Render the manuscript: full, text-only, and revised (when revision_marks.py exists)
python engine/render_paper.py sample

# Render with AI style validation (blocks if score > threshold)
python engine/render_paper.py sample --validate --threshold 30

# Render every folder that holds a manuscript.qmd, with validation
python engine/render_paper.py --all --validate

# Render the four companion documents (7 documents in all)
python engine/render_figures_tables.py sample
python engine/render_response.py sample
python engine/render_coverletter.py sample
python engine/render_supplementary.py sample
```

The documents are written to `sample/_output/`. `sample` is a folder beside `engine/`. What a paper folder holds:

| File | Needed for |
|------|------------|
| `manuscript.qmd` | everything |
| `references.bib`, or the files named in `bibliography:` | citations and reference list |
| `revision_marks.py` | `manuscript_revised.docx` |
| `Reviewers_Comments.txt`, `responses.yaml` | `response_to_reviewers.docx` |
| `supplementary.yaml` | `supplementary_material.docx` |
| `cover_letter.md` | `cover_letter.docx` |

The sample has one of each. Without `responses.yaml`, `supplementary.yaml` or `cover_letter.md` the document shows placeholders in square brackets.

## Pre-render Validation Hook

The `--validate` flag automatically runs [ai_style_checker](https://github.com/ksk5429/ai_style_checker) before rendering:

```bash
# Check + render (continues regardless of score)
python engine/render_paper.py sample --validate

# Gate: block render if AI score exceeds threshold (exit code 1)
python engine/render_paper.py sample --validate --threshold 30

# Works with --all (skips papers exceeding threshold)
python engine/render_paper.py --all --validate --threshold 30
```

The hook:
- Auto-discovers ai_style_checker in sibling directories
- Returns `True` (passed), `False` (blocked), or `None` (checker not found, or it failed: the paper is rendered, with a warning)
- Saves `style_report.json` to the paper's `_output/` directory
- Logs warnings at WARNING level on checker failures

## Architecture

```
publishing_engine/
├── engine/                      # Core rendering modules
│   ├── docx_engine.py           # DocxBuilder class (title page, abstract, TOC)
│   ├── qmd_parser.py            # .qmd to structured blocks
│   ├── bib_formatter.py         # .bib to citations + bibliography
│   ├── math_renderer.py         # LaTeX to MathML to OMML
│   ├── equation_handler.py      # Math renderer + pandoc fallback
│   ├── render_paper.py          # Main renderer + --validate hook
│   ├── render_figures_tables.py # Companion figures DOCX
│   ├── render_response.py       # Response to reviewers
│   ├── render_supplementary.py  # Supplementary material
│   ├── render_coverletter.py    # Cover letter
│   └── style_checker.py         # Small pattern check, separate from ai_style_checker
├── protocol.py                  # ManuscriptProtocol (vendored copy; the engine itself does not import it)
├── sample/                      # Demo manuscript with all its files: invented authors, synthetic data
│   └── make_figures.py          # Draws the three sample figures from synthetic numbers
├── tests/
│   └── test_engine.py           # 103 tests
├── requirements.txt
└── README.md
```

## Manuscript Source Format

Content is written in `.qmd` (Quarto-compatible Markdown) with YAML frontmatter:

```yaml
---
title: "Paper Title"
author:  # or "authors:"
  - name: Author Name
    affiliation: University  # or "affiliations:" as in Quarto
    email: name@example.org
    corresponding: true  # has the star; if nobody is named, the first author with an address has it
keywords: [keyword1, keyword2]
highlights: [highlight1, highlight2]
nomenclature:
  - ["S/D", "--", "Scour depth ratio"]  # symbol, unit, meaning; the unit can be left out
limits:
  max_words: 9000
citation_style: authoryear  # or "numbered"
bibliography: references.bib
---
```

Values stay as they are typed: `2.50`, `no` and `2020-01-31` need no quotes. All files are UTF-8.

Labels are written as in Quarto: `{#fig-setup}`, `{#tbl-params}`, `{#eq-energy}`, `{#sec-methods}`. The caption of a table is a line such as `: Soil layers. {#tbl-params}` above or below it. Sections can begin with `#` or, in the whole paper, with `##`.

`{{< include methods.qmd >}}` puts another file in this place. `{{< pagebreak >}}` and `\newpage` begin a new page, and a line `---` is left out. The reference list stands at `::: {#refs}`, else below a heading such as "References" or "Bibliography", else at the end.

In `Reviewers_Comments.txt` a line such as `Reviewer #1` stands above the comments, and an ID in front of each one: `R1.2:` is the second comment of the first reviewer. `responses.yaml` has the answers under these IDs.

## Limits

- Bold and italic type is lost, the words stay. Code is not run: code blocks are left out, and with them the figures and tables that they make.
- Links, footnotes, quotes, dashes (`--`), `~sub~` and `^super^` stay as they are typed. So do code inside a line, other shortcodes, LaTeX commands outside of formulas, HTML tags and a picture that does not stand alone, with a warning. A picture that is stored in the text itself (`data:image/png;base64,`) is not shown.
- The answers to the reviewers, the cover letter, the keywords and the page header are plain text: `$f_1$` and `*` stay as they are typed. The title and the nomenclature show formulas, but `*` and `\%` stay.
- Nested lists come out on one level. Items with letters (`a.`, `b.`) are joined to the item above.
- Only tables of the form `| a | b |` are read. Other lines with `:::` are left out: a figure made of several pictures has no number of its own, and a table or a picture loses a label that stands there, as in `::: {#tbl-params}`.
- Headings below level 3 have no number.
- A display equation stands between `$$` and always has a line and a number of its own. Its rows have none. `\begin{equation}` without the dollar signs stays as it is typed.
- Two dollar signs in one paragraph or table row can make a formula, as in Quarto. Write `\$` for the currency.
- In a formula there is no space between a name and what follows it: write `\sin\,x`. `\not=` does not come out right, `\neq` does. Without Microsoft Word on the computer, `\boxed`, `\cancel`, `\phantom`, `\mathop` and `\sideset` do not come out right either.
- The reference list has author, year, title, journal or book, volume, pages, publisher, and DOI or note. Other fields of the `.bib` file, such as `url`, `number` and `edition`, are not read. A `?` stands for a missing author or year. The list stands in the order of the citations, and a bracket with two sources is printed as `(Doe, 2020); (Roe, 2021)`. Two sources of one author and year look the same, with a warning: write `2020a` and `2020b` into the `.bib` file.
- The tables of the supplement begin with Table 1 again.
- A paragraph that stands in square brackets as a whole counts as a note and is left out.
- The sections on CRediT and on competing interests are known by their usual headings, such as "Author contributions" or "Declaration of interest", or by such words in bold in front of the text (`**Competing interests:** None.`). Entries of the header such as `author-contributions:` and `conflict-of-interest:` count as well. If there is none, the document has a placeholder in square brackets, and the renderer warns. It states nothing in the name of the authors.
- A section that declares the use of generative AI is left out with its text. The renderer warns about it: add it to the document if the journal asks for it.
- Phrases in `revision_marks.py` are found as they are printed or as they stand in the source. In a formula only the source counts: write `\pi_6`, not `π₆`. The renderer warns about a comment without a match. Only the abstract, paragraphs and list items are marked, and a formula in them is red, but not a tracked change.
- `revision_marks.py` is run as Python code. Do not render a folder from somebody else without reading that file.

## Dependencies

- Python 3.10+ (CI tests 3.10 to 3.15)
- python-docx, pybtex, latex2mathml, lxml, pyyaml (see `requirements.txt`)
- Optional: Microsoft Word's `MML2OMML.XSL` (used when found on Windows; otherwise a built-in MathML-to-OMML converter is used) and `pandoc` on `PATH` as a last fallback for equations
- The sample figures script needs numpy and matplotlib

## Ecosystem

| Repo | Purpose |
|------|---------|
| [ai_style_checker](https://github.com/ksk5429/ai_style_checker) | 12-checker AI detection + fingerprinting |
| [sentence_evolver](https://github.com/ksk5429/sentence_evolver) | 10-persona sentence rewriting + A/B scoring |
| **publishing_engine** | .qmd to publication DOCX (this repo) |
| [manuscript_pipeline](https://github.com/ksk5429/manuscript_pipeline) | Orchestrator chaining all engines |
| [pdf_search_engine](https://github.com/ksk5429/pdf_search_engine) | Academic PDF discovery + markdown conversion |

## License

Apache 2.0. `engine/math_renderer.py` comes from [markdocx](https://pypi.org/project/markdocx/) and is under the MIT License, see the top of the file.
