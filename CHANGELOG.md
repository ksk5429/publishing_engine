# Changelog

## Unreleased (2026-12-25)

The documents change: render your papers again and read them before you send them.

### Added
- Formulas in `$...$` inside text, headings, captions and tables are native Word equations
- `@sec-label` references, numbered and bulleted lists, headings to level 6 (numbered to level 3)
- `responses.yaml`, `supplementary.yaml` and `cover_letter.md` in the paper folder. The demo text of the sample moved from the code into these files
- The header is read in more of the forms of Quarto: `authors:`, `affiliations:` with name, city and `ref`, affiliations named by a number or an `id`, a name in parts, `corresponding: true`, the roles of an author, `subtitle:`, several files in `bibliography:`, `nocite:`, `reference-section-title:`, and statements such as `conflict-of-interest:` and `author-contributions:`
- `.bib` files for biblatex, with `date`, `journaltitle` and names in parts, and `crossref`
- `{{< include file.qmd >}}` and a code block with `child="file.qmd"` are read as a part of the paper. `{{< pagebreak >}}` and `\newpage` begin a new page
- The reference list stands at `::: {#refs}`, else below its heading, which keeps its words: "Bibliography", "Works cited" or "参考文献". The supplement ends with a list of the sources that only it cites
- `width=` and `height=` of a picture, and PDF pictures with the package PyMuPDF
- Hidden blocks and blocks for other formats, such as `::: {.content-visible when-format="html"}`, are left out, and `when-meta=` follows the header
- The log names what is lost, not read or printed as typed: figures that only code would draw, blocks such as `::: {#fig-pile}` that have no number, notes in square brackets, links, footnotes, inline code, shortcodes, LaTeX and HTML in the text, unknown commands in formulas, pictures that cannot be read, tables of other forms, affiliations that no author names, unknown names in a YAML file, faults in a `.bib` file with the entry in which they are, two sources that look the same, and lines of a reviewer without an ID

### Fixed: what the engine says in the name of the authors
- It no longer states that they have no competing interests. A paper without such a statement gets a placeholder in square brackets, as it does for CRediT
- The paper's own statements on contributions and competing interests are used: below their usual headings, behind such words in bold, or from the header. Before, the default text was printed above them and again at the end. The default for the acknowledgements only fills an empty section
- A section is special only if its heading says so: "Competing failure modes" or "Generative AI in design" stay in the paper. Other statements below the one on the use of generative AI stay as well, and so do callouts on something else
- The reply to reviewers, the supplement and the cover letter of a paper no longer contain the text of the sample. Without a file of its own a paper gets placeholders, an unanswered comment is "Open", not "Addressed", and the letter says that every comment is addressed only if every one has an answer and no line of a reviewer is left out. `figures_and_tables.docx` no longer says that it has all figures and tables
- All documents take the authors from the manuscript instead of fixed names. Without authors there is a placeholder, and no address is rewritten
- Only the corresponding author has a star, with the address if there is one: the authors with `corresponding: true`, the one under `corresponding-author:` or with `*` beside the number of the affiliation (`2,*`), else the first one with an address. An address that stands there or behind `email:` goes to the author whom it names (`jane.doe@...`) or beside whose name it stands. The log says if only the order of the authors tells whose it is, and names one whose owner is not clear. A `*` that the header explains in another way, such as "Equal contribution", marks nobody
- What the authors did for the paper is printed, also in other words than those of CRediT. A job title such as "Professor of Data Analysis" is not
- A cover letter that has a signature below its closing line, or ends with the name of an author, is not signed a second time, and the log says who signs. Its own closing line is used
- A date, a salutation and a subject that a cover letter has itself are not put in front of it once more

### Fixed: text
- An abstract with headings such as "Background" and "Methods" is printed as a whole, and it ends at a page break or at a callout with a title. Below "Results", "Use of generative AI" is a part of the study and stays
- Abstract and highlights were printed twice, and the text of a section that was left out stood in the section above it
- Values of the header and of the YAML files stay as they are typed, such as `2.50`, `no`, `1:50` and `2020-01-31`. `keywords: piles, sand` without a list was printed letter by letter
- A YAML header with `---` inside a value is read to its end, and one with tabs or `!expr` is read at all. `author: Jane Doe` without a list is one author
- A broken header, an equation or a code block without its end and a table row with too many cells are errors that name the header, the equation, the block or the row. A file that is not UTF-8 is named, too
- A paper whose sections begin with `##` has the numbers 1 and 1.1 instead of 0.1 and 0.1.1. A number that is typed in front of a heading or a caption is no longer printed beside that of the engine, "1. 1. 1." in a list is 1, 2, 3, also around a code block, and a callout with a title stays in the paper without a number, also if it is called "Highlights"
- The hint how to fill the table of contents disappears when Word fills it
- The lines of a text in a cover letter are joined as in Markdown. Those of an address, a list, a table and a signature stay lines
- Comments (`<!-- -->`) and code between `~~~` or four backticks are not printed, nor is a line `---` or the `\` of a line break
- Code spans, web addresses, `\%` and `\&`, the stars in "5 * 3 * 2", "0.51***" and "0.45^***^", signs such as `&mu;`, spans such as `[mice]{.pkg}` and underlined headings are printed as Pandoc reads them

### Fixed: citations and cross-references
- `@doe2020` in a sentence is Doe (2020), `[@doe2020; @roe2021]` is (Doe, 2020; Roe, 2021) or [1, 2], `[@doe2020; @fig-a]` is (Doe, 2020; Fig. 1), and "see", a page, a hyphen in a key and `-@doe2020` are read. Before, each source had brackets of its own
- References to figures, tables, equations and sections get the right number, also as `[-@fig-a]`, `Figure @fig-a`, `\ref{fig-a}` and with letters directly behind them
- Numbered citations count in the order of the text, also inside a bracket, and `figures_and_tables.docx` and the supplement show the numbers of the manuscript
- LaTeX in a `.bib` file, such as `{DNV}`, `M{\"u}ller` and `Garc{\'{\i}}a`, is not printed as typed
- References have all initials of an author, "van der", "Jr." and "et al.", whole Korean, Chinese and Japanese names, volume and pages of a book, and the publisher, institution or school. A source without an author has its editors or its institution, and a name such as `{, R Core Team}` is printed as a whole
- Two entries whose keys differ only in capital letters are two sources. Of two entries with one key the last one counts, as in Quarto, and the log names the key if the sources differ. An entry in a comment (`%`, `@comment{...}`) is none
- A paper without a "References" heading gets its list, and one that cites nothing gets none of the entries of its `.bib` file

### Fixed: formulas
- Word can open documents that were made on a computer without Microsoft Word. Before, it called them corrupted if a formula had a fraction such as `\frac{a+b}{c}`, a power such as `x^{n+1}` or a root in it
- An equation shows no label, one that cannot be converted is printed once instead of twice, and it stays on one page with its number. It can begin inside a line of text, and the text behind it is complete
- The columns of an array are read in all their forms, such as `*{20}{c}` from MathType, instead of printed
- The rows of `align`, `gather`, `cases` and their relatives stand below each other with their equals signs aligned, without a second number
- A sum, a product and an integral have their operand and, in an equation, their limits above and below. Word showed an empty box behind them, and the same box in `kN/m$^2$`
- Brackets and braces grow with what stands between them. Lines, accents and texts above a sign (`\overline`, `\dot`, `\overset`) stand in the right place, also without Microsoft's stylesheet
- Spaces stay (`210\,\mathrm{GPa}`, `\hspace{1cm}`), names such as `\log` stand apart from the letter behind them, and units, capital Greek letters and the d in `\mathrm{d}x` are upright
- Commands that begin with R, N, Z, Q or C, such as `\Rightarrow`, and the signs `<`, `&`, `--` and `\mu{}` in `\text{...}`
- Fraction bars, roots, brackets and sum signs have the size of the text around them, and are red in a red formula

### Fixed: figures and tables
- The caption of a table stands above or below it, also with a blank line between them, and a caption may go over several lines
- A picture in `::: {#fig-pile}` and a table in `::: {#tbl-params}` have this label, and the last paragraph of the block is the caption, as in Quarto. Several pictures there without captions are one figure
- A `|` inside a formula or a code span does not end a table cell, an empty cell keeps its place, and a line that begins with `|` is a table only above `|---|---|`
- The nomenclature has no table number, so tables are numbered as in the text and in `figures_and_tables.docx`. A picture or a table without a caption and a label has none either
- A picture and a table stay on one page with their captions, no picture is larger than the page, and `figures_and_tables.docx` and the supplement have no empty page. `figures_and_tables.docx` has no table of contents, which would be empty, and its page header shows the title of the paper instead of the name of the folder
- The document shows the picture that the paper names, not an older PNG of the same name. A damaged picture gets a placeholder, and one that is stored in the text (`data:image/png;base64,`) is not printed as one endless word, at which Word hung
- Borders and shading of tables follow the order of the file format

### Fixed: reviewers and revision
- In `Reviewers_Comments.txt` a line without an ID below "Reviewer #2" is no longer added to the last comment of the first reviewer, and a sentence that begins with "Reviewer 2" is kept. The headings and IDs of more journals are read
- The revised version marks the abstract, too. A comment in `revision_marks.py` whose phrases are not in the text gives a warning. Phrases can be copied from the source: write `\pi_6`, not `π₆`
- A `responses.yaml`, a `supplementary.yaml` or a cover letter that cannot be read ends with a message instead of a traceback

### Fixed: program
- `--all` renders every folder with a `manuscript.qmd` instead of a fixed list of folders that are not in the repository, also in `render_figures_tables.py` and `style_checker.py`. Its exit code is 1 if a paper could not be rendered or was blocked, and the revised version is rendered, too
- `pip install .`, which now installs the dependencies
- pandoc fallback is looked up on `PATH`
- Each DocxBuilder no longer leaves an empty `eq_*` folder in the temp directory

### Changed
- Sample: invented authors (example.org), synthetic data and figures drawn by `sample/make_figures.py`, new reviewer comments and responses; sample documents rendered again
- CI runs the tests and renders all seven sample documents on Python 3.10 to 3.15 with actions v7
- `--validate` gives a warning if ai_style_checker is not found
- `pypandoc` is no longer required
- `engine/math_renderer.py` names its source and license (markdocx, MIT)
- `protocol.py` is the new version of manuscript_pipeline: a file with a byte order mark is read, and a new rewrite of a sentence replaces the earlier one
- README: status block, install line, document count, examples and limits match the code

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
