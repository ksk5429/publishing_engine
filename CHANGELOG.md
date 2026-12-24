# Changelog

## Unreleased (2026-12-25)

### Fixed
- Abstract and highlights were rendered twice (title page and body); the body of a dropped AI-declaration section leaked into the previous section
- The manuscript's own Acknowledgements text is used; the default (now a neutral placeholder) only fills an empty section
- Companion documents and the cover letter take the authors from the manuscript instead of fixed names; track-change author is the first author
- A manuscript without authors gets a placeholder on its title page instead of a fixed person, and no address is rewritten
- `--all` renders every folder with a `manuscript.qmd` instead of a fixed list of folders that are not in the repository (also in `render_figures_tables.py` and `style_checker.py`)
- pandoc fallback is looked up on `PATH`
- Each DocxBuilder no longer leaves an empty `eq_*` folder in the temp directory

### Changed
- Sample: invented authors (example.org), synthetic data and figures drawn by `sample/make_figures.py`, new reviewer comments and responses; sample documents rendered again
- CI runs the 22 tests and renders all seven sample documents on Python 3.11 to 3.14 with actions v7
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
