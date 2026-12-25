# Changelog

## Unreleased (2026-12-25)

The documents change: render your papers again and read them before you send them.

### Added
- Formulas in `$...$` inside text, headings, captions and tables are native Word equations
- `@sec-label` references, numbered and bulleted lists, headings to level 6 (numbered to level 3)
- `responses.yaml`, `supplementary.yaml` and `cover_letter.md` in the paper folder. The demo text of the sample moved from the code into these files
- The header is read in more of the forms of Quarto: `authors:`, `affiliations:` with name, city and `ref`, affiliations named by a number or an `id`, a name in parts, `corresponding: true`, `subtitle:` and several files in `bibliography:`
- `.bib` files for biblatex, with `date`, `journaltitle` and names in parts
- The supplement ends with a list of the sources that only it cites
- A display equation can begin inside a line of text
- `{{< include file.qmd >}}` is read as a part of the paper. `{{< pagebreak >}}` and `\newpage` begin a new page, and a line `---` is left out
- The reference list stands at `::: {#refs}`. Headings such as "Bibliography", "Works cited" and "参考文献" keep their words
- Entries of the header such as `conflict-of-interest:` and `author-contributions:`, and `crossref` in a `.bib` file
- Warnings about a command that a formula or a reference cannot show, a picture that does not stand alone or cannot be read, an author without `name:`, an affiliation or a nomenclature entry that cannot be read, a reviewer's comment without an ID, an unknown name in a YAML file, two sources that look the same in the text, and code, shortcodes, LaTeX and HTML that are printed as typed

### Fixed
- The engine no longer states in the name of the authors that they have no competing interests. A paper without such a statement gets a placeholder, as it does for CRediT
- A manuscript's own CRediT and competing-interest sections are used. Before, the default statement was printed above them and again at the end
- A section is special only if its heading says so: "Competing failure modes" or "Generative AI in design" stay in the paper
- The reply to reviewers, the supplement and the cover letter of a paper no longer contain the text of the sample. Without a file of its own a paper gets placeholders, and an unanswered comment is "Open", not "Addressed"
- Equations no longer show their label, one that cannot be converted is printed once instead of twice, and `aligned` is converted. The rows of `align` have no numbers beside that of the equation. References to figures, tables and equations get the right number
- The nomenclature has no table number, so tables are numbered as in the text and in `figures_and_tables.docx`
- Word can open documents that were made on a computer without Microsoft Word. Before, it called them corrupted if a formula had a fraction such as `\frac{a+b}{c}`, a power such as `x^{n+1}` or a root in it
- Brackets grow with the fraction or the matrix between them. Lines, accents and texts above a sign (`\overline`, `\dot`, `\overset`) stand in the right place, also without Microsoft's stylesheet
- Spaces in formulas stay (`210\,\mathrm{GPa}`), and names such as `\lim` and `\max`, units and the d in `\mathrm{d}x` are upright
- An equation and its number stay on one page, and so do a picture or a table and its caption. `figures_and_tables.docx` and the supplement have no empty page
- A paper whose sections begin with `##` has the numbers 1 and 1.1 instead of 0.1 and 0.1.1
- A sum, a product and an integral have their operand. Word showed an empty box behind them, and the same box in `kN/m$^2$`
- Fraction bars, roots, brackets and sum signs have the size of the text around them, and are red in a red formula
- The authors' statements are found by more of their usual headings, such as "Declaration of interest" or "Authors' contributions", and by such words in bold in front of the text
- Highlights written in the text and the file named in `bibliography:` are used. A manuscript without a "References" heading gets its reference list, too
- `keywords: piles, sand` and `highlights: One point` without a list were printed letter by letter. A row of the nomenclature may leave the unit out
- Only the corresponding author has a star, with the address if there is one: the authors with `corresponding: true`, else the first one with an address
- A YAML header with `---` inside a value is read to its end, and one with tabs or `!expr` is read at all. A broken header, an equation or a code block without its end and a table row with too many cells are errors that name the place. `author: Jane Doe` without a list is one author
- The caption of a table stands above or below it, also with a blank line between them. Captions of tables and figures may go over several lines
- Comments (`<!-- -->`) are not printed, and a heading is not cut at the braces of a formula
- A `|` inside a formula or a code span does not end a table cell, `_word_` loses its marks, and a paragraph that begins and ends with a citation is not left out
- Code spans are printed as typed, `\%` and `\&` without the backslash, and the stars in "5 * 3 * 2" and "0.51***" stay
- The revised version marks the abstract, too. A comment in `revision_marks.py` whose phrases are not in the text gives a warning. Phrases can be copied from the source: write `\pi_6`, not `π₆`
- Citations with a hyphen in the key, with a page, or with "see"
- A picture that is stored in the text (`data:image/png;base64,`) is not printed as one endless word, at which Word hung
- Numbered citations count in the order of the text, and `figures_and_tables.docx` and the supplement show the numbers of the manuscript
- The values of the header and of the YAML files stay as they are typed, such as `2.50`, `no` and `2020-01-31`
- Two entries of a `.bib` file whose keys differ only in capital letters are two sources
- LaTeX in a `.bib` file, such as `{DNV}`, `M{\"u}ller` and `Garc{\'{\i}}a`, is not printed as typed
- References have all initials of an author, "van der", "Jr." and "et al.", and the publisher, institution or school of a book, a report or a thesis. A source without an author has its editors or its institution
- LaTeX commands that begin with R, N, Z, Q or C, such as `\Rightarrow`
- Borders and shading of tables follow the order of the file format
- The exit code of `--all` is 1 if a paper could not be rendered or was blocked, and the revised version is rendered, too
- A `responses.yaml`, a `supplementary.yaml` or a cover letter that cannot be read ends with a message instead of a traceback
- In `Reviewers_Comments.txt` a line without an ID below "Reviewer #2" is no longer added to the last comment of the first reviewer, and a sentence that begins with "Reviewer 2" is kept
- `pip install .`, which now installs the dependencies
- Abstract and highlights were rendered twice (title page and body); the body of a dropped AI-declaration section leaked into the previous section
- The manuscript's own Acknowledgements text is used; the default (now a neutral placeholder) only fills an empty section
- Companion documents and the cover letter take the authors from the manuscript instead of fixed names; track-change author is the first author
- A manuscript without authors gets a placeholder on its title page instead of a fixed person, and no address is rewritten
- `--all` renders every folder with a `manuscript.qmd` instead of a fixed list of folders that are not in the repository (also in `render_figures_tables.py` and `style_checker.py`)
- pandoc fallback is looked up on `PATH`
- Each DocxBuilder no longer leaves an empty `eq_*` folder in the temp directory

### Changed
- Sample: invented authors (example.org), synthetic data and figures drawn by `sample/make_figures.py`, new reviewer comments and responses; sample documents rendered again
- CI runs the 103 tests and renders all seven sample documents on Python 3.10 to 3.15 with actions v7
- `--validate` gives a warning if ai_style_checker is not found
- `pypandoc` is no longer required
- `engine/math_renderer.py` names its source and license (markdocx, MIT)
- `protocol.py` is the new version of manuscript_pipeline: a file with a byte order mark is read, and a new rewrite of a sentence replaces the earlier one
- README: status block, install line, document count and examples match the code

## 2026.04.2 (2026-04-17)

### Added
- `--validate` flag: run ai_style_checker before rendering
- `--threshold` flag: block render if AI score exceeds limit
- 3-state return from `_run_pre_render_check()` (True/False/None)
- `--all` mode correctly blocks papers exceeding threshold
- protocol.py: ManuscriptProtocol for pipeline integration

## 2026.04.1 (2026-04-17)

### Added
- Initial release: .qmd to 7 DOCX document types
- Native OMML equations (MathML to OMML)
- Booktabs-style tables, embedded figures
- Bibliography from .bib (author-year and numbered styles)
- Auto cross-references, Track Changes XML
- Response to reviewers with grey comment boxes
