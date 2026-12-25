# Publishing Engine

> **Status, 25 December 2026:** paused since April 2026. A new engine is being built and is not public yet. This engine still works: today the 187 tests pass, and all seven documents render from `sample/`, with and without `--validate`. An AI agent opened and read them in Word 2016. 568 of 587 public manuscripts written for Quarto render as well; for the others the engine names the reason, mostly an included file that was not at hand.
> Checked by an AI agent on Windows with Python 3.10 to 3.15; not checked by a person.

Python-based manuscript rendering pipeline for generating publication-quality DOCX files for SCI journal submission. No Quarto or LaTeX dependency -- builds Word documents entirely from Python.

## Features

- **Native OMML equations** -- editable in Word, rendered via MathML to OMML, also inside text (`$...$`)
- **Booktabs-style tables** -- navy headers, alternating rows, no vertical borders
- **Embedded figures** -- PNG, JPG and, with the package PyMuPDF, PDF, with auto-numbered captions
- **Bibliography from .bib** -- pybtex parses BibTeX and biblatex files; `(Doe, 2020)` and `Doe (2020)`, or `[1]` as numbered style
- **Auto cross-references** -- `@fig-label`, `@eq-label`, `@tbl-label`, `@sec-label` to `Fig. 3`, `Eq. (2)`, `Table 1`, `Section 4`
- **Track Changes XML** -- revised paragraphs marked with `w:ins` elements
- **Word/page count validation** -- the last line of the manuscript has the counts, and a limit of the journal that is passed stands there in red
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
│   └── test_engine.py           # 187 tests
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
    corresponding: true  # has the star; so does the author under "corresponding-author:", else the first one with an address
keywords: [keyword1, keyword2]
highlights: [highlight1, highlight2]
nomenclature:  # symbol, unit, meaning; the unit can be left out
  - [S/D, "--", Scour depth ratio]
  - ['$\alpha$', rad, Slope]
limits:
  max_words: 9000  # also max_pages and max_figures
citation_style: authoryear  # or "numbered"
bibliography: references.bib
---
```

Values stay as they are typed: `2.50`, `no` and `2020-01-31` need no quotes. A text with `: ` or ` #` in it needs them, and so does a comma inside `[ ]`. A text with a backslash stands in single quotes. All files are UTF-8.

Labels are written as in Quarto: `{#fig-setup}`, `{#tbl-params}`, `{#eq-energy}`, `{#sec-methods}`, also in the first line of a block: `::: {#fig-setup}`. The caption of a table is a line such as `: Soil layers. {#tbl-params}` above or below it. Sections can begin with `#` or, in the whole paper, with `##`.

| In the source | In the document |
|---|---|
| `@fig-setup`, `Figure @fig-setup`, `[-@fig-setup]` | Fig. 1, Figure 1, 1 |
| `@tbl-params`, `@eq-energy`, `@sec-methods` | Table 1, Eq. (1), Section 2 |
| `[@doe2020; @roe2021]`, `[see @doe2020, p. 5]` | (Doe, 2020; Roe, 2021), (see Doe, 2020, p. 5) |
| `@doe2020`, `@doe2020 [p. 5]`, `Doe [-@doe2020]` | Doe (2020), Doe (2020, p. 5), Doe (2020) |
| the same with `citation_style: numbered` | [1, 2], [see 1, p. 5], [1], [1, p. 5], Doe [1] |

`{{< include methods.qmd >}}` puts another file in this place, and so does a code block with `child="methods.qmd"`. `{{< pagebreak >}}` and `\newpage` begin a new page, and a line `---` is left out. Hidden blocks, and blocks and code for other formats, such as `::: {.content-visible when-format="html"}` and `` `\newline`{=latex} ``, are left out as well. The reference list stands at `::: {#refs}`, else below a heading such as "References" or "Bibliography", else at the end. Sources under `nocite:` are listed, too.

In `Reviewers_Comments.txt` a line such as `Reviewer #1` stands above the comments, and an ID in front of each one: `R1.2:` is the second comment of the first reviewer. A line without an ID belongs to the comment above it. It is left out above the first ID and below a title such as "Minor comments:", and the log names it, as well as lines that look like something else. `responses.yaml` has the answers under these IDs.

## Limits

The log names texts, figures and tables that are left out, what cannot be read, and what is printed as typed. Read these messages before you send a document.

**Text**

- Bold and italic type is lost, the words stay. Code is not run: code blocks are left out, and with them the figures and tables that they make, also those of mermaid and dot. The log names those that it knows by a label, a caption or a command such as `ggplot(` or `kable(`, so compare the figures and tables with your paper. It also names a block without a language, because this often holds a text such as a search string.
- Links, footnotes, block quotes, `~sub~`, `^super^`, `~~struck out~~`, code inside a line, other shortcodes, LaTeX commands outside of formulas and HTML tags stay as they are typed. So do dashes (`--`) and straight quotation marks, but the log does not name these.
- Nested lists come out on one level. Items with letters (`a.`, `b.`) are joined to one paragraph.
- A paragraph that stands in square brackets as a whole counts as a note and is left out. A note for the margin stands in brackets behind its word.
- Headings, figures and tables have numbers of the engine. One that is typed in front of a heading or a caption, such as "Table S1." or "Figure 2.1:", is left out, and the log names those that change. Headings below level 3 have no number.

**Figures and tables**

- A picture is as wide as the text, or as `width=` and `height=` say, and never larger than the page. One that is not alone in its paragraph stays as it is typed, and one that is stored in the text itself (`data:image/png;base64,`) is not shown.
- Pictures and tables without a caption and a label have no number.
- Only tables of the form `| a | b |` with a line `|---|---|` are read. The rows of other forms, also those without a `|` at both ends, stay as text, and the log names them.
- The last paragraph of a block such as `::: {#fig-pile}` or `::: {#tbl-params}` is the caption of the picture or the table in it, as in Quarto, also one in square brackets. Several pictures in it are one figure if none has a caption or a label of its own, else each has a number and the figure as a whole has none. A block `#fig-` without a picture, or `#tbl-` without a table, has no number either, and the log names both. Other lines with `:::` are left out.
- The tables of the supplement begin with Table 1 again.

**Formulas**

- A display equation stands between `$$` and has a line and a number of its own. Its rows have none, and a `\tag{1}` is printed beside that number. In a table, a caption or the abstract it is a formula inside the text. `\begin{equation}` without the dollar signs stays as it is typed.
- Commands of your own (`\newcommand`) and of packages such as siunitx (`\SI`, `\qty`) are not known. They stay as they are typed, and the log names them.
- Two dollar signs in one paragraph or table row can make a formula, as in Quarto. Write `\$` for the currency.

**References**

- Only `.bib` files are read, and `csl:` is not: `citation_style:` selects author and year or numbers. The reference list has author, year, title, journal or book, volume, pages, publisher, and DOI or note. Other fields, such as `url`, `number` and `edition`, are not read. Of several entries with one key the last one counts, as in Quarto, and lines that begin with `%` and `@comment{...}` are comments. More than three authors are the first one and "et al.", and a `?` stands for a missing author or year.
- The list stands in the order of the citations. Two sources of one author and year look the same in the text, with a warning: write `2020a` and `2020b` into the `.bib` file.

**Statements of the authors**

- The sections on CRediT and on competing interests are known by their usual headings, such as "Author contributions" or "Declaration of interest", or by such words in bold in front of the text (`**Competing interests:** None.`). Entries of the header such as `author-contributions:` and `conflict-of-interest:` count as well. If there is none, the document has a placeholder in square brackets, and the renderer warns. It states nothing in the name of the authors.
- These headings, "Abstract" and the parts of an abstract ("Background", "Methods") are known in English only. An abstract under another heading can stand behind `abstract:` in the header. It ends at the next section, at a page break or at a callout with a title, and "Introduction" behind its text is a section of the paper.
- ORCID iDs and marks for authors who contributed equally are not printed.
- A section that declares the use of generative AI is left out with its text, up to the next section, statement or callout with a title of its own. A callout whose title names nothing but the use of AI, such as "Prompts used in this study", belongs to it. The renderer warns about it: add it to the document if the journal asks for it.

**Other documents**

- The last line of the manuscript documents has the numbers of words, figures, tables, equations and pages (estimated). The title page, headings, captions and references count as well. If a limit of the header is passed, a line in red below it says so. Delete both before you send the document.
- Above the text of `cover_letter.md` stand the date of today, `to:` (else "Dear Editor,") and `subject:` (else "Re:" and the title). If the letter has a salutation, a line "Subject: ..." or a line with nothing but a date itself, this is not put there a second time.
- What stands below a closing line of the letter, such as "Kind regards,", is the signature, whoever signs. If there is nothing, the corresponding author signs there. A letter without a closing line is signed if the name of an author stands in a line of its own below the last sentence, else the corresponding author signs at its end. "Corresponding author: Jane Doe" and "Name: Jane Doe" are no signatures there. The log says who signs.
- The lines of a text in the letter are joined, but not in Chinese or Japanese, where no space stands between two words. Those of an address, a table, a signature and a list with signs such as `-`, `1.` or `(a)` stay lines, and so do those above the salutation. A `\` at the end of a line keeps it in any case.
- The answers to the reviewers, the cover letter, the keywords and the page header are plain text: `$f_1$` and `*` stay as they are typed. The title and the nomenclature show formulas, but `*` and `\%` stay.
- Phrases in `revision_marks.py` are found as they are printed or as they stand in the source. In a formula only the source counts: write `\pi_6`, not `π₆`. The renderer warns about a comment without a match. Only the abstract, paragraphs and list items are marked, and a formula in them is red, but not a tracked change.
- `revision_marks.py` is run as Python code. Do not render a folder from somebody else without reading that file.

## Dependencies

- Python 3.10+ (CI tests 3.10 to 3.15)
- python-docx, pybtex, latex2mathml, lxml, pyyaml (see `requirements.txt`)
- Optional: Microsoft Word's `MML2OMML.XSL` (used when found on Windows; otherwise a built-in MathML-to-OMML converter is used), PyMuPDF for PDF pictures, and `pandoc` on `PATH` as a last fallback for equations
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
