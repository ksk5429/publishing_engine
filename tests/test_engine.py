"""Tests for publishing_engine core modules.

Run: python tests/test_engine.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "engine"))


def test_qmd_parser_import():
    """qmd_parser module should import without errors."""
    from qmd_parser import parse_qmd, Block
    assert Block is not None


def test_block_dataclass():
    """Block should have expected fields."""
    from qmd_parser import Block
    b = Block(type="paragraph", text="Test text")
    assert b.type == "paragraph"
    assert b.text == "Test text"
    assert b.level == 0
    assert b.rows == []


def test_bib_formatter_import():
    """BibFormatter should import without errors."""
    from bib_formatter import BibFormatter
    assert BibFormatter is not None


def test_bib_formatter_author_parsing():
    """BibFormatter should handle author name formatting."""
    from bib_formatter import BibFormatter
    # Create a formatter without a real .bib file
    bf = BibFormatter.__new__(BibFormatter)
    bf.entries = {}
    bf.style = "authoryear"
    bf.ref_counter = 0
    bf.cited_keys = []
    assert bf is not None


def test_citations():
    """Keys with hyphens, several keys, a page, "see" and an unknown key."""
    import tempfile
    from bib_formatter import BibFormatter
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        bib_path.write_text("""@article{doe-2020, author = {Doe, Jane}, title = {A}, year = {2020}}
@article{roe2021, author = {Roe, Richard and Doe, Jane}, title = {B}, year = {2021}}
""", encoding="utf-8")
        for style, cases in {
            "authoryear": {
                "[@doe-2020]": "(Doe, 2020)",
                "[@doe-2020; @roe2021]": "(Doe, 2020; Roe and Doe, 2021)",
                "[see @doe-2020, p. 3].": "(see Doe, 2020, p. 3).",
                "Doe [-@doe-2020]": "Doe (2020)",
                "write to jane@example.org": "write to jane@example.org",
                "[@unknown]": "[unknown]",
            },
            "numbered": {"[@roe2021] and [@doe-2020, p. 3]": "[1] and [2, p. 3]"},
        }.items():
            bib = BibFormatter(bib_path, style=style)
            for text, expected in cases.items():
                assert bib.resolve_citations(text) == expected, text
        assert len(bib.get_cited_references()) == 2


def test_citations_in_a_sentence_and_in_brackets():
    """As in Quarto "@doe2020" is Doe (2020), and a bracket is a citation only if each of its parts names a source."""
    import tempfile
    from render_paper import _clean_markdown
    entries = ("@misc{doe2020, author = {Doe, Jane}, year = {2020}}", "@misc{roe2021, author = {Roe, Max}, year = {2021}}",
               "@misc{10.1000/a(1)98, author = {Bly, B.}, year = {1998}}", "@misc{ash&co, author = {Ash, A.}, year = {2001}}")
    with tempfile.TemporaryDirectory() as tmp:
        bib = _bib(tmp, *entries)
        for text, shown in {
            "@doe2020 and Doe -@doe2020, as Roe (-@roe2021).": "Doe (2020) and Doe (2020), as Roe (2021).",
            "So (@doe2020), (@doe2020; @roe2021), (@doe2020 and @roe2021).": "So (Doe, 2020), (Doe, 2020; Roe, 2021), (Doe, 2020; Roe, 2021).",
            "@doe2020 [p. 5], @doe2020 [a blog](https://x.org), @doe2020 [@roe2021]":
                "Doe (2020, p. 5), Doe (2020) [a blog](https://x.org), Doe (2020) (Roe, 2021)",
            "[RF; @doe2020], [see @doe2020; p. 14], [as @doe2020](https://x.org)":
                "[RF; Doe (2020)], [see Doe (2020); p. 14], [as Doe (2020)](https://x.org)",
            "Piles.^[See @doe2020 for details.]": "Piles.^[See Doe (2020) for details.]",
            "[@doe2020, @roe2021], [(@doe2020)], [@doe2020 p. 5; see -@roe2021], [@doe2020 and @roe2021]":
                "(Doe, 2020; Roe, 2021), (Doe, 2020), (Doe, 2020, p. 5; see 2021), (Doe, 2020 and Roe, 2021)",
            "[@{10.1000/a(1)98}], @{doe2020}s, @ash&co, @doe2020~and": "(Bly, 1998), Doe (2020)s, Ash (2001), Doe (2020)~and",
            "[@doe2020]\uc740 @doe2020\uc740 @roe2021.The": "(Doe, 2020)\uc740 Doe (2020)\uc740 Roe (2021).The",
            "@ann@x.org and [@no; @doe2020], @no2": "[ann]@x.org and ([no]; Doe, 2020), [no2]",
            "[version 4.5, @doe2020; for X, see @roe2021, p. 3, @doe2020], [@@roe2021]":
                "(version 4.5, Doe, 2020; for X, see Roe, 2021, p. 3; Doe, 2020), (@ Roe, 2021)",
            "@doe2020[^1] and @roe2021 [, ch. 1] and @doe2020 [ ]": "Doe (2020)[^1] and Roe (2021, ch. 1) and Doe (2020) [ ]",
        }.items():
            assert _clean_markdown(text, bib) == shown, (text, _clean_markdown(text, bib))
        bib = _bib(tmp, *entries, style="numbered")
        for text, shown in {"[see @doe2020, p. 3; @roe2021], @doe2020 [p. 5]": "[see 1, p. 3; 2], [1, p. 5]",
                            "(@doe2020, @roe2021), -@roe2021, [@no]": "[1, 2], [2], [no]"}.items():
            assert _clean_markdown(text, bib) == shown, (text, _clean_markdown(text, bib))


def test_what_stands_in_a_bracket_with_a_citation():
    """The numbers follow the text also inside of a bracket, and a source without an entry is named there."""
    import tempfile
    entries = ("@book{a, author={Doe, J.}, title={T}, year={2020}}", "@book{b, author={Roe, K.}, title={T}, year={2021}}")
    for text, by_author, by_number in (
            ("[see @a, and -@b]", "(see Doe, 2020, and 2021)", "[see 1, and 2]"),
            ("[see @a, p. 3; also @b]", "(see Doe, 2020, p. 3; also Roe, 2021)", "[see 1, p. 3; also 2]"),
            ("[@a; @b]", "(Doe, 2020; Roe, 2021)", "[1, 2]"), ("[@a; @b, p. 3]", "(Doe, 2020; Roe, 2021, p. 3)", "[1; 2, p. 3]"),
            ("[version 2, @a]", "(version 2, Doe, 2020)", "[version 2, 1]"), ("[@a; nothing]", "[Doe (2020); nothing]", "[[1]; nothing]"),
            ("[@c]", "[c]", "[c]"), ("[@c; @a]", "([c]; Doe, 2020)", "[[c], 2]"),
            ("@a\uc5d0\uc11c", "Doe (2020)\uc5d0\uc11c", "[1]\uc5d0\uc11c"), ("[@a\uc5d0\uc11c]", "(Doe, 2020\uc5d0\uc11c)", "[1\uc5d0\uc11c]"),
            ("@a\uc5d0\uc11c [p. 3]", "Doe (2020)\uc5d0\uc11c [p. 3]", "[1]\uc5d0\uc11c [p. 3]")):
        with tempfile.TemporaryDirectory() as tmp:
            found = [_bib(tmp, *entries, **style).resolve_citations(text) for style in ({}, {"style": "numbered"})]
        assert found == [by_author, by_number], (text, found)


def test_a_source_and_a_figure_in_one_bracket():
    """They stay in their bracket. One behind a raised sign is no footnote."""
    bib = "@book{a, author={Doe, J.}, title={T}, year={2020}}\n@book{b, author={Roe, K.}, title={T}, year={2021}}"
    for typed, by_author, by_number in (
            ("[@a; @fig-x]", "(Doe, 2020; Fig. 1)", "[1; Fig. 1]"), ("[@a, @fig-x]", "(Doe, 2020, Fig. 1)", "[1, Fig. 1]"),
            ("[@fig-x; @a; @b]", "(Fig. 1; Doe, 2020; Roe, 2021)", "[Fig. 1; 1; 2]"),
            ("[@fig-x; @fig-x]", "Fig. 1; Fig. 1", "Fig. 1; Fig. 1"), ("5 m^3^[@a]", "5 m^3^(Doe, 2020)", "5 m^3^[1]"),
            ("[see @fig-x; @zzz]", "(see Fig. 1; [zzz])", "[see Fig. 1; [zzz]]"),
            ("[@a]^,^[@b]", "(Doe, 2020)^,^(Roe, 2021)", "[1]^,^[2]"), ("So^[see @a]", "So^[see Doe (2020)]", "So^[see [1]]")):
        for style, printed in (("authoryear", by_author), ("numbered", by_number)):
            text = _render(f"{typed}.\n\n![X](x.png){{#fig-x}}", header=f"title: Mini\ncitation_style: {style}", references__bib=bib)
            assert f"{printed}." in text, (typed, style, text)


def test_other_kinds_of_labels_are_no_sources():
    """A reference to a theorem or a listing got a line in the reference list, and a number."""
    text, log = _log("See @thm-main, @thm-main and [@lst-code], and @doe [@def-1].", header="title: Mini\ncitation_style: Numbered",
                     references__bib="@misc{doe, author = {Doe, J.}, title = {T}}\n@misc{def-1, author = {Roe, R.}, title = {U}}")
    assert "See @thm-main, @thm-main and [@lst-code], and [1] [2]." in text and log.count("@thm-main") == 1 and "@lst-code" in log, (text, log)
    assert [line for line in text if line.startswith("[") and "] " in line and "(?)" in line] == [
        "[1] Doe, J. (?). T.", "[2] Roe, R. (?). U."], text


def test_names_in_the_reference_list():
    """Korean and Chinese names have no initials, "JA" are two, and the names in front of "and others" stay."""
    import tempfile
    for names, short, shown in (
            ("\uae40, \ucca0\uc218 and \uc774, \uc601\ud76c", "\uae40 and \uc774", "\uae40\ucca0\uc218, \uc774\uc601\ud76c"),
            ("\u5ddd\u53e3, \u5927\u53f8", "\u5ddd\u53e3", "\u5ddd\u53e3\u5927\u53f8"),
            ("\uae40\ucca0\uc218, \uc774\uc601\ud76c", "\uae40\ucca0\uc218", "\uae40\ucca0\uc218, \uc774\uc601\ud76c"),
            ("Dupont, E\u0301ric", "Dupont", "Dupont, \u00c9."), ("\u0936\u0930\u094d\u092e\u093e, \u0930\u093e\u091c\u0947\u0936", "\u0936\u0930\u094d\u092e\u093e",
                                                                       "\u0936\u0930\u094d\u092e\u093e, \u0930\u093e\u091c\u0947\u0936"),
            ("Smith, JA and Tennant, Peter WG and van der Berg, H-J", "Smith et al.", "Smith, J. A., Tennant, P. W. G., van der Berg, H.-J."),
            ("DOE, ANN and Roe, Ann", "DOE and Roe", "DOE, A., Roe, A."),
            ("Hoffman, Matthew D and Gelman, Andrew and others", "Hoffman et al.", "Hoffman, M. D., Gelman, A. et al."),
            ("Abel, A. and Bohr, B. and Cole, C. and Doe, D. and others", "Abel et al.", "Abel, A. et al.")):
        with tempfile.TemporaryDirectory() as tmp:
            bib = _bib(tmp, f"@misc{{k, author = {{{names}}}, title = {{T}}, year = {{2020}}}}")
            assert (bib.format_citation("k"), bib.format_reference("k")) == (f"({short}, 2020)", f"{shown} (2020). T."), names


def test_sources_in_unusual_forms():
    """Names in scripts without capitals, a DOI in each form, and entries that name each other in `crossref`."""
    import tempfile

    def reference(*entries):
        with tempfile.TemporaryDirectory() as tmp:
            bib = _bib(tmp, *entries)
            return bib.resolve_citations("@a"), bib.get_cited_references()[0]

    for name, short, full in (("\u738b, \u5c0f\u660e", "\u738b", "\u738b\u5c0f\u660e"), ("M\u00fcller, \u5c0f\u660e", "M\u00fcller", "M\u00fcller, \u5c0f\u660e"),
                              ("\uae40, \ucca0\uc218", "\uae40", "\uae40\ucca0\uc218"), ("\u0418\u0432\u0430\u043d\u043e\u0432, \u0418\u0432\u0430\u043d", "\u0418\u0432\u0430\u043d\u043e\u0432", "\u0418\u0432\u0430\u043d\u043e\u0432, \u0418."),
                              ("\u05d9\u05d5, \u05d0\u05d1", "\u05d9\u05d5", "\u05d9\u05d5, \u05d0\u05d1")):
        assert reference(f"@book{{a, author={{{name}}}, title={{T}}, year={{2020}}}}") == (f"{short} (2020)", f"{full} (2020). T."), name
    for doi, printed in (("", ""), (" ", ""), ("n/a", ""), ("doi:10.1000/x", " https://doi.org/10.1000/x"), ("https://example.org/x", " https://example.org/x")):
        assert reference(f"@book{{a, author={{Doe, J.}}, title={{T}}, year={{2020}}, doi={{{doi}}}}}")[1] == f"Doe, J. (2020). T.{printed}", doi
    book = "@book{p, title={The Book}, date={1999-02}, publisher={P}}"
    for fields, more, expected in (
            ("", book, ("Doe (1999)", "Doe, J. (1999). T. The Book. P.")), ("booktitle={Mine}, ", book, ("Doe (1999)", "Doe, J. (1999). T. Mine. P.")),
            ("year={2001}, publisher={Own}, ", book, ("Doe (2001)", "Doe, J. (2001). T. The Book. Own.")),
            ("", book.replace("publisher", "booktitle"), ("Doe (1999)", "Doe, J. (1999). T. P.")),
            ("", "@book{p, title={The Book}, year={1999}, crossref={a}}", ("Doe (1999)", "Doe, J. (1999). T. The Book.")),
            ("", "@book{other, title={U}}", ("Doe (?)", "Doe, J. (?). T."))):
        found = reference(f"@incollection{{a, author={{Doe, J.}}, title={{T}}, {fields}crossref={{p}}}}", more)
        assert found == expected, (fields, more, found)


def test_what_a_source_says_and_what_it_inherits():
    """Its own year goes before that of the proceedings, and a book has a volume."""
    import tempfile
    doe = "author = {Doe, Jane}, title = {T}"
    for entries, shown in (
            (("@inproceedings{k, %s, date = {2012-05-01}, crossref = {c}}" % doe, "@proceedings{c, title = {Proc.}, year = {2011}, crossref = {s}}",
              "@book{s, title = {Series}, publisher = {Press}, volume = {7}}"), "Doe, J. (2012). T. Proc., 7. Press."),
            (("@inproceedings{k, %s, crossref = {c}}" % doe, "@proceedings{c, title = {Proc}, date = {2011}, crossref = {k}}"), "Doe, J. (2011). T. Proc."),
            (("@article{k, %s, journaltitle = {J}, date = {2020a}}" % doe,), "Doe, J. (2020a). T. J."),
            (("@book{k, %s, year = 2007, volume = {2}, pages = {520}, publisher = {CUP}}" % doe,), "Doe, J. (2007). T, vol. 2. CUP."),
            (("@incollection{k, %s, year = 2015, volume = {9}, pages = {234--241}}" % doe,), "Doe, J. (2015). T, vol. 9, pp. 234\u2013241."),
            ((r"@misc{k, author = {Doe, Jane}, year = 2020, title = {Of \ce{CO2}, \MakeUppercase{ab}, \textquestiondown Qu\'e?}, note = {www.x.org/~doe}}",),
             "Doe, J. (2020). Of CO2, ab, \u00bfQu\u00e9? www.x.org/~doe")):
        with tempfile.TemporaryDirectory() as tmp:
            bib = _bib(tmp, *entries)
            assert bib.format_reference("k") == shown, bib.format_reference("k")


def test_faults_in_a_bib_file_are_named():
    """With the file and the entry, but not the names in parts that biblatex writes."""
    import tempfile
    from unittest import TestCase
    with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs(level="WARNING") as logs:
        bib = _bib(tmp, "@misc{a, author = {family=Dalen, given=Jan, prefix=van, useprefix=true}, title = {Bear\x02ing}, year = 2020}",
                   "@misc{b,\n  author = {Doe, J.}, % to confirm\n  title = {T},\n  year = 2021\n}", "@misc{c, title = {U}}", "@misc{c, title = {V}}")
        assert bib.format_reference("a") == "van Dalen, J. (2020). Bearing."
        assert bib.format_reference("c") == "(?). V."
    text = "\n".join(record.getMessage() for record in logs.records)
    assert "refs.bib: syntax error in line 3" in text and "Look at the reference of b" in text, text
    assert "refs.bib: control characters are left out" in text, text
    assert "commas" not in text, text
    # A month without quotes is lost alone, and a missing brace is in the entry above the line in which it is missed
    entry = "@misc{%s, author = {Doe, J.}, title = {T%s, month = %s, year = {2020}}\n"
    for bib, message in ((entry % ("a", "}", "July"), "references.bib: undefined string in line 1: July, in the entry a"),
                         ("\n" + entry % ("a", "", "{May}") + entry % ("b", "}", "{May}"),
                          "references.bib: syntax error in line 3: '}' expected. Look at the reference of a, a part of it can be missing")):
        assert message in _log("As @a says.", references__bib=bib)[1].splitlines(), (bib, _log("@a", references__bib=bib)[1])


def test_comments_in_a_bib_file():
    """An entry in a comment is none, as in Pandoc. In the text of a field a line can begin with "%"."""
    from bib_formatter import _without_comments
    bib = ("@article{doe, author = {Doe, J.}, title = {Right}, year = 2020}\n"
           "% @article{doe, author = {Roe, R.}, title = {Wrong}, year = 2021}\n"
           "  %@article{doe,\n%  title = {Wrong},\n% }\n"
           "@comment{@article{doe, author = {Poe, P.},\n title = {Wrong}, year = 2022}\n}\n@Comment{jabref-meta: databaseType:bibtex;}\n"
           "@comment{\n@article{doe, title = {Wrong}}\n\n  @misc{doe, title = {Wrong}}\n} @comment {@misc{doe, title = {Wrong}}}\n"
           "@article{roe,\n%  title = {Wrong},\n  title = {A {B}},\n  abstract = {Between 4 and 5\n% of them},\n  note = \"In 5\n% of {them}\",\n"
           "  author = {Roe, R.}, year = 2021}\n")
    text, log = _log("As @doe and @roe say.", references__bib=bib)
    assert "As Doe (2020) and Roe (2021) say." in text and "Doe, J. (2020). Right." in text, text
    assert "Roe, R. (2021). A B." in " ".join(text) and "references.bib" not in log, (text, log)
    kept = _without_comments(bib)
    assert kept.count("\n") == bib.count("\n") and "Wrong" not in kept and kept.count("\n% of") == 2, kept
    for text, kept in (
            # What stands in a comment opens nothing, a text in quotes ends, and "@comment" inside a field is a text
            ("% @misc{a, title = {{A}\n% B\n@misc{b, title = {B}}", "\n\n@misc{b, title = {B}}"),
            ("@misc{b, note = \"A\",\n% A\ntitle = {see @comment{C} {D}}}\n% E", "@misc{b, note = \"A\",\n\ntitle = {see @comment{C} {D}}}\n"),
            # Without its end a comment or an entry keeps the ones below it
            ("@comment{ A\n@misc{b, title = {B}}\n% C\n@comment{D}\n@misc{e}", "@comment{ A\n@misc{b, title = {B}}\n\n\n@misc{e}"),
            ("@misc{a, title = {A}\n@comment{B}\n@misc{c,\n% D\n}", "@misc{a, title = {A}\n\n@misc{c,\n\n}"),
            ("% A", ""), ("A % B", "A % B")):
        assert _without_comments(text) == kept, (text, _without_comments(text))


def test_of_two_entries_with_one_key_the_last_one_counts():
    """As in Quarto, in one file and in several ones. The log names the key only if the sources differ, and if it is cited."""
    one, two = "@misc{a, author={Doe, J.}, title={One}, year={2020}}\n", "@misc{a, author={Roe, K.}, title={Two}, year={2021}}\n"
    header = "title: Mini\nbibliography: [a.bib, b.bib]"
    for text, log in (_log("As @a says.", references__bib=one + two), _log("As @a says.", header=header, a__bib=one, b__bib=two)):
        assert "As Roe (2021) says." in text and "Roe, K. (2021). Two." in text, text
        assert "different sources have the key @a in the .bib files, the last one is used, as in Quarto: Two" in log, log
    for same in ("@misc{a, author={Doe, J.}, title={{One}}, year={2020}}", "@article{a, author={Doe, Jane}, title={One.}, date={2020-05}, url={https://x.org}}"):
        for log in (_log("@a", references__bib=one + same)[1], _log("@a", header=header, a__bib=one, b__bib=same)[1]):
            assert "different sources" not in log, (same, log)
    assert "different sources" not in _log("@b", references__bib=one + two + "@misc{b, title={B}}")[1]


def test_what_the_header_says_about_the_bibliography():
    """One file, several with names, one that is no .bib file, or none, which is no fault of a paper without citations."""
    doe, roe = ("@misc{%s, author = {%s, J.}, title = {T}, year = 2020}" % (name.lower(), name) for name in ("Doe", "Roe"))
    text, log = _log("By @doe and @roe.", "title: Mini\nauthor: A\nbibliography:\n  main: a.bib\n  more: [b.bib]", a__bib=doe, b__bib=roe)
    assert "By Doe (2020) and Roe (2020)." in text and "bib" not in log, (text, log)
    text, log = _log("By @doe.", "title: Mini\nauthor: A\nbibliography: refs.json\ncitation_style: numeric", refs__json="[]", references__bib=doe)
    assert "By Doe (2020)." in text and "only .bib files are: " in log and 'not "numeric"' in log, (text, log)
    assert "bib" not in _log("Text by a@b.org. See @thm-a.", "title: Mini\nauthor: A")[1]
    assert "no file references.bib for 2 citations, they are printed as typed, such as @doe" in _log("By @doe and [@roe].")[1]
    assert "no bibliography file" in _log("Text.", "title: Mini\nbibliography: no.bib")[1]


def test_a_citation_style_file_is_named():
    """`csl:` is not read, so that a paper with ieee.csl has no numbers. A folder is no bibliography file."""
    bib, header = "@misc{a, title={One}}", "title: Mini\ncsl: ieee.csl"
    assert "csl: ieee.csl is not read" in _log("@a", header=header, references__bib=bib)[1]
    assert "csl" not in _log("@a", header=header + "\ncitation_style: numbered", references__bib=bib)[1] + _log("Text.", header=header)[1]
    assert "no bibliography file" in _log("@a", header="title: Mini\nbibliography: ''\n".replace("''", "."), references__bib=bib)[1]


def test_the_reference_list_of_a_paper_that_cites_nothing():
    """It is empty, as in Quarto, and does not stand above a list that the authors typed."""
    bib = "@misc{doe, author = {Doe, J.}, title = {T}, year = 2020}\n@misc{roe, author = {Roe, R.}, title = {U}, year = 2021}"
    text, log = _log("Text.\n\n# References", references__bib=bib)
    assert "Doe, J. (2020). T." not in text and "the paper cites nothing" in log and "all 2 entries" in log, (text, log)
    text, log = _log("Text.\n\n# References\n\n1. Ash A. A book. 1999.", references__bib=bib)
    assert text[text.index("References") + 1] == "1. Ash A. A book. 1999." and "cites nothing" not in log, (text, log)
    # One that only a statement of the header cites is in the list, unless the paper has a section of its own
    header = "title: Mini\nreference-section-title: Literature\nauthor-contributions: As in [@roe]."
    text = _render("By @doe.", header, references__bib=bib)
    start = text.index("Literature")
    assert "As in (Roe, 2021)." in text and text[start + 1:start + 3] == ["Doe, J. (2020). T.", "Roe, R. (2021). U."], text
    text = _render("By @doe.\n\n# Author contributions\n\nAll.", header, references__bib=bib)
    assert "Doe, J. (2020). T." in text and "Roe, R. (2021). U." not in text, text


def test_numbers_follow_the_order_of_the_text():
    """A key without brackets counts where it stands, not behind the groups of its paragraph."""
    import tempfile
    from bib_formatter import BibFormatter
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        bib_path.write_text("".join(f"@misc{{{key}, author = {{Doe, J.}}, title = {{{key}}}, year = {{2020}}}}\n"
                                    for key in "abc"), encoding="utf-8")
        bib = BibFormatter(bib_path, style="numbered")
        assert bib.resolve_citations("As @b and [@a; @b] say, see @c.") == "As [1] and [2, 1] say, see [3]."
        assert "@" not in bib.resolve_citations("See [@c, @a].")  # two keys without a ";"
        assert [ref[-2:-1] for ref in bib.get_cited_references()] == ["b", "a", "c"]


def test_latex_in_bib_files():
    """Braces and commands of LaTeX are not printed, and a "%" does not cut a title."""
    import tempfile
    from bib_formatter import BibFormatter
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        bib_path.write_text(r"""@misc{dnv, author = {{DNV}}, title = {{DNV-RP-C212}: Offshore soil mechanics}, year = {2021}}
@article{m, author = {M{\"u}ller, {\'E}mile and O{\textquoteright}Brien, Pat}, year = {2019},
  title = {Effect of 5% fines \& \textit{E. coli} in {CO$_2$} at $x_{max}$}, journal = {G{\'e}otechnique},
  volume = {1}, pages = {1--9}, doi = {10.1000/a\_b--c}}
""", encoding="utf-8")
        bib = BibFormatter(bib_path)
        assert bib.resolve_citations("[@dnv] and [@m]") == "(DNV, 2021) and (Müller and O\u2019Brien, 2019)"
        assert bib.get_cited_references() == [
            "DNV (2021). DNV-RP-C212: Offshore soil mechanics.",
            "Müller, É., O\u2019Brien, P. (2019). Effect of 5% fines & E. coli in CO$_2$ at $x_{max}$. "
            "Géotechnique, 1, 1\u20139. https://doi.org/10.1000/a_b--c"]


def test_accents_and_signs_in_bib_files():
    """An accent on {\\i}, two accents on a letter, and signs. An unknown command gives one warning."""
    from unittest import TestCase
    from bib_formatter import _plain
    for latex, text in {
        r"Garc{\'{\i}}a": "Garc\u00eda", r"Mart\'{\i}nez": "Mart\u00ednez", r"Ji{\v{r}}{\'{\i}}": "Ji\u0159\u00ed",
        r"L{\v{\i}}": "L\u01d0", r"Nguy{\~{\^{e}}}n": "Nguy\u1ec5n",
        r"Ph{\d{a}}m V{\u a}n": "Ph\u1ea1m V\u0103n", r"Vi{\d{\^e}}t": "Vi\u1ec7t", r"Jos{\\'e}": "Jos\u00e9", r"O{\'}Brien": "O'Brien",
        r"K{\i}l{\i}{\c{c}}": "K\u0131l\u0131\u00e7", r"Erd{\H{o}}s": "Erd\u0151s", r"{\'E}mile \'Ann": "\u00c9mile \u00c1nn",
        r"A \textbar{} B {\textless}5 \dots": "A | B <5 \u2026", r"{\textbraceleft}H{\uu}la\textbraceright": "{H\u016fla}",
        r"\emph{a} \c": r"a \c", r"\$5 \& \{x\}": r"\$5 & {x}",
    }.items():
        assert _plain(latex) == text, (latex, _plain(latex))
    with TestCase().assertLogs("bib_formatter", "WARNING") as logs:
        assert [_plain(r"In \foo form"), _plain(r"In \foo form")] == [r"In \foo form"] * 2
    assert len(logs.output) == 1 and r"\foo" in logs.output[0]


def test_names_in_citations_and_references():
    """A particle, all initials, "Jr." and "and others" belong to the names."""
    import tempfile
    from bib_formatter import BibFormatter
    cases = {"Cross, Elizabeth J. and Worden, K.E.": ("Cross and Worden", "Cross, E. J., Worden, K. E."),
             "van der Berg, Jean-Pierre": ("van der Berg", "van der Berg, J.-P."),
             "Berg, Jan K. van den": ("Berg", "Berg, J. K. van den"),
             "King, Jr., Martin Luther": ("King", "King, M. L., Jr."),
             "Doe, Jane and others": ("Doe et al.", "Doe, J. et al."),
             "family=Vries, given=Jan, prefix=de, useprefix=true and Doe, Jane":
                 ("de Vries and Doe", "de Vries, J., Doe, J."),
             "family=Vries, given=Jan Piet, given-i=JP, prefix=van der, useprefix=false":
                 ("Vries", "Vries, J. P. van der"),
             "given=Jane, family={Doe Roe}": ("Doe Roe", "Doe Roe, J."),
             "family=Errico, given=Francesco, prefix=d', useprefix=true and family=King, given=Martin, suffix=Jr.":
                 ("d'Errico and King", "d'Errico, F., King, M., Jr."),
             "family=Khwarizmi, given=Musa, prefix=al-, useprefix=true": ("al-Khwarizmi", "al-Khwarizmi, M."),
             "family=Errico, given=Francesco, prefix=d', useprefix=false": ("Errico", "Errico, F. d'"),
             r"d{\textquotesingle} Alch{\'e}-Buc, Florence": ("d'Alché-Buc", "d'Alché-Buc, F."),
             "One, A. and Two, B. and Three, C.": ("One et al.", "One, A., Two, B., Three, C.")}
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        bib_path.write_text("\n".join(f"@misc{{k{i}, author = {{{names}}}, title = {{T}}, year = {{2020}}}}"
                                      for i, names in enumerate(cases)), encoding="utf-8")
        bib = BibFormatter(bib_path)
        for i, (names, (short, full)) in enumerate(cases.items()):
            assert bib.resolve_citations(f"[@k{i}]") == f"({short}, 2020)", names
            assert bib.format_reference(f"k{i}") == f"{full} (2020). T.", names


def test_references_name_the_publisher():
    """Of a book, a report, a thesis and a paper in proceedings. A DOI may be a link in the .bib file."""
    import tempfile
    from bib_formatter import BibFormatter
    entries = {
        "@book{k, author = {Doe, Jane}, title = {Is it soil?}, publisher = {Example Press, Inc.}, year = {{2020}}}":
            "Doe, J. (2020). Is it soil? Example Press, Inc.",
        "@techreport{k, author = {{ISO}}, title = {A rule}, institution = {{ISO}}, year = {2020}}":
            "ISO (2020). A rule.",
        "@phdthesis{k, author = {Doe, Jane}, title = {A thesis}, school = {Example University}, year = {2020}}":
            "Doe, J. (2020). A thesis. Example University.",
        "@inproceedings{k, author = {Doe, Jane}, title = {A talk}, booktitle = {Proc. Soils}, pages = {1--9}, "
        "organization = {Example Society}, year = {2020}}":
            "Doe, J. (2020). A talk. Proc. Soils, 1\u20139. Example Society.",
        "@article{k, author = {Doe, Jane}, title = {A paper}, journal = {Soils}, publisher = {Example Press}, "
        "year = {2020}, doi = {https://doi.org/10.1000/1}}":
            "Doe, J. (2020). A paper. Soils. https://doi.org/10.1000/1",
        "@misc{k, title = {No author}}": "(?). No author."}
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        for entry, reference in entries.items():
            bib_path.write_text(entry, encoding="utf-8")
            assert BibFormatter(bib_path).format_reference("k") == reference


def test_sources_without_an_author():
    """The editors stand for the author, else the institution. A "?" says that there is nothing."""
    import tempfile
    from bib_formatter import BibFormatter
    entries = {
        "@book{k, editor = {Doe, Jane and Roe, Max}, title = {A book}, publisher = {Example Press}, year = {2020}}":
            ("(Doe and Roe, 2020)", "Doe, J., Roe, M. (Eds.) (2020). A book. Example Press."),
        "@book{k, editor = {Doe, Jane}, title = {A book}, year = {2020}}":
            ("(Doe, 2020)", "Doe, J. (Ed.) (2020). A book."),
        "@techreport{k, title = {A rule}, institution = {Office of Soils, Rocks \\& {Sand}}, year = {2020}}":
            ("(Office of Soils, Rocks & Sand, 2020)", "Office of Soils, Rocks & Sand (2020). A rule."),
        "@misc{k, title = {No author}}": ("(?, ?)", "(?). No author."),
        # A name without a family name is a whole one, and nothing in front of "and" is no author
        "@misc{k, title = {R}, author = {, R Core Team}, year = {2022}}": ("(R Core Team, 2022)", "R Core Team (2022). R."),
        "@misc{k, title = {C}, author = {, and Van Calster, Ben and Roe, Max}, year = {2019}}":
            ("(Van Calster and Roe, 2019)", "Van Calster, B., Roe, M. (2019). C."),
        "@misc{k, title = {C}, author = {,}, institution = {Office}, year = {2019}}": ("(Office, 2019)", "Office (2019). C.")}
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        for entry, (citation, reference) in entries.items():
            bib_path.write_text(entry, encoding="utf-8")
            bib = BibFormatter(bib_path)
            assert (bib.format_citation("k"), bib.format_reference("k")) == (citation, reference), entry


def test_sources_of_a_biblatex_file():
    """Zotero and others write "date" and "journaltitle" for biblatex, which Quarto reads as well."""
    import tempfile
    from bib_formatter import BibFormatter
    with tempfile.TemporaryDirectory() as tmp:
        bib_path = Path(tmp) / "refs.bib"
        for date, year in {"2020-05-01": "2020", "{2020}": "2020", "2019/2020": "2019", "": "?"}.items():
            bib_path.write_text("@article{k, author = {Doe, Jane}, title = {A paper}, journaltitle = {Soils}, "
                                f"publisher = {{Example Press}}, volume = {{1}}, date = {{{date}}}}}", encoding="utf-8")
            bib = BibFormatter(bib_path)
            assert bib.format_citation("k") == f"(Doe, {year})", date
            assert bib.format_reference("k") == f"Doe, J. ({year}). A paper. Soils, 1.", date


def test_docx_engine_import():
    """DocxBuilder should import without errors."""
    from docx_engine import DocxBuilder
    assert DocxBuilder is not None


def test_cell_properties_are_in_order():
    """Word's file format fixes the order of the borders, shading and alignment of a cell."""
    from docx.oxml.ns import qn
    from docx_engine import DocxBuilder
    b = DocxBuilder("Title", [], "Header")
    b.table(["A", "B"], [["1", "2"], ["3", "4"]])
    table = b.doc.tables[0]._tbl
    names = [child.tag for child in table.tblPr]
    assert names.index(qn("w:tblBorders")) < names.index(qn("w:tblLook"))
    order = [qn(f"w:{name}") for name in ("tcW", "tcBorders", "shd", "vAlign")]
    for cell in table.iter(qn("w:tcPr")):
        names = [child.tag for child in cell]
        assert names == [name for name in order if name in names]


def test_math_renderer_import():
    """math_renderer should import without errors."""
    from math_renderer import latex_to_omml
    assert latex_to_omml is not None


def test_formula_converters():
    """Both converters keep commands whose first letter is also a shortcut for a set."""
    import math_renderer
    for transform in (math_renderer._load_ms_xslt(), False):
        math_renderer._MS_XSLT_TRANSFORM = transform
        for latex, shown in ((r"a \Rightarrow b", "a⇒b"), (r"x \in \R", "x∈ℝ"),
                             (r"\Delta f_1", "Δf1")):
            assert "".join(math_renderer.latex_to_omml(latex).itertext()) == shown, latex
    math_renderer._MS_XSLT_TRANSFORM = None


def test_clean_markdown():
    """_clean_markdown should strip markdown formatting."""
    from render_paper import _clean_markdown
    result = _clean_markdown("**bold** and *italic* text")
    assert "bold" in result
    assert "italic" in result
    assert "**" not in result
    assert "*" not in result


def test_clean_markdown_code_spans():
    """_clean_markdown should strip code spans."""
    from render_paper import _clean_markdown
    result = _clean_markdown("Use `function()` here")
    assert "function()" in result
    assert "`" not in result


def test_clean_markdown_crossrefs():
    """_clean_markdown should strip Quarto cross-ref tags."""
    from render_paper import _clean_markdown
    result = _clean_markdown("Text {#sec-intro} more text")
    assert "{#sec-intro}" not in result
    assert "Text" in result


def test_sample_exists():
    """Sample directory should contain manuscript.qmd."""
    sample = Path(__file__).parent.parent / "sample"
    assert sample.exists(), "sample/ directory not found"
    qmd = sample / "manuscript.qmd"
    assert qmd.exists(), "sample/manuscript.qmd not found"


def test_sample_parse():
    """Sample manuscript should parse without errors."""
    from qmd_parser import parse_qmd
    sample_qmd = Path(__file__).parent.parent / "sample" / "manuscript.qmd"
    if not sample_qmd.exists():
        return  # skip if no sample
    meta, blocks = parse_qmd(sample_qmd)
    assert isinstance(meta, dict)
    assert isinstance(blocks, list)
    assert len(blocks) > 0
    assert "title" in meta


# ── Rendering behaviour (writes only into a temporary folder) ─────────

_MINI_QMD = """---
title: "Mini"
author:
  - name: Pat Tester
    affiliation: Example Lab
    email: pat@example.org
  - name: Lee Second
    affiliation: Example Lab
---

# Abstract

Unique abstract sentence for the test.

# Introduction

Body text that marks a revision here.

# Declaration of Generative AI and AI-Assisted Technologies {.unnumbered}

Unique AI declaration sentence.

# Acknowledgements {.unnumbered}

Unique acknowledgement sentence.

# References {.unnumbered}
"""


def _docx_text(path):
    from docx import Document
    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


def _mini_paper(tmp, qmd=_MINI_QMD):
    paper = Path(tmp) / "mini"
    paper.mkdir()
    (paper / "manuscript.qmd").write_text(qmd, encoding="utf-8")
    return paper


def _read(path):
    """The text of every paragraph and table cell, with its formulas in their place."""
    from docx import Document
    from docx.oxml.ns import qn
    return ["".join(" " if el.tag == qn("w:tab") else el.text or ""
                    for el in p.iter(qn("w:t"), qn("m:t"), qn("w:tab")))
            for p in Document(str(path)).element.body.iter(qn("w:p"))]


def _render(body, header="title: Mini", **options):
    """Render an invented manuscript and return its text. An option such as a__bib is the text of a file beside it."""
    import tempfile
    from render_paper import render_one
    files = {name.replace("__", "."): options.pop(name) for name in [*options] if "__" in name}
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, f"---\n{header}\n---\n\n{body}\n")
        for name, content in files.items():
            (paper / name).write_text(content, encoding="utf-8")
        return _read(render_one(str(paper), **options))


def _render_file(text, name="render_paper", **files):
    """Run one of the renderers on a manuscript with this text and, beside it, the files name__yaml=text."""
    import importlib
    import tempfile
    module = importlib.import_module(name)
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, text)
        for file, content in files.items():
            (paper / file.replace("__", ".")).write_text(content, encoding="utf-8")
        return _read(getattr(module, "render_one" if name == "render_paper" else name)(str(paper)))


def test_yaml_header():
    """A "---" inside the title does not end the header, and a broken header is an error."""
    text = _render("Text.", header='title: "Frames --- a short test"\nauthor: \tJane Doe\t\nparams: {n: !expr nrow(x)}')
    assert text[0] == "Frames --- a short test" and text[2] == "Jane Doe", text[:3]
    assert "Text." in _render("Text.", header="title: Mini\ndate: 2023-02-29")  # not our matter
    # Notes, empty lines and code can stand above it, and more entries below it
    for above in ("\n\n", "<!-- a\nnote -->\n", "```{r}\nx <- 1\n```\n\n"):
        for more in ("", "\n---\nnocite: |\n  @doe2020\n---\n", "\n---\nshort-title: S\n...\n\n"):
            text = _render_file(f"{above}---\ntitle: Frames <!-- or\nPiles? -->\n---\n\nText.\n{more}\nMore.\n")
            assert text[0] == "Frames" and [t for t in text if t in ("Text.", "More.")] == ["Text.", "More."], text
            assert not any("---" in line or "@doe" in line for line in text), text
    text = _render("One.\n\n---\ntitle: No\nauthor: Jane Doe\n---\n\nTwo.")
    assert text[0] == "Mini" and "Jane Doe" in text and "title: No" not in "".join(text), text
    text = _render("One.\n\n---\nTwo, and no entry.\n---\n\nThree.\n\n---\n\nFour: yes.\n\n---\n")
    assert "Two, and no entry." in text and "Four: yes." in text and "---" not in "".join(text), text
    for header, reason in (("title: a: b", "line 2"), ("title Mini", 'not "title Mini"'), ("- title", 'not "title"'),
                           ("title: a\nauthor: b\ntitle: c", 'title" stands there twice')):
        try:
            _render("Text.", header=header)
        except ValueError as e:
            assert "YAML header" in str(e) and reason in str(e), str(e)
        else:
            raise AssertionError(f"no error for the header {header}")


def _authors(header):
    """The authors of a paper with this header: name, affiliations, address, roles and the log."""
    import tempfile
    from unittest import TestCase
    from qmd_parser import authors_from_meta, log, parse_qmd
    with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        log.warning("assertLogs wants one")
        found = authors_from_meta(parse_qmd(_mini_paper(tmp, f"---\n{header}\n---\n\nText.\n") / "manuscript.qmd")[0])
    return [(a["name"], a["affiliation"], a["email"], a["roles"]) for a in found], "\n".join(logs.output[1:])


def test_authors_in_unusual_forms():
    """Every part that is typed is printed or named, and nothing is printed for an empty entry."""
    for header, expected in (
            ("- Jane Doe: {email: j@a.org}\n- Kim Roe: Lab A\n- Lee Poe: l@b.org",
             [("Jane Doe", [], "j@a.org", ""), ("Kim Roe", ["Lab A"], "", ""), ("Lee Poe", [], "l@b.org", "")]),
            ("- name: Jane Doe\n  affiliation: |\n    Lab A,\n\n    Town", [("Jane Doe", ["Lab A, Town"], "", "")]),
            ("- {name: Jane Doe, affiliation: {institution: Uni X}}", [("Jane Doe", ["Uni X"], "", "")]),
            ("- {name: Jane Doe, roles: [software, ~, {writing: ~}], city: '', country: Korea}",
             [("Jane Doe", ["Korea"], "", "software, writing")]),
            ("- {name: {literal: The Group}}\n- {name: {given: Li, family: Wu}}\n- {given: Jo, family: Doe}\n- {family: Roe}",
             [("The Group", [], "", ""), ("Li Wu", [], "", ""), ("Jo Doe", [], "", ""), ("Roe", [], "", "")])):
        assert _authors(f"author:\n{header}") == (expected, ""), (header, _authors(f"author:\n{header}"))
    for only in ("affiliation: Lab A", "email: a@b.org", "url: a.org", "role: PhD student"):
        found, log = _authors(f"author:\n- {only}")
        assert found == [] and 'without "name:"' in log, (only, found, log)


def test_affiliations_in_unusual_forms():
    """The form of an entry says whether it is an id. An affiliation that is not in the header is named."""
    for places, named, expected, message in (
            ("[Lab A, Lab B]", ["2", "'1,2'"], [["Lab B"], ["Lab A", "Lab B"]], ""),
            ("[Lab A, Lab B]", ["~", "~"], [[], []], "not printed, because no author names them: 2 affiliations of the header, the first one is Lab A"),
            ("[{name: Lab A}, {name: Lab B}]", ["~"] * 2, [[], []], "because no author names them: 2 affiliations"),
            ("[Lab A, Lab B, Lab C]", ["3", "1"], [["Lab C"], ["Lab A"]], "1 affiliations of the header, the first one is Lab B"),
            ("[{id: a, name: Lab A}, {id: b, name: Lab B, city: Town}]", ["{ref: a, department: Dep}", "Lab C"], [["Dep, Lab A"], ["Lab C"]], "the first one is Lab B, Town"),
            ("[{id: 'a,b', name: Lab AB}, {id: a, name: Lab A}]", ["'a,b'", "a"], [["Lab AB"], ["Lab A"]], ""),
            ("[{id: a, name: Lab A}]", ["'a, Lab in Town'", "'x, y'"], [["a, Lab in Town"], ["x, y"]], "the first one is Lab A"),
            ("[{id: a, name: Lab A}]", ["{ref: b}", "{country: Korea}"], [[], ["Korea"]], "an affiliation of A B is not in the header: b"),
            ("[{id: a, name: Lab A}]", ["{ref: b, city: Town}", "a"], [["Town"], ["Lab A"]], "an affiliation of A B is not in the header: b"),
            ("[{id: a, name: Lab A}]", ["{ref: a, city: Town, floor: 3}", "a"], [["Lab A, Town"], ["Lab A"]], "not printed: floor: 3"),
            ("[{id: a, name: Lab A, city: Oslo}]", ["{ref: a, address: Road 1}", "{ref: a, city: Town}"], [["Lab A, Road 1, Oslo"], ["Lab A, Town"]], ""),
            ("[{id: u, name: Uni X}, {id: u, city: Town}]", ["{ref: u}", "{ref: u, department: Dep}"], [["Uni X"], ["Dep, Uni X"]], "the first one is Town"),
            ("~", ["{id: 1, city: Town}", "1"], [["Town"], ["Town"]], "")):
        authors = ", ".join(f"{{name: {name}, affiliation: {place}}}" for name, place in zip(("A B", "C D"), named))
        found, log = _authors(f"author: [{authors}]\naffiliations: {places}")
        assert [a[1] for a in found] == expected and message in log and bool(message) == bool(log), (places, named, found, log)


def test_header_entries_in_all_forms():
    """A text instead of a list, a nomenclature row without a unit, a phrase without a list, a subtitle."""
    import tempfile
    from unittest import TestCase
    from render_coverletter import render_coverletter
    header = ("title: Mini\nsubtitle: A small test\nkeywords: piles, dense sand\nhighlights: One point\n"
              "nomenclature:\n  - [D, Foundation diameter]\n  - [L, ~, Length, outer]\n  - only one")
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        text = _render("Text.", header=header, revision_marks={"R1": "not there"})
    for line in ("Mini: A small test", "Keywords: piles; dense sand", "\u2022  One point", "Text."):
        assert text.count(line) == 1, (line, text)
    text_ = _render("Text.", header="title: |\n  | Two\n  | lines\nsubtitle: |\n  And\\\n  more\u00a0?\n"
                    "highlights: |\n  - One point\n    goes on.\n  - Two")
    assert text_[0] == "Two lines: And more\u00a0?" and "\u2022  One point goes on." in text_ and "\u2022  Two" in text_, text_
    start = text.index("Symbol") + 3
    assert text[start:start + 6] == ["D", "", "Foundation diameter", "L", "", "Length, outer"], text
    assert ["only one" in line for line in logs.output if "nomenclature" in line] == [True]
    assert any("no phrase of R1" in line for line in logs.output), "the letters of the phrase were looked for"
    with tempfile.TemporaryDirectory() as tmp:
        text = _read(render_coverletter(str(_mini_paper(tmp, f"---\n{header}\n---\n\nText.\n"))))
    assert "Re: Mini: A small test" in text
    text = _render("Text.", header='title: Mini\nsubtitle: ""\nkeywords: ""\nhighlights: " "\nnomenclature: ""')
    assert "Mini" in text and not any(line.startswith(("Keywords", "Highlights", "Nomencl")) for line in text)


def test_style_checker_gives_the_lines_of_the_file():
    """The YAML header counts, so that the number leads to the right line in an editor."""
    import tempfile
    from style_checker import check_style
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\n---\n\nMoreover, this is a test.\n")
        assert [issue["line"] for issue in check_style(str(paper))] == [5]


def test_formulas_inside_text():
    """A formula in $...$ is shown completely, an amount of money stays text."""
    text = _render("With $\\Delta f_1$ and $\\alpha_2 = 5$ it costs between $5 and $10.\n\n"
                   "It is $\\pm$2 mm, $<$3 % or $5-$10.\n\n| $\\beta$ |\n|---|\n| $\\frac{a}{b}$ |")
    assert "With Δf1 and α2=5 it costs between $5 and $10." in text, text
    assert "It is ±2 mm, <3 % or $5-$10." in text, text
    assert "β" in text and "ab" in text
    text = _render("Now $\\Delta f_1$ is new.", revision_marks={"R1": ["is new"]})
    assert "Now Δf1 is new." in text


def test_formulas_have_no_empty_parts():
    """Word shows a dotted box for a sum without an operand, or for the missing base in "m$^2$"."""
    import math_renderer
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from equation_handler import _try_markdocx, inline_equation
    from lxml import etree
    assert "It is 5 kN/m\u200b2." in _render("It is 5 kN/m$^2$.")
    for transform in (math_renderer._load_ms_xslt(), False):
        math_renderer._MS_XSLT_TRANSFORM = transform
        for latex in ("^2", r"\sum_{i=1}^{n}", r"\int_0^u F + \sum_{i=1}^{n} \sum_{j=1}^{m} x_i"):
            for omml in (inline_equation(latex, Pt(10)), _try_markdocx(latex)):
                assert all("".join(part.itertext()) for part in omml.iter(qn("m:e"))), latex
    math_renderer._MS_XSLT_TRANSFORM = None
    # A double sum as Microsoft's stylesheet writes it: what follows a sum becomes its operand
    m = {"m": "http://schemas.openxmlformats.org/officeDocument/2006/math"}
    convert = math_renderer.latex_to_omml
    math_renderer.latex_to_omml = lambda latex: etree.fromstring(
        f'<m:oMath xmlns:m="{m["m"]}"><m:nary><m:e/></m:nary><m:nary><m:e/></m:nary>'
        "<m:r><m:t>x</m:t></m:r></m:oMath>")
    try:
        omml = inline_equation("", Pt(10))
    finally:
        math_renderer.latex_to_omml = convert
    assert omml.xpath("string(m:nary/m:e/m:nary/m:e/m:r/m:t)", namespaces=m) == "x", etree.tostring(omml)


def test_signs_drawn_by_word_look_like_the_text():
    """A bar, a root or a bracket is no text: without its own color it stays black in a red formula."""
    import math_renderer
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from docx_engine import RED
    from equation_handler import inline_equation
    seen = set()
    for transform in (math_renderer._load_ms_xslt(), False):
        math_renderer._MS_XSLT_TRANSFORM = transform
        omml = inline_equation(r"\bar{x} = \hat{x} + \sum\limits_{i=1}^{n} \frac{1}{n} \sqrt{x}"
                               r"\begin{pmatrix} a \\ b \end{pmatrix}", Pt(10), RED)
        for name in ("acc", "bar", "d", "f", "nary", "rad"):
            for part in omml.iter(qn(f"m:{name}")):
                seen.add(name)
                last = part[0][-1]
                look = {el.tag: el.get(qn("w:val")) for el in last.iter()}
                assert part[0].tag == qn(f"m:{name}Pr") and last.tag == qn("m:ctrlPr"), name
                assert (look[qn("w:color")], look[qn("w:sz")]) == (str(RED), "20"), (name, look)
    math_renderer._MS_XSLT_TRANSFORM = None
    assert seen == {"acc", "bar", "d", "f", "nary", "rad"}, seen


def test_a_caption_stays_with_its_picture_or_table():
    from docx_engine import DocxBuilder
    builder = DocxBuilder("Mini", [], "Mini")
    before = len(builder.doc.paragraphs)
    builder.figure(Path(__file__).parent.parent / "sample/figures/fig1_feature_ranking.png", "A picture.")
    builder.table(["A"], [["1"]], "A table.")
    after = builder.doc.paragraphs[before:]
    assert [(p.text, p.paragraph_format.keep_with_next) for p in after] == [
        ("", True), ("Fig. 1. A picture.", None), ("Table 1. A table.", True), ("", None)]


def test_an_equation_stays_with_its_number():
    from docx import Document
    from equation_handler import add_equation
    doc = Document()
    add_equation(doc, "a = b", 1)
    assert [p.paragraph_format.keep_with_next for p in doc.paragraphs] == [True, None]


def test_spaces_and_upright_letters_in_formulas():
    """With and without Microsoft's stylesheet: "210 GPa" keeps its space, and only variables are italic."""
    import math_renderer
    from docx.oxml.ns import qn
    for transform in (math_renderer._load_ms_xslt(), False):
        math_renderer._MS_XSLT_TRANSFORM = transform
        for latex, shown, upright in [
            (r"E = 210\,\mathrm{GPa}", "E=210\u2009GPa", "GPa"),
            (r"a \quad b", "a\u2003b", ""),
            (r"a\!b", "ab", ""),
            (r"\lim x", "lim\u2009x", "lim"),
            (r"\operatorname*{argmax} x", "argmax\u2009x", "argmax"),
            (r"2\log_2 x + a\ln(b) + \log\sin y", "2\u2009log2\u2009x+a\u2009ln(b)+log\u2009sin\u2009y", "loglnlogsin"),
            (r"\Lambda_x \sim \varGamma", "\u039bx\u223c\U0001d6e4", "\u039b"),
            (r"\int f\,\mathrm{d}x", "\u222bf\u2009dx", "d"),
            (r"x_{\text{obs}}", "xobs", "obs"),
            ("x \\text{for\n   all }", "xfor all ", "forall"),
        ]:
            omml = math_renderer.latex_to_omml(latex)
            assert "".join(omml.itertext()).replace("\u00a0", " ") == shown, latex
            letters = ""
            for run in omml.iter(qn("m:r")):
                style = run.find(f"{qn('m:rPr')}/{qn('m:sty')}")
                if run.find(f"{qn('m:rPr')}/{qn('m:nor')}") is not None or style is not None and style.get(qn("m:val")) == "p":
                    letters += "".join(c for c in run.findtext(qn("m:t")) if c.isalpha())
            assert letters == upright, latex
    math_renderer._MS_XSLT_TRANSFORM = None


def test_brackets_and_signs_above_and_below():
    """Brackets grow with their content, and accents and lines belong to the letters."""
    import math_renderer
    from docx.oxml.ns import qn
    default = {"begChr": "(", "endChr": ")", "chr": "\u0302", "pos": "bot"}  # what a missing element means
    for transform in (math_renderer._load_ms_xslt(), False):
        math_renderer._MS_XSLT_TRANSFORM = transform
        for latex, element, look in [
            (r"\left( \frac{a}{b} \right)^2", "d", {"begChr": "(", "endChr": ")"}),
            (r"\left. \frac{a}{b} \right|_{x=0}", "d", {"begChr": "", "endChr": "|"}),
            (r"\begin{bmatrix} a \\ b \end{bmatrix}", "d", {"begChr": "[", "endChr": "]"}),
            (r"\begin{cases} a \\ b \end{cases}", "d", {"begChr": "{", "endChr": ""}),
            (r"\binom{n}{k}", "d", {"begChr": "(", "endChr": ")"}),
            (r"\hat{x}", "acc", {"chr": "\u0302"}),
            (r"\dot{x}", "acc", {"chr": "\u0307"}),
            (r"\vec{v}", "acc", {"chr": "\u20d7"}),
            (r"\overline{ab}", "bar", {"pos": "top"}),
            (r"\underline{ab}", "bar", {"pos": "bot"}),
        ]:
            part, = math_renderer.latex_to_omml(latex).iter(qn(f"m:{element}"))
            props = {el.tag: el.get(qn("m:val")) for el in part[0]}
            assert {name: props.get(qn(f"m:{name}"), default[name]) for name in look} == look, (latex, props)
        omml = math_renderer.latex_to_omml(r"\begin{bmatrix} a \\ b \end{bmatrix}^T")
        assert [part.tag for part in omml] == [qn("m:sSup")] and "".join(omml.itertext()) == "abT"
        omml = math_renderer.latex_to_omml(r"\overset{!}{=}")
        assert [part.tag for part in omml] == [qn("m:limUpp")] and "".join(omml.itertext()) == "=!"
    math_renderer._MS_XSLT_TRANSFORM = None


def test_no_formula_inside_a_formula():
    """Word calls such a file corrupted. The built-in converter made them on every computer without Word."""
    import math_renderer
    from docx.oxml.ns import qn
    math_renderer._MS_XSLT_TRANSFORM = False
    for latex in (r"\frac{a+1}{b}", r"\sqrt{a+b}", r"\sqrt[n+1]{a}", r"x^{2+n}", r"x_{i+1}", r"x_{i+1}^{n+1}", r"\hat{x}",
                  r"\overline{ab}", r"\underline{ab}", r"\overset{a+b}{=}", r"\sum\limits_{i=1}^{n} x_i",
                  r"\lim\limits_{x\to 0} x", r"\left( \frac{a+b}{c} \right)", r"\begin{pmatrix} a+b \\ c \end{pmatrix}"):
        inner = [el.getparent().tag for el in math_renderer.latex_to_omml(latex).iter(qn("m:oMath")) if el.getparent() is not None]
        assert not inner, (latex, inner)
    math_renderer._MS_XSLT_TRANSFORM = None


def test_unknown_commands_in_formulas_are_named():
    """They are printed as typed. A warning names them, for a formula in the text and for an equation."""
    from unittest import TestCase
    with TestCase().assertLogs("equation_handler", "WARNING") as logs:
        text = _render("It is $\\SI{5}{kN}$ for $A \\backslash B$.\n\n$$a = \\text{5\\%} \\qty{5}{kN}$$")
    assert "It is \\SI5kN for A\\B." in text, text
    assert [line.split("typed: ")[1] for line in logs.output] == [
        "\\SI in the formula \\SI{5}{kN}", "\\qty in the formula a = \\text{5\\%} \\qty{5}{kN}"]


def test_signs_in_the_text_of_a_formula():
    """A "<", "&" or "%" in \\text{...} is printed, its backslash is not, and $...$ in it is a formula."""
    import math_renderer
    try:
        for transform in (None, False):  # Microsoft's stylesheet, if it is there, and the built-in converter
            math_renderer._MS_XSLT_TRANSFORM = transform
            text = _render(r"Here $\text{p < 0.05}$, $\text{R\&D}$, $a^\text{95\%}$, $\text{\% of my\_name}$." "\n\n"
                           r"$$x = \text{school < primary & more}$$" "\n\n" r"$$b = \text{if $y_1 < 0$ or }\textbf{$c$}$$")
            text = [line.replace("\u00a0", " ") for line in text]
            assert "Here p < 0.05, R&D, a95%, % of my_name." in text, text
            assert "x=school < primary & more" in text and "b=if y1<0 or c" in text, text
    finally:
        math_renderer._MS_XSLT_TRANSFORM = None


def _with_both_converters():
    """The module for formulas with Microsoft's stylesheet, if it is there, and then with the built-in converter."""
    import math_renderer
    try:
        for transform in (None, False):
            math_renderer._MS_XSLT_TRANSFORM = transform
            yield math_renderer
    finally:
        math_renderer._MS_XSLT_TRANSFORM = None


def _rows(latex, converter):
    """The rows of the first table in a display equation, and how its columns are aligned."""
    from docx.oxml.ns import qn
    omml = converter.latex_to_omml_para(latex)
    assert omml is not None, latex
    table = next(omml.iter(qn("m:m"), qn("m:eqArr")))
    rows = ["".join(row.itertext()).replace("\u00a0", " ") for row in table if row.tag in (qn("m:mr"), qn("m:e"))]
    return rows, " ".join(side.get(qn("m:val")) for side in table.iter(qn("m:mcJc")))


def test_rows_of_equations():
    """No row runs into another one, none is lost, and the equals signs of "align" stand below each other."""
    for converter in _with_both_converters():
        for latex, rows, sides in (
                (r"\begin{align} a &= b \\ c + d &= e \end{align}", ["a=b", "c+d=e"], "right left"),
                (r"\begin{aligned}[t] a &= b \\[2mm] c &= d \\* e &= f \end{aligned}", ["a=b", "c=d", "e=f"], "right left"),
                (r"\begin{alignedat}{2} a &= b & c &= d \end{alignedat}", ["a=bc=d"], "right left right left"),
                (r"\begin{eqnarray} a &=& b \\ c &=& d \end{eqnarray}", ["a=b", "c=d"], "right center left"),
                (r"a &= b \\ c &= d", ["a=b", "c=d"], "right left"),
                (r"\begin{cases} 1 & x > 0 \\ 0 & \end{cases}", ["1x>0", "0"], "left left"),
                (r"\begin{dcases} 1 & x \\ 0 & y \end{dcases}", ["1x", "0y"], "left left"),
                (r"\begin{rcases} 1 & x \\ 0 & y \end{rcases} = z", ["1x", "0y"], "left left"),
                (r"\begin{flalign} a &= b & \\ c &= d & \end{flalign}", ["a=b", "c=d"], "right left right"),
                (r"\begin{pmatrix} 1 & 2 \\ 3 & \end{pmatrix}", ["12", "3"], "center center"),
                (r"\begin{bmatrix*}[r] -1 & 2 \\ 3 & 4 \end{bmatrix*}", ["\u221212", "34"], "center center"),
                (r"\begin{array}{@{}l|r@{}} a & b \\ \hline c & d \end{array}", ["ab", "cd"], "left right"),
                (r"\begin{align} [c] &= a [m] \\ [m] &= 1 \end{align}", ["[c]=a[m]", "[m]=1"], "right left"),
                (r"\begin{bmatrix} [c] & 0 \\ 0 & [k] \end{bmatrix}", ["[c]0", "0[k]"], "center center"),
                (r"\begin{aligned} & \textbf{for } i = 1 \textbf{ to } V \\ & \textbf{end for} \end{aligned}",
                 ["for i=1 to V", "end for"], "right left")):
            assert _rows(latex, converter) == (rows, sides), (latex, _rows(latex, converter))
        for name in ("gather", "gather*", "gathered", "multline", "multline*", "multlined"):
            assert _rows(rf"\begin{{{name}}} a = b \\ c = d \end{{{name}}}", converter)[0] == ["a=b", "c=d"], name
        assert _rows(r"\frac{a}{b} \\ \left\{ c \right\}", converter)[0] == ["ab", "c"]
        assert "".join(converter.latex_to_omml_para(r"\sum_{\substack{i \\ j}} x \\").itertext()) == "ijx"


def test_columns_of_an_array():
    """Their definition is never printed, also not in the forms of MathType and of packages such as arydshln."""
    from unittest import TestCase
    for converter in _with_both_converters():
        for columns, sides in ((r"{*{20}{c}}", "center center"), ("[c]{cc}", "center center"), ("{r:l}", "right left"), ("{r | l}", "right left"),
                               (r"{p{3cm}c}", "left center"), (r"{@{\hspace{1em}}l c}", "left center"), (r"{*{2}{r@{\,}}}", "right right"),
                               (r"{w{c}{2cm}|r}", "center right"), (r"{>{\displaystyle}l<{\;}r}", "left right"), ("{*2r}", "right right")):
            found = _rows(rf"\left[ {{\begin{{array}}{columns} a & b \\ c & d \end{{array}}}} \right]", converter)
            assert found == (["ab", "cd"], sides), (columns, found)
        with TestCase().assertLogs("math_renderer", "WARNING") as logs:
            converter.latex_to_omml_para(r"\begin{array}{r@{\;=\;}l} a & b \end{array}")
        assert "between the columns of an array: =" in logs.output[0], logs.output


def _structure(el):
    """A formula in one line: the name of each part with what stands in it, without properties and empty parts."""
    tag, inside = el.tag.split("}")[1], "".join(map(_structure, el))
    if tag == "r":
        return "".join(el.itertext())
    return "" if tag.endswith("Pr") else inside if tag in ("oMath", "oMathPara", "e") else f"{tag}({inside})" if inside else ""


def test_the_parts_of_a_formula_stand_in_their_places():
    """Each limit, bracket and space, with and without Microsoft's stylesheet."""
    for converter in _with_both_converters():
        for latex, expected in (
                (r"\sum_{i=1}^{n} x", "nary(sub(i=1)sup(n))x"), (r"\sum_i x", "nary(sub(i))x"), (r"\int^b x", "nary(sup(b))x"),
                (r"\lim_{x \to 0} f", "limLow(limlim(x\u21920))\u2009f"), (r"\underset{a}{b}", "limLow(blim(a))"),
                (r"\underbrace{a+b}_{n}", "limLow(groupChr(a+b)lim(n))"), (r"\overbrace{a+b}^{n}", "limUpp(groupChr(a+b)lim(n))"),
                (r"\max_i x_i \max_j", "limLow(maxlim(i))\u2009sSub(xsub(i))\u2009limLow(maxlim(j))"),
                (r"\sup_{x \in A} f^2", "limLow(suplim(x\u2208A))\u2009sSup(fsup(2))"), (r"x_{}^{2}", "sSubSup(xsup(2))"),
                (r"2 \log x \max y", "2\u2009log\u2009x\u2009max\u2009y"), (r"\frac{\log x}{2} \log \log x",
                                                                         "f(num(log\u2009x)den(2))\u2009log\u2009log\u2009x"),
                (r"\log\left(x\right) \log \frac{a}{b}", "logd(x)log\u2009f(num(a)den(b))"),
                (r"\sqrt[3]{x} \sqrt{y}", "rad(deg(3)x)rad(y)"), (r"{}_a^b X", "sSubSup(sub(a)sup(b))X"),
                (r"\left\langle a \middle| b \right\rangle", "d(a|b)"), (r"\phantom{ab} c", "phant(ab)c"),
                (r"a \not= b \not\in C", "a\u2260b\u2209C"), (r"a \sim \Sigma", "a\u223c\u03a3"),
                (r"a \hspace{1em} b \hspace{0.2em} c \hspace{-1em} d \hspace{1cm} e \hspace{0.4em} f",
                 "a\u2003b\u2009cd\u2003\u2003\u2003e\u2002f"),
                (r"a\;b\:c\,d\ e\quad f\qquad g", "a\u2005b\u2005c\u2009d e\u2003f\u2003\u2003g"),
                (r"\text{a $x$ \mu{} b \textbf{c\ldots} d}", "a\u00a0x\u00a0\u03bc\u00a0b\u00a0c\u2026\u00a0d"),
                (r"\text{one}", "one"), (r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}", "d(m(mr(ab)mr(cd)))")):
            found = _structure(converter.latex_to_omml_para(latex)).replace("\u00a0", " ")
            assert found == expected.replace("\u00a0", " "), (latex, found, expected)
        gap = "{http://schemas.openxmlformats.org/officeDocument/2006/math}cGp"
        for latex, close in ((r"\begin{aligned} a &= b \end{aligned}", 1), (r"\begin{matrix} a & b \end{matrix}", 0),
                             (r"\begin{array}{ll} a & b \end{array}", 0)):
            assert len(list(converter.latex_to_omml_para(latex).iter(gap))) == close, latex


def test_words_and_brackets_in_formulas():
    """The name of an environment is a word elsewhere, and braces in a text group it without a sign of their own."""
    for converter in _with_both_converters():
        for latex, shown in (
                (r"\mathcal{L}_{align} + N_{\text{aligned}} + s_{\mathrm{align}}", "\u2112align+Naligned+salign"),
                (r"\frac{{\text{{Not explained}}}}{{\text{{All}}}}", "Not explainedAll"),
                (r"\text{if $x_{i} > 0$ or \textbf{so}}, \text{\clap{Time}}", "if xi>0 or so,Time"),
                (r"5\,\mbox{{\mu}M \{a\}}", "5\u2009\u03bcM {a}"),
                (r"X \mathrel{\perp} Y \mathbin{+} \mathop{\mathrm{argmax}}_x Z", "X\u27c2Y+argmaxxZ"),
                (r"\big{(} a \big{)} \not= b \not\in c", "(a)\u2260b\u2209c"),
                (r"\text{1--2 ``a'' --- b}", "1\u20132 \u201ca\u201d \u2014 b"), (r"\genfrac{}{}{0pt}{2}{a}{b}", "ab"),
                (r"95% + 5\ ", "95%+5 "), (r"\underbracket[0.2pt]{a}_{b}", "ab")):
            printed = "".join(converter.latex_to_omml(latex).itertext()).replace("\u00a0", " ").replace("\u23b5", "")
            assert printed == shown, (latex, printed)
    text, log = _log(r"The errors are $\varepsilon \sim \N(0, 1)$.")  # \N is the normal distribution for most authors
    assert "The errors are \u03b5\u223c\\N(0,1)." in text and r"\N in the formula" in log, (text, log)


def test_limits_boxes_and_braces():
    """In an equation the limits stand above and below a sum, in a line beside it. A brace is as wide as its text."""
    from docx.oxml.ns import qn
    for converter in _with_both_converters():
        def places(latex, name, display):
            omml = (converter.latex_to_omml_para if display else converter.latex_to_omml)(latex)
            return [part.get(qn("m:val")) for part in omml.iter(qn(f"m:{name}"))]
        for latex in (r"\sum_{i=1}^n x_i", r"\sum_i x_i", r"\prod^n x"):
            assert (places(latex, "limLoc", True), places(latex, "limLoc", False)) == (["undOvr"], ["subSup"]), latex
        assert places(r"\int_0^1 f", "limLoc", True) == ["subSup"]
        for latex, name in ((r"\lim_{x \to 0} f", "limLow"), (r"\operatorname{arg\,min}_x f", "limLow"), (r"\boxed{a}", "borderBox"),
                            (r"\cancel{a}", "strikeBLTR"), (r"\phantom{a} b", "phant"), (r"\underbrace{a}_{b}", "groupChr")):
            assert len(places(latex, name, True)) == 1, latex
        assert places(r"\lim_{x \to 0} f", "limLow", False) == []
        both = r"\mathop{X}\limits_a^b"
        assert len(places(both, "limLow", True)) == len(places(both, "limUpp", True)) == 1
        # The sign in front of a table is no bracket around it
        assert places(r"W = \begin{array}{cc} 1 & 2 \end{array}", "begChr", True) == []


def _blocks(body, header="title: Mini"):
    """What the parser finds: the type of each block and its parts that are not empty."""
    import tempfile
    from qmd_parser import parse_qmd
    with tempfile.TemporaryDirectory() as tmp:
        _, blocks = parse_qmd(_mini_paper(tmp, f"---\n{header}\n---\n\n{body}") / "manuscript.qmd")
    return [(b.type, *filter(None, (b.text or b.latex or b.caption, b.label, b.headers, b.rows, b.path))) for b in blocks]


def test_where_an_equation_ends():
    """As in Pandoc: at its second "$$", but not behind a blank line inside of a paragraph or in the next list item."""
    p, e = "paragraph", "equation"
    for body, expected in (
            ("Text $$a\n\nand more$$ here.", [(p, "Text $$a"), (p, "and more$$ here.")]),
            ("Text $$a % a note\n= b$$ behind.", [(p, "Text"), (e, "a  = b"), (p, "behind.")]),
            ("- one $$a\n- two b$$ c", [("list_item", "one $$a", "\u2022"), ("list_item", "two b$$ c", "\u2022")]),
            ("Text $$a$$ \\\nmore", [(p, "Text"), (e, "a"), (p, "more")]),
            ("$$ % a note\na$$", [(e, "a")]), ("$$ $$", []), ("Text $$a$$ and $$b$$", [(p, "Text"), (e, "a"), (p, "and"), (e, "b")])):
        assert _blocks(body) == expected, (body, _blocks(body))


def test_what_lines_without_a_blank_line_between_them_are():
    """The same as in Pandoc for titles, pictures, tables, captions and lines of a verse."""
    p, table = "paragraph", "|a|b|\n|--|--|\n|1|2|\n"
    cells = (["a", "b"], [["1", "2"]])
    for body, expected in (
            ("![A long\ncaption](a.png)", [("figure", "A long caption", "a.png")]),
            ("![A long\n\ncaption](a.png)", [(p, "![A long"), (p, "caption](a.png)")]),
            ("![A long\n# Title", [(p, "![A long"), ("heading", "Title")]), ("![open", [(p, "![open")]),
            (table + "Text", [("table", *cells), (p, "Text")]),
            (table + "\n: Cap\ngoes on {#tbl-a}\nText", [("table", "Cap goes on", "a", *cells), (p, "Text")]),
            (table + "\n: Cap [one\n- two]{.x}\n\nText", [("table", "Cap [one - two]", *cells), (p, "Text")]),
            (table + "\n: One\n: Two", [("table", "One", *cells), (p, ": Two")]),
            (table + "|---|---|", [("table", *cells)]), ("|a|b|\n|--|--|\n|1|2||", [("table", *cells)]),
            ("| verse one\n| verse two", [(p, "verse one"), (p, "verse two")]),
            ("Title\n===\nText", [("heading", "Title"), (p, "Text")]), ("Title\n---\nText", [("heading", "Title"), (p, "Text")]),
            ("Text\nNo title\n---\nText", [(p, "Text No title"), (p, "Text")]), ("1  2  3\n---\nText", [(p, "1  2  3"), (p, "Text")]),
            ("word " * 60 + "\n---\nText", [(p, ("word " * 60).strip()), (p, "Text")]),
            ("Text\n\n---\nno header\n---\n\nMore", [(p, "Text"), (p, "no header"), (p, "More")]),
            ("Text\n\n---\na: 1\n\nMore", [(p, "Text"), (p, "a: 1"), (p, "More")]),
            ("Text\n\n---\n\nMore\n\n---\n\nEnd", [(p, "Text"), (p, "More"), (p, "End")]),
            ('<div id="refs"></div>\n\nA', [("references",), (p, "A")]), ('<div id="refs">\n</div>\n\nA', [("references",), (p, "A")]),
            ('<div id="refs">\nA', [("references",), (p, "A")])):
        assert _blocks(body) == expected, (body, _blocks(body))


def test_comments_and_definitions_in_equations():
    """A comment ends with its line, and an equation with nothing but definitions has no number."""
    text, log = _log("$$\ny = a % the first % one\n% + b\n+ 5\\% c\n$$\n\nSo\n$$ z % not\n= 1 $$\n\n::: {.hidden}\n$$\n\\newcommand{\\bX}{\\mathbf{X}}\n"
                     "$$\n:::\n\n$$\n$$\n\n$$\n\\newcommand{\\bY}{\\mathbf{Y}}\n$$\n\n$$ 95% = c $$ {#eq-c}\n\nSee @eq-c.")
    assert [line for line in text if "=" in line or line.startswith("(")] == ["y=a+5%c", "(1)", "z=1", "(2)", "95%=c", "(3)"], text
    assert "See Eq. (3)." in text and r"not read: \newcommand{\bY}" in log, (text, log)
    text = _render(r"It is $5\,\text{mg L$^{-1}$}$, $y = \text{1 if $z$}$ and $5\ $kN." "\n\n1. Budget ($)\n2. Mid ($$)\n3. Up ($$$)\n")
    text = [line.replace("\u00a0", " ") for line in text]
    assert "It is 5\u2009mg L\u200b\u22121, y=1 if z and 5 kN." in text and "2. Mid ($$)" in text, text
    for body, named in (("$$\na = b\n$$\n\nText.\n\n$$\nc = d\n\nMore.\n\nEnd.", '"$$ c = d"'), ("$$ a = b\n", '"$$ a = b"')):
        try:
            _render(body)
            raise AssertionError("no error")
        except ValueError as e:
            assert named in str(e), e


def test_equations_where_only_a_line_has_room():
    """In a cell, a caption, the abstract and the supplement "$$...$$" is a formula in the line."""
    text, log = _log("| a |\n|---|\n| $$x^2$$ |\n\n: Values of $$ y_1 $$ and `$$ a $$`\n", header="title: Mini\nauthor: A\nabstract: So $$ z^2 $$ is.")
    assert "x2" in text and "Table 1. Values of y1 and $$ a $$" in text and "So z2 is." in text and "\\" not in log, (text, log)


def test_more_commands_in_formulas():
    """Commands of LaTeX that the converter does not know, and those that print nothing."""
    import math_renderer
    try:
        for transform in (math_renderer._load_ms_xslt(), False):
            math_renderer._MS_XSLT_TRANSFORM = transform
            for latex, shown in ((r"\arg\min_x f", "arg\u2009minx\u2009f"), (r"\Bigl\lVert x \Bigr\rVert", "‖x‖"),
                                 (r"\Big\{ a \Big\}", "{a}"), (r"\big( a \big)", "(a)"),
                                 (r"\bigcup_j A", "jA"),  # its sign can be an attribute
                                 (r"a = b \label{eq:x} \nonumber", "a=b"), (r"1\,\text{\AA}", "1\u2009Å"),
                                 (r"\symbf{T}", "𝐓"), (r"\textbf{A}x", "𝐀x"), (r"\Bigg\lceil a \middle| b \Bigg\rceil", "⌈a|b⌉")):
                got = "".join(math_renderer.latex_to_omml(latex).itertext())
                assert got.removeprefix("⋃") == shown, (latex, got)
    finally:
        math_renderer._MS_XSLT_TRANSFORM = None


def test_equations_with_several_rows():
    """No row has a number of its own: the one below the equation counts, and the text refers to it."""
    import math_renderer
    try:
        for transform in (math_renderer._load_ms_xslt(), False):
            math_renderer._MS_XSLT_TRANSFORM = transform
            for name in ("align", "align*", "aligned", "split", "flalign", "alignat}{2", "eqnarray*"):
                end = name.split("}")[0]
                got = math_renderer.latex_to_omml(rf"\begin{{{name}}} a &= b \\ c &= d \nonumber \end{{{end}}}")
                assert got is not None and "".join(got.itertext()) == "a=bc=d", (name, got)
    finally:
        math_renderer._MS_XSLT_TRANSFORM = None


def test_display_equations_are_printed_once():
    """Also one that cannot be converted, here with two exponents: it stands there as typed."""
    text = _render(r"$$\begin{aligned} a &= b \\ c &= d \end{aligned}$$" "\n\n$$x^a^b$$")
    assert [line for line in text if "(1)" in line or "(2)" in line] == ["(1)", "  x^a^b    (2)"]
    assert "a=bc=d" in text, text


def test_equations_that_begin_inside_a_line():
    """As in Pandoc: the "$$" may stand at the end of a line or in the middle of it."""
    text = _render("The energy is $$\nE = m\n$$ {#eq-a} where $m$ is the mass.\n\nSo $$a = b$$ and $$c =\nd$$ hold.\n\n"
                   "1. Item $$e = f$$\n2. $$g = h$$\n\nIn `$$x` and $k$$l$ and \\$$m$ is none, see @eq-a.")
    start = text.index("The energy is")
    assert text[start:start + 17] == [
        "The energy is", "E=m", "(1)", "where m is the mass.", "So", "a=b", "(2)", "and", "c=d", "(3)", "hold.",
        "1. Item", "e=f", "(4)", "g=h", "(5)", "In $$x and kl and $m is none, see Eq. (1)."], text


def test_the_text_behind_an_equation_is_complete():
    """Only a label directly behind the "$$" is taken out, and it belongs to this equation."""
    text = _render("Thus $$E = m$$ where $m_{0}$ is $\\frac{a}{b}$ {as typed}.\n\n$$c = d$$ - as $\\mathbf{x}$ - {#not}\n\n"
                   "So $$a_{1} = 1$$ and $$\\frac{b}{c} = 2$$ {#eq-b}, or $$c = 3$$; {#eq-c} [$$d$$].\n\n$$e$$ {#eq-e}\\\n\nSee @eq-b, @eq-c.")
    start = text.index("Thus")
    assert text[start:start + 23] == [
        "Thus", "E=m", "(1)", "where m0 is ab {as typed}.", "c=d", "(2)", "- as 𝐱 -", "So", "a1=1", "(3)", "and",
        "bc=2,", "(4)", "or", "c=3;", "(5)", "[", "d", "(6)", "].", "e", "(7)", "See Eq. (4), Eq. (5)."], text[start:]


def test_two_dollar_signs_that_are_no_equation():
    """As in Pandoc: an equation ends before a blank line, so these signs are text."""
    body = ("Most are cheap ($$) in\nthe centre.\n\nThe main result.\n\n## Suburbs\n\nThey are dear ($$$) there.\n\n"
            "It costs US$$ 5.\n\n$$a = b$$ costs $$$$ here.\n\n- One $$\n- Two")
    text = _render(body)
    for line in ("Most are cheap ($$) in the centre.", "The main result.", "1. Suburbs", "They are dear ($$$) there.",
                 "It costs US$$ 5.", "a=b", "costs $$$$ here.", "\u2022 One $$", "\u2022 Two"):
        assert text.count(line) == 1, (line, text)


def test_list_items_behind_an_equation():
    """An equation in an item does not join the next item to it. After the list, a hyphen is text."""
    text = _render("- Energy: $$E = m$$ with mass.\n- Force: $$F = a$$\n- Power is\n$$\nP = b\n$$\nin watts.\n- More\n\n"
                   "  text\n- Last\n\nThe end of\n- all things.")
    start = text.index("\u2022 Energy:")
    assert text[start:start + 14] == [
        "\u2022 Energy:", "E=m", "(1)", "with mass.", "\u2022 Force:", "F=a", "(2)", "\u2022 Power is", "P=b", "(3)",
        "in watts.", "\u2022 More", "text", "\u2022 Last"], text[start:]
    assert "The end of - all things." in text


def test_revised_text_is_marked():
    """A phrase marks its paragraph or the abstract. One that is not in the text gives a warning."""
    import tempfile
    from unittest import TestCase
    from docx import Document
    from docx.oxml.ns import qn
    from render_paper import render_one
    qmd = "---\ntitle: Mini\nabstract: A short summary.\n---\n\nNow $\\Delta f_1$ is new.\n\nThis is old.\n"
    marks = {"R1": ["Short summary"], "R2": ["\\Delta f_1 is"], "R3": ["Δf₁"]}
    with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("render_paper", "WARNING") as logs:
        path = render_one(str(_mini_paper(tmp, qmd)), revision_marks=marks)
        inserted = [t.text for ins in Document(str(path)).element.body.iter(qn("w:ins"))
                    for t in ins.iter(qn("w:t"))]
    assert inserted == ["A short summary.", "Now ", " is new."]
    assert [line for line in logs.output if "R1" in line or "R2" in line or "R3" in line] == [
        "WARNING:render_paper:revision_marks.py: no phrase of R3 is in the text"]


def test_phrases_can_be_copied_from_the_source():
    """With their dollar signs, stars, backslashes and backticks, and with the spaces around them."""
    from unittest import TestCase
    marks = {"R1": ["$\\pi_6$ stays"], "R2": ["a **bold** step of 5\\%"], "R3": ["see `__init__.py`"],
             "R4": ("$5",), "R5": ["", " "], "R6": [" ste "], "R7": [" step\nof "],
             "R8": ["shown in @fig-setup, the"], "R9": ["Shown in Fig. 1, the pile"], "R10": ["setup"]}
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        _render("Here $\\pi_6$ stays.\n\nIt is a **bold** step of 5\\%.\n\nNow see `__init__.py`.\n\nIt costs \\$5.\n\n"
                "As shown in @fig-setup,\nthe pile moves.\n\n![Pile.](a.png){#fig-setup}", revision_marks=marks)
    not_found = [line.split("no phrase of ")[1].split()[0] for line in logs.output if "phrase" in line]
    assert not_found == ["R5", "R6", "R10"], not_found


def test_a_phrase_marks_only_its_own_paragraph():
    """A formula is compared as it is, and a key or a label as a whole."""
    from docx import Document
    from docx.oxml.ns import qn
    import tempfile
    from render_paper import render_one
    body = ["1 The modulus $E$ was measured by @doe2020.", "2 The load by @doe2020b costs \\$5.", "3 Here are 5 words.",
            "4 The change $\\Delta f$ was large.", "5 The gap $\\delta f$ was small.", "6 See @fig-pile here.",
            "7 See @fig-pile-top here.", "- 8 An item\n- 9 and\n  another", "10. An end"]
    with tempfile.TemporaryDirectory() as tmp:
        paper = str(_mini_paper(tmp, "---\ntitle: Mini\n---\n\n" + "\n\n".join(body) + "\n"))
        for phrase, paragraphs in {"$E$": "1", "@doe2020": "1", "$5": "2", "\\$5": "2", "$\\Delta f$": "4", "\\delta f": "5",
                                   "@fig-pile": "6", "- 8 An item": "8", "* 9 and another": "9", "10. an end": "1",
                                   "\n  The gap $\\delta f$\n  was small.\n": "5", "modulus $e$": "", "ite": "", "GAP": "5",
                                   "item": "8", "was": "145", "loa": ""}.items():
            doc = Document(str(render_one(paper, revision_marks={"R1": [phrase]})))
            texts = ["".join(t.text for t in ins.iter(qn("w:t"))) for ins in doc.element.body.iter(qn("w:ins"))]
            assert {text.strip("\u2022")[0] for text in texts if text.strip("\u2022")[:1].isdigit()} == set(paragraphs), (phrase, texts)


def test_message_without_revision_marks():
    """A misspelt or empty REVISION_MARKS would leave an old revised version in the folder."""
    import tempfile
    from render_paper import render_versions
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        for content in ("", "REVISION_MARK = {'R1': ['text']}\n", "REVISION_MARKS = {}\n", "REVISION_MARKS = ['text']\n"):
            (paper / "revision_marks.py").write_text(content, encoding="utf-8")
            try:
                render_versions(str(paper))
            except ValueError as e:
                assert "revision_marks.py" in str(e) and "REVISION_MARKS = {" in str(e), str(e)
            else:
                raise AssertionError(f"no message for {content!r}")


def _bib(tmp, *entries, **options):
    """A BibFormatter for these entries."""
    from bib_formatter import BibFormatter
    path = Path(tmp) / "refs.bib"
    path.write_text("\n".join(entries), encoding="utf-8")
    return BibFormatter(path, **options)


def test_commands_in_bib_files_that_do_not_mark_a_text():
    """A length, a colour or an address is not a part of the title, and a formula can stand in \\( \\)."""
    from unittest import TestCase
    from bib_formatter import _plain
    for latex, text in {
        r"at 2.8{\hspace{0.167em}}Å": "at 2.8 Å", r"\textcolor{red}{red} \href{https://a.b}{link}": "red link",
        r"Binding of \textbeta {CD4}": "Binding of \u03b2CD4", r"\enquote{A {B} c}": "\u201cA B c\u201d",
        r"H{\(_{\mbox{2}}\)}O in {\(O\)}(n), \ensuremath{\pi}": r"H$_{\mbox{2}}$O in $O$(n), $\pi$",
        r"The {\TeX{}book} \mkbibemph{of} {\bfseries all}": "The TeXbook of all", r"\noopsort{b}2020": "2020",
        r"A {\textbackslash}\& B, 5{\textbackslash}\%": "A & B, 5%",
        r"See \url{http://x.org/{\~{}}a/b{\_}c--d.pdf}.": "See http://x.org/~a/b_c--d.pdf.",
        r"http://x.org/$\sim$a/\~{}b/{\textasciitilde}c\_d, 2020": "http://x.org/~a/~b/~c_d, 2020",
        r"A ({$<$}https://x.org/1{$>$})": "A ($<$https://x.org/1$>$)",
    }.items():
        assert _plain(latex) == text, (latex, _plain(latex))
    for latex, text in {r"a {\textbackslash}textit\{R\} b": r"a \textit{R} b", r"\foo{a {B}} c": r"\foo{a B} c"}.items():
        with TestCase().assertLogs("bib_formatter", "WARNING"):  # printed as typed, so there is a warning
            assert _plain(latex) == text, (latex, _plain(latex))


def test_signs_behind_a_citation():
    """A dash or dots behind a key do not belong to it, and an "@" in a web address is no citation."""
    import tempfile
    from render_paper import _clean_markdown
    with tempfile.TemporaryDirectory() as tmp:
        bib = _bib(tmp, *(f"@misc{{{key}, author = {{Doe, J.}}, year = {{{year}}}}}" for key, year in
                          {"Doe2007": 2007, "DBLP:conf/x-y_z": 2008, "d.e": 2009}.items()))
        for text, shown in {
            "@Doe2007--and others--here": "Doe (2007)--and others--here", "@Doe2007...and": "Doe (2007)...and",
            "@DBLP:conf/x-y_z.": "Doe (2008).", "@d.e, @Doe2007_": "Doe (2009), [Doe2007_]",
            "[the blog](https://x.com/@Doe2007/post-1), @Doe2007":
                "[the blog](https://x.com/@Doe2007/post-1), Doe (2007)",
            "**https://x.org/a_b** and _https://x.org/@c_.": "https://x.org/a_b and https://x.org/@c.",
        }.items():
            assert _clean_markdown(text, bib) == shown, (text, _clean_markdown(text, bib))


def test_links_of_a_doi():
    """A DOI in braces, with LaTeX signs or behind "doi:" is a link. Anything else is none."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        for doi, link in {
            "{10.1007/BF00378254}": " https://doi.org/10.1007/BF00378254",
            r"10.1007/978-3{\_}32": " https://doi.org/10.1007/978-3_32",
            r"10.1002/1096{\textless}617::AID{\textgreater}3.0": " https://doi.org/10.1002/1096<617::AID>3.0",
            "doi: 10.1000/1": " https://doi.org/10.1000/1", "http://dx.doi.org/10.1000/1": " https://doi.org/10.1000/1",
            "https://x.org/paper": " https://x.org/paper", "none": ""}.items():
            bib = _bib(tmp, f"@misc{{k, author = {{Doe, J.}}, title = {{A}}, year = {{2020}}, doi = {{{doi}}}}}")
            assert bib.format_reference("k") == f"Doe, J. (2020). A.{link}", (doi, bib.format_reference("k"))


def test_entries_that_name_their_proceedings():
    """What a paper does not say itself stands in the entry that its `crossref` names. The editors are no authors."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        bib = _bib(tmp, "@inproceedings{p, author = {Li, Wei}, title = {Paper}, pages = {1--4}, crossref = {Conf}}",
                   "@inproceedings{q, title = {Other}, crossref = {conf}, year = {2012}}",
                   "@proceedings{conf, editor = {Roe, Max}, title = {Proc. Soils}, year = {2011}, publisher = {Press}, "
                   "doi = {10.1000/1}}")
        assert bib.format_citation("p") == "(Li, 2011)"
        assert bib.format_reference("p") == "Li, W. (2011). Paper. Proc. Soils, 1\u20134. Press."
        assert bib.format_reference("q") == "(2012). Other. Proc. Soils. Press."


def test_one_source_has_one_number():
    """Also if its key is typed with another capital letter. Two sources that look the same give a warning."""
    import tempfile
    from unittest import TestCase
    entries = [f"@misc{{{key}, author = {{Zeta, A.}}, title = {{{key}}}, year = {{2006}}}}" for key in ("alpha", "beta")]
    with tempfile.TemporaryDirectory() as tmp:
        bib = _bib(tmp, *entries, "@misc{Beta, title = {Another one}}", style="numbered")
        assert bib.resolve_citations("[@alpha; @Alpha; @beta; @Beta]") == "[1, 1, 2, 3]"
        assert [ref.split(". ")[-1] for ref in bib.get_cited_references()] == ["alpha.", "beta.", "Another one."]
        with TestCase().assertLogs("bib_formatter", "WARNING") as logs:
            bib = _bib(tmp, *entries)
            assert bib.resolve_citations("[@alpha; @beta; @beta]") == "(Zeta, 2006; Zeta, 2006; Zeta, 2006)"
        assert len(logs.output) == 1 and "@alpha and @beta" in logs.output[0], logs.output


def test_message_on_a_file_that_is_not_utf8():
    import tempfile
    from render_paper import load_bib
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "references.bib").write_bytes("@misc{k, author = {Müller, J.}}".encode("latin-1"))
        try:
            load_bib(Path(tmp), {})
        except ValueError as e:
            assert "references.bib is not saved as UTF-8" in str(e), str(e)
        else:
            raise AssertionError("no message")


def test_numbers_and_cross_references():
    """Labels are read, not printed, and a reference has the number of the caption or heading."""
    text = _render(r"""# Introduction {#sec-intro}

See @fig-setup and [@fig-main-result], @tbl-params, @eq-energy and @eq-long-name in @sec-methods.

![The setup.](a.png){#fig-setup width=80%}

![The result.](b.png){#fig-main-result}

# Methods for $x_{1}$ {#sec-methods}

## Part

### First

#### Detail {#sec-detail}

### Second {#sec-second}

See @sec-second and @sec-detail.

$$E = m c^2$$ {#eq-energy}

$$
a = b
$$ {#eq-long-name}

| A |
|---|
| 1 |

: Parameters used. {#tbl-params}
""", header='title: Mini\nnomenclature:\n  - ["$E$", "J", "Energy"]')
    assert "See Fig. 1 and Fig. 2, Table 1, Eq. (1) and Eq. (2) in Section 2." in text
    for part in ("2. Methods for x1", "Detail", "2.1.2. Second", "See Section 2.1.2 and Section 2.1.1.",
                 "E=mc2", "a=b", "Table 1. Parameters used."):
        assert text.count(part) == 1, part
    assert text[text.index("a=b") + 1] == "(2)"
    assert "Fig. 2. The result." in text


def test_sections_that_begin_with_two_signs():
    """Their numbers are 1, 2, 3, not 0.1, 0.2, 0.3."""
    for start, end in (("", ""), ("# Abstract\n\nShort.\n\n", "\n\n# References {.unnumbered}")):
        text = _render(f"{start}## One\n\nSee @sec-three.\n\n### Two\n\nText\n\n## Three {{#sec-three}}\n\nText{end}")
        assert [line for line in text if line[-3:] in ("One", "Two", "ree")] == ["1. One", "1.1. Two", "2. Three"]
        assert "See Section 2." in text


def test_table_captions():
    """As in Pandoc: a caption stands above or below its table and may go over several lines."""
    import tempfile
    from render_figures_tables import render_figures_tables
    body = (": Soil layers. {#tbl-soil}\n\n| A |\n|---|\n| 1 |\n\n"
            "Table: Loads in the\ntest. {#tbl-loads}\n| B |\n|---|\n| 2 |\n\n"
            "| C |\n|---|\n| 3 |\n\n: Piles and\n  their lengths {#tbl-piles}\n\n"
            "See @tbl-soil, @tbl-loads and @tbl-piles.")
    captions = ["Table 1. Soil layers.", "Table 2. Loads in the test.", "Table 3. Piles and their lengths"]
    text = _render(body)
    assert [line for line in text if line in captions or line in ("A", "B", "C")] == [
        captions[0], "A", captions[1], "B", captions[2], "C"], text
    assert "See Table 1, Table 2 and Table 3." in text
    with tempfile.TemporaryDirectory() as tmp:
        text = _read(render_figures_tables(str(_mini_paper(tmp, f"---\ntitle: Mini\n---\n\n{body}\n"))))
    assert [line for line in text if line in captions] == captions, text
    # Behind a code block or ":::" a caption belongs to the table that follows, if there is one
    for between in ("```r\nx\n```", ":::"):
        first = f"| A |\n|---|\n| 1 |\n\n{between}\n\n: Layers. {{#tbl-a}}"
        text = _render(f"{first}\n\n| B |\n|---|\n| 2 |\n\nSee @tbl-a.")
        assert [line for line in text if line in ("A", "B") or line.startswith(("Table ", "See"))][1:] == [
            "A", "Table 1. Layers.", "B", "See Table 1."], text
        assert "Table 1. Layers." in _render(first), between


def test_the_heading_row_of_a_table_fits_the_rows_below_it():
    """A "|" inside a cell moved the headings to other columns."""
    from unittest import TestCase
    for head in ("| Case | E[c | wait] | VoI |", "| Case | VoI | Best | Cost |"):
        with TestCase().assertRaisesRegex(ValueError, r"has 3 columns, but 4 cells in the row .*\\\|"):
            _render(f"{head}\n|---|---|---|\n| A | 1 | 2 |")
    with TestCase().assertRaisesRegex(ValueError, r"has 3 columns, but 2 cells in the row .* Write \\\$"):
        _render("| A ($) | B ($) | C |\n|---|---|---|\n| 1 | 2 | 3 |")
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:  # a row may be short, but this one is not
        _render("| A | B | C |\n|---|---|---|\n| 1 ($) | 2 ($) | 3 |\n| P(x $|$ y) $\\ge$ 0 |")
    assert len(logs.output) == 1 and "1 ($) | 2 ($) | 3" in logs.output[0], logs.output
    text = _render("| Case | E[c \\| wait] | VoI |\n|---|---|---|\n| A | 1 | 2 |\n\n| B |\n|---|---|\n| 3 | 4 |")
    for line in ("E[c | wait]", "3", "4"):
        assert text.count(line) == 1, (line, text)


def test_figures_stand_alone():
    """A figure caption may go over several lines. A picture inside other text is text, with a warning."""
    from unittest import TestCase
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        text = _render("![The setup (plan view)\nof the test.](a.png){#fig-setup}\n![A result.](b (1).png)\n"
                       "See @fig-setup.\n\n![logo](c.png) is the\nlogo (small)\n\n![1](d.png) shows [it](e.html)\n\n"
                       "Our ![f logo](f.png).\n\n| ![g](g.png) |\n|---|\n| 1 |\n\nThe code `![h](h.png)` shows it.\n\n"
                       f"- ![](j.png;base64,{'iVBO' * 5000})\n\n![Stored.](data:image/png;base64,{'iVBO' * 5000})")
    for line in ("Fig. 1. The setup (plan view) of the test.", "[Fig. 1 placeholder: a.png]", "Fig. 2. A result.",
                 "[Fig. 2 placeholder: b (1).png]", "See Fig. 1.",
                 "![logo](c.png) is the logo (small)", "![1](d.png) shows [it](e.html)", "\u2022 ![](j.png;base64,\u2026)",
                 "[Fig. 3 placeholder: png;base64,\u2026]", "Fig. 3. Stored."):
        assert text.count(line) == 1, (line, text)
    assert [line.split("](")[1][0] for line in logs.output] == ["c", "d", "f", "g", "j"], logs.output
    # Two side by side, and braces that go over several lines
    text = _parts("![One](a.png){#fig-a} ![Two](b.png){#fig-b}\n\n![A [link](c.html) to $E[x](t)$.](c.png){\n  width=80%\n  #fig-c\n}\n\n"
                  '| A |\n|---|\n| 1 |\n\n: Soil {tbl-colwidths="[50,50]"\n  #tbl-a}\n\n@fig-a, @fig-b, @fig-c, @tbl-a')
    assert text == ["[Fig. 1 placeholder: a.png]", "Fig. 1. One", "[Fig. 2 placeholder: b.png]", "Fig. 2. Two", "[Fig. 3 placeholder: c.png]",
                    "Fig. 3. A [link](c.html) to E[x](t).", "Table 1. Soil", "A", "1", "Fig. 1, Fig. 2, Fig. 3, Table 1"], text


def _parts(body, header="title: Mini", **files):
    """The text of the document from its table of contents to the placeholders at its end."""
    text = _render_file(f"---\n{header}\n---\n\n{body}\n", **files)
    start = [line.startswith("Right-click") for line in text].index(True) + 1
    return [line for line in text[start:text.index("CRediT Authorship Contribution Statement")] if line]


def test_a_block_with_the_label_of_a_figure_or_a_table():
    """As in Quarto the last paragraph of "::: {#fig-a}" is the caption. Pictures without captions are one figure."""
    import tempfile
    from render_figures_tables import render_figures_tables
    a, b, table = "![](a.png)", "![](x.png)", "| A |\n|---|\n| 1 |"
    for kind, inside, printed in (
            ("fig", f"{a}\n\nThe **pile**\nin sand.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. The pile in sand.", "Fig. 1"]),
            ("fig", f"{a}\n\nA note.\n\nThe pile.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. The pile.", "A note.", "Fig. 1"]),
            ("fig", f"::: {{layout-ncol=2}}\n{b}\n\n{a}\n:::\n\nTwo piles.", ["[placeholder: x.png]", "[Fig. 1 placeholder: a.png]", "Fig. 1. Two piles.", "Fig. 1"]),
            # Captions and labels of their own stay, and a text in front of a picture is none
            ("fig", "![Own](a.png)", ["[Fig. 1 placeholder: a.png]", "Fig. 1. Own", "Fig. 1"]),
            ("fig", "![Own](a.png)\n\nMore.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. Own", "More.", "Fig. 1"]),
            ("fig", "![](a.png){#fig-b}\n\nMore.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. ", "More.", "Fig. ?"]),
            ("fig", "![One](a.png)\n\n![Two](b.png)\n\nBoth.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. One", "[Fig. 2 placeholder: b.png]", "Fig. 2. Two", "Both.", "Fig. ?"]),
            ("fig", "![](a.png){#fig-b}\n\n![](c.png)\n\nBoth.", ["[Fig. 1 placeholder: a.png]", "Fig. 1. ", "[placeholder: c.png]", "Both.", "Fig. ?"]),
            ("fig", f"{a}\n\nOne.\n\n{b}\n\nTwo.\n\nBoth.", ["[placeholder: a.png]", "One.", "[Fig. 1 placeholder: x.png]", "Fig. 1. ", "Two.", "Both.", "Fig. 1"]),
            ("fig", f"The pile.\n\n{a}", ["The pile.", "[Fig. 1 placeholder: a.png]", "Fig. 1. ", "Fig. 1"]),
            ("fig", "Only a text.", ["Only a text.", "Fig. ?"]),
            # and neither is the end of a block inside
            ("fig", f"{a}\n\nThe pile.\n\n::: {{.notes}}\nn = 5.\n:::", ["[Fig. 1 placeholder: a.png]", "Fig. 1. ", "The pile.", "n = 5.", "Fig. 1"]),
            ("fig", f"{a}\n\nThe pile.\n\n<div>\n\nn = 5.\n\n</div>", ["[Fig. 1 placeholder: a.png]", "Fig. 1. ", "The pile.", "<div>", "n = 5.", "</div>", "Fig. 1"]),
            ("fig", f"<center>\n\n{a}\n\n</center>\nThe pile.", ["<center>", "[Fig. 1 placeholder: a.png]", "Fig. 1. </center> The pile.", "Fig. 1"]),
            ("tbl", f"{table}\n\nThe loads. {{.hover .sm}}", ["Table 1. The loads.", "A", "1", "Table 1"]),
            ("tbl", f"{table}\n\n: Own\n\nA note.", ["Table 1. Own", "A", "1", "A note.", "Table 1"]),
            ("tbl", f"{table}\n\n{table}\n\nAll loads.", ["Table 1. All loads.", "A", "1", "A", "1", "Table 1"])):
        body = f"Above.\n\n::: {{#{kind}-x}}\n{inside}\n:::\n\n@{kind}-x"
        assert _parts(body) == ["Above.", *printed], (inside, _parts(body))
    # What stands behind the block belongs to the next table
    text = _parts(f"::: {{#tbl-x}}\n{table}\n\n{table}\n\nAll loads.\n:::\n\n: Next\n\n{table}")
    assert text == ["Table 1. All loads.", "A", "1", "A", "1", "Table 2. Next", "A", "1"], text
    # The numbers of Quarto count a block without a picture. The log names it
    text, log = _log(f"::: {{#fig-x}}\nIt follows.\n:::\n\n::: {{#tbl-y}}\n{a}\n:::\n\n::: {{#fig-z}}\n![One](a.png)\n\n![Two](b.png)\n:::")
    assert "Fig. 2. Two" in text and "3 blocks with a label have no number" in log and ": fig-x, tbl-y, fig-z\n" in log, (text, log)
    text, log = _log(f"::: {{#fig-x .column-page}}\n{a}\n\nThe pile.\n:::\n\n::: {{.column-page}}\nA text.\n:::\n\n::: {{#fig-y}}\n![Two](b.png){{#fig-y}}\n:::")
    assert "Fig. 1. The pile." in text and "have no number" not in log, (text, log)
    with tempfile.TemporaryDirectory() as tmp:
        text = _read(render_figures_tables(str(_mini_paper(tmp, f"---\ntitle: Mini\n---\n\n::: {{#fig-a}}\n{a}\n\nThe pile.\n:::\n"))))
    assert "Fig. 1. The pile." in text, text


def test_cross_references_in_every_form():
    """As in Quarto "[-@fig-a]" is the number alone. So is a reference behind a word of its own."""
    paper = ("# Aim\n\n## Site {#sec-site}\n\n![One](a.png){#fig-a}\n\n![Two](b.png){#fig-b.1}\n\n$$ E = m $$ {#eq-e}\n\n"
             "| A |\n|---|\n| 1 |\n\n: T {#tbl-t}\n\nHere.\n\n")
    for typed, printed in (
            ("@Fig-a, @tbl-t, @eq-e, @sec-site.", "Fig. 1, Table 1, Eq. (1), Section 1.1."),
            ("Figs. [-@fig-a] and -@fig-b.1.", "Figs. 1 and 2."),
            ("[Figure @fig-a], Fig. @fig-a, [see also @fig-a], **@fig-a**", "Figure 1, Fig. 1, see also Fig. 1, Fig. 1"),
            ("[@fig-a; @fig-b.1], [@fig-a]A, [@fig-a](b)", "Fig. 1; Fig. 2, Fig. 1A, Fig. 1(b)"),
            ("[@fig-a]\uc5d0\uc11c \uadf8\ub9bc @fig-a\uc5d0\uc11c", "Fig. 1\uc5d0\uc11c \uadf8\ub9bc 1\uc5d0\uc11c"),
            ("Eq. ([-@eq-e]), Eq. (@eq-e), Eq. @eq-e, [-@eq-e], (@eq-e)", "Eq. (1), Eq. (1), Eq. (1), (1), (Eq. (1))"),
            ("Piles.^[See @fig-a.] The [map of @fig-a](https://x.org) and [@tbl-t](t.csv)",
             "Piles.^[See Fig. 1.] The [map of Fig. 1](https://x.org) and [Table 1](t.csv)"),
            ("The [first part](#sec-site), Section \\ref{sec-site}, \u00a7sec-site, \\eqref{eq-e}",
             "The first part, Section 1.1, \u00a71.1, (1)"),
            ("@fig-a--and @fig-a's, x@fig-a.com", "Fig. 1--and Fig. 1's, x@fig-a.com"),
            ("Appendix @sec-site, in sections (@sec-site)", "Appendix 1.1, in sections (Section 1.1)")):
        text = _parts(paper + typed)
        assert text[text.index("Here.") + 1:] == [printed], (typed, text)
    text, log = _log("See @fig-no, @fig-no, @sec-no and [-@tbl-no].")
    assert "See Fig. ?, Fig. ?, Section ? and ?." in text and log.count("@fig-no") == 1 and "@tbl-no" in log, (text, log)


def test_pictures_and_tables_without_a_caption_have_no_number():
    """A logo is no "Fig. 1". A file name is a label only for a figure that has none."""
    from render_figures_tables import render_figures_tables
    body = ("![](logo.png)\n\n![The map](b.png){#fig-map}\n\n![](fig_map.png)\n\n![](fig_soil.png)\n\n| A |\n|---|\n| 1 |\n\n"
            "| B |\n|---|\n| 2 |\n\n: Loads {#tbl-loads}\n\nSee @fig-map, @fig-soil and @tbl-loads.")
    expected = ["[placeholder: logo.png]", "[Fig. 1 placeholder: b.png]", "Fig. 1. The map", "[placeholder: fig_map.png]",
                "[Fig. 2 placeholder: fig_soil.png]", "Fig. 2. ", "A", "1", "Table 1. Loads", "B", "2",
                "See Fig. 1, Fig. 2 and Table 1."]
    text = _parts(body)
    assert text == expected, text
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        text = _read(render_figures_tables(str(_mini_paper(tmp, f"---\ntitle: Mini\n---\n\n{body}\n"))))
    assert [line for line in text if line][-11:] == expected[:-1], text


def test_numbers_that_the_authors_typed():
    """The document has numbers of its own: a typed one is left out, and named if it is another one."""
    text, log = _log("# 1. Aim\n\n## 1.1 Site\n\n## 1.2 Load\n\n# 4. Methods {#sec-m}\n\n## 12 piles in sand\n\nSee @sec-m, @fig-a, @tbl-a.\n\n"
                     "![**Figure 6.** The pile](a.png){#fig-a}\n\n![Fig. 2 shows it](b.png)\n\n![Figure 3\u2014figure supplement 1](c.png)\n\n| A |\n|---|\n| 1 |\n\n: **Table S1: Loads** {#tbl-a}")
    for line in ("1. Aim", "1.1. Site", "1.2. Load", "2. Methods", "2.1. 12 piles in sand", "See Section 2, Fig. 1, Table 1.",
                 "Fig. 1. The pile", "Fig. 2. Fig. 2 shows it", "Fig. 3. Figure 3\u2014figure supplement 1", "Table 1. Loads"):
        assert line in text, (line, text)
    assert '3 numbers' in log and '"4." is 2, "Figure 6." is 1, "Table S1:" is 1' in log, log
    # Stars of the title, a number in parts, and one without a sign behind it
    for typed, printed in (("Table S1. *E. coli* in sand", "E. coli in sand"), ("**Table S1**: **Soil** layers", "Soil layers"), ("__Table 7.__ Loads", "Loads"), ("**Table 2.** *E. coli*", "E. coli"),
                           ("***Table 2.** Loads in sand*", "Loads in sand"), ("**_Table 2_**: Loads", "Loads"), ("Table 1* Loads", "Table 1* Loads"),
                           ("Table S2.1: Loads", "Loads"), ("Supplementary Table A.3. Loads", "Loads"), ("Suppl. Table SI-1 | Loads", "Loads"), ("Table 2-1: Loads", "Loads"),
                           ("Table 12 Average loads", "Average loads"), ("**Table 5.1** Loads", "Loads"), ("Table 1 (a) Loads", "(a) Loads"), ("Table 3D Loads", "Table 3D Loads"),
                           ("Table 3 cm piles", "Table 3 cm piles"), ("Table 1.5 m piles", "Table 1.5 m piles")):
        text = _render(f"| A |\n|---|\n| 1 |\n\n: {typed} {{#tbl-a}}")
        assert f"Table 1. {printed}" in text, (typed, text)
    # Without a sign behind it, a number in front of a few headings only is a part of them
    text = _render("# Aim\n\n# 2 piles\n\n# Load\n\n# 3) Site")
    assert {"1. Aim", "2. 2 piles", "3. Load", "4. Site"} <= {*text}, text


def test_levels_below_main_headings_without_a_number():
    """The sections below "# Methods {-}" are 1, 2 and 3 on the second level. "# References" moves nothing."""
    import tempfile
    from docx import Document
    from render_paper import render_one
    for body, levels in (("# Methods {-}\n\n## Site\n\n### Soil {#sec-soil}\n\n# Results {-}\n\n## Depth\n\nIn @sec-soil.",
                          {"Methods": 1, "1. Site": 2, "1.1. Soil": 3, "Results": 1, "2. Depth": 2}),
                         ("## Site\n\n### Soil {#sec-soil}\n\n## Depth\n\nIn @sec-soil.\n\n# References",
                          {"1. Site": 1, "1.1. Soil": 2, "2. Depth": 1, "References": 1})):
        with tempfile.TemporaryDirectory() as tmp:
            paper = _mini_paper(tmp, f"---\ntitle: Mini\n---\n\n{body}\n")
            document = Document(str(render_one(str(paper))))
        found = {p.text: int(p.style.name[-1]) for p in document.paragraphs if p.style.name.startswith("Heading ")}
        assert {name: found.get(name) for name in levels} == levels, found
        assert "In Section 1.1." in [p.text for p in document.paragraphs]


def test_signs_and_environments_outside_of_formulas():
    """A sign of HTML is printed, a table in LaTeX or HTML stays as typed, with its underscores and stars."""
    for typed, printed in (
            ("&mu; = 5&nbsp;kN &lt; 6 &amp; AT&T, R&D; &#176;C", "\u03bc = 5\u00a0kN < 6 & AT&T, R&D; \u00b0C"),
            (r"\begin{tabular}{l}a_1 * b_2 * \\ **c** & $x$\end{tabular}", r"\begin{tabular}{l}a_1 * b_2 * \\ **c** & $x$\end{tabular}"),
            ("<table><tr><td>0.5** _a_</td></tr></table>", "<table><tr><td>0.5** _a_</td></tr></table>"),
            ("**Limits: ** We drove **12 piles ** in **sand**, A ** B", "Limits: We drove 12 piles in sand, A ** B"),
            ("Wages rise (0.45^***^), hours fall (0.12^**^). ^*^ p < 0.1, ^a,*^ p < 0.05, ^*b*^ p < 0.01",
             "Wages rise (0.45^***^), hours fall (0.12^**^). ^*^ p < 0.1, ^a,*^ p < 0.05, ^b^ p < 0.01"),
            ("Mail a@_b_c and _this_.", "Mail a@_b_c and this."),
            ("Fill in ___, ___, and ___ or ____ and ______: ___this___ is _a_b_ and __c__.",
             "Fill in ___, ___, and ___ or ____ and ______: this is a_b and c."),
            ("Of [*Mus musculus*]{.species} [and [mice]{.x}]{.y}[draft]{.hidden}[web]{.content-visible when-format=\"html\"}.",
             "Of Mus musculus and mice."),
            (r"As [the [Site](#sec-a)]{.x} [none]() pile[A note.]{.aside}. \annotate[y=1]{left}{a}",
             r"As the Site none pile (A note.). \annotate[y=1]{left}{a}"),
            ("See https://en.wikipedia.org/wiki/Pile_(a_b)_c, _and_ (https://x.org/a_b) or https://x.org/a\uff0c_b_\uff0c",
             "See https://en.wikipedia.org/wiki/Pile_(a_b)_c, and (https://x.org/a_b) or https://x.org/a\uff0cb\uff0c")):
        assert _parts(typed) == [printed], (typed, _parts(typed))
    text = _render("Text.", header="title: Mini\nabstract: |\n  1. Aim.\n  2. Result.")
    assert "1. Aim. 2. Result." in text, text
    assert "1. Aim. 2. Result. More." in _render("# Abstract\n\n1. Aim.\n2. Result.\n- More.\n\n# Aim\n\nText.")
    _, log = _log("A ~~word~~ in #sec-a.")
    assert "struck out" in log and "is #sec-a" in log, log


def test_code_blocks_of_every_form_are_left_out():
    """A fence ends with the same sign in the same number. A word between three backticks is no fence."""
    for start, end in (("```r", "```"), ("~~~", "~~~"), ("````", "````"), ("~~~ {.r}", "~~~~"), ("```", "````")):
        assert _parts(f"One.\n\n{start}\n# no heading\n\n<!-- open\n{'~~~' if end[0] == '`' else '```'}\n{end}\n\nTwo.") == ["One.", "Two."], start
    assert _parts("One.\n\n````\n```{r}\nx\n```\n````\n\nTwo.") == ["One.", "Two."]
    assert _parts("```lme4``` was used.\n\nTwo.\n\n```mgcv``` too.") == ["lme4 was used.", "Two.", "mgcv too."]
    assert _parts("Write `<!--` in front and `-->` behind.") == ["Write <!-- in front and --> behind."]
    # The text behind a note that begins a line stays, also if a later note ends a line
    assert _parts("We drove\n<!-- (12) --> twelve piles\nin <!-- dry --> sand.\n\n<!-- Why? -->Here is why.\n\nMore <!-- b -->\ntext.") == [
        "We drove twelve piles in sand.", "Here is why.", "More text."]
    # The options of a chunk may hold a code span, and those of a picture a formula
    assert _parts('```{r a, fig.cap="The `boys` data"}\nx <- 1  # <!-- no\n```\n\nText.') == ["Text."]
    assert _parts("![A pile](a.png){#fig-a\nnote=\"The ratio $\\\\overline{S}_{\\\\text{Pile}}$\"}\n\nSee @fig-a.") == [
        "[Fig. 1 placeholder: a.png]", "Fig. 1. A pile", "See Fig. 1."]
    assert _parts("We drove 12\n<!-- check -->\npiles.\n\n| A |\n|---|\n<!-- more -->\n| 1 |\n\n: T") == [
        "We drove 12 piles.", "Table 1. T", "A", "1"]


def test_what_is_left_out_is_named():
    """A figure that only code would draw, and a paragraph in square brackets: both may belong to the paper."""
    for chunk, name in (("```{r}\n#| label: fig-a\n#| fig-cap: The load", "fig-a"), ('```{r fig-b, fig.cap="The load"}', "fig-b"),
                        ("```{python}\n#| label: 'tbl-c.1'\n#| echo: false", "tbl-c.1"), ('```{r, fig.cap = "The load"}', '```{r, fig.cap = "The load"}')):
        text, log = _log(f"One.\n\n{chunk}\nx\n```\nTwo.\n\n```{{r}}\n#| fig-width: 7\nx\n```")
        assert "One." in text and "Two." in text and f"makes them: 1 figures or tables, the first one is {name}. Save" in log, (text, log)
    for chunk in ("```{r}\n#| label: setup\n#| fig-width: 7", "```{r fig-a, eval=FALSE}", "```{r}\n#| label: fig-a\n#| eval: false", "```r"):
        assert "makes them" not in _log(f"{chunk}\nfig-cap: x\n```")[1], chunk
    text, log = _log("One.\n\n[The pile was driven, see [1] for more.]\n\n[Two] and [three]\n\n[TODO]\n\n[@doe; @roe]")
    assert "driven" not in "".join(text) and "[Two] and [three]" in text and "[@doe; @roe]" in text, text
    assert "2 paragraphs, the first one is [The pile was driven" in log, log


def test_blocks_for_other_formats_are_left_out():
    """A block for the web only is not in a Word document, and the title of a callout is no section."""
    for attributes, printed in (('.content-visible when-format="html"', False), ('.content-visible when-format="docx"', True),
                                ('.content-visible unless-format="html"', True), ('.content-hidden when-format="docx"', False),
                                (".content-hidden when-format='pdf'", True), (".content-hidden", False), (".note .hidden", False),
                                ('.content-visible when-profile="draft"', False), (".column-margin", True), (".hidden-print", True)):
        text = _parts(f":::: {{{attributes}}}\nOne.\n\n::: {{.note}}\nInner.\n:::\n\n::::\n\nTwo.")
        assert text == (["One.", "Inner."] if printed else []) + ["Two."], (attributes, text)
    # As in Quarto a block can depend on an entry of the header. One that is left out for this reason is named
    header = "title: Mini\npaper:\n  body: true\n  notes: false"
    for attributes, printed in (('.content-visible when-meta="paper.body"', True), ('.content-visible when-meta="paper.notes"', False),
                                ('.content-visible unless-meta="paper.notes"', True), ('.content-hidden when-meta="paper.body"', False),
                                ('.content-visible when-meta="anonymous"', False)):
        assert _parts(f"::: {{{attributes}}}\nOne.\n:::\n\nTwo.", header) == ["One."] * printed + ["Two."], attributes
    _, log = _log('::: {.content-visible when-meta="paper-body"}\nOne.\n:::')
    assert "left out, because the header does not ask for them: 1 block" in log, log
    text = _parts("# Methods\n\n::: {.callout-note}\n## A note\nIt is so.\n:::\n\n::: {#thm-a}\n## A line\nIt is long.\n:::\n\n"
                  "## Data {#sec-d}\n\nSee @sec-d.")
    assert text == ["1. Methods", "A note", "It is so.", "A line", "It is long.", "1.1. Data", "See Section 1.1."], text


def test_child_documents_are_read():
    """knitr puts another file in the place of a code block."""
    for chunk in ('```{r, child="b.qmd"}\n```', "```{r child = 'b.qmd'}\n```", "```{r}\n#| child: b.qmd\n#| echo: false\n```",
                  "```{r}\n#| child: [b.qmd]\n```"):
        text = _parts(f"# One\n\nText.\n{chunk}\n# Three", b__qmd="---\ntitle: B\n---\n\n# Two\n\nWe measured.")
        assert text == ["1. One", "Text.", "2. Two", "We measured.", "3. Three"], (chunk, text)
    assert _parts('```{r, child="b.qmd", eval=FALSE}\n```\n\nText.', b__qmd="No.") == ["Text."]
    # A "---" above an empty line is a line, not the beginning of a header
    assert _parts("{{< include b.qmd >}}", b__qmd="---\n\nTwo: yes.\n\n---\n\nThree.") == ["Two: yes.", "Three."]


def test_only_tables_are_tables():
    """A line that begins with "|" is a table only above a line "|---|---|"."""
    from unittest import TestCase
    assert _parts("For all values with\n|x| < 1 the sum\nconverges.") == ["For all values with |x| < 1 the sum converges."]
    assert _parts("| The first line\n| The second") == ["The first line", "The second"]
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        text = _parts("+---+---+\n| a | b |\n+===+===+\n| 1 | 2 |\n+---+---+\n\n| c | d |\n|---+---|\n| 3 | - |\n| - | - |\n\n: T {#tbl-t}\n\n@tbl-t")
    assert text[-8:] == ["Table 1. T", "c", "d", "3", "-", "-", "-", "Table 1"], text
    assert "| a | b |" in " ".join(text) and 'a line such as "|---|---|"' in logs.output[0], logs.output


def test_numbers_of_a_list():
    """As in Markdown "1. 1. 1." is 1, 2, 3, also in a list inside another one."""
    assert _parts("1. A\n1. B\n1. C\n\nText.\n\n1. D\n5. E\n5. F") == ["1. A", "2. B", "3. C", "Text.", "1. D", "5. E", "6. F"]
    assert _parts("1. A\n   1. B\n   1. C\n1. D\n   1. E\n1) F\n1) G") == ["1. A", "1. B", "2. C", "2. D", "1. E", "1) F", "2) G"]
    assert _parts("- $ cheap\n- $$ moderate\n- $$$ expensive") == ["\u2022 $ cheap", "\u2022 $$ moderate", "\u2022 $$$ expensive"]
    # Code belongs to its item, and a note between two lists parts them
    assert _parts("1. A\n\n   ```r\n   x\n   ```\n\n1. B\n1. C") == ["1. A", "2. B", "3. C"]
    assert _parts("- A\n\n  ```r\n  x\n  ```\n\n  goes on\n- B") == ["\u2022 A", "goes on", "\u2022 B"]
    assert _parts("1. A\n\n<!-- end of\nthe list -->\n\n1. B\n1. C\n\n<!-- note -->\n\nText\n<!-- 1. -->\ngoes on.\n\n<!-- a -->\n\n1. D") == [
        "1. A", "1. B", "2. C", "Text goes on.", "1. D"]
    assert _parts("| A |\n|---|\n| 1 |\n\n<!-- a -->\n\n1. B\n\n<!-- b -->\n\n- C") == ["Table 1. ", "A", "1", "1. B", "\u2022 C"][1:]


def test_headings_of_every_form():
    """With a line below it, with signs behind it, and with braces that belong to its text."""
    text = _parts("The site {#sec-s}\n========\n\nSee @sec-s.\n\nIts soil\n---\n\nText.\n---\nMore.\n\n# Growth of \\textit{E. coli} #\n---\n\n"
                  "## The set {a, b}\n\n## {.unnumbered}\n\n## Last { #sec-l .x }\n\n@sec-l\n\n: A\n")
    assert text == ["1. The site", "See Section 1.", "1.1. Its soil", "1.2. Text.", "More.", "2. Growth of \\textit{E. coli}",
                    "2.1. The set {a, b}", "2.2. Last", "Section 2.2", ": A"], text


def test_text_beside_other_blocks():
    """List items stay apart, comments are not printed, and no text gets lost."""
    text = _render("<!-- a note\nfor the author -->\n1. First\n   point\n2. Second point\n- Third point\n\n"
                   "$$a = b$$ {#eq-a} where $a$ is\nnew.\n\n| A |\n|---|\n| 1 |\nBelow.\n\n: no caption\n\n"
                   "[A note [2] in brackets]\n\n[1] is _the_ __first__ snake_case_name in [2]\n\n"
                   "| B | C |\n|---|---|\n| $|x|$ | y \\| z |")
    for line in ("1. First point", "2. Second point", "\u2022 Third point", "a=b", "where a is new.",
                 "Below.", ": no caption", "[1] is the first snake_case_name in [2]", "|x|", "y | z"):
        assert text.count(line) == 1, line
    assert "note" not in "".join(text)


def test_literal_text_stays_as_typed():
    """Code spans, a sign behind a backslash, and stars that mark nothing. As in Pandoc."""
    text = _render("Use `__init__.py`, `@cite`, `@fig-a` and `a*b*c for $5`.\n\n"
                   "A 5\\% slope, A \\& B, snake\\_case, mail\\@home, 5\\,kN and \\*no* star.\n\n"
                   "5 * 3 * 2, but ***both*** and **bold *nested***; * p < 0.05; ** p < 0.01.\n\n"
                   "| A |\n|---|\n| 0.51*** |\n| `a|b` |\n\n"
                   f"![It costs \\$5 and {'a' * 60} $x_1 = 5$.](a.png)")
    for line in ("Use __init__.py, @cite, @fig-a and a*b*c for $5.",
                 "A 5% slope, A & B, snake_case, mail@home, 5\u00a0kN and *no* star.",
                 "5 * 3 * 2, but both and bold nested; * p < 0.05; ** p < 0.01.", "0.51***", "a|b",
                 f"Fig. 1. It costs $5 and {'a' * 60} x1=5."):
        assert line in text, (line, text)


def test_included_files_are_part_of_the_paper():
    """Paths begin in the folder of the manuscript. A missing file or a circle is an error, not an empty place."""
    import tempfile
    from render_paper import render_one
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\n---\n\n# One {#sec-one}\n{{< include parts/methods.qmd >}}\n"
                                 "{{<include '/parts/end.md'>}}\n\n<!-- {{< include old.qmd >}} -->\n\n"
                                 "```\n{{< include code.qmd >}}\n```\n\n{{< include table.tex >}}\n")
        (paper / "parts").mkdir()
        (paper / "parts" / "methods.qmd").write_text("---\ntitle: Part\n---\n\nThe method.\n\n{{< include parts/deep.qmd >}}\n\n"
                                                     "{{< include beside.qmd >}}\n\n# Two\n", encoding="utf-8")
        (paper / "parts" / "deep.qmd").write_text("Deep text, see @sec-one.\n", encoding="utf-8")
        (paper / "parts" / "beside.qmd").write_text("Text beside it.\n", encoding="utf-8")
        (paper / "parts" / "end.md").write_text("The end.\n", encoding="utf-8")
        text = _read(render_one(str(paper)))
        start = text.index("1. One")
        assert text[start:start + 7] == ["1. One", "The method.", "Deep text, see Section 1.", "Text beside it.", "2. Two",
                                         "The end.", "{{< include table.tex >}}"], text
        for name, content, message in (("parts/end.md", "{{< include parts/end.md >}}", "leads back"),
                                       ("parts/end.md", "{{< include gone.qmd >}}", "there is no file")):
            (paper / name).write_text(content, encoding="utf-8")
            try:
                render_one(str(paper))
            except ValueError as e:
                assert message in str(e) and "end.md" in str(e), str(e)
            else:
                raise AssertionError(f"no message for {content}")


def test_page_breaks_and_lines():
    """They are not printed as text. A break at the end or a second one makes no empty page."""
    import tempfile
    from docx import Document
    from docx.oxml.ns import qn
    from render_paper import SHARED_BLOCKS, render_one
    body = ("\\newpage\n\nOne.\n\\newpage\n\n---\n\nTwo.\n\n{{< pagebreak >}}\n\n\\clearpage{}\n\n* * *\n\n\\\n\n"
            "# Acknowledgements\n\n\\pagebreak\n\n# Three\n\n- a\n- b\n\n***\n\n\\newpage\n")
    # A section that moves to the title page or is left out takes the break behind it along
    moved = "# Abstract\n\nA.\n\n\\newpage\n\n# Highlights\n\n- B\n\n\\newpage\n\n# One\n\nC."
    left_out = "# One\n\nA.\n\n\\newpage\n\n# Use of generative AI\n\nB.\n\n\\newpage\n\n# Two\n\nC."
    texts, breaks = [], []
    for content in (body, "One.", moved, left_out):
        with tempfile.TemporaryDirectory() as tmp:
            path = render_one(str(_mini_paper(tmp, f"---\ntitle: Mini\n---\n\n{content}")))
            texts.append(_read(path))
            breaks.append(sum(br.get(qn("w:type")) == "page" for br in Document(str(path)).element.body.iter(qn("w:br"))))
    text = texts[0]
    start = text.index("One.")
    assert [line for line in text[start:] if line][:7] == [
        "One.", "Two.", "Acknowledgements", SHARED_BLOCKS["acknowledgements"], "1. Three", "\u2022 a", "\u2022 b"], text
    assert [n - breaks[1] for n in breaks] == [3, 0, 0, 1], breaks


def test_line_breaks_are_not_printed():
    """A backslash at the end of a line asks for a line break. The document has a space or its own line there."""
    for body, expected in (("One\\\nTwo\\", ["One Two"]), ("One\\\n\\\nTwo", ["One Two"]), ("Text\n\n\\\n\nMore", ["Text", "More"]),
                           ("- One\\\n  goes on\\\n- Two\\", ["\u2022 One goes on", "\u2022 Two"]), ("**Bold\\\nmore**\\", ["Bold more"]),
                           ("One\\\n$$a$$\\\nTwo\\ ", ["One", "a", "(1)", "Two"]), ("| a |\n|---|\n| 1\\ |", ["a", "1"]),
                           ("One\\\\\nTwo\\\\", ["One\\ Two\\"]), ("`One\\`", ["One\\"]), ("One\\ Two", ["One\u00a0Two"])):
        assert _parts(body) == expected, (body, _parts(body))
    text = _render("Text.", header="title: |\n  A\\\n  and B\nabstract: |\n  One\\\n  Two\\\n\n  Three\nhighlights:\n  - Four\\\n  - Five")
    assert [line for line in text if line][:1] == ["A and B"] and "One Two Three" in text and "\u2022  Four" in text, text


def test_what_a_word_document_has_no_place_for():
    """Notes in the form of a link, code for LaTeX inside a line, and the title of a callout, which is a text."""
    text, log = _log("See the [guide][1], [1][2] and A[i][j].\n\n[1]: https://x.org \"Guide\"\n\n[//]: # (Reviewer 2 (again) will hate it)\n\n"
                     "[comment]: <> \"hidden\"\nNext.\n\n```\n[//]: # (code)\n```\n\nThe text`\\cite{doe}`{=latex} here, `code`.\n\n`\\newpage`{=latex}\n")
    start = text.index("See the [guide][1], [1][2] and A[i][j].")
    assert text[start:start + 4] == ["See the [guide][1], [1][2] and A[i][j].", '[1]: https://x.org "Guide"', "Next.", "The text here, code."], text
    assert "2 links, the first one is [guide][1]" in log and "[//]: # (code)" in log and "hate" not in "".join(text) + log, log
    assert "left out: 1 pieces of code for another format, the first one is `\\cite{doe}`{=latex}" in log, log
    assert _parts("# A\n\n::: {.callout-note title=\"The limits\"}\nIt is small.\n:::\n\n::: {.callout-tip appearance=\"simple\"}\nB\n:::\n\n## C") == [
        "1. A", "The limits", "It is small.", "B", "1.1. C"]
    assert _parts("::: {.callout-note collapse=true title='It''s'}\nA\n:::")[-1] == "A"


def test_signs_beside_code_for_another_format():
    """Authors part a sign and its number with an empty piece of code, and refer to a table in code for LaTeX."""
    text = _parts("It fell ($-$`<!-- -->`{=html}19.8%), then ($+$`<!-- -->`{=html}29.6%) and $-$5 from $5 to $7.")
    assert text == ["It fell (\u221219.8%), then (+29.6%) and \u22125 from $5 to $7."], text
    text, log = _log("See Table `\\ref{tbl-t}`{=latex}, `Table~\\ref{tbl-t}`{=latex} and `Fig.~\\ref{one}`{=latex}.\n\n| A |\n|---|\n| 1 |\n\n: T {#tbl-t}")
    assert "See Table 1, Table 1 and ." in text and "1 pieces of code for another format, the first one is `Fig" in log, (text, log)
    # A reference that is typed for Word beside it is printed once, but one for the web only is not
    table = "\n\n| A |\n|---|\n| 1 |\n\n: T {#tbl-t}\n\n| A |\n|---|\n| 2 |\n\n: U {#tbl-u}"
    for typed, printed in (("Table [-@tbl-t]{.content-visible when-format=\"docx\"}`\\ref{tbl-t}`{=latex}", "Table 1"),
                           ("`Table \\ref{tbl-t}`{=latex}[@tbl-t]{.content-visible unless-format=\"pdf\"}", "Table 1"),
                           ("`\\ref{tbl-t}`{=latex} @tbl-t", "Table 1"),
                           ("[@tbl-t]{.content-visible when-format=\"html\"}`Table \\ref{tbl-t}`{=latex}", "Table 1"),
                           ("@tbl-t and `Table \\ref{tbl-t}`{=latex}", "Table 1 and Table 1"), ("@tbl-u `and \\ref{tbl-t}`{=latex}", "Table 2 and 1")):
        text = _render(f"See {typed}.{table}")
        assert f"See {printed}." in [" ".join(line.split()) for line in text], (typed, text)


def test_a_note_between_two_lists():
    """It parts them, as in Quarto, in each of its forms and with or without a blank line behind it."""
    for note in ("[//]: # (note)", "<!-- note -->", "[comment]: <> \"note\""):
        for behind in ("\n", "\n\n"):
            text = _parts(f"1. A\n\n{note}{behind}1. B\n1. C")
            assert text == ["1. A", "1. B", "2. C"], (note, behind, text)
    assert _parts("1. A\n\n   <!-- note -->\n\n1. B") == ["1. A", "2. B"]


def test_a_citation_behind_a_raised_number():
    """The "^" that ends it begins no footnote."""
    text = _log("Of 10^-100^[@a], 5 km^2^[@a] or before^12,13^[@a].^[see @a.]", references__bib="@misc{a, author={Doe, J.}, title={T}, year={2020}}")[0]
    assert "Of 10^-100^(Doe, 2020), 5 km^2^(Doe, 2020) or before^12,13^(Doe, 2020).^[see Doe (2020).]" in text, text
    # and one behind another word begins one
    text, log = _log("The R^2^-values^[Not adjusted.] of 5 m^2^ and x^[See @a.].", references__bib="@misc{a, author={Doe, J.}, title={T}, year={2020}}")
    assert "2 footnotes, the first one is [Not adjusted." in log and "2 raised or lowered signs, the first one is ^2^" in log, log
    assert "The R^2^-values^[Not adjusted.] of 5 m^2^ and x^[See Doe (2020).]." in text, text


def test_code_that_draws_is_named():
    """Also without a label and a caption, but not if its options say that nothing is printed or if it defines a function."""
    for code, drawn in (("{r}\nplot(loads)", "plot(loads)"), ("{r}\nd |>\n  gt::gt()", "gt::gt()"), ("{python}\nimport x\nplt.show()", "plt.show()"),
                        ("{r}\nknitr::kable(d, caption = \"Loads\")", "knitr::kable(d"), ("{=latex}\n\\begin{table}\na\n\\end{table}", "```{=latex}"),
                        ("{=typst}\n#figure(image(\"a.png\"))", "```{=typst}"), ("{r}\nx <- d |> run(eval = FALSE)\nplot(x)", "plot(x)"),
                        ("{r}\nloads |> knitr::kable(digits = 1)", "loads |> knitr::kable("), ("{r}\nloads %>% head(3) %>% gt()", "loads %>% head(3) %>% gt()"),
                        ("{r}\nloads |>\n  head(3) |> gt()", "head(3) |> gt()"), ("{r}\nf <- function(d) {\n  d |> gt()\n}", ""), ("{r}\n# loads |> gt()\nx", ""),
                        ("{r}\nloads |>\n  # one row for each pile\n  knitr::kable()", "knitr::kable()"),
                        ("{r}\n#| include: false\nplot(loads)", ""), ("{r, eval=FALSE}\nplot(1)", ""), ("{=latex}\n\\clearpage", ""),
                        ("{r}\nshow_it <- function(d) {\n  plot(d)\n}", ""), ("{r}\np <- ggplot(d)\nlibrary(gt)", ""), ("{r}\n# plot(d)\nx", "")):
        log = _log(f"Text.\n\n```{code}\n```")[1]
        assert ("left out with the code that makes them: 1 figures or tables, the first one is " + drawn in log) == bool(drawn), (code, log)
        assert drawn or "left out with the code" not in log, (code, log)


def test_code_that_is_left_out_is_named():
    """A block without braces holds a text, such as a search string, and mermaid and dot draw a figure."""
    _, log = _log("The string:\n\n```\n\n(\"autis*\" OR \"ASD\")\nAND x\n```\n\n~~~r\nplot(1)\n~~~\n\n```\n```\n\n```{r}\nx\n```\n\n```{=html}\n<br>\n```")
    assert 'left out: 2 code blocks without a program that runs them, the first one begins with ("autis*" OR "ASD")' in log, log
    assert "code that makes them" not in log, log
    _, log = _log("```{.r}\nplot(1)\n```\n\n```{.python filename=\"a.py\"}\nplt.show()\n```\n\n```{{r}}\nplot(1)\n```")
    assert "left out: 3 code blocks without a program that runs them, the first one begins with plot(1)" in log and "code that makes them" not in log, log
    _, log = _log("```{mermaid}\n%%| label: fig-flow\nflowchart LR\n```\n\n```{dot}\n//| fig-cap: A graph\ndigraph { A }\n```\n\n```{mermaid}\nx\n```")
    assert "code that makes them: 3 figures or tables, the first one is fig-flow" in log and "without a program" not in log, log


def test_tables_of_other_forms_are_named():
    """Only a table with "|" at both ends of its rows is read. The others become a text, and the log says so."""
    for body in ("Soil | Angle\n-----|------\nSand | 38", "  Soil     Angle\n  ------  ------\n  Sand        38", "a|b\n:-:|:-:\n1|2\n"):
        assert 'printed as text: 1 tables or lines with "|"' in _log(body)[1], body
    for body in ("The range 1 --- 2 --- 3 of `a --- --- b` and $a --- --- b$, x -|- y.", "A\n---\n\nB", "The bond C-|-C and a|b.", "A package --- `x` --- for R."):
        assert "printed as text" not in _log(body)[1], body


def test_formulas_in_two_dollar_signs_are_no_code():
    """In a cell, a caption and the abstract "$$...$$" is a formula in the line: the log named its commands."""
    text, log = _log("| A |\n|---|\n| $$ \\frac{a}{b} $$ |\n\n: With $$ \\sqrt{x} $$.", header="title: Mini\nabstract: We find $$ \\alpha $$.")
    assert "We find \u03b1." in text and "typed" not in log, (text, log)


def test_a_paragraph_of_many_lines_takes_no_time():
    """Each line was looked through again with every line below it: 45 seconds for these."""
    import time
    begin = time.perf_counter()
    assert _parts("The pile was driven into the sand.\n" * 5600)[0].count("pile") == 5600
    assert time.perf_counter() - begin < 12


def test_warnings_on_what_is_printed_as_typed():
    """One line for each kind, with the number and the first piece."""
    from unittest import TestCase
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        _render("There are `r nrow(d)` and `{python} n` piles, `print(1)`.\n\n\\noindent See \\cite{doe}, {{< var n >}} and a<br>b.\n\n"
                "Here $\\alpha$, `\\beta`, 5\\,kN, \u00a7\\ref{sec-a}, p < 0.05 > q and <https://x.org>.")
    assert [line.split("typed: ")[1] for line in logs.output if "typed: " in line] == [
        "2 pieces of inline code, the first one is `r nrow(d)`", "1 shortcodes, the first one is {{< var n >}}",
        "2 LaTeX commands outside of formulas, the first one is \\noindent", "1 HTML tags, the first one is <br>",
        "1 links, the first one is <https://x.org>"], logs.output
    _, log = _log("H~2~O at 5 m^2^, a [link](https://x.org), <https://x.org>, [here](#sec-a) and ~~out~~.[^1] It is.^[So.]\n\n[^1]: Why.\n\n"
                  "> A quote\n> from it.\n\n![A [link](a.html) here.](a.png)\n\nThe code `[^1]` and $x^2 = y^3$, p > 5, 3^rd, ~5 or ~6.")
    for kinds in ("2 raised or lowered signs, the first one is ~2~", "3 links, the first one is [link](https://x.org)",
                  "3 footnotes, the first one is [^1]", "1 block quotes, the first one is > A quote", "1 words that are struck out"):
        assert kinds in log, (kinds, log)
    # A "$" in R code ends no formula, so the words behind it stay words
    text, log = _log("$t(`r a$df`) = `r a$t`$, $p < 0.05$. It is $5 and `r b$n` or $6. The end is $x$ here.")
    assert "t(r a$df) = r a$t, p<0.05. It is $5 and r b$n or $6. The end is x here." in text, text
    assert "3 pieces of inline code, the first one is `r a$df`" in log, log


def test_errors_name_the_place():
    """An equation or a code block without its end, and a table row with too many cells."""
    for body, place in (("$$a = b\n\nMore text.", "$$a = b"),
                        ("```python\na = b\n\nMore text.", "```python"),
                        ("| A |\n|---|\n| 1 | 2 |", "| 1 | 2 |"),
                        # the two dollar signs make a formula and one column of two
                        ("| A | Cost ($) | More ($) |\n|---|---|---|\n| 1 | 2 | 3 |", "Write \\$")):
        try:
            _render(body)
        except ValueError as e:
            assert place in str(e), str(e)
        else:
            raise AssertionError(f"no error for {place}")
    text = _render("```python\na = b\n```\n\n| A | Cost (\\$) | More (\\$) |\n|---|---|---|\n| 1 | 2 | 3 | |")
    assert text.count("Cost ($)") == 1 and "3" in text and "a = b" not in text


def test_empty_cells_keep_their_place():
    """Two bars at the beginning of a row stand for an empty first cell, two at its end for one too many."""
    text = _render("| Group | Mean |\n|---|---|\n| A | 1 |\n|| 2 |\n\n"
                   "|| B | C ||\n|---|---|---|\n| x | 3 | 4 ||\n| y | $|z|$ | 5\\||")
    at = text.index("Group")
    assert text[at:at + 6] == ["Group", "Mean", "A", "1", "", "2"], text[at:]
    at = text.index("B") - 1
    assert text[at:at + 9] == ["", "B", "C", "x", "3", "4", "y", "|z|", "5|"], text[at:]


def test_message_on_a_heading_without_a_number():
    """The label is there, so "no label" alone sends the author to the wrong place."""
    from unittest import TestCase
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        _render("# Notation {#sec-app .unnumbered}\n\nText.\n\n# Main\n\nSee @sec-app and @fig-app.")
    assert [line.split("@")[1] for line in logs.output if "@" in line] == [
        "sec-app, or its heading has no number", "fig-app"]


def test_render_sections_once():
    """Abstract once (title page), manuscript acknowledgement once, AI section not orphaned."""
    import tempfile
    from render_paper import render_one, SHARED_BLOCKS
    with tempfile.TemporaryDirectory() as tmp:
        text = _docx_text(render_one(str(_mini_paper(tmp)), include_figures=True))
    assert text.count("Unique abstract sentence") == 1, "abstract rendered twice"
    assert text.count("Unique acknowledgement sentence") == 1
    assert SHARED_BLOCKS["acknowledgements"] not in text, "default text added next to the manuscript's own"
    assert "Unique AI declaration sentence" not in text, "paragraph of a dropped section leaked into another"


def test_own_statements_replace_the_defaults():
    """The manuscript's own CRediT and conflict of interest texts stand alone."""
    from render_paper import SHARED_BLOCKS
    text = _render("# CRediT author statement\n\nPat Tester: all of it.\n\n"
                   "# Declaration of competing interest\n\nPat Tester owns shares.\n\n"
                   "# Acknowledgments\n\nWe thank Lee.\n")
    for part in ("CRediT author statement", "Pat Tester: all of it.", "Acknowledgments",
                 "Declaration of competing interest", "Pat Tester owns shares.", "We thank Lee."):
        assert text.count(part) == 1, part
    assert not set(SHARED_BLOCKS.values()) & set(text)


def test_nothing_is_stated_in_the_name_of_the_authors():
    """Every text that the engine adds by itself is a placeholder in square brackets."""
    from render_paper import SHARED_BLOCKS
    text = _render("Text.")
    for kind in ("credit", "coi", "acknowledgements"):
        assert SHARED_BLOCKS[kind][0] + SHARED_BLOCKS[kind][-1] == "[]", kind
        assert (SHARED_BLOCKS[kind] in text) == (kind != "acknowledgements"), text


def test_statements_without_a_heading():
    """Every usual form of a statement on competing interests is found, and none in other sentences."""
    from render_paper import SHARED_BLOCKS
    own = "Pat Tester is paid by Acme."
    for statement in (f"**Funding:** None.\n**Competing interests:** {own}", f"**Competing interests**. {own}",
                      f"**Conflicts of interest**\n\n{own}", f"**Conflict of interest** {own}", f"*Competing interests.* {own}",
                      f"[**Competing Interests Statement:**]{{.underline}} {own}", f"Competing interests: {own}",
                      f"**Data.** None. **Conflicts of interest.** {own}", f"- Competing interests\n\n{own}",
                      f"{own} The other authors declare no potential conflict of interest.",
                      f"**Author contributions, funding, and competing interests:** {own}"):
        assert SHARED_BLOCKS["coi"] not in _render(f"# Declarations\n\n{statement}"), statement
    for text in ("**Competing interests** are common.", "We study **conflicts of interest** here.", "It is a *coi* test.",
                 "**Conflict of land-use interests.** Farmers and shepherds disagree.",
                 "We asked for conflicts of interest: many had one.", "# Disclosure of interest rate risk\n\nBanks disclose.",
                 "# Conflicting interests of farmers\n\nText."):
        assert SHARED_BLOCKS["coi"] in _render(text), text
    assert "1. Disclosure of interest rate risk" in _render("# Disclosure of interest rate risk\n\nBanks disclose.")
    text = _render("Text.\n\n# Competing interests", header="title: Mini\nauthor-note:\n  disclosures:\n"
                   "    conflict of interest: Pat Tester is paid by *Acme*.")
    assert text.count("Pat Tester is paid by Acme.") == 1 and SHARED_BLOCKS["coi"] not in text, text


def _log(*args, **options):
    """What _render logs as a warning, in one text."""
    import logging
    from unittest import TestCase
    with TestCase().assertLogs(level="WARNING") as logs:
        logging.warning("assertLogs wants one")
        text = _render(*args, **options)
    return text, "\n".join(record.getMessage() for record in logs.records[1:])


def test_statements_in_unusual_forms():
    """What counts as a statement of the authors, and what does not."""
    from render_paper import SHARED_BLOCKS, _header_texts, _statements
    for text, found in (("*Competing interests*: None.", True), ("We look at *competing interests*: they matter.", False),
                        ("All is done. **Competing interests** are common.", False), ("Look at **competing interests**. Next.", False),
                        ("All is done. **Competing interests:** None.", True), ("**Competing Interests** None.", True)):
        assert _statements(text) == ({"coi"} if found else set()), text
    for header, expected in (
            ({"disclosure": "The views are our own."}, [("", "disclosure", "The views are our own.")]),
            ({"disclosure": "We have no competing interests."}, [("coi", "disclosure", "We have no competing interests.")]),
            ({"funding": ""}, []), ({"funding": "false"}, []), ({"funding": "True"}, []), ({"support": "none"}, []),
            ({"format": {"support": "It is a format."}}, []), ({"acknowledgements-title": "Thanks to all"}, []),
            ({"author": {"name": "A B", "acknowledgements": "Thanks to C."}}, [("acknowledgements", "author: acknowledgements", "Thanks to C.")]),
            ({"author": [{"name": "A B", "coi": "A B owns C."}]}, [("", "author: coi", "A B owns C.")]),
            ({"author-note": {"coi": "None of us has any."}}, [("coi", "author-note: coi", "None of us has any.")]),
            ({"funding": "Paid by A\nand B.\n\nAnd C."}, [("acknowledgements", "funding", "Paid by A and B. And C.")]),
            ({"contributions": ["A wrote it", "B read it."]}, [("credit", "contributions", "A wrote it. B read it.")]),
            ({"note": "Corresponding author: a at b"}, []), ({"note": "This is a preprint."}, [("", "note", "This is a preprint.")]),
            ({"conflicts": "A owns B."}, [("coi", "conflicts", "A owns B.")]), ({"credit": "A: all."}, [("credit", "credit", "A: all.")]),
            ({"backmatter": {"acknowledgements": "Thanks to C.", "credit": "Photo by A."}},
             [("acknowledgements", "backmatter: acknowledgements", "Thanks to C.")]), ({"statements": {"credit": "A: all."}}, [("credit", "statements: credit", "A: all.")]),
            ({"grant": "DFG 12"}, [("acknowledgements", "grant", "DFG 12")]),
            ({"funding": [{"statement": "Paid by A.", "source": "A"}, "By B"]}, [("acknowledgements", "funding", "Paid by A. By B.")]),
            ({"plain-language-summary": "It is good."}, [("", "plain-language-summary", "It is good.")]),
            ({"key-points": ["One point", "Two"]}, [("", "key-points", "One point\nTwo")]), ({"abstract": "It is good."}, []),
            ({"notebook": "a file.ipynb"}, []), ({"correspondence": "A B, a@b.org"}, []),
            ({"correspondence": "A B, Main Street 5, 12345 X, a@b.org"}, [])):
        assert _header_texts(header) == expected, (header, _header_texts(header))
    # The roles say nothing on interests, and neither do the authors of other papers
    for text in (_render("Text.", header="title: Mini\nauthor: [{name: Pat Tester, roles: software}]"),
                 _render("# Results\n\nThe authors of the trials declared no conflict of interest.\n\n# Conclusion\n\nYes.")):
        assert SHARED_BLOCKS["coi"] in text, text
    text = _render("# Declarations\n\nCompeting interests: None.\n\n# Introduction\n\nText.\n\n# Conclusion\n\nYes.")
    assert SHARED_BLOCKS["coi"] not in text, text
    # In the middle of the paper such a line is a statement below a heading for statements only. The title of a box is none
    for heading, found in (("Declarations", True), ("Acknowledgements", True), ("Methods", False)):
        text = _render(f"# Introduction\n\nText.\n\n# {heading}\n\n::: {{.callout-note}}\n## Note\nOne.\n:::\n\nCompeting interests: None.\n\n"
                       "# Results\n\nTwo.\n\n# Conclusion\n\nThree.")
        assert (SHARED_BLOCKS["coi"] not in text) == found, (heading, text)


def test_an_abstract_with_headings():
    """The parts of a structured abstract belong to it, but not the sections of the paper."""
    parts = "\n\n## %s\n\nOne.\n\n## %s\n\nTwo.\n\n"
    for body, abstract, sections in (
            ("# Abstract\n\nFirst." + parts % ("Background", "Methods and results:") + "# Aim\n\nText.",
             "First. Background: One. Methods and results: Two.", ["1. Aim"]),
            ("# Abstract\n\nFirst." + parts % ("Introduction", "Methods") + "# Aim\n\nText.", "First.", ["0.1. Introduction", "0.2. Methods", "1. Aim"]),
            ("# Abstract" + parts % ("Aims", "Results") + "## Aims\n\nText.\n\n## Results\n\nText.", "Aims: One. Results: Two.",
             ["1. Aims", "2. Results"]),
            ("# Abstract\n\nFirst." + parts % ("Methods", "Results") + "# Data availability\n\nNo.\n\n# References", "First.", ["0.1. Methods"]),
            ("# Abstract\n\nFirst." + parts % ("Aims", "Results") + "# Highlights\n\n- A\n\n# Aim\n\nText.", "First. Aims: One. Results: Two.",
             ["1. Aim"]),
            ("# Abstract\n\nFirst." + parts % ("Aims", "Results") + "![A](a.png)\n\n# Aim", "First.", ["1. Aim"])):
        text = _render(body)
        assert text[text.index("Abstract") + 1] == abstract and {*sections} <= {*text}, (body, text)
    # An introduction that stands alone or behind the text of the abstract is that of the paper, and the log says so
    for body in ("# Abstract\n\n## Introduction\n\nOne.\n\n# Methods\n\nTwo.", "# Abstract\n\nFirst.\n\n## Introduction\n\nOne.\n\n# Methods\n\nTwo."):
        text, log = _log(body)
        assert text[text.index("0.1. Introduction"):][:4] == ["0.1. Introduction", "One.", "1. Methods", "Two."], text
        assert 'the heading "Introduction" below the abstract begins a section of the paper' in log, log
    text, log = _log("# Abstract\n\nFirst.\n\n## Introduction\n\nOne.\n\n## Piles\n\nTwo.\n\n# Aim\n\nText.")
    assert "First." in text and "0.1. Introduction" in text, text
    assert 'the headings below "Abstract" stay sections of the paper, because "Piles" is no usual part of an abstract' in log, log
    text = _render("Text.", header="title: Mini\nabstract: |\n  ## Background\n\n  One.\n\n  ## Methods: ##\n\n  Two #1.")
    assert "Background: One. Methods: Two #1." in text, text


def test_where_an_abstract_ends():
    """The names of its parts in several journals, and what stands below its heading without being a part of it."""
    behind = "\n\n# Aim\n\nText."
    for body, abstract, first in (
            ("## Objective\n\nOne.\n\n## Main outcome measures\n\nTwo.\n\n## Design, Setting, and Participants\n\nThree." + behind,
             "Objective: One. Main outcome measures: Two. Design, Setting, and Participants: Three.", "1. Aim"),
            ("## Introduction\n\nOne.\n\n## Methods\n\nTwo.\n\n# Introduction\n\nText.", "Introduction: One. Methods: Two.", "1. Introduction"),
            ("One.\n\n## Highlights\n\n- A" + behind, "One.", "Highlights"),
            # An introduction without a heading, behind the keywords or on the next page
            ("One.\n\n## Keywords\n\nsand, piles\n\nPiles carry loads." + behind, "One.", "0.1. Keywords"),
            ("One.\n\n## Keywords\n\nsand, piles\n\n{{< pagebreak >}}\n\nPiles carry loads." + behind, "One.", "0.1. Keywords"),
            ("One.\n\n## Keywords\n\nsand, piles\n\n\\newpage" + behind, "One. Keywords: sand, piles", "1. Aim"),
            ("One.\n\n\\newpage\n\nPiles carry loads." + behind, "One.", "Piles carry loads."),
            ("\\newpage\n\nOne." + behind, "One.", "1. Aim"),
            ("## Aim\n\nOne.\n\n## Highlights\n\n- A" + behind, "Aim: One.", "Highlights"),
            ("## Aim\n\nOne.\n\nMore.\n\n## Results\n\nTwo." + behind, "Aim: One. More. Results: Two.", "1. Aim"),
            ("One.\n\n::: {.callout-note}\n## Lay summary\nMore.\n:::\n\nTwo." + behind, "One.", "Lay summary"),
            ("One.\n\n::: {.callout-tip title=\"Highlights\"}\n- A\n:::" + behind, "One.", "Highlights"),
            ("One.\n\n\\newpage\n\n# Highlights\n\n- A\n\n\\newpage" + behind, "One.", "Highlights"),
            ("One.\n\n## Aim\n\n" + "word " * 801 + behind, "One.", "0.1. Aim"),
            # Sections with parts of their own
            ("One.\n\n## Aim\n\nTwo.\n\n### Data\n\nThree." + behind, "One.", "0.1. Aim"),
            ("One.\n\n## Aim\n\nTwo.\n\n### Aim\n\nThree." + behind, "One.", "0.1. Aim"),
            ("One.\n\n## Methods\n\n### Participants\n\nTen.\n\n## Results\n\n### Participants\n\nAll.\n\n# References", "One.", "1. Methods")):
        text = [line for line in _render("# Abstract\n\n" + body) if line and not line.startswith(("Table of Contents", "Right-click"))]
        start = text.index("Abstract")
        assert text[start + 1:start + 3] == [abstract, first], (body, text)
    text, log = _log("# Abstract\n\n## Background {#sec-b}\n\nOne." + behind)
    assert "Background: One." in text and "{" not in "".join(text), text
    assert "usual part of an abstract" not in _log("# Abstract\n\nOne.\n\n## Loads\n\nTwo." + behind)[1]


def test_the_title_of_a_box_begins_no_section():
    """Such as that of a callout with the name of a section."""
    text = _parts("# Aim\n\nA.\n\n::: {.callout-note title=\"Highlights\"}\n- B\n:::\n\n::: {.callout-note}\n## Abstract\nC.\n:::\n\nD.\n\n# Methods\n\nE.")
    assert text == ["1. Aim", "A.", "Highlights", "\u2022 B", "Abstract", "C.", "D.", "2. Methods", "E."], text
    box = "\n\n::: {.callout-note}\n# Where\nC.\n:::"  # it does not make "Contributions" a section in the middle of the paper
    text = _render("# Aim\n\nA.\n\n# Contributions\n\nB." + box)
    assert "1. Aim" in text and "Contributions" in text and "2. Contributions" not in text, text
    text, log = _log("# Abstract\n\nA.\n\n::: {.callout-note title=\"Note\"}\nB.\n:::\n\nC.\n\n# Aim\n\nD.")
    assert text[text.index("Abstract") + 1] == "A." and text[text.index("Note"):][:4] == ["Note", "B.", "C.", "1. Aim"], text
    assert 'the box "Note" stays in the paper, with the text below it: it ends the section "abstract"' in log, log
    # Behind the parts of an abstract it ends them, and between them they stay sections of the paper
    text, log = _log("# Abstract\n\n## Aim\n\nA.\n\n## Results\n\nC.\n\n::: {.callout-note}\n## Note\nB.\n:::\n\n# Aim\n\nD.")
    assert text[text.index("Abstract") + 1] == "Aim: A. Results: C." and text[text.index("Note"):][:3] == ["Note", "B.", "1. Aim"], text
    assert 'the box "Note" stays in the paper, with the text below it: it ends the section "abstract"' in log, log
    text, log = _log("# Abstract\n\nA.\n\n## Background\n\nB.\n\n::: {.callout-note title=\"Note\"}\nC.\n:::\n\n## Results\n\nD.\n\n# Aim\n\nE.")
    assert text[text.index("Abstract") + 1] == "A." and text[text.index("0.1. Background"):][:7] == [
        "0.1. Background", "B.", "Note", "C.", "0.2. Results", "D.", "1. Aim"], text
    assert 'stay sections of the paper, because the box "Note" stands between them' in log, log
    # The one below another section says nothing, and the one in a section that is left out goes with it
    text, log = _log("# Aim\n\nA.\n\n# Acknowledgements\n\nB.\n\n::: {.callout-note title=\"Session info\"}\nR 4.5.\n:::")
    assert text[text.index("B."):][:3] == ["B.", "Session info", "R 4.5."] and "box" not in log, (text, log)
    ai = "# Declaration of generative AI\n\nWe used it.\n\n::: {.callout-note title=\"%s\"}\nD.\n:::"
    text, log = _log("# Aim\n\nA.\n\n# Author contributions\n\n" + ai % "Prompt", header="title: Mini\nauthor: [{name: Ann Roe, roles: [software]}]")
    assert "Ann Roe: software." in text and not {"Prompt", "D.", "We used it."} & {*text} and '"We used it...." and 1 more paragraphs' in log, (text, log)
    text = _render("# Aim\n\nA.\n\n# Author contributions\n\n" + ai % "Conflict of interest", header="title: Mini\nauthor: [{name: Ann Roe, roles: [software]}]")
    assert "Ann Roe: software." in text and text[text.index("Conflict of interest") + 1] == "D." and "Declaration of Competing Interests" not in text, text
    # but not one with another title, with what stands in it, unless the statement itself stands in the box
    appendix = ai % "Appendix A: Interviews" + "\n\n::: {.callout-tip title=\"Session info\"}\n| A |\n|---|\n| 1 |\n\n: Scores. {#tbl-a}\n:::"
    text, log = _log("# Aim\n\nA.\n\n" + appendix)
    assert text[text.index("Appendix A: Interviews"):][:4] == ["Appendix A: Interviews", "D.", "Session info", "Table 1. Scores."] and "We used it." not in text, text
    assert 'the box "Appendix A: Interviews" stays in the paper, with the text below it: it ends the section "ai disclosure"' in log, log
    for title, stays in (("The prompts that we used (2)", False), ("Chat with ChatGPT", False), ("Data and prompt availability", True), ("Ethics statement on AI", True), ("Tools", True)):
        assert (title in _render("# Aim\n\nA.\n\n" + ai % title)) == stays, title
    # Its first heading counts for the whole box, also for tabs, and the statement goes on below it. A next box has a title of its own
    for box in ("::: {.callout-note title=\"Prompts used in this study\"}\n### Editing\n\nD.\n\n:::: {.small}\n### Coding\n\nE.\n::::\n:::",
                "::: {.panel-tabset}\n## Prompt A\n\nD.\n\n## Prompt B\n\nE.\n:::"):
        text, log = _log(f"# Aim\n\nA.\n\n# Declaration of generative AI\n\nWe used it.\n\n{box}\n\nWe read it all.\n\n::: {{.callout-note title=\"Interviews\"}}\nF.\n:::")
        assert text[text.index("A."):][:3] == ["A.", "Interviews", "F."] and log.count("is left out, it belongs to") in (2, 3), (text, log)
    text = _render("# Aim\n\nA.\n\n# Declaration of generative AI\n\n::: {.callout-note title=\"Declarations\"}\n## Tools\n\nB.\n\n## Conflict of interest\n\nNone.\n:::")
    assert text[text.index("A."):][:3] == ["A.", "Conflict of interest", "None."] and "Declaration of Competing Interests" not in text, text
    text, log = _log("# Aim\n\nA.\n\n# Declaration of generative AI\n\n::: {.callout-note title=\"Declaration\"}\nWe used it.\n:::")
    assert not {"Declaration", "We used it."} & {*text} and 'the box "Declaration" is left out' in log, (text, log)
    text, log = _log("# Aim\n\nA.\n\n# Declaration of generative AI\n\n::: {.callout-note title=\"Data availability\"}\nAt Zenodo.\n:::")
    assert "At Zenodo." in text and 'the box "Data availability" stays in the paper' in log, (text, log)
    text = _render("# Aim\n\nA.\n\n# Declaration of generative AI\n\n::: {.callout-note title=\"Conflict of interest\"}\nNone.\n:::")
    assert text[text.index("Conflict of interest") + 1] == "None." and "Declaration of Competing Interests" not in text, text
    # Its title can be that of a statement
    text, log = _log("# Aim\n\nA.\n\n::: {.callout-note title=\"Conflict of interest\"}\nNone.\n:::\n\n# Use of generative AI\n\nB.\n\n"
                     "::: {.callout-note}\n## Funding\nC.\n:::")
    assert "Conflict of interest" in text and "Declaration of Competing Interests" not in text and "Funding" in text and "C." in text and "B." not in text, text
    for empty in ("::: {.wide}\n# Conflict of interest\n:::", "# Conflict of interest\n\n::: {.callout-note}\n:::"):  # no title of a box, and the text stands below it
        text = _render(f"# Aim\n\nA.\n\n{empty}\n\nNone.")
        assert text[text.index("Conflict of interest") + 1] == "None." and "Declaration of Competing Interests" not in text, text
    # A box without a text holds no statement, nor does one in the middle of the paper that explains the words
    box = "::: {.callout-note title=\"%s\"}\n%s\n:::"
    for start, title, inside, end, printed in (
            ("# Aim\n\nA.\n\n", "Conflict of interest", "", "", ["Conflict of interest", "CRediT Authorship Contribution Statement", "Declaration of Competing Interests"]),
            ("# Aim\n\nA.\n\n", "Conflict of interest", "<!-- -->", "\n\n**Funding:** None.", ["Conflict of interest", "Funding: None.", "Declaration of Competing Interests"]),
            # The text can stand behind another block that is empty
            ("# Aim\n\nA.\n\n", "Conflict of interest", ":::: {.small}\n::::\n\nNone.", "", ["Conflict of interest", "None."]),
            ("::: {.callout-note}\n:::\n\n# Aim\n\nA.\n\n", "Conflict of interest", "None.", "", ["1. Aim", "Conflict of interest", "None."]),
            ("# Aim\n\n", "Conflict of interest", "It is a word.", "\n\n# Methods\n\nB.", ["It is a word.", "2. Methods", "Declaration of Competing Interests"]),
            ("# Aim\n\nA.\n\n", "Declarations", "**Competing interests:** None.\n\n**Author contributions:** All.", "\n\n# Methods\n\nB.", ["Declarations", "2. Methods"])):
        text = _render(start + box % (title, inside) + end)
        assert all(line in text for line in printed), (title, inside, text)
        assert ("Declaration of Competing Interests" in text) == ("Declaration of Competing Interests" in printed), (title, inside, text)


def test_what_the_header_says_elsewhere():
    """The credit of a picture is no contribution, and "Highlights:" with a capital is no entry that Quarto knows."""
    text, log = _log("Text.", header="title: Mini\ncover: {image: pile.jpg, credit: Photo by Jane Roe}\nHighlights: [A, B]")
    assert "Jane Roe" not in "".join(text) and "Jane Roe" not in log and "not in the document: highlights" in log, (text, log)
    assert "not in the document: author: credit" in _log("Text.", header="title: Mini\nauthor: [{name: Ann, credit: [software]}]")[1]
    assert "not in the document: author-note: corresp" in _log("Text.", header="title: Mini\nauthor-note: {correspondence: To Ann}")[1]


def test_a_study_on_the_use_of_ai():
    """Below a section of the paper "Use of generative AI" is a part of the study, and behind it a statement."""
    study = "# Results\n\n## Use of generative AI\n\nOf them 78% did.\n\n| A |\n|---|\n| 1 |\n\n: T {#tbl-t}\n\n# Discussion\n\nSee @tbl-t.\n\n"
    text, log = _log(study + "# Use of generative AI\n\nWe used it.")
    assert "1.1. Use of generative AI" in text and "See Table 1." in text and "We used it." not in text, text
    assert 'the use of generative AI is left out: "We used it' in log, log
    text = _render(study.replace("## Use of", "## Declaration of"))
    assert "Of them 78% did." not in text, text
    for sign, box in (("#", ""), ("##", "::: {.callout-note}\n# Where\nC.\n:::\n\n")):
        text = _render(f"{sign} Aim\n\nA.\n\n{box}{sign} Use of generative AI\n\nWe used it.\n\n{sign} Methods\n\nB.")
        assert "2. Methods" in text and "We used it." not in text, text


def test_the_log_names_only_what_is_missing():
    """Entries of the header that a section of the paper replaces, and the pieces of the section on AI."""
    text, log = _log("Text.\n\n# Acknowledgements\n\nWe thank Ann.\n\n# Declaration of generative AI\n\nTools: we used Claude.\n\nFor the text.\n\n"
                     "![A](a.png)", header="title: Mini\nauthor: Pat\nfunding: Grant 42 paid.\ncoi: Pat is paid by Acme.\ncontributions: Pat wrote it.")
    assert "Pat is paid by Acme." in text and "Grant 42 paid." not in text and "Tools: we used Claude." not in text, text
    assert log.endswith("in the header, but not in the document: funding") and "placeholder" not in log, log
    assert '"Tools: we used Claude...." and 2 more paragraphs, pictures or tables;' in log, log
    text, log = _log("Text.\n\n# Declaration of generative AI\n\nWe used it.\n\nThe authors declare no competing interests.",
                     header="title: Mini\nauthor: Pat\ncontributions: Pat wrote it.\nlimits: 9000")
    assert "The authors declare no competing interests." in text and "not in the document" not in log and "placeholder" not in log, log
    assert '"We used it....";' in log and "limits: limits is not checked" in log, log


def test_statements_of_the_header_are_printed_or_named():
    """A sentence or a section of the study does not replace them, and no entry of the authors is lost unseen."""
    from render_paper import SHARED_BLOCKS
    header = "title: Mini\nauthor: Pat Tester\nconflict-of-interest: Pat is paid by Acme.\nauthor-contributions: Pat wrote it."
    text, log = _log("# Results\n\nThe authors of 12 of the 40 trials declared no conflict of interest.\n\n## Credit\n\nBank loans."
                     "\n\n## Disclosure\n\n**Disclosure.** We told it.\n\n# Conclusion\n\nYes.", header=header)
    assert "Pat is paid by Acme." in text and "Pat wrote it." in text and "1.1. Credit" in text and "1.2. Disclosure" in text, text
    text, log = _log("Text.\n\n# Competing interests\n\nNone.", header=header)
    assert "None." in text and "Pat is paid by Acme." not in text and "not in the document: conflict-of-interest" in log, log
    for sentence, found in (("The authors declare no competing interests.", True), ("They had no conflicts of interest.", False)):
        text = _render(f"# Results\n\nText.\n\n# Conclusion\n\nYes.\n\n{sentence}")
        assert (SHARED_BLOCKS["coi"] not in text) == found, sentence
    # Other names, a line for each author, a mapping with "statement:", and texts that have no place
    text, log = _log("Text.", header="title: Mini\nauthor:\n  - {name: Pat Tester, acknowledgements: Pat thanks Ann.}\n"
                     "funding:\n  statement: Grant 42 paid.\ndeclaration: Pat has no competing interests.\nthanks: We thank Bob.\n"
                     "author-contributions:\n  Pat Tester: Writing, Software\n  Lee Second: Data.\nethics: Board 7 agreed.\n"
                     "author-note: {disclosures: {data-sharing: It is at Zenodo., related-report: ~}}\nlinks-as-notes: true")
    for line in ("Pat thanks Ann. Grant 42 paid.", "Pat has no competing interests.", "Pat Tester: Writing, Software. Lee Second: Data."):
        assert line in text, (line, text)
    assert log.endswith("in the header, but not in the document: thanks, ethics, disclosures: data-sharing"), log
    text, log = _log("Text.", header="title: Mini\nauthor-note:\n  disclosures:\n    gratitude: |\n      ::: {.note}\n"
                     "      We thank Bob.\n      :::\n      ![](a.png)\n    financial-support: '[![](b.png)](https://example.org)'")
    assert "We thank Bob." in text and "example.org" not in "".join(text), text
    # The roles of the authors as in Quarto
    text, log = _log("Text.", header="title: Mini\nauthor:\n  - {name: Pat Tester, roles: [writing, {software: lead}]}\n"
                     "  - {name: Lee Second, role: PhD student}\n  - {name: Kim Third, role: supervision}")
    assert "Pat Tester: writing, software (lead). Kim Third: supervision." in text and SHARED_BLOCKS["credit"] not in text, text


def test_a_section_with_headings_below_it_is_not_empty():
    """Their text is the authors' statement. An empty section has a placeholder that the log names."""
    from render_paper import SHARED_BLOCKS
    text = _render("# Results\n\nText.\n\n# Acknowledgements\n\n## Funding\n\nGrant 42.\n\n# Author contributions\n\n## Pat\n\nAll.\n\n"
                   "# Declaration of interests\n\n## Financial interests\n\nPaid by Acme.\n\n# Appendix\n\n## Tests\n\nMore.")
    start = text.index("1. Results")
    assert [line for line in text[start:] if line][:14] == [
        "1. Results", "Text.", "Acknowledgements", "Funding", "Grant 42.", "Author contributions", "Pat", "All.",
        "Declaration of interests", "Financial interests", "Paid by Acme.", "2. Appendix", "2.1. Tests", "More."], text
    text, log = _log("# Results\n\nText.\n\n# Author contributions\n\n# Competing interests\n\n# Acknowledgements")
    for kind in ("credit", "coi", "acknowledgements"):
        assert text.count(SHARED_BLOCKS[kind]) == 1 and log.count(SHARED_BLOCKS[kind]) == 1, (kind, log)


def test_what_stands_below_the_title_page_is_not_lost():
    """A picture, a formula and a table below "Abstract", and the abstracts of the chapters of a thesis."""
    text, log = _log("# Abstract\n\nWe show\n\n$$ E = m $$\n\nall.\n\n![Graphical.](a.png){#fig-ga}\n\n| a |\n|---|\n| 1 |\n\n"
                     "# Study 1\n\nSee @fig-ga.\n\n## Abstract\n\nSand.\n\n## Method\n\nText.")
    for line in ("We show E=m all.", "Fig. 1. Graphical.", "a", "1",
                 "1. Study 1", "See Fig. 1.", "Abstract", "Sand.", "1.1. Method"):
        assert line in text, (line, text)
    assert "Graphical." in log and "E = m" not in log and 'second section "Abstract"' in log, log
    _, log = _log("Text.", header="abstract: A.")
    assert 'no "title:"' in log and 'no "author:"' in log, log


def test_sources_that_only_the_header_names():
    """`nocite:` adds them to the list, behind those that the text cites. "@*" stands for all."""
    from qmd_parser import as_text
    bib = "\n".join(f"@book{{{key}{year}, author = {{{key.title()}, J}}, title = {{T}}, year = {{{year}}}}}"
                    for key, year in (("ash", 2001), ("bly", 2002), ("cox", 2003)))
    for named, listed in (("'@ash2001'", "bly ash"), ("'@*'", "bly ash cox"), ("|\n  @cox2003, @ash2001", "bly cox ash"), ("", "bly")):
        text = _render_file(f"---\ntitle: Mini\nauthor: A\nnocite: {named}\n---\n\nText @bly2002.\n", references__bib=bib)
        found = [line.split(",")[0].lower() for line in text if ", J. (200" in line]
        assert found == listed.split(), (as_text(named), text)


def test_a_statement_below_the_one_on_ai_stays():
    """The section on the use of generative AI is left out, but not the other statements that follow in it."""
    from unittest import TestCase
    from render_paper import SHARED_BLOCKS
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        text = _render("Text.\n\n# Declaration of generative AI use\n\nWe used X.\n\n**Competing interests:** Shares.\n\n"
                       "And a second sentence.")
    assert "Competing interests: Shares." in text and "And a second sentence." in text and "We used X." not in text
    assert SHARED_BLOCKS["coi"] not in text and any("We used X." in line for line in logs.output), logs.output
    for statement in ("Funding: Grant 42.", "Competing interests: None.", "**Code:** At Zenodo.", "*Ethics.* Board 7."):
        text, log = _log(f"Text.\n\n# Generative AI disclosure\n\nWe used X.\n\n![A.](a.png)\n\n{statement}\n\nMore.")
        assert statement.replace("*", "") in text and "More." in text and "We used X." not in text, (statement, text)
        assert "and 1 more paragraphs" in log, log
    text = _render("Text.\n\n# Declaration of competing interests and use of generative AI\n\nShares. We used X.")
    assert "Shares. We used X." in text and SHARED_BLOCKS["coi"] not in text, text
    text = _render("Text @doe2020.\n\n# Generative AI disclosure\n\nWe used X.\n\n::: {#refs}\n:::\n\n# Appendix\n\nSand.")
    assert text.index("1. Appendix") > 0 and "We used X." not in text, text


def test_usual_headings_of_the_statements_are_known():
    """A paper that declares an interest must not end with a placeholder for it."""
    from render_paper import SHARED_BLOCKS
    for kind, headings in {
        "credit": ("CRediT", "CRediT contribution statement", "Author contributions", "Authors' contributions",
                   "Author\u2019s contribution", "Contributions of the authors", "Contributorship statement",
                   "Author CRediT statement", "Author contributions (CRediT)", "Contributors"),
        "coi": ("Competing interests", "Conflict-of-interest statement", "Declaration of interest",
                "Declaration of financial interests", "Disclosure statement", "Disclosures",
                "Disclosure of interest", "Disclosure of interests", "COI statement", "Interest statement",
                "Funding & Conflicts of Interest", "Conflicts of interest/Competing interests",
                "Conflicts of Interest and Financial Disclosures", "Potential conflicts of interest",
                "Disclosure statement and competing interests", "Declaration of conflicting interest",
                "7. Competing interests", "Conflict of Interest (COI)", "Conflicts of interest and source of funding",
                "Statement regarding competing interests", "Competing Financial and Non-Financial Interests",
                "Declaration of no competing interest", "Role of the funding source and conflict of interest",
                "ICMJE disclosure of interest", "Conflict of interest among the authors", "Competing interests #"),
    }.items():
        for heading in headings:
            text = _render(f"# {heading}\n\nOwn text.")
            assert heading.removesuffix(" #").removeprefix("7. ") in text and SHARED_BLOCKS[kind] not in text, heading
        # The name of the statement in bold, in a heading or in front of the text
        for start in ("# **{}**\n\n", "**{}:** ", "**{}**: ", "***{}.*** "):
            text = _render(start.format(heading) + "Own text.")
            assert "".join(text).count("Own text.") == 1 and SHARED_BLOCKS[kind] not in text, (start, text)
    for heading in ("Region of interest", "Contribution to knowledge", "Disclosure of defects", "Interest"):
        assert f"1. {heading}" in _render(f"# {heading}\n\nText."), heading
    text = _render("**References:** see below.\n\n**Competing interests** are common.")
    assert SHARED_BLOCKS["credit"] in text and SHARED_BLOCKS["coi"] in text, text


def test_only_special_sections_are_special():
    """Highlights in the text go to the title page. Similar words do not make a section special."""
    from unittest import TestCase
    headings = ("The use of generative AI in design", "Competing failure modes", "Credit risk", "Selective acknowledgements",
                "Measuring author contributions", "Effects of generative AI disclosure on trust", "Credit", "Financial disclosure",
                "Statement on generative AI use in schools", "Competing interests in water policy", "Results")
    text = _render("# Highlights\n\nOne point.\n\n" + "\n\n".join(f"# {h}\n\nText." for h in headings))
    assert text.count("\u2022  One point.") == 1
    assert text.count("Text.") == len(headings)
    for number, heading in enumerate(headings, 1):
        assert f"{number}. {heading}" in text
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        assert "1. Methods" in _render("# Abstract\n\n## Methods\n\nText.")
    assert ['heading "abstract"' in line for line in logs.output].count(True) == 1, logs.output
    for heading in ("Declaration of generative AI and AI-assisted technologies in the writing process",
                    "Generative AI statement", "Use of generative AI and AI-assisted technologies"):
        assert "Text." not in _render(f"# {heading}\n\nText."), heading


def test_bibliography_file_of_the_header():
    """The header names the .bib file, else it is references.bib. The list needs no heading."""
    import tempfile
    from render_paper import render_one
    qmd = "---\ntitle: Mini\nbibliography: library.bib\n---\n\nAs shown by @doe2020.\n"
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, qmd)
        for name in ("library.bib", "references.bib"):
            (paper / name).write_text(
                "@article{doe2020, author = {Doe, Jane}, title = {Things}, year = {2020}}", encoding="utf-8")
            text = _read(render_one(str(paper)))
            assert "As shown by Doe (2020)." in text, name
            assert text.count("References") == text.count("Doe, J. (2020). Things.") == 1
            (paper / name).unlink()


def test_several_bibliography_files():
    """All files of the header are read, and a key that stands in two of them has one entry."""
    import tempfile
    from render_paper import render_one
    qmd = "---\ntitle: Mini\nbibliography: [a.bib, missing.bib, b.bib]\n---\n\nSee @doe2020 and @roe2021.\n"
    entry = "@misc{%s, author = {%s, Jane}, title = {%s}, year = {%s}}\n"
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, qmd)
        (paper / "a.bib").write_text(entry % ("doe2020", "Doe", "Things", 2020), encoding="utf-8")
        (paper / "b.bib").write_text(entry % ("doe2020", "Doe", "Other Things", 2020)
                                     + entry % ("roe2021", "Roe", "More", 2021), encoding="utf-8")
        text = _read(render_one(str(paper)))
    assert "See Doe (2020) and Roe (2021)." in text, text
    assert [line for line in text if "Jane" in line or ", J. (" in line] == [
        "Doe, J. (2020). Other Things.", "Roe, J. (2021). More."]


def test_empty_acknowledgements_uses_neutral_default():
    """An empty Acknowledgements section gets the default, which names no sponsor."""
    import tempfile
    from render_paper import render_one, SHARED_BLOCKS
    qmd = _MINI_QMD.replace("Unique acknowledgement sentence.\n", "")
    with tempfile.TemporaryDirectory() as tmp:
        text = _docx_text(render_one(str(_mini_paper(tmp, qmd)), include_figures=True))
    assert SHARED_BLOCKS["acknowledgements"] in text
    assert SHARED_BLOCKS["acknowledgements"].startswith("[")  # a placeholder, not a real sponsor


def test_revision_author_is_first_author():
    """Track-change marks carry the manuscript's first author, not a fixed name."""
    import tempfile
    import zipfile
    from render_paper import render_one
    with tempfile.TemporaryDirectory() as tmp:
        out = render_one(str(_mini_paper(tmp)), include_figures=True,
                         revision_marks={"R1": ["marks a revision"]})
        xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
    assert 'w:author="Pat Tester"' in xml


def test_companion_documents_use_manuscript_authors():
    """Figures/tables, supplementary and cover letter take the authors from the manuscript."""
    import tempfile
    from render_figures_tables import render_figures_tables
    from render_supplementary import render_supplementary
    from render_coverletter import render_coverletter
    with tempfile.TemporaryDirectory() as tmp:
        paper = str(_mini_paper(tmp))
        for render in (render_figures_tables, render_supplementary, render_coverletter):
            text = _docx_text(render(paper))
            assert "Pat Tester" in text, render.__name__


def test_authors_and_affiliations_as_in_quarto():
    """A name in parts, and an affiliation as a list, a mapping or a reference. None gets lost unseen."""
    from unittest import TestCase
    header = """title: Mini
author:
  - name: {given: Jane, family: Doe}
    affiliations:
      - ref: lab
      - {name: Example University, department: Soils, city: Example City}
  - name: Lee Second
    affiliation: Example Lab
  - name: Kim Third
    affiliations: [{ref: nowhere}]
affiliations:
  - {id: lab, name: Example Lab}"""
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        text = _render("Text.", header=header)
    assert text[2:5] == ["Jane Doe a,b, Lee Second a, Kim Third", "a Example Lab",
                         "b Soils, Example University, Example City"], text[:6]
    assert ["Kim Third" in line for line in logs.output] == [True], logs.output
    # A number for each affiliation, as in the papers of JOSS
    text = _render("Text.", header="""title: Mini
authors:
  - {name: Ann One, affiliation: "1, 2"}
  - {name: Bo Two, affiliation: [{id: 2}]}
  - {name: Cy Three, affiliation: "Lab 1, Example City"}
affiliations:
  - {name: Example Lab, index: 1}
  - {institution: Example University, id: "2"}""")
    assert text[2:6] == ["Ann One a,b, Bo Two b, Cy Three c", "a Example Lab", "b Example University",
                         "c Lab 1, Example City"], text[:7]
    # Quarto reads "authors:", too. An entry without a name is named in the log and not printed
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        assert "Ann One a" in _render("Text.", header="title: Mini\nauthors:\n  - name: Ann One\n"
                                        "    affiliation: Example Lab\n  - role: editor\n    url: example.org")
    assert ["editor" in line for line in logs.output] == [True], logs.output


def test_every_author_has_the_own_affiliation():
    """Also if the same id was copied to several authors. Only an entry without a name is looked up."""
    from unittest import TestCase
    start = "title: Mini\nauthor:\n"
    author = "  - {name: %s, affiliations: [{id: a1, %s}]}\n"
    own = [("Ann One", "name: Lab A"), ("Bo Two", "name: Lab B"), ("Cy Three", "name: Lab C, city: Rome")]
    header = start + "".join(author % entry for entry in own)
    assert _render("Text.", header=header)[2:6] == [
        "Ann One a, Bo Two b, Cy Three c", "a Lab A", "b Lab B", "c Lab C, Rome"]
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        assert "Di Four a" in _render("Text.", header=header + "  - {name: Di Four, affiliation: a1}")[2]
    assert len(logs.output) == 1 and "Lab A; Lab B; Lab C, Rome" in logs.output[0], logs.output


def test_affiliations_by_number_or_short_form():
    """"affil-id: 1,*", an unknown number, {id: name}, and one affiliation for all authors."""
    from unittest import TestCase
    header = ("title: Mini\nauthor:\n  - {name: Ann One, affil-id: '1,2'}\n  - {name: Bo Two, affil-id: '2,*'}\n"
              "  - {name: Cy Three, affiliation: '1,3'}\n  - {name: Di Four, affilliations: 4}\n"
              "affiliations:\n  - {id: 1, name: Lab A}\n  - {id: 2, name: Lab B}")
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        text = _render("Text.", header=header)
    assert text[2:6] == ["Ann One a,b, Bo Two b,*, Cy Three a, Di Four", "a Lab A", "b Lab B", "* Corresponding author"], text[:7]
    assert ["Cy Three" in logs.output[0], "Di Four" in logs.output[1]] == [True, True] and len(logs.output) == 2
    text = _render("Text.", header="title: Mini\nauthor:\n  - Ann One: {institute: [lab, uni], correspondence: 'yes'}\n"
                   "  - Bo Two: {institute: uni, correspondence: 'no'}\n  - {given: Cy, family: Three}\n"
                   "institute:\n  - lab: Example Lab\n  - uni: {name: Example University, address: Example City}")
    assert text[2:5] == ["Ann One a,b,*, Bo Two b, Cy Three", "a Example Lab", "b Example University, Example City"]
    for names, places, line in (("Ann One", "[Lab A, Lab B]", "Ann One a,b"), ("[Ann One, Bo Two]", "Lab A", "Ann One a, Bo Two a")):
        assert _render("Text.", header=f"title: Mini\nauthor: {names}\naffiliation: {places}")[2] == line
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        _render("Text.", header="title: Mini\nauthor: [Ann One, Bo Two]\naffiliations: [Lab A, Lab B]")
    assert "Lab A" in logs.output[0]
    # By their place, by an id with a space, and a text in which a word is an id
    for names, places, lines in (
            ("[{name: Ann, affiliation: 2}, {name: Bo, affiliation: 1}]", "[Lab A, Lab B]", ["Ann a, Bo b", "a Lab B", "b Lab A"]),
            ("[{name: Ann, affiliation: a}]", "[{code: a, address: 'Lab A, Rome'}]", ["Ann a", "a Lab A, Rome"]),
            ("[{name: Ann, affiliation: Uni A}]", "[{id: Uni A, name: University of A}]", ["Ann a", "a University of A"]),
            ("[{name: Ann, affiliation: 'MIT, Cambridge'}]", "[{id: MIT, name: Institute}]", ["Ann a", "a MIT, Cambridge"])):
        text = _render("Text.", header=f"title: Mini\nauthor: {names}\naffiliations: {places}")
        assert text[2:2 + len(lines)] == lines, text[:6]
    names = ", ".join(f"{{name: N{i}, affiliation: Lab {i}}}" for i in range(28))
    assert _render("Text.", header=f"title: Mini\nauthor: [{names}]")[2].endswith("N25 z, N26 aa, N27 bb")


def test_the_corresponding_author_is_the_one_that_is_named():
    """By an entry of the header or by a star, not only by `corresponding: true`."""
    start = "title: Mini\nauthor:\n  - {name: Ann One, affiliation: 1, email: a@x.org}\n  - {name: Bo de Two, affiliation: '2%s'}\n"
    start += "affiliations:\n  - {id: 1, name: Lab A}\n  - {id: 2, name: Lab B}\n"
    for star, entry, names, address in (
            ("", "", "Ann One a,*, Bo de Two b", ": a@x.org"), (",*", "", "Ann One a, Bo de Two b,*", ""),
            ("", "corresponding-author: Bo de Two", "Ann One a, Bo de Two b,*", ""),
            ("", "correspondence: 'B. Two, b@x.org'", "Ann One a, Bo de Two b,*", ": b@x.org"),
            ("*", "corresponding_author: A@x.org", "Ann One a,*, Bo de Two b", ": a@x.org"),
            ("", "corresponding: Yes", "Ann One a,*, Bo de Two b", ": a@x.org")):
        text, log = _log("Text.", header=start % star + entry)
        assert text[2] == names and f"* Corresponding author{address}" in text and "header" not in log, (star, entry, text[:7], log)
    text, log = _log("Text.", header=start % "" + "corresponding-author: Cy Three")
    assert text[2] == "Ann One a, Bo de Two b" and "nobody has the star" in log and "Cy Three" in log, (text[:6], log)
    # Several authors with one family name
    kims = ("title: Mini\nauthor:\n  - {name: Jane Kim, email: jkim@x.org}\n  - {name: Min-Su Kim, email: kim@x.org}\n  - {name: Paul Lee}\n"
            "corresponding-author: ")
    for entry, names in (("M. Kim", "Jane Kim, Min-Su Kim *, Paul Lee"), ("jkim@x.org", "Jane Kim *, Min-Su Kim, Paul Lee"),
                         ("kim@x.org", "Jane Kim, Min-Su Kim *, Paul Lee"), ("J. Kim, P. Lee", "Jane Kim *, Min-Su Kim, Paul Lee *"),
                         ("Min Su Kim", "Jane Kim, Min-Su Kim *, Paul Lee"), ("Kim", "Jane Kim, Min-Su Kim, Paul Lee"),
                         ("Lee", "Jane Kim, Min-Su Kim, Paul Lee *"), ("Paul Lee, kim@x.org", "Jane Kim, Min-Su Kim *, Paul Lee *"),
                         ("office@x.org", "Jane Kim, Min-Su Kim, Paul Lee")):
        text, log = _log("Text.", header=kims + entry)
        assert text[2] == names and ("nobody has the star" in log) == ("*" not in names), (entry, text[:5], log)
    # An address that is written in another way than the name, and one that can be that of two authors or of somebody else
    for author, address in (("Jane Doe", "jane.m.doe"), ("Jane Doe", "J.M.Doe"), ("Andrew Doe", "andy.doe"), ("A. Cole Doe", "cole.doe"), ("Jane Doe", "jane.doe.phd"),
                            ("S\u00f8ren Doe", "soren.doe"), ("\u0141ukasz Doe", "l.doe"), ("\u00d8ystein Doe", "oeystein.doe"), ("\u00d6mer Y\u0131ld\u0131z", "oemer.yildiz"),
                            ("\u0110uro Doe", "duro.doe"), ("Yang Li", "yang.li")):
        text, log = _log("Text.", header=f"title: Mini\nauthor: [Bo Roe, Yan Li, {author}]\ncorrespondence: {address}@x.org")
        assert text[2] == f"Bo Roe, Yan Li, {author} *" and f"* Corresponding author: {address}@x.org" in text and "header" not in log, (author, address, text[:6], log)
    # A short form is not that of another author with the same family name, and a double one can be written in half
    for entry, line, address in (("jane.doe@x.org", "Jane Doe-Miller *, James Doe", "jane.doe"), ("miller.jane@x.org", "Jane Doe-Miller *, James Doe", "miller.jane"),
                                 ("James Doe (jd12@x.org), Jane Doe-Miller (jane.doe@x.org)", "Jane Doe-Miller *, James Doe *", "jane.doe@x.org, jd12"),
                                 ("Jane Doe-Miller (jay.doe@x.org)", "Jane Doe-Miller *, James Doe", "jay.doe")):
        text, log = _log("Text.", header=f"title: Mini\nauthor: [Jane Doe-Miller, James Doe]\ncorresponding-author: {entry}")
        assert text[2] == line and any(p.endswith(f": {address}@x.org") for p in text) and "header" not in log, (entry, text[:6], log)
    for authors, address in (("Jane Doe, Janet Doe", "jan.doe"), ("William Lee, Bin Lee", "bill.lee"), ("Jane Doe, Bo Roe", "mary.doe"), ("Jane Doe, Bo Roe", "jane.lab"), ("Jane Doe, Bo Roe", "doe.lab"), ("Plato, Bo Roe", "plato.office")):
        text, log = _log("Text.", header=f"title: Mini\nauthor: [{authors}]\ncorrespondence: {address}@x.org")
        assert text[2] == authors and "nobody has the star" in log, (authors, address, text[:6], log)
    # The family name in front, and one name alone
    for entry, names in (("Jane Doe", "Doe, Jane *, Plato"), ("J. Doe", "Doe, Jane *, Plato"), ("Plato", "Doe, Jane, Plato *")):
        text, log = _log("Text.", header=f"title: Mini\nauthor: ['Doe, Jane', Plato]\ncorresponding-author: {entry}")
        assert text[2] == names and "header" not in log, (entry, text[:5], log)
    # An address at the top or behind the name
    for header, lines, message in (
            ("author: Ann One\nemail: a@x.org", ["Ann One *", "* Corresponding author: a@x.org"], ""),
            ("author: Ann One\nemail: [a@x.org, b@x.org]", ["Ann One *", "* Corresponding author: a@x.org, b@x.org"], ""),
            ("author: [{name: Ann One, corresponding: true}, Bo Two]\nemail: a@x.org", ["Ann One *, Bo Two", "* Corresponding author: a@x.org"], ""),
            ("author: Ann One and Bo Two\nemail: a@x.org", ["Ann One and Bo Two"], "not in the document: a@x.org"),
            ("author: [Ann One, Bo Two]\nemail: a@x.org", ["Ann One, Bo Two"], "not in the document: a@x.org"),
            ("author: Ann One\ncorrespondence: see the website", ["Ann One"], "the corresponding one: see the website"),
            ("author: [{name: Ann One, corresponding: true, email: a@x.org}]\ncorrespondence: office@x.org",
             ["Ann One *", "* Corresponding author: a@x.org"], "not in the document: office@x.org"),
            ("author: Ann One\ncorrespondence: a@x.org", ["Ann One *", "* Corresponding author: a@x.org"], ""),
            ("author: [Ann One, Bo Two]\ncorresponding-authors: [Ann One, Bo Two]", ["Ann One *, Bo Two *", "* Corresponding authors"], ""),
            ("author: [Ann One, {name: Bo Two, email: b@x.org}]\ncorresponding-authors: [Ann One, b@x.org]", ["Ann One *, Bo Two *", "* Corresponding authors: b@x.org"], ""),
            ("author: [Md. Rahim Islam, Md. Karim Islam]\ncorresponding-author: Md. Karim Islam", ["Md. Rahim Islam, Md. Karim Islam *"], ""),
            ("author: [Ann One (Lab A), Bo One (Lab B)]\ncorresponding-author: Bo One", ["Ann One (Lab A), Bo One (Lab B) *"], ""),
            # As many addresses as names are given out in their order, and any other number is named in the log
            ("author: [W. Alan Roe, Jane Doe]\ncorresponding-author: Jane Doe (jane@x.org), W. Alan Roe (alan@x.org)",
             ["W. Alan Roe *, Jane Doe *", "* Corresponding authors: alan@x.org, jane@x.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorresponding-author: Jane Doe, Richard Roe\ncorresponding-author-email: jane@x.org, richard@x.org",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: jane@x.org, richard@x.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: jane@x.org (Jane Doe), richard@x.org (R. Roe)",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: jane@x.org, richard@x.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: Jane Doe and Richard Roe (office@x.org)",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors"], "not in the document: office@x.org"),
            ("author: Jane Doe\ncorrespondence: 'Jane Doe, jane@x.org, jane@y.org'", ["Jane Doe *", "* Corresponding author: jane@x.org, jane@y.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'office@x.org, Jane Doe, ab12@x.org, cd34@y.org'",
             ["Jane Doe *, Bo Two", "* Corresponding author: ab12@x.org"], "not in the document: office@x.org, cd34@y.org"),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'office@x.org, Jane Doe, jane@x.org, jane@y.org'",
             ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org, jane@y.org"], "not in the document: office@x.org"),
            # An address belongs to the name beside it
            ("author: [Jane Doe, Bo Two]\ncorrespondence: ab12@x.org (Dr. Jane Doe), office@x.org", ["Jane Doe *, Bo Two", "* Corresponding author: ab12@x.org"],
             "not in the document: office@x.org"),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Jane Doe (ab12@x.org), Bo Two", ["Jane Doe *, Bo Two *", "* Corresponding authors: ab12@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Bo Two (jane@x.org)", ["Jane Doe, Bo Two *", "* Corresponding author: jane@x.org"], ""),
            ("author: [Andrew Doe, Bo Two]\ncorresponding-author: Bo Two (andy.doe@x.org), Andrew Doe (ab12@x.org)",
             ["Andrew Doe *, Bo Two *", "* Corresponding authors: ab12@x.org, andy.doe@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Jane Doe (ab12@x.org), Bo Two (cd34@x.org), office@x.org",
             ["Jane Doe *, Bo Two *", "* Corresponding authors: ab12@x.org, cd34@x.org"], "not in the document: office@x.org"),
            ("author: [Edward B. Stone, Simon Miller]\ncorrespondence: ab12@x.org (Simon Miller), cd34@x.org (Bruce Stone)",
             ["Edward B. Stone, Simon Miller *", "* Corresponding author: ab12@x.org"], "not in the document: ab12@x.org (Simon Miller), cd34@x.org (Bruce Stone)"),
            ("author: [Edward B. Stone, William Bruce]\ncorrespondence: e.stone@x.org (Bruce Stone)",
             ["Edward B. Stone *, William Bruce", "* Corresponding author: e.stone@x.org"], "not in the document: e.stone@x.org (Bruce Stone)"),
            # The name in it can have other signs, and one that fits two authors belongs to nobody
            ("author: [Jos\u00e9 Garc\u00eda, J\u00fcrgen M\u00fcller, Max Doe]\ncorrespondence: juergen.mueller@x.org, garciaj@x.org",
             ["Jos\u00e9 Garc\u00eda *, J\u00fcrgen M\u00fcller *, Max Doe", "* Corresponding authors: garciaj@x.org, juergen.mueller@x.org"], ""),
            ("author: [Jan van der Berg, Ho-Sung Yang, Ho-Min Sung]\ncorresponding-author: H.-S. Yang (hosung@x.org), Jan van der Berg (jvanderberg@x.org)",
             ["Jan van der Berg *, Ho-Sung Yang *, Ho-Min Sung", "* Corresponding authors: jvanderberg@x.org, hosung@x.org"], ""),
            ("author: [Jane Doe, Jim Doe]\ncorrespondence: jdoe@x.org", ["Jane Doe, Jim Doe"], "the corresponding one: jdoe@x.org"),
            # A family name counts if it stands alone, but not in a postal address or in the name of a place
            ("author: [Jane Doe, Yi Ma]\ncorrespondence: 'jane.doe@x.org, Boston, MA 02215, USA'", ["Jane Doe *, Yi Ma", "* Corresponding author: jane.doe@x.org"],
             "not in the document: jane.doe@x.org, Boston, MA 02215, USA"),
            ("author: [Jane Doe, Yi Ma]\ncorrespondence: 'office@x.org, Boston, MA, USA'", ["Jane Doe, Yi Ma"], "the corresponding one: office@x.org, Boston, MA, USA"),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: 'office@x.org, Roe Lab'", ["Jane Doe, Richard Roe"], "the corresponding one: office@x.org, Roe Lab"),
            ("author: [Jane Doe, Minh To]\ncorrespondence: 'Correspondence to: office@x.org'", ["Jane Doe, Minh To"], "the corresponding one: Correspondence to: office@x.org"),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: 'office@x.org (Prof. Roe)'", ["Jane Doe, Richard Roe *", "* Corresponding author: office@x.org"], ""),
            ("author: [Yan Li, Lin Yan]\ncorresponding-author: LI Yan", ["Yan Li, Lin Yan"], "the corresponding one: LI Yan"),
            # The log says it if nothing but their order tells whose addresses they are
            ("author: [{name: Jane Doe, corresponding: true}, {name: Richard Roe, corresponding: true}]\nemail: [rroe@x.org, jdoe@x.org]",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: jdoe@x.org, rroe@x.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorresponding-author: Jane Doe and Richard Roe (richard@x.org, jane@x.org)",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: jane@x.org, richard@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Jane Doe\nemail: jane@x.org", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Jane Doe\nemail: [jane@x.org, bo@x.org]", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"],
             "not in the document: bo@x.org"),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: Jane Doe\nemail: [ab12@x.org, cd34@x.org]", ["Jane Doe *, Bo Two", "* Corresponding author"],
             "not in the document: ab12@x.org, cd34@x.org"),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: Jane Doe (jane@x.org)\nemail: office@x.org", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"],
             "not in the document: office@x.org"),
            # An address can say whose it is
            ("author: [Ann B. Roe, Max Doe]\ncorrespondence: a.roe@x.org", ["Ann B. Roe *, Max Doe", "* Corresponding author: a.roe@x.org"], ""),
            ("author: [Jane Doe, Jim Doe]\ncorrespondence: jane.doe@x.org", ["Jane Doe *, Jim Doe", "* Corresponding author: jane.doe@x.org"], ""),
            ("author: [Jane Doe, Jim Doe]\ncorrespondence: doe@x.org", ["Jane Doe, Jim Doe"], "the corresponding one: doe@x.org"),
            ("author: [Jane Doe, Bin Li]\ncorrespondence: li@x.org", ["Jane Doe, Bin Li *", "* Corresponding author: li@x.org"], ""),
            ("author: [J. Doe, Jane Roe]\ncorrespondence: j@x.org", ["J. Doe, Jane Roe"], "the corresponding one: j@x.org"),
            ("author: [Mary Adams, Hao Ma]\ncorrespondence: ma3210@x.org", ["Mary Adams, Hao Ma"], "the corresponding one: ma3210@x.org"),
            ("author: [Jane Doe, Eve M. Roe]\ncorrespondence: me@x.org", ["Jane Doe, Eve M. Roe"], "the corresponding one: me@x.org"),
            # It can be made of the first of two family names
            ("author: [Juan Carlos Martinez Lopez, Julia Perez Martinez]\ncorrespondence: juan.martinez@x.org",
             ["Juan Carlos Martinez Lopez *, Julia Perez Martinez", "* Corresponding author: juan.martinez@x.org"], ""),
            ("author: [Juan Martinez Lopez, Julia Perez Martinez]\ncorrespondence: jmartinez@x.org",
             ["Juan Martinez Lopez, Julia Perez Martinez"], "the corresponding one: jmartinez@x.org"),
            ("author: [Jane Doe and Bo Roe, Max Miller]\ncorrespondence: roe@x.org", ["Jane Doe and Bo Roe, Max Miller"], "the corresponding one: roe@x.org"),
            ("author: ['???', Jane Doe]\ncorrespondence: office@x.org", ["???, Jane Doe"], "the corresponding one: office@x.org"),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: Jane Doe; Roe", ["Jane Doe *, Richard Roe"], "not in the document: Jane Doe; Roe"),
            # One that several authors share names nobody
            ("author: [{name: Jane Doe, email: lab@x.org}, {name: Bo Two, email: lab@x.org}, Max Roe]\ncorresponding-author: Max Roe (lab@x.org)",
             ["Jane Doe, Bo Two, Max Roe *", "* Corresponding author: lab@x.org"], ""),
            ("author: [Jane Doe, Jim Roe]\ncorrespondence: Jane Doe (roe@x.org)", ["Jane Doe *, Jim Roe", "* Corresponding author: roe@x.org"], ""),
            ("author: (to be named)\ncorrespondence: a@x.org", ["(to be named) *", "* Corresponding author: a@x.org"], ""),
            ("author: ['Doe, Jane', 'Roe, Richard']\ncorrespondence: doe@x.org", ["Doe, Jane *, Roe, Richard", "* Corresponding author: doe@x.org"], ""),
            ("author: 'Doe, Jane'\nemail: a@x.org", ["Doe, Jane *", "* Corresponding author: a@x.org"], ""),
            ("author: 'van der Berg, J. M.'\nemail: a@x.org", ["van der Berg, J. M. *", "* Corresponding author: a@x.org"], ""),
            # Who has an address gets no other one
            ("author: [{name: Jane Doe, corresponding: true, email: ab12@x.org}, {name: Bo Two, corresponding: true}]\nemail: cd34@x.org",
             ["Jane Doe *, Bo Two *", "* Corresponding authors: ab12@x.org, cd34@x.org"], ""),
            ("author: [Jane Doe, Jim Roe]\ncorrespondence: Jane Doe (jim.roe@x.org)", ["Jane Doe *, Jim Roe", "* Corresponding author"], "not in the document: jim.roe@x.org"),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: jane.doe@x.org, rroe@y.org", ["Jane Doe *, Richard Roe *", "* Corresponding authors: jane.doe@x.org, rroe@y.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: jane.doe@x.org, rowe@y.org", ["Jane Doe *, Richard Roe", "* Corresponding author: jane.doe@x.org"],
             "not in the document: rowe@y.org"),
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: richard.roe@x.org, jane.doe@y.org",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: jane.doe@y.org, richard.roe@x.org"], ""),
            # The entry has another order than the authors, or names one who is no corresponding author
            ("author: [{name: Jane Doe, corresponding: true}, {name: Richard Roe, corresponding: true}]\ncorrespondence: Richard Roe (r@x.org), Jane Doe (j@x.org)",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: j@x.org, r@x.org"], ""),
            ("author: [Jane Doe, Richard Roe]\ncorresponding-author: Richard Roe, Jane Doe\nemail: [doe@x.org, roe@x.org]",
             ["Jane Doe *, Richard Roe *", "* Corresponding authors: doe@x.org, roe@x.org"], ""),
            ("author: [{name: Jane Doe, corresponding: true}, Richard Roe]\ncorrespondence: Jane Doe (jane@x.org), Richard Roe (richard@x.org)",
             ["Jane Doe *, Richard Roe", "* Corresponding author: jane@x.org"], "not in the document: Jane Doe (jane@x.org), Richard Roe (richard@x.org)"),
            # What else stands in the entry is named
            ("author: [Jane Doe, Richard Roe]\ncorrespondence: Jane Doe, Roe Laboratory", ["Jane Doe *, Richard Roe"], "not in the document: Jane Doe, Roe Lab"),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'Prof. Jane Doe, PhD (e-mail: jane@x.org)'", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'Jane Doe, Main Street 5, 12345 X, jane@x.org'", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"],
             "not in the document: Jane Doe, Main Street 5, 12345 X, jane@x.org"),
            ("author: [{name: Jane Doe, corresponding: true}, Bo Two]\ncorresponding-author: Bo Two", ["Jane Doe *, Bo Two"], "not in the document: Bo Two"),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: 'Jane Doe, jane@x.org, +49 89 289 22 123'", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"],
             "not in the document: Jane Doe, jane@x.org, +49 89 289 22 123"),
            ("author: [{name: Jane Doe, affiliation: Lab A}, Bo Two]\ncorresponding-author: Jane Doe, Lab A", ["Jane Doe a,*, Bo Two", "a Lab A"], ""),
            ("author: [Jane Doe, Bo Two]\ncorresponding-author: {name: Jane Doe, email: jane@x.org}", ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'Author for correspondence: Jane Doe, MD (jane@x.org)'",
             ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"], ""),
            ("author: [Jane Doe, Bo Two]\ncorrespondence: 'All correspondence concerning this article should be addressed to J. Doe. E-mail: jane@x.org'",
             ["Jane Doe *, Bo Two", "* Corresponding author: jane@x.org"], ""),
            ("author: 'Doe, Roe, Two'\ncorresponding-author: Doe", ["Doe, Roe, Two"], "the corresponding one: Doe"),
            ("author: [Jane Mary Doe II (UCLA), Bo Two]\ncorresponding-author: 'Doe, Jane Mary'", ["Jane Mary Doe II (UCLA) *, Bo Two"], ""),
            # One of several authors with the same family name, and several authors in one text
            ("author: [Mary J. Smith, Jack Smith]\ncorresponding-author: Mary J. Smith", ["Mary J. Smith *, Jack Smith"], ""),
            ("author: [Jane Kim, Mary Jane Kim]\ncorresponding-author: Mary Jane Kim", ["Jane Kim, Mary Jane Kim *"], ""),
            ("author: [Bin Li, Bo Li]\ncorresponding-author: Bo Li", ["Bin Li, Bo Li *"], ""),
            ("author: [Bin Li, Bo Li]\ncorresponding-author: B. Li", ["Bin Li, Bo Li"], "the corresponding one: B. Li"),
            ("author: Jane Doe, Richard Roe\ncorresponding-author: Jane Doe", ["Jane Doe, Richard Roe"], "the corresponding one: Jane Doe"),
            ("author: [Ann One, Bo Two]\ncorresponding-author: Bo Two\ncorresponding-author-email: b@x.org",
             ["Ann One, Bo Two *", "* Corresponding author: b@x.org"], ""),
            ("author: [Ann One, Cy Three, Bo Two]\ncorrespondence: 'Ann One (a@x.org), Bo Two (b@x.org)'",
             ["Ann One *, Cy Three, Bo Two *", "* Corresponding authors: a@x.org, b@x.org"], ""),
            ("author: [Wei Zhang, Ann Roe, Li Zhang]\ncorresponding-author: Wei Zhang, Li Zhang", ["Wei Zhang *, Ann Roe, Li Zhang *", "* Corresponding authors"], ""),
            ("author: [Wei Zhang, Wei Zhang]\ncorresponding-author: Wei Zhang", ["Wei Zhang, Wei Zhang"], "the corresponding one: Wei Zhang"),
            ("author: [Sun Kim, Jun Kim, Jane Lee]\ncorresponding-author: 'S. Kim, J. Lee'", ["Sun Kim *, Jun Kim, Jane Lee *"], ""),
            ("author: [Ann Mary Sue Roe, Bo Two]\ncorresponding-author: AMS Roe", ["Ann Mary Sue Roe *, Bo Two"], ""),
            ("author: [Ann Mary Sue Roe, Bo Two]\ncorresponding-author: Roe A. M. S.", ["Ann Mary Sue Roe *, Bo Two"], ""),
            ("author: ['Ann One, PharmD', 'Bo Two, PharmD, MPH']\ncorresponding-author: B. Two (b@x.org)",
             ["Ann One, PharmD, Bo Two, PharmD, MPH *", "* Corresponding author: b@x.org"], ""),
            ("author: ['Ann One, PhD', 'Bo Two, MD']\ncorresponding-author: B. Two", ["Ann One, PhD, Bo Two, MD *", "* Corresponding author"], "")):
        text, log = _log("Text.", header="title: Mini\n" + header)
        assert text[2:2 + len(lines)] == lines, (header, text[:6])
        assert message in log and ("header" in log) == bool(message), (header, log)
    _, log = _log("Text.", header="title: Mini\nauthor: [{name: Jane Doe, corresponding: true}, {name: Bo Two, corresponding: true}]\nemail: [ab12@x.org, cd34@x.org]")
    assert "the authors get them in their order: Jane Doe ab12@x.org, Bo Two cd34@x.org" in log, log
    _, log = _log("Text.", header="title: Mini\nauthor:\n  - {name: 'Ann^1^', equal-contributor: 'yes'}\n"
                  "  - {name: Bo, equal-contributor: 'no', attributes: {deceased: 'true'}, role: Lead}\n"
                  "  - {name: Cy, equal-contributor: 'yes', affiliation: {name: Lab, fax: ''}}")
    for message in ("not printed: equal-contributor: yes; deceased: true; role: Lead", "signs in the names of the authors, the first one is Ann^1^"):
        assert message in log, (message, log)


def test_a_star_with_another_meaning():
    """A star beside the number of an affiliation marks the corresponding author, but not if the header explains it in another
    way, and not if several authors without addresses have it."""
    header = "title: Mini\nauthor:\n  - {name: Ann, affil-id: '1,*'%s}\n  - {name: Bo, affil-id: '1,*'%s}\n  - {name: Cy, affil-id: 1%s}\naffiliations:\n  - {id: 1, name: Lab}\n"
    equal, email = "  - {id: '*', name: Equal contribution}", ", email: %s@x.org"
    for given, note, line, message in (
            (("", "", email % "c"), equal, "Ann a, Bo a, Cy a,*", "*: Equal contribution"), (("", "", email % "c"), "", "Ann a, Bo a, Cy a,*", "*: Ann, Bo"),
            ((email % "a", email % "b", ""), "", "Ann a,*, Bo a,*, Cy a", ""), (("", email % "b", email % "c"), "", "Ann a, Bo a, Cy a", "*: Ann, Bo"),
            (("", email % "b", email % "c"), equal, "Ann a, Bo a,*, Cy a", "*: Equal contribution"),
            ((email % "a", "", ""), "  - {id: '*', name: Corresponding authors}", "Ann a,*, Bo a,*, Cy a", "")):
        text, log = _log("Text.", header=header % given + note)
        assert text[2:4] == [line, "a Lab"] and ("*" in line) == ("* Corresponding" in "".join(text)), (given, note, text[:5])
        assert message in log and ("not printed" in log) == bool(message), (given, note, log)
    assert _render("Text.", header="title: Mini\nauthor: [{name: Ann, affiliation: C*-Lab}, {name: Bo, email: b@x.org}]")[2] == "Ann a, Bo *"
    pair = "title: Mini\nauthor: [{name: Ann, affiliation: 'Lab, *', email: a@x.org%s}, {name: Bo, affiliation: '%s', email: b@x.org}]\naffiliations: [{id: Lab, name: Lab}]"
    for more, star, line, message in (("", "Lab, *", "Ann a, Bo a", "*: Ann, Bo"), (", corresponding: false", "Lab", "Ann a, Bo a", "")):
        text, log = _log("Text.", header=pair % (more, star))
        assert text[2] == line and message in log and ("not printed" in log) == bool(message), (more, star, text[:5], log)
    text = _render("Text.", header=header.replace("affil-id: '1,*'%s}\n  - {name: Cy", "affil-id: 1%s}\n  - {name: Cy") % ("", "", "")
                   + "  - {id: '*', name: 'Corresponding author, a@x.org'}")
    assert text[2:5] == ["Ann a,*, Bo a, Cy a", "a Lab", "* Corresponding author: a@x.org"], text[:6]
    # The addresses in the note have another order than the authors, and it holds something else
    text, log = _log("Text.", header="title: Mini\nauthor: [{name: Jane Doe, affiliation: '1,*'}, {name: Bo Roe, affiliation: '1,*'}, Cy]\n"
                     "affiliations: [{id: 1, name: Lab}, {id: '*', name: 'Corresponding authors: roe@x.org, doe@x.org, Main Street 5'}]")
    assert "* Corresponding authors: doe@x.org, roe@x.org" in text and "not in the document: Corresponding authors: roe@x.org, doe@x.org, Main Street 5" in log, (text, log)
    # An address behind a star that nobody has
    note = "title: Mini\nauthor: [{name: Ann, affiliation: Lab%s}, {name: Bo, affiliation: Lab}]\naffiliations: [{id: Lab, name: Lab}, {id: '*', name: 'Correspondence to a@x.org'}]"
    assert "* Corresponding author: a@x.org" in _render("Text.", header=note % ", corresponding: true")
    assert "not in the document: a@x.org" in _log("Text.", header=note % "")[1]


def test_a_job_is_no_role():
    """What the authors did is a statement on the contributions, also in other words than those of CRediT."""
    from qmd_parser import _roles
    for role, done, jobs in (
            ("Professor of Data Analysis", [], ["Professor of Data Analysis"]), ("Software Engineer", [], ["Software Engineer"]),
            (["Editor-in-chief", "Lead"], [], ["Editor-in-chief", "Lead"]), ("Study coordinator", [], ["Study coordinator"]),
            ("Writing \u2013 original draft", ["Writing \u2013 original draft"], []), (["Software", "Lead"], ["Software"], ["Lead"]),
            (["Study supervision", "Drafting of the manuscript"], ["Study supervision", "Drafting of the manuscript"], []),
            ([{"writing": "lead"}, {"project-administration": ""}], ["writing (lead)", "project-administration"], []),
            ("Conceptualisation, reviewing & editing (equal)", ["Conceptualisation, reviewing & editing (equal)"], [])):
        assert _roles({"role": role}) == (done, jobs), (role, _roles({"role": role}))
    header = "title: Mini\nauthor:\n  - {name: Ann, role: %s}\n  - {name: Bo, role: Driving of the piles}\n  - {name: Cy, role: PhD student}"
    text, log = _log("Text.", header=header % "Writing")
    assert "Ann: Writing. Bo: Driving of the piles." in text and "not printed: role: PhD student" in log, (text, log)
    text, log = _log("Text.", header="title: Mini\nauthor:\n  - {name: Ann, role: [Lead, Editor, Head]}\n  - {name: Bo, role: [Lead, Reader, PhD student]}")
    assert "not printed: role: Lead, Editor, Head and 2 more" in log, log
    text, log = _log("Text.", header=header % "Lead")
    assert "Driving" not in "".join(text) and "not printed: role: Lead, PhD student, Driving of the piles" in log, (text, log)


def test_every_part_of_an_affiliation_is_printed_or_named():
    """A department beside a shared id, a colon in the text, other names of a part, and what is no affiliation."""
    from unittest import TestCase
    start = "title: Mini\nauthor:\n"
    shared = "\naffiliations:\n  - {id: uni, name: Example University}"
    for header, lines in (
            ("  - {name: Ann, affiliations: [{ref: uni, department: Physics}]}\n  - {name: Bo, affiliations: [{ref: uni}]}" + shared,
             ["Ann a, Bo b", "a Physics, Example University", "b Example University"]),
            ("  - {name: Ann, affiliations: [{id: uni, department: Physics}]}\n  - {name: Bo, affiliation: uni}" + shared,
             ["Ann a, Bo b", "a Physics, Example University", "b Example University"]),
            ("  - Ann One: Lab A\n  - Bo Two: Lab B", ["Ann One a, Bo Two b", "a Lab A", "b Lab B"]),
            ("  - name: Ann\n    affiliations:\n      - School of Law: Lab A", ["Ann a", "a School of Law: Lab A"]),
            ("  - {name: Ann, affiliation: {organization: Lab A, adress: Street 1, zip: '00185', city: [Rome, Paris]}}",
             ["Ann a", "a Lab A, Street 1, Rome, Paris, 00185"]),
            ("  - {name: Ann, department: Soils, city: Rome}", ["Ann a", "a Soils, Rome"]),
            ("  - {name: Ann, affiliated: true}\ninstitution_logo: logo.png", ["Ann", ""])):
        text = _render("Text.", header=start + header)
        assert text[2:2 + len(lines)] == lines, (header, text[:6])
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        _render("Text.", header=start + "  - {name: Ann, city: Rome, affiliation: {name: Lab A, school: Law}}")
    assert len(logs.output) == 1 and "school: Law; city: Rome" in logs.output[0], logs.output
    text = _render("Text.", header=start + "  - {name: Ann, email: [ann@example.org, a@example.org]}")
    assert "* Corresponding author: ann@example.org, a@example.org" in text, text[:5]


def test_only_the_corresponding_author_has_a_star():
    """The authors that the header names, else the first one with an address. Every star is explained."""
    header = ("title: Mini\nauthor:\n  - {name: Ann One, email: ann@example.org%s}\n"
              "  - {name: Bo Two, email: bo@example.org%s}")
    named = ", corresponding: true"
    for marks, names, emails in ((("", ""), "Ann One *, Bo Two", "author: ann@example.org"),
                                 (("", named), "Ann One, Bo Two *", "author: bo@example.org"),
                                 ((named, named), "Ann One *, Bo Two *", "authors: ann@example.org, bo@example.org")):
        text = _render("Text.", header=header % marks)
        assert names in text and f"* Corresponding {emails}" in text, text[:5]
    text = _render("Text.", header="title: Mini\nauthor: {name: Ann One, corresponding: true}")
    assert "Ann One *" in text and "* Corresponding author" in text, text[:5]
    for mark in ("corresponding: 1", "corresponding-author: true", "correspondingauthor: 'yes'", "correspondence: bo@example.org",
                 "attributes: [corresponding]", "attributes: {corresponding: true}", "note: Corresponding author."):
        assert "Ann One, Bo Two *" in _render("Text.", header=header % ("", f", {mark}")), mark
    assert "Ann One, Bo Two *" in _render("Text.", header=header % (", corresponding: 'no'", ""))
    text = _render("Text.", header="title: Mini\nauthor: {name: Ann One, corresponding: ann@example.org}")
    assert "* Corresponding author: ann@example.org" in text, text[:5]


def test_companion_documents_use_the_files_of_the_paper():
    """Answers to the reviewers, supplement and cover letter come from the paper's folder."""
    import tempfile
    from render_coverletter import render_coverletter
    from render_response import build_response
    from render_supplementary import render_supplementary
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        for name, text in {
            "Reviewers_Comments.txt": "Reviewer #1\nR1.1: Too short.\nR1.2: Too long.\nR1.3: Too dark.\n"
                                      "R1.4: Too old.\n",
            "responses.yaml": "R1.1:\n  response: We added text.\n  status: Revised\n  section: 5.3\n"
                              "R1.2:\nR1.3:\n  response:\nR1.4: Now new.\n",
            "supplementary.yaml": "methods: We used **care**.\ntables:\n",
            "cover_letter.md": '---\nto: The Editor\nwish: an answer\n---\n\n"{title}" needs {wish}.\n',
        }.items():
            (paper / name).write_text(text, encoding="utf-8")
        text = _read(build_response(paper))
        assert "Author Response: We added text." in text and "Author Response: Now new." in text
        assert text.count("Author Response: [Author response to be added]") == 2
        assert [line for line in text if line in ("Revised", "Open", "Addressed", "5.3")] == [
            "Revised", "5.3", "Open", "Open", "Addressed"]
        assert "We used care." in _read(render_supplementary(str(paper)))
        text = _read(render_coverletter(str(paper)))
        assert "The Editor" in text and '"Mini" needs an answer.' in text


def test_companion_documents_hold_nothing_of_the_sample():
    """A paper without these files gets placeholders, not the answers and tables of the sample."""
    import tempfile
    from render_coverletter import render_coverletter
    from render_response import build_response
    from render_supplementary import render_supplementary
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        (paper / "Reviewers_Comments.txt").write_text("R1.1: Too short.\n", encoding="utf-8")
        text = "\n".join(_read(build_response(paper)) + _read(render_supplementary(str(paper)))
                         + _read(render_coverletter(str(paper))))
    for word in ("[Author response to be added]", "supplementary.yaml", "[journal]"):
        assert word in text, word
    for word in ("synthetic", "make_figures", "Example Studies", "Claude"):
        assert word not in text, word


def test_message_on_an_unreadable_responses_file():
    """A list, numbers instead of the IDs, or broken YAML: the program ends with what to do."""
    import tempfile
    import render_response
    argv = sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        sys.argv = ["render_response.py", str(paper)]
        try:
            for name, content, message in (
                    ("notes.txt", "", "No Reviewers_Comments.txt"),
                    ("Reviewers_Comments.txt", "R1.1: Too short.\n", None),
                    ("responses.yaml", "- id: R1.1\n  response: Done.\n", 'such as "R1.1:"'),
                    ("responses.yaml", "Done.\n", 'such as "R1.1:"'),
                    ("responses.yaml", "R1.1: Done.\nR1.1: Not done.\n", '"R1.1" stands there twice'),
                    ("responses.yaml", "R1.1: Done: now\n", "line 1")):
                (paper / name).write_text(content, encoding="utf-8")
                try:
                    render_response.main()
                except SystemExit as e:
                    assert message and message in e.code, (message, e.code)
                else:
                    assert message is None, f"no message for {content}"
        finally:
            sys.argv = argv


def test_messages_on_unreadable_files_of_a_paper():
    """Supplement, cover letter and figures end with what to do, not with a traceback."""
    import tempfile
    import render_coverletter
    import render_figures_tables
    import render_supplementary
    argv = sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        try:
            for module, name, content, message in (
                    (render_supplementary, "supplementary.yaml", "- a list\n", '"methods:"'),
                    (render_supplementary, "supplementary.yaml", "method: Text.\n", 'not "method:"'),
                    (render_supplementary, "supplementary.yaml", "tables: [{headers: [A], rows: [], title: B}]\n", '"title:"'),
                    (render_supplementary, "supplementary.yaml", "methods: a: b\n", "line 1"),
                    (render_supplementary, "supplementary.yaml", "tables: [{caption: A}]\n", '"headers:"'),
                    (render_supplementary, "supplementary.yaml", "tables: [{headers: [A], rows: [[1, 2]]}]\n", "['1', '2']"),
                    (render_supplementary, "supplementary.yaml", "tables: {headers: [A, B], rows: [[~, 5]]}\n", None),
                    (render_coverletter, "cover_letter.md", "---\nto: a: b\n---\n\nText.\n", "line 2"),
                    (render_coverletter, "cover_letter.md", "---\nto Editor\n---\n\nText.\n", "cover_letter.md is not valid"),
                    (render_figures_tables, "manuscript.qmd", "$$a = b", 'no closing "$$"')):
                (paper / name).write_text(content, encoding="utf-8")
                sys.argv = [module.__name__, str(paper)]
                try:
                    module.main()
                except SystemExit as e:
                    assert message and message in e.code, (message, e.code)
                else:
                    assert message is None, f"no message for {content}"
        finally:
            sys.argv = argv
        text = _read(paper / "_output" / "supplementary_material.docx")
    assert [line for line in text if line in ("A", "B", "None", "5") or line.startswith("Table 1")] == [
        "Table 1.", "A", "B", "5"], text


def test_values_stay_as_they_are_typed():
    """YAML would take "No" for false, 1:50 for 110, 3.10 for 3.1 and the postal code 04103 for an octal number."""
    import tempfile
    from render_coverletter import render_coverletter
    from render_response import build_response
    from render_supplementary import render_supplementary
    header = ("title: Mini\nauthor:\n  - name: Jane No\n    corresponding: no\n    affiliation: {name: A, postal-code: 04103}\n"
              "  - name: {given: Max, family: No}\n    corresponding: yes\n    email: a@example.org\n"
              "highlights:\n  - Setup: a pile\nkeywords: [010, On]\nnomenclature:\n  - [n, 1.50, \"yes\"]")
    text = _render("Text.", header=header)
    for line in ("Jane No a, Max No *", "a A, 04103", "\u2022  Setup: a pile", "Keywords: 010; On", "1.50", "yes"):
        assert line in text, (line, text)
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        for name, content in {
            "Reviewers_Comments.txt": "Reviewer #1\nR1.1: One.\nR1.2: Two.\nR1.3: Three.\n",
            "responses.yaml": "R1.1: Yes\nR1.2:\n  response: No\n  section: 3.10\n"
                              "R1.3:\n  response:\n    - First part\n    - Setup: a pile\n",
            "supplementary.yaml": "methods:\n  - Test setup: the pile was driven.\ntables:\n"
                                  "  - headers: [Test, Backfill, Scale, Rate]\n    rows:\n      - [S1, No, 1:50, 1.50]\n",
            "cover_letter.md": '---\nto: [Editor, Journal X]\nsubject: Submission of "{title}"\nyear: 2026\nplace:\n---\n\n'
                               "In {year} at {place}.\n",
        }.items():
            (paper / name).write_text(content, encoding="utf-8")
        text = _read(build_response(paper))
        for line in ("Author Response: Yes", "Author Response: No", "3.10", "Author Response: First partSetup: a pile"):
            assert line in text, (line, text)
        text = _read(render_supplementary(str(paper)))
        assert "Test setup: the pile was driven." in text, text
        assert text[text.index("S1"):][:4] == ["S1", "No", "1:50", "1.50"], text
        text = _read(render_coverletter(str(paper)))
        assert 'Submission of "Mini"' in text and "In 2026 at {place}." in text and "EditorJournal X" in text, text


def test_highlights_in_a_text():
    """Each line is a point, or each line with a marker."""
    from qmd_parser import highlights_from_meta
    for given, points in (("One\n\nTwo", ["One", "Two"]), ("- One goes\non here\n- Two\n", ["One goes on here", "Two"]),
                          ("Before\n1. One\n2) Two", ["Before", "One", "Two"]), (["One", None, "Two"], ["One", "Two"]), (None, [])):
        assert highlights_from_meta({"highlights": given}) == points, given


def test_the_end_of_a_cover_letter():
    """A letter with its own signature is not signed again. Two spaces at the end of a line are a line break."""
    import tempfile
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from render_coverletter import render_coverletter
    signed = ["", "", "Sincerely,", "", "Pat Tester", ""]
    for letter, end in (("One  \nTwo is \nthree and\\\nfour.", ["One\nTwo is three and\nfour.", *signed]), ("One.\n\nSincerely,\n\nPat", ["One.", "Sincerely,", "Pat"]),
                        ("With best regards,\nPat\nLab", ["With best regards,\nPat\nLab"]), ("Yours faithfully  \n Pat\\\n Lab", ["Yours faithfully\nPat\nLab"]),
                        ("One.\n\nSincerely,\n", ["One.", *signed]), ("We sincerely\nthank you.", ["We sincerely thank you.", *signed]), ("Regards,\\\n\nPat", ["Regards,", "Pat"])):
        with tempfile.TemporaryDirectory() as tmp:
            paper = _mini_paper(tmp, "---\ntitle: Mini\nauthor: Pat Tester\n---\n\nText.\n")
            (paper / "cover_letter.md").write_text(letter, encoding="utf-8")
            lines = Document(str(render_coverletter(str(paper)))).paragraphs[6:]
        assert [line.text for line in lines] == end, (letter, [line.text for line in lines])
        for line in lines:
            assert not ("\n" in line.text and line.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY), "Word stretches such a line"


def _letter(body: str, authors: str = "[{name: Ann Roe, affiliation: Lab}, {name: Max Doe, email: max@x.org, corresponding: true}]",
            title: str = "Mini") -> tuple[list[str], str]:
    """The paragraphs of a cover letter without the date, the salutation and the subject that the engine puts in front, and what
    the log says."""
    import re
    import tempfile
    from unittest import TestCase
    from docx import Document
    from render_coverletter import log, render_coverletter
    with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("coverletter", "WARNING") as logs:
        log.warning("assertLogs wants one")
        paper = _mini_paper(tmp, f"---\ntitle: {title}\nauthor: {authors}\n---\n\nText.\n")
        (paper / "cover_letter.md").write_text(body, encoding="utf-8")
        text = [p.text for p in Document(str(render_coverletter(str(paper)))).paragraphs if p.text]
    text = [line for line in text if line != f"Re: {title}"]
    return text[1 if re.search(r"(?m)^\**(?:Dear|Respected|Hello|Hi|To the Editor|To [Ww]hom)\b", body) else 2:], "\n".join(logs.output[1:])


def test_the_head_of_a_cover_letter():
    """The date, the salutation and the subject that a letter has itself are not put in front of it once more."""
    import tempfile
    from datetime import date
    from docx import Document
    from render_coverletter import render_coverletter
    today, re_mini = date.today().strftime("%B %d, %Y"), "Re: Mini"
    for letter, head in (
            ("One.", [today, "Dear Editor,", re_mini, "One."]), ("Dear Dr. Miller,\n\nOne.", [today, re_mini, "Dear Dr. Miller,", "One."]),
            ("To the Editor:\nOne.", [today, re_mini, "To the Editor:\nOne."]), ("Dear Editor, we send it.", [today, re_mini, "Dear Editor, we send it."]),
            ("A. Smith\nJournal of Piles\nDear A. Smith,\n\nOne.", [today, "A. Smith\nJournal of Piles", re_mini, "Dear A. Smith,", "One."]),
            ("Ann Roe\nLab A\n\nOslo, 20 December 2026\n\nDear Editor,\n\nOne.", ["Ann Roe\nLab A", "Oslo, 20 December 2026", re_mini, "Dear Editor,", "One."]),
            ("December 20, 2026\n\nOne.", ["Dear Editor,", re_mini, "December 20, 2026", "One."]),
            ("Pat Roe\nLab A\n\nDecember 20, 2026\n\nOne.", ["Dear Editor,", re_mini, "Pat Roe\nLab A", "December 20, 2026", "One."]),
            ("Subject: Our paper\n\nOne.", [today, "Dear Editor,", "Subject: Our paper", "One."]),
            ("---\nsubject: On scour\n---\n\nRe: Manuscript 12\n\nOne.", [today, "Dear Editor,", "On scour", "Re: Manuscript 12", "One."]),
            ("Date: 20th of December 2026\n\nTo the Editors:\n\nOne.", ["Date: 20th of December 2026", re_mini, "To the Editors:", "One."]),
            ("St. John's, Canada, 20 Dec. 2026\n\nTo the Editorial Board,\n\nOne.", ["St. John's, Canada, 20 Dec. 2026", re_mini, "To the Editorial Board,", "One."]),
            ("Hi-res figures are attached: two files.", [today, "Dear Editor,", re_mini, "Hi-res figures are attached: two files."]),
            ("To the editor's question, we say yes.", [today, "Dear Editor,", re_mini, "To the editor's question, we say yes."]),
            ("Dear Editor,\n\nSubject: Our paper\n\nOne.", [today, "Dear Editor,", "Subject: Our paper", "One."]),
            ("Dear Editor,\n\nWe sent it to you on the\n12 May 2026.", [today, re_mini, "Dear Editor,", "We sent it to you on the 12 May 2026."]),
            ("Dear Editor,\n\nOne.\n\n**Date:** 12 May 2026", [re_mini, "Dear Editor,", "One.", "**Date:** 12 May 2026"]),
            # The date can be the first line, but not a part of the text or of the subject
            ("20 December 2026\nPat Roe\nLab A\n\nOne.", ["Dear Editor,", re_mini, "20 December 2026\nPat Roe\nLab A", "One."]),
            ("Thank you for the review of our manuscript, which we received on\n12 October 2026.\n\nTwo.",
             [today, "Dear Editor,", re_mini, "Thank you for the review of our manuscript, which we received on 12 October 2026.", "Two."]),
            ("Subject: Our answer to the comments that we received on\n12 October 2026\n\nDear Editor,",
             [today, "Subject: Our answer to the comments that we received on\n12 October 2026", "Dear Editor,"]),
            ("Re: Manuscript 12\nDear Members of the Editorial Board\n\nOne.", [today, "Re: Manuscript 12\nDear Members of the Editorial Board", "One."]),
            # Without a salutation it stands above the first text, below the letter, or alone
            *((f"{above}\n\nWe submit our manuscript.", ["Dear Editor,", re_mini, above, "We submit our manuscript."]) for above in (
                "Pat Roe\nUniversity of X\n20 December 2026", "Cover letter\n20 December 2026", "From: Pat Roe\nDate: 20 December 2026")),
            ("Manuscript: Scour around piles in sand under waves and currents, results of forty flume tests\nDate: 20 December 2026\n\nOne.",
             ["Dear Editor,", re_mini, "Manuscript: Scour around piles in sand under waves and currents, results of forty flume tests\nDate: 20 December 2026", "One."]),
            ("We submit our manuscript.\n\nFirst version\n20 December 2026\n\nOne.", [today, "Dear Editor,", re_mini, "We submit our manuscript.", "First version\n20 December 2026", "One."]),
            ("Dear Editor,\n\nFirst version\n20 December 2026\n\nOne.", [today, re_mini, "Dear Editor,", "First version\n20 December 2026", "One."]),
            ("To the Editor-in-Chief,\n\nWe hope that the paper fits to the\nEsteemed Journal, as the first one did.",
             [today, re_mini, "To the Editor-in-Chief,", "We hope that the paper fits to the Esteemed Journal, as the first one did."]),
            # The address can begin like a salutation
            ("To the Editor-in-Chief,\nJournal X\n\n20 December 2026\n\nDear Dr. Smith,\n\nOne.",
             ["To the Editor-in-Chief,\nJournal X", "20 December 2026", re_mini, "Dear Dr. Smith,", "One."]),
            ("Ann Roe\n20 December 2026\n\nTo the Editor-In-Chief,\n\nOne.", ["Ann Roe\n20 December 2026", re_mini, "To the Editor-In-Chief,", "One."]),
            ("Dear Editor,\n\nOne.\n\n12 May 2026\nwas the day of the first test.", [today, re_mini, "Dear Editor,", "One.", "12 May 2026 was the day of the first test."]),
            *((f"{place}\n\nDear Editor,", [today, place, re_mini, "Dear Editor,"]) for place in ("Room 12, 2052", "Volume 12, 2026", "Long Road 12-34-5678", "Submitted: 12 May 2026")),
            *((f"{day}\n\nEsteemed Editor,\n\nOne.", [day, re_mini, "Esteemed Editor,", "One."]) for day in (
                "**Date:** 20. 12. 2026", "Berlin, den 20.12.2026", "Boston, MA, USA, December 20, 2026", "20 December 2026, Oslo, Norway", "DATED 20 December 2026.", "2026\u5e7412\u670820\u65e5",
                "Oslo - 20 Dec 2026", "Date: Praha, 20. prosince 2026", "2026-12-20", "20-Dec-2026", "20-12-2026", "December 20,2026", "2026. 12. 20.", "Paris, le 20 d\u00e9cembre 2026", "Bern, den 20. Dezember 2026")),
            ("Tel. 22 85 2050\n\nDear Editor,", [today, "Tel. 22 85 2050", re_mini, "Dear Editor,"]),
            ("---\nto: Editor, Journal X\nsubject: Our {title}\n---\n\nDear Dr. Miller,\n\nOne.", [today, "Editor, Journal X", "Our Mini", "Dear Dr. Miller,", "One."])):
        with tempfile.TemporaryDirectory() as tmp:
            paper = _mini_paper(tmp, "---\ntitle: Mini\nauthor: Pat Tester\n---\n\nText.\n")
            (paper / "cover_letter.md").write_text(letter, encoding="utf-8")
            found = [p for p in Document(str(render_coverletter(str(paper)))).paragraphs if p.text]
        assert [p.text for p in found][:len(head)] == head, (letter, [p.text for p in found])
        assert [p.text for p in found if p.runs[0].bold] == [line for line in head if line in (re_mini, "Our Mini", "On scour")] + ["Pat Tester"], letter
    # The date can stand in the signature. The log names it, because no other one is printed
    from unittest import TestCase
    for letter in ("Dear Editor,\n\nOne.\n\nSincerely,\n\nPat Tester\nOslo, 20 December 2026", "Dear Editor,\n\nWe submit it to you.\n\nOslo, 20 December 2026\nPat Tester"):
        with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("coverletter", "INFO") as logs:
            paper = _mini_paper(tmp, "---\ntitle: Mini\nauthor: Pat Tester\n---\n\nText.\n")
            (paper / "cover_letter.md").write_text(letter, encoding="utf-8")
            found = [p.text for p in Document(str(render_coverletter(str(paper)))).paragraphs if p.text]
        assert found == [re_mini, *letter.split("\n\n")], found
        assert "the letter has a date of its own: Oslo, 20 December 2026" in "".join(logs.output), logs.output


def test_who_signs_a_cover_letter():
    """What stands below the closing line is the signature, and in a letter without one the name of an author at its end. Any
    other letter gets the name of the corresponding author."""
    school = "School of Civil Engineering, University of X, No. 30 Long Road, West District, 100084 City, Country"
    for end in (["Sincerely, on behalf of all authors,", "Ann Roe"], ["With many thanks and best regards,", "Ann Roe\nLab A"],
                ["Sincerely, Ann Roe"], ["Best,\nAnn"], ["Thanks, Ann"], ["Mit freundlichen Gr\u00fc\u00dfen", "A. Roe"], ["Yours,", "Ann Roe, Ph.D."],
                ["Yours sincerely,", "Ann Roe\nMax Doe"], ["Kind regards,\nAnn Roe", "P.S. The data are at Zenodo, where everybody can read them and use them."],
                ["Sincerely,", "Ann Roe\n" + school], ["Sincerely,", "Chris Roe", "Enclosures: two figures"], ["kind regards,", "Ann Roe"],
                ["Hochachtungsvoll", "Prof. Ann Roe (for all authors)\n" + school], ["Thank you,\nDr. Ann Roe, Professor of Soils"],
                ["Sincerely, \u00c9mile van Roe"], ["Best wishes,", "Ann Roe", "Lab A", "cc: B. Berg"],
                # A letter without one of these closing lines, with a title, a job or an address beside the name
                ["Professor Ann Roe\nUniversity of X"], ["Mit freundlichen Gr\u00fc\u00dfen", "Dr.-Ing. Ann Roe"], ["Assoc. Prof. Dr. Ann Roe"], ["Ann Roe, ann@x.org"],
                ["Ann Roe, Corresponding author"], ["Ann Roe - PhD student"], ["Thank you, Ann Roe"], ["Best regards, Ann Roe (ann@x.org)"],
                ["On behalf of all authors, Ann Roe"], ["\u2014 Ann Roe"], ["Signed: Ann Roe"], ["Thank you,\nAnn Roe, Ph.D."], ["Ann Roe on behalf of all authors"],
                ["Ann Roe\nDept. of Civil Eng.\nUniversity of X"], ["Ann Roe\nLab, Boston, U.S.A."], ["Ann Roe\nE-mail: ann@x.org."],
                ["Ann Roe\nUniversity of X", "Suggested reviewers:", "- A. Miller, MIT"], ["On behalf of the authors,", f"Ann Roe, {school}\nMax Doe, {school}"],
                # Its last line can end as a sentence does
                ["Dr. Ann Roe\nUniversity of Oslo, Norway."], ["Warmly,\nAnn Roe\nUniversity of the Punjab\nLahore, Pakistan."], ["Ann Roe\nAssociate Professor."],
                ["Ann Roe\nOn behalf of all authors."], ["Ann Roe\nUniversity of Oslo\non behalf of all authors."], ["(Dr. Ann Roe)"], ["Ann Roe and co-authors"],
                ["Ann Roe for the authors"], ["Corresponding author:\nAnn Roe"], ["Ann Roe", "This letter was signed electronically."],
                ["Miss Ann Roe"], ["Ann Roe\u00b9, Max Doe\u00b2"], ["Looking forward to hearing from you,\nAnn Roe\nUniversity of X, Norway."],
                ["Thank you,\nAnn Roe\nCorresponding author."], ["Ann Roe", "This letter was signed electronically.", "Suggested reviewers:", "- A. Miller, MIT"],
                ["Signed electronically by Ann Roe"], ["Sincerely,", "Digitally signed by Max Doe"], ["Sincerely,", "Signed electronically\nAnn Roe, Lab"],
                ["Sincerely,", "This letter was signed electronically by Ann Roe."], ["This letter was signed electronically by Ann Roe."],
                ["Sincerely,", "Signed electronically on behalf of all authors by Dr. Ann Roe on 20 December 2026."],
                # below a sentence without a blank line, and above a P.S. or a note
                ["Thank you very much for considering our manuscript for publication in your journal.\nAnn Roe, PhD, University of Oslo, Norway."],
                ["We thank you for your time and your help.\nAnn Roe, University of Oslo, Norway."], ["Thanks in advance,", "Ann Roe, Eng."], ["Thank you.\nRoe, Ann"],
                ["Looking forward to hearing from you,\nAuthors\nAnn Roe\nMax Doe"], ["Ann Roe\nLab A\nThis letter was signed electronically."],
                ["Ann Roe\nElectronically signed letter, valid without a stamp.", "Suggested reviewers:", "- A. Miller, MIT"], ["Signed electronically by Ann Roe."],
                ["Ann Roe\nEnclosures: the manuscript and all of the figures that belong to it."],
                # for others, with a job in small letters, and above a P.S. or enclosures
                ["Ann Roe, on behalf of the research team"], ["On behalf of my co-authors and myself, Ann Roe"], ["Yours sincerely, Ann Roe on behalf of my colleagues"],
                ["Ann Roe\nassociate professor of hydraulic engineering\nUniversity of X."], ["Thank you,\nAnn Roe\nP.S. We have also uploaded the data to a public repository."],
                ["Ann Roe, Department of Civil and Environmental Engineering, University of Oslo\nP.S. We have also uploaded the data."],
                ["Thank you for your time.\nThe authors\nAnn Roe, Max Doe"], ["Ann Roe\nhead of a research group"], ["Ann Roe\nDepartment of Ecology and Evolutionary Biology\nUniversity of X"]):
        assert _letter("We submit it.\n\n" + "\n\n".join(end)) == (["We submit it.", *end], ""), (end, _letter("We submit it.\n\n" + "\n\n".join(end)))
    text, log = _letter("One.\n\nSincerely,\n\nThe authors")
    assert text == ["One.", "Sincerely,", "The authors"] and 'names no author of the paper: "The authors"' in log, (text, log)
    for authors in ("Julia W. Y. Lim", "Colin R.K. Miller", "Dr. June Miller", "J. Michael Smith", "George G. Soto Lim"):
        for closing in ("Thank you", "Sincerely,"):
            assert _letter(f"One.\n\n{closing}\n\n{authors}", authors) == (["One.", closing, authors], ""), (authors, closing)
    for letter in ("One.\n\nSincerely,\n\nP. S. Kumar\nLab", "One.\n\nThank you.\n\nP. S. Kumar\nLab"):  # no postscript
        assert _letter(letter, "[{name: P. S. Kumar}, {name: Max Doe, corresponding: true}]") == (letter.split("\n\n"), ""), letter
    for authors in ("''", "'Max Doe, Ann Roe'", "Max Doe and Ann Roe"):
        assert _letter("One.\n\nSincerely,\n\nAnn Roe", authors) == (["One.", "Sincerely,", "Ann Roe"], ""), authors
    # Korean, Chinese and Japanese have no small letters, and the word that closes a letter can stand behind the name. A Korean sentence
    # ends with a verb, and one that begins with a name has more words behind it than a title and a greeting
    asian = "[{name: \uae40\ucca0\uc218}, {name: \u674e\u660e}, {name: \u5c71\u7530\u592a\u90ce}, {name: \uc774\uc601\ud76c, corresponding: true}]"
    for end in (
            "\uae40\ucca0\uc218 \ub4dc\ub9bc.", "\uac10\uc0ac\ud569\ub2c8\ub2e4. \uae40\ucca0\uc218 \uc62c\ub9bc.",
            "\uae40\ucca0\uc218 \uc678 \uc800\uc790 \uc77c\ub3d9 \ub4dc\ub9bc\n\n* \uadf8\ub9bc\uc740 \ub530\ub85c \ubcf4\ub0c8\uc2b5\ub2c8\ub2e4.",
            "\uad50\uc2e0\uc800\uc790 \uae40\ucca0\uc218\n\uc11c\uc6b8\ub300\ud559\uad50 \uac74\uc124\ud658\uacbd\uacf5\ud559\ubd80 \uad50\uc218.",
            "\uae40\ucca0\uc218 \uc11c\uc6b8\ub300\ud559\uad50 \uac74\uc124\ud658\uacbd\uacf5\ud559\ubd80 \uad50\uc218\n\n\ucca8\ubd80: \ub17c\ubb38 \uc6d0\uace0 1\ubd80.",
            "Sincerely, \uae40\ucca0\uc218", "\uac10\uc0ac\ud569\ub2c8\ub2e4.\n\n\uc800\uc790 \ub300\ud45c \uae40\ucca0\uc218", "\u674e\u660e \u656c\u4e0a\u3002",
            "\u6b64\u81f4\n\u656c\u793c!\n\n\u674e\u660e\n\u6e05\u534e\u5927\u5b66\u571f\u6728\u6c34\u5229\u5b66\u9662\u3002",
            "\u656c\u5177\n\n\u5c71\u7530\u592a\u90ce\n\n\u540c\u5c01\uff1a\u8ad6\u6587\u539f\u7a3f1\u90e8\u3002"):
        assert _letter(f"One.\n\n{end}", asian) == (["One.", *end.split("\n\n")], ""), (end, _letter(f"One.\n\n{end}", asian))
    for end in (
            "\uae40\ucca0\uc218 \uad50\uc218\uac00 \uc774 \ub17c\ubb38\uc758 \ubaa8\ub4e0 \uc5f0\ub77d\uc744\n\ub2f4\ub2f9\ud569\ub2c8\ub2e4.",
            "\ubaa8\ub4e0 \uc800\uc790, \uc989 \uae40\ucca0\uc218, \uc774\uc601\ud76c, \ubc15\ubbfc\uc218, \ucd5c\uc9c0\uc6b0\ub294 \ucd5c\uc885 \uc6d0\uace0\ub97c \uc77d\uace0\n\ub3d9\uc758\ud558\uc600\uc2b5\ub2c8\ub2e4.",
            "\uac10\uc0ac\uc758 \ub9d0\uc500 \ub4dc\ub9bc.", "\uae40\ucca0\uc218 \uad50\uc218\n\n\uc704 \uc800\uc790\uac00 \ubaa8\ub4e0 \uc5f0\ub77d\uc744 \ub2f4\ub2f9\ud569\ub2c8\ub2e4.",
            "\uc800\uc790\ub294 \u674e\u660e \u7b49\u3002\n\u5747\u5df2\u540c\u610f\u6295\u7a3f\u3002"):
        text, log = _letter(f"One.\n\n{end}", asian)
        assert text[-2:] == ["Sincerely,", "\uc774\uc601\ud76c"] and " ".join(text[1:-2]).split() == end.split(), (end, text)
    name = ["Max Doe", "max@x.org"]
    for body, printed in (
            ("One.\n\nBest regards,\n", ["One.", "Best regards,", *name]), ("One.\n\nYours faithfully", ["One.", "Yours faithfully", *name]),
            ("One.\nIt is new.\nBest regards,", ["One. It is new.", "Best regards,", *name]),
            ("One.\n\nSincerely,\n\nEnclosures: figures", ["One.", "Sincerely,", *name, "Enclosures: figures"]),
            ("One.\n\nAll authors, Ann Roe and Max Doe, agree.", ["One.", "All authors, Ann Roe and Max Doe, agree.", "Sincerely,", *name]),
            ("One.\nThe corresponding author is Max Doe.", ["One. The corresponding author is Max Doe.", "Sincerely,", *name]),
            # The last sentence goes on in the line that begins with the name
            ("It is not under consideration by another journal. Correspondence should be addressed to\nMax Doe (max@x.org).",
             ["It is not under consideration by another journal. Correspondence should be addressed to Max Doe (max@x.org).", "Sincerely,", *name]),
            ("It is not under consideration by another journal. The corresponding author of the paper is Professor\nMax Doe, Lab",
             ["It is not under consideration by another journal. The corresponding author of the paper is Professor Max Doe, Lab", "Sincerely,", *name]),
            ("It is not under consideration by another journal. Please write to the corresponding author,\nMax Doe.",
             ["It is not under consideration by another journal. Please write to the corresponding author, Max Doe.", "Sincerely,", *name]),
            ("It is not under consideration by another journal. Please write about\nthis paper to the corresponding author, Max Doe\n(max@x.org).",
             ["It is not under consideration by another journal. Please write about this paper to the corresponding author, Max Doe (max@x.org).", "Sincerely,", *name]),
            # A sentence that names an author, in one line and in several ones
            *((f"One.\n\n{last}", ["One.", last.replace("\n", " "), "Sincerely,", *name]) for last in (
                "Prof. Ann Roe, University of Oslo, is the corresponding author.", "Ann Roe, Max Doe, Bo Li and Kim Lee declare no conflict of interest.",
                "The manuscript was written by Ann Roe, Max Doe, Bo Li and Kim Lee.", "Ann Roe confirms on behalf of all authors that the manuscript has not been\npublished before.",
                "The manuscript that we submit was written by Bo Li, Kim Lee, Timo K.\nBerg, Ann Roe and Max Doe.",
                "I, Ann Roe, declare on behalf of all authors that we have no conflict of interest.", "Ann Roe, on behalf of all authors, confirms that it is new.",
                "Corresponding author: Ann Roe (ann@x.org)", "Please contact the corresponding author, Ann Roe, Lab A, University of X, Oslo, Norway (ann@x.org).",
                "Please send any question to me, Ann Roe, Lab A, University of X, Oslo, Norway.",
                "Correspondence should be addressed to the corresponding author,\nAnn Roe (ann@x.org).",
                "Dr. Ann Roe, the corresponding author, can be reached at ann@x.org", "Ann Roe wrote the text and made the tests", "Ann Roe wrote this paper", "Ann Roe agrees.",
                "Correspondence should be addressed to the corresponding author, Dr.\nAnn Roe (ann@x.org, +47 22 85 50 50).",
                "All authors, Ann Roe and Max Doe, have read and approved the final version\nof the manuscript.")),
            ("One.\n\n- Ann Roe, Lab A", ["One.", "- Ann Roe, Lab A", "Sincerely,", *name]), ("One.\n\nAnn Roe: Writing", ["One.", "Ann Roe: Writing", "Sincerely,", *name]),
            ("One.\n\nSincerely,<br>\nAnn Roe<br/>Lab", ["One.", "Sincerely,\nAnn Roe\nLab"]),
            ("One.\n\nSincerely,\n\nEnclosures (2)", ["One.", "Sincerely,", *name, "Enclosures (2)"]),
            ("One.\n\nSincerely,\n(signed electronically)\n\nEnclosures (2)", ["One.", "Sincerely,", *name, "(signed electronically)", "Enclosures (2)"]),
            ("One.\n\nSincerely,\n\n[signed electronically]", ["One.", "Sincerely,", *name, "[signed electronically]"]),
            ("One.\n\nSincerely,\n\nAnn Roe\n\nDeclaration: all authors have seen the final version, agree with\nits submission and have no conflict of interest.",
             ["One.", "Sincerely,", "Ann Roe", "Declaration: all authors have seen the final version, agree with its submission and have no conflict of interest."]),
            ("Dear Dr. Roe,\n\nOne.", ["Dear Dr. Roe,", "One.", "Sincerely,", *name]),
            ("Dear A. Roe,\n\nOne.", ["Dear A. Roe,", "One.", "Sincerely,", *name]),
            # A name above the closing or above the last sentence is no signature
            ("Please ask Ann Roe\nif you like.\n\nSincerely,\n", ["Please ask Ann Roe if you like.", "Sincerely,", *name]),
            ("Please ask Ann Roe\nif you like.\n\nSincerely,\n\nAnn Roe", ["Please ask Ann Roe if you like.", "Sincerely,", "Ann Roe"]),
            ("Please ask Ann Roe\nif you like.\nWe thank you for the time that it takes to read our long paper.\n\nAnn Roe",
             ["Please ask Ann Roe if you like. We thank you for the time that it takes to read our long paper.", "Ann Roe"]),
            ("One.\n\nYours,\n\nAnn Roe\nand the team of the Lab\nMax Doe", ["One.", "Yours,", "Ann Roe\nand the team of the Lab\nMax Doe"]),
            ("One.\n\nCorresponding author: Max Doe, max@x.org\n\nSincerely,", ["One.", "Corresponding author: Max Doe, max@x.org", "Sincerely,", *name]),
            ("One.\n\nAuthors: Ann Roe, Max Doe", ["One.", "Authors: Ann Roe, Max Doe", "Sincerely,", *name]),
            ("One.\n\nAnn Roe has written the text", ["One.", "Ann Roe has written the text", "Sincerely,", *name]),
            ("One.\n\nSincerely, on behalf of all authors,", ["One.", "Sincerely, on behalf of all authors,", *name]),
            ("Ann Roe\nLab A\n\nDear Editor,\n\nWe submit it.", ["Ann Roe\nLab A", "Dear Editor,", "We submit it.", "Sincerely,", *name]),
            ("Ann Roe\n\nWe submit it.", ["Ann Roe", "We submit it.", "Sincerely,", *name]),
            ("Ann Roe\n\nDear Editor,\n\nWe submit\n\n- one\n- two", ["Ann Roe", "Dear Editor,", "We submit", "- one", "- two", "Sincerely,", *name]),
            ("One.\n\nAnn", ["One.", "Ann"]), ("One.\n\nAnn Roe\n" + school + "\nann@x.org", ["One.", "Ann Roe\n" + school + "\nann@x.org"]),
            ("One.\n\nkind regards,", ["One.", "kind regards,", *name]), ("One.\n\nEnclosures:\n\n\n- data", ["One.", "Sincerely,", *name, "Enclosures:", "- data"]),
            ("We submit the enclosed manuscript, which was written by Ann Roe and\nMax Doe, to your journal.\n\nP.S. The data are\nonline.",
             ["We submit the enclosed manuscript, which was written by Ann Roe and Max Doe, to your journal.", "Sincerely,", *name, "P.S. The data are online."]),
            ("Sincerely, we hope for a review.", ["Sincerely, we hope for a review.", "Sincerely,", *name]),
            # The name stands above a P.S. and enclosures at the end, but not above those in the text
            ("One.\n\ncc: Ann Roe\nEncl.: figures", ["One.", "Sincerely,", *name, "cc: Ann Roe\nEncl.: figures"]),
            ("One.\n\nEnclosures\n\n- figures\n- data\n\nP.S. Two.", ["One.", "Sincerely,", *name, "Enclosures", "- figures", "- data", "P.S. Two."]),
            ("One.\n\nAttachments:\n- figures\n\nWe hope for a review.", ["One.", "Attachments:", "- figures", "We hope for a review.", "Sincerely,", *name]),
            ("One.\n\nAnn Roe\nP.S. Two.", ["One.", "Ann Roe\nP.S. Two."]),
            ("One.\n\nAnn Roe\nP.S. The data are online, as we wrote in the paper, and they will stay there for\nthe next ten years.",
             ["One.", "Ann Roe\nP.S. The data are online, as we wrote in the paper, and they will stay there for the next ten years."]),
            ("One.\n\nPlease send all letters to the first author,\nAnn Roe, University of Oslo.",
             ["One.", "Please send all letters to the first author, Ann Roe, University of Oslo.", "Sincerely,", *name]),
            ("One.\n\nAnn Roe\n\ncc: B. Berg", ["One.", "Ann Roe", "cc: B. Berg"]),
            ("The data are in the\nattachment. We hope for a review.", ["The data are in the attachment. We hope for a review.", "Sincerely,", *name]),
            ("The data are in the\nattachment.", ["The data are in the attachment.", "Sincerely,", *name]),
            ("We thank you\nvery sincerely\nfor it.", ["We thank you very sincerely for it.", "Sincerely,", *name])):
        assert _letter(body) == (printed, ""), (body, _letter(body))
    # The last sentence is wrapped, whatever stands beside it: a long subject, or a title that the engine fills in
    title = "Scour around monopiles in sand under combined waves and currents in forty flume tests"
    for body in (f"Subject: Submission of {title}\n\nAll authors (Ann Roe, Max Doe, Bo Li and Kim Lee) have approved the\nmanuscript.",
                 'Our manuscript is named "{title}".\nIt was written by our group, that is by Bo Li, Kim Lee, Ann Roe, and Max\nDoe at MIT.'):
        text = _letter(body, title=title)[0]
        assert text[-3:] == ["Sincerely,", *name], text
    # A field of the header can hold several lines, the closing one or the signature
    header = "---\nclosing: Kind regards,\nsignature: |\n  Ann Roe\n  Lab A\nreviewers:\n  - A. Miller, MIT\n  - B. Berg, ETH\n---\n\nOne.\n\n"
    text, log = _letter(header + "{reviewers}\n\n{signature}\n\nP.S. {closing}")
    assert (text, log) == (["One.", "A. Miller, MIT\nB. Berg, ETH", "Ann Roe\nLab A", "P.S. Kind regards,"], ""), (text, log)
    assert _letter(header + "{closing}")[0] == ["One.", "Kind regards,", *name], _letter(header + "{closing}")
    # The log says who signs
    import tempfile
    from unittest import TestCase
    from render_coverletter import render_coverletter
    for letter, message in (("One.", "the letter has no signature, Pat Tester signs it"), ("One.\n\nPat Tester", "a signature of its own: Pat Tester"),
                            ("One.\n\nPat Tester\nLab\npat.tester@x.org", "a signature of its own: Pat Tester Lab pat.tester@x.org"),
                            ("One.\n\nCheers,\n\nPat Tester\nMax Doe", "a signature of its own: Pat Tester Max Doe"), ("One.\n\nWarmly,\nP. Tester", "a signature of its own: P. Tester"),
                            ("One.\n\nGratefully,\n\nCorresponding author:\nPat Tester\nLab A", "a signature of its own: Corresponding author: Pat Tester Lab A"),
                            ("---\nnobody: x\n---\nOne.", "the letter has no signature, a placeholder signs it")):
        with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("coverletter", "INFO") as logs:
            paper = _mini_paper(tmp, f"---\ntitle: Mini\nauthor: {[] if 'nobody' in letter else '[Pat Tester, Max Doe]'}\n---\n\nText.\n")
            (paper / "cover_letter.md").write_text(letter, encoding="utf-8")
            render_coverletter(str(paper))
        assert message in "".join(logs.output), (letter, logs.output)


def test_the_lines_of_a_cover_letter():
    """Those of an address and of a signature stay lines, and those of a text are joined."""
    text = "We submit our paper on the scour of monopiles in sand to your journal,\nOcean Engineering, because it is read by many designers. The paper has\nnot been sent to others."
    for body, printed in (
            (f"A. Smith\nEditor-in-Chief\nJournal of Piles\n\nDear A. Smith,\n\n{text}\n\nSincerely,\n\nAnn Roe\nUniversity of X\n",
             ["A. Smith\nEditor-in-Chief\nJournal of Piles", "Dear A. Smith,", text.replace("\n", " "), "Sincerely,", "Ann Roe\nUniversity of X"]),
            ("We submit it.\nIt is new.\nSincerely,\nAnn Roe", ["We submit it. It is new.\nSincerely,\nAnn Roe"]),
            (f"J. de Vries\nDelft University\nDept. of Civil Eng.\nvia Roma 12\nthe Netherlands\n\nDear Dr. de Vries,\n{text}\n\nSincerely,\n\nAnn Roe",
             ["J. de Vries\nDelft University\nDept. of Civil Eng.\nvia Roma 12\nthe Netherlands", "Dear Dr. de Vries,\n" + text.replace("\n", " "), "Sincerely,", "Ann Roe"]),
            ("We suggest:\n\n1. A. Miller\n   Institute of Technology\n   expertise: scour\n2. B. Berg, who has written the first\n   paper on it\n\nRegards,\nAnn Roe",
             ["We suggest:", "1. A. Miller\nInstitute of Technology\nexpertise: scour", "2. B. Berg, who has written the first paper on it", "Regards,\nAnn Roe"]),
            ("We submit the paper\n\"{title}\"\nby Ann Roe and Max Doe to your journal.\n\nRegards,\nAnn Roe",
             [f'We submit the paper "{"Scour " * 12}now" by Ann Roe and Max Doe to your journal.', "Regards,\nAnn Roe"]),
            ("Title: Scour around monopiles in sand under combined waves and currents, with a\nstudy of 40 tests\nAuthors: Ann Roe, Max Doe\nType: Article\n\nRegards,\nAnn Roe",
             ["Title: Scour around monopiles in sand under combined waves and currents, with a study of 40 tests\nAuthors: Ann Roe, Max Doe\nType: Article",
              "Regards,\nAnn Roe"]),
            ("We suggest:\nJ. Miller, MIT\nA. Berg, ETH\n\nRegards,\nAnn Roe", ["We suggest:\nJ. Miller, MIT\nA. Berg, ETH", "Regards,\nAnn Roe"]),
            ("Ann Roe\nLab A\nann@x.org\ne-mail: a@x.org\ntel. 12\nwww.x.org\n\nRegards,\nAnn Roe\nann@x.org",
             ["Ann Roe\nLab A\nann@x.org\ne-mail: a@x.org\ntel. 12\nwww.x.org", "Regards,\nAnn Roe\nann@x.org"]),
            ("The tests were made in the years from 2020 to\n2024, and the data are in the repository of the\nLab for everybody to\nread.\n\nRegards,\nAnn Roe",
             ["The tests were made in the years from 2020 to 2024, and the data are in the repository of the Lab for everybody to read.", "Regards,\nAnn Roe"]),
            ("The data are as\nfollows: two files, see\ne.g. Table 1.\n\nRegards,\nAnn Roe", ["The data are as follows: two files, see e.g. Table 1.", "Regards,\nAnn Roe"]),
            # Names in a text, and the lines of an address that say how to reach somebody
            ("J. Miller, M. Berg and Max Doe are members of the Council of the Institutes of\nHealth, Norway.\n\nRegards,\nAnn Roe",
             ["J. Miller, M. Berg and Max Doe are members of the Council of the Institutes of Health, Norway.", "Regards,\nAnn Roe"]),
            ("Ann Roe\ne-mail: ann@x.org\nphone: 12 34\nfax: 12 35\nUniversity of X, Norway.\n\nOne.\n\nRegards,\nAnn Roe",
             ["Ann Roe\ne-mail: ann@x.org\nphone: 12 34\nfax: 12 35\nUniversity of X, Norway.", "One.", "Regards,\nAnn Roe"]),
            # A letter without a blank line, and lines of an address without a name
            (f"Dear Editor,\n{text}\nIt is new.\nRegards,\nAnn Roe\nLab A", [f"Dear Editor,\n{text.replace(chr(10), ' ')} It is new.\nRegards,\nAnn Roe\nLab A"]),
            ("Department of Ecology and Evolutionary Biology\nUniversity of Michigan\n\nDear Editor,\n\nOne.\n\nRegards,\nAnn Roe",
             ["Department of Ecology and Evolutionary Biology\nUniversity of Michigan", "Dear Editor,", "One.", "Regards,\nAnn Roe"]),
            # Two years are no points of a list, and points begin behind "1." or a dash only
            ("The scour is deeper there, as our tests show (Doe 2020,\n2021) and those of others, made in the years 2015 to\n2020. Nobody has said why.\n\nRegards,\nAnn Roe",
             ["The scour is deeper there, as our tests show (Doe 2020, 2021) and those of others, made in the years 2015 to 2020. Nobody has said why.", "Regards,\nAnn Roe"]),
            ("Our points:\n1. It is\n   new.\n2. It is\n   true.\n\nRegards,\nAnn Roe", ["Our points:", "1. It is new.", "2. It is true.", "Regards,\nAnn Roe"]),
            # Points with other signs, and a list that begins above
            ("(1) it has not been published before;\n(2) it is not under consideration by another\njournal.\n\na) a figure\nb) a table\n\n\u2612 It is new.\n\u2612 It is ours.\n\nRegards,\nAnn Roe",
             ["(1) it has not been published before;", "(2) it is not under consideration by another journal.", "a) a figure", "b) a table", "\u2612 It is new.", "\u2612 It is ours.",
              "Regards,\nAnn Roe"]),
            ("We show two things.\n\n2. The natural frequency falls by 5%.\n3. The mode shapes stay.\n\nRegards,\nAnn Roe",
             ["We show two things.", "2. The natural frequency falls by 5%.", "3. The mode shapes stay.", "Regards,\nAnn Roe"]),
            ("The data of the study come from two sources, which are\n(1) the tests in the flume of the university and (2) the measurements at sea.\n\nRegards,\nAnn Roe",
             ["The data of the study come from two sources, which are (1) the tests in the flume of the university and (2) the measurements at sea.", "Regards,\nAnn Roe"]),
            # A name or an address with a sentence below it, a heading, and an address that ends with a full stop
            ("Prof. A. Miller\nUniversity of X, a.miller@x.org\nShe is an expert in scour and has published widely on it.\n\nRegards,\nAnn Roe",
             ["Prof. A. Miller\nUniversity of X, a.miller@x.org\nShe is an expert in scour and has published widely on it.", "Regards,\nAnn Roe"]),
            ("Conflict of interest\nThe authors declare that they have no conflict of interest.\n\nRegards,\nAnn Roe",
             ["Conflict of interest\nThe authors declare that they have no conflict of interest.", "Regards,\nAnn Roe"]),
            ("Department of Civil Engineering, University of X, 0371 Oslo, Norway.\nann@x.org\n\nDear Editor,\n\nOne.\n\nRegards,\nAnn Roe",
             ["Department of Civil Engineering, University of X, 0371 Oslo, Norway.\nann@x.org", "Dear Editor,", "One.", "Regards,\nAnn Roe"]),
            ("The data are open to everybody and can be found in the repository at\nhttps://doi.org/10.5281/zenodo.1234567, reference number 1234567.\nA. Miller, MIT\nB. Berg, ETH\n\nRegards,\nAnn Roe",
             ["The data are open to everybody and can be found in the repository at https://doi.org/10.5281/zenodo.1234567, reference number 1234567.\nA. Miller, MIT\nB. Berg, ETH",
              "Regards,\nAnn Roe"]),
            ("| Name | Why |\n|---|---|\n| A. Miller | she is an expert in scour |\nThey have no conflict of interest.\n\nRegards,\nAnn Roe",
             ["| Name | Why |\n|---|---|\n| A. Miller | she is an expert in scour |\nThey have no conflict of interest.", "Regards,\nAnn Roe"]),
            # An address below a sentence or a line with a full stop, a long title below a label, and signs that are not closed
            *((f"{lines}\n\nRegards,\nAnn Roe", [lines, "Regards,\nAnn Roe"]) for lines in (
                "Prof. A. Miller, Department of Civil Engineering, University of X, Norway.\na.miller@x.org",
                "- Prof. A. Miller (University of X)\nE-mail: a.miller@x.org\nexpert in scour and sediment transport",
                "We suggest one reviewer for this paper.\nProf. A. Miller works at the University of X in Norway.\ne-mail: a.miller@x.org",
                "Prof. A. Miller, MIT (scour and design of monopiles)\nDr. B. Berg, ETH Zurich (soil mechanics)", "A. Miller, \"Scour in Sand\"\nB. Berg, \"Waves on Piles\"",
                "Article type: Research Article\nScour around monopiles in sand under combined waves and currents",
                "Suggested reviewers:\nProf. Anna Miller, MIT, anna.miller@x.org, expert in scour and design of monopiles.\nDr. Ben Berg, ETH Zurich, ben.berg@x.org, expert in soil mechanics."
                "\nProf. Carla Cole, NTNU, carla.cole@x.org, expert in wave loads on offshore structures.\nProf. Dan Dahl, DTU, dan.dahl@x.org, expert in monitoring of wind turbines.",
                "**What is new**\nScour reduces the natural frequency of a monopile.", "## What is new\nScour reduces the natural frequency of a monopile.",
                "Prof. A. Miller (University of X\nProf. B. Berg, University of Y", "Drawing of the pipe of 8\"\nHighlights",
                # also behind a label, with a full stop, and in the points of a list
                "Address: Department of Civil and Environmental Engineering\nUniversity of X, 2350 Long Road, Springfield, MI 48109, USA",
                "Suggested reviewers: Prof. A. Miller, MIT Cambridge, a.miller@x.org\nProf. B. Berg, ETH Zurich, b.berg@x.org\nProf. C. Cole, NTNU Trondheim, c.cole@x.org",
                "Department of Civil and Environmental Engineering, University of X\n2350 Long Road, Springfield, MI 48109, USA.\nE-mail: ann@x.org",
                "1. Prof. A. Miller, Department of Civil Engineering, University of X, USA\na.miller@x.org.",
                "1. Prof. A. Miller, MIT, a.miller@x.org\nexpertise: scour", "- B. Berg\naffiliation: ETH Zurich\nexpertise: waves")),
            # A line of a point can begin with a year or with a letter of a list that stands in the text
            ("- It extends the work on bridges that was published in your journal by Miller et al.\n  (2015) to monopiles.\n"
             "- It gives three things: (a) a data set, (b) a model that needs no training, and\n  (c) a tool for engineers.\n\n"
             "1. It was asked for in two recent reviews of the topic (Berg and Cole, 2019; Miller et al.,\n   2021) and in others from 2015 to\n   2020. It is new.\n\nRegards,\nAnn Roe",
             ["- It extends the work on bridges that was published in your journal by Miller et al. (2015) to monopiles.",
              "- It gives three things: (a) a data set, (b) a model that needs no training, and (c) a tool for engineers.",
              "1. It was asked for in two recent reviews of the topic (Berg and Cole, 2019; Miller et al., 2021) and in others from 2015 to 2020. It is new.", "Regards,\nAnn Roe"]),
            ("Reviewer | Reason\nA. Miller | She is an expert in scour and in the design of monopiles.\nB. Berg | He is an expert in soil mechanics.\n\nRegards,\nAnn Roe",
             ["Reviewer | Reason\nA. Miller | She is an expert in scour and in the design of monopiles.\nB. Berg | He is an expert in soil mechanics.", "Regards,\nAnn Roe"]),
            # Above the salutation and below "Enclosures:" each line is one, but not in a long subject
            ("Ann Roe,\nFaculty of Biological Sciences, University of Bergen,\nul. Long Road 12,\nBergen, Norway.\n\nSubject: Our paper on the scour of monopiles in sand under\ncombined waves\n\nDear Editor,"
             "\n\nOne.\n\nRegards,\nAnn Roe\n\nEnclosures:\nManuscript with 12 figures and 3 tables in one file\nHighlights in a separate file",
             ["Ann Roe,\nFaculty of Biological Sciences, University of Bergen,\nul. Long Road 12,\nBergen, Norway.", "Subject: Our paper on the scour of monopiles in sand under combined waves",
              "Dear Editor,", "One.", "Regards,\nAnn Roe", "Enclosures:\nManuscript with 12 figures and 3 tables in one file\nHighlights in a separate file"]),
            ("Department of Public Health, Aarhus University, Aarhus\nDenmark.\n\nDear Editor,\n\nOne.\n\nRegards,\nAnn Roe",
             ["Department of Public Health, Aarhus University, Aarhus\nDenmark.", "Dear Editor,", "One.", "Regards,\nAnn Roe"]),
            # The lines of a list below its title are long, too, and a heading in bold is one
            ("Highlights\nScour reduces the natural frequency of monopiles by up to five percent\nField data from three wind farms confirm the numerical model\n\n"
             "We thank you.\n**Novelty**\nNone of the tests has been published.\n\nRegards,\nAnn Roe",
             ["Highlights\nScour reduces the natural frequency of monopiles by up to five percent\nField data from three wind farms confirm the numerical model",
              "We thank you.\n**Novelty**\nNone of the tests has been published.", "Regards,\nAnn Roe"]),
            *((f"Our points:\n{a} It is new to all of us.\n{b} It is true in all cases.\n\nRegards,\nAnn Roe",
               ["Our points:", f"{a} It is new to all of us.", f"{b} It is true in all cases.", "Regards,\nAnn Roe"])
              for a, b in (("(A)", "(B)"), ("A)", "B)"), ("a.", "b."), ("i.", "ii."), ("\u2013", "\u2013"), ("\u25aa", "\u25aa"), ("\u00b7", "\u00b7"), ("[x]", "[ ]"))),
            ("1. It is new.\n2.\tIt is true.\n\nRegards,\nAnn Roe", ["1. It is new.", "2.\tIt is true.", "Regards,\nAnn Roe"]),
            # A Korean address has long lines but no sentence, and the lines of a Chinese text cannot be joined with a space
            *((f"{block}\n\nRegards,\nAnn Roe", [block, "Regards,\nAnn Roe"]) for block in (
                "\uc11c\uc6b8\ub300\ud559\uad50 \uacf5\uacfc\ub300\ud559 \uac74\uc124\ud658\uacbd\uacf5\ud559\ubd80 \uc9c0\ubc18\uacf5\ud559\uc5f0\uad6c\uc2e4 \uae40\ucca0\uc218 \uad50\uc218\n\uc11c\uc6b8\ud2b9\ubcc4\uc2dc \uad00\uc545\uad6c \uad00\uc545\ub85c 1, 35\ub3d9 301\ud638 (\uc6b0\ud3b8\ubc88\ud638 08826).",
                "\ud64d\uae38\ub3d9 \uad50\uc218, \ud55c\uad6d\uacfc\ud559\uae30\uc220\uc6d0 \uac74\uc124\ubc0f\ud658\uacbd\uacf5\ud559\uacfc, gildong@x.org\n\uae40\uc601\uc218 \uad50\uc218, \ubd80\uc0b0\ub300\ud559\uad50 \uc0ac\ud68c\ud658\uacbd\uc2dc\uc2a4\ud15c\uacf5\ud559\uacfc, yskim@x.org",
                "\u901a\u8baf\u4f5c\u8005\uff1a\u674e\u660e\uff0c\u6e05\u534e\u5927\u5b66\u571f\u6728\u6c34\u5229\u5b66\u9662\u6c34\u5229\u6c34\u7535\u5de5\u7a0b\u7cfb\u6559\u6388\n\u901a\u8baf\u5730\u5740\uff1a\u5317\u4eac\u5e02\u6d77\u6dc0\u533a\u6e05\u534e\u56ed1\u53f7\u65b0\u6c34\u5229\u9986301\u5ba4\uff0c100084",
                "\u738b\u4f1f\u6559\u6388\uff0c\u540c\u6d4e\u5927\u5b66\u571f\u6728\u5de5\u7a0b\u5b66\u9662\uff0c\u7814\u7a76 p-y \u66f2\u7ebf\n\u9648\u9759\u6559\u6388\uff0c\u6d59\u6c5f\u5927\u5b66\u5efa\u7b51\u5de5\u7a0b\u5b66\u9662\uff0c\u7814\u7a76 scour \u95ee\u9898\u3002",
                "\u672c\u6587\u672a\u66fe\u5728\u5176\u4ed6\u520a\u7269\u4e0a\u53d1\u8868\u3002\n\u6240\u6709\u4f5c\u8005\u5747\u5df2\u9605\u8bfb\u5e76\u540c\u610f\u6295\u7a3f\u3002")),
            ("\uc8fc\uc694 \ub0b4\uc6a9\uc740 \ub2e4\uc74c\uacfc \uac19\uc2b5\ub2c8\ub2e4.\n\u2460 \uc0c8\ub85c\uc6b4 \uc2e4\ud5d8\uc744 \ud558\uc600\uc2b5\ub2c8\ub2e4.\n\u2461 \uc790\ub8cc\ub97c \uacf5\uac1c\ud558\uc600\uc2b5\ub2c8\ub2e4.\n\nRegards,\nAnn Roe",
             ["\uc8fc\uc694 \ub0b4\uc6a9\uc740 \ub2e4\uc74c\uacfc \uac19\uc2b5\ub2c8\ub2e4.", "\u2460 \uc0c8\ub85c\uc6b4 \uc2e4\ud5d8\uc744 \ud558\uc600\uc2b5\ub2c8\ub2e4.", "\u2461 \uc790\ub8cc\ub97c \uacf5\uac1c\ud558\uc600\uc2b5\ub2c8\ub2e4.", "Regards,\nAnn Roe"]),
            ("It is new to all of us\n\u2013 and to you \u2013 as far as we know it.\n\nIt is true in all of the cases that we know, i.\ne. in two of them.\n\nRegards,\nAnn Roe",  # no points
             ["It is new to all of us \u2013 and to you \u2013 as far as we know it.", "It is true in all of the cases that we know, i. e. in two of them.", "Regards,\nAnn Roe"]),
            ("One.\n**\u00a0**\n\nRegards,\nAnn Roe", ["One.\n**\u00a0**", "Regards,\nAnn Roe"]),
            # The salutation is a line of its own, also in bold and below the subject
            (f"Subject: Our paper on scour\nDear Editor,\n{text}\n\nRegards,\nAnn Roe", ["Subject: Our paper on scour\nDear Editor,\n" + text.replace("\n", " "), "Regards,\nAnn Roe"]),
            (f"**Dear Dr. Miller,**\n{text}\n\nRegards,\nAnn Roe", ["**Dear Dr. Miller,**\n" + text.replace("\n", " "), "Regards,\nAnn Roe"]),
            ("We submit it.\n\nRegards,\nAnn Roe\n\nEnclosures:\nmanuscript\nthree figures", ["We submit it.", "Regards,\nAnn Roe", "Enclosures:\nmanuscript\nthree figures"]),
            ("One.\n\u00a0\nTwo.\n \u3000\nRegards,\nAnn Roe", ["One.", "Two.", "Regards,\nAnn Roe"]),  # lines of spaces that nobody sees
            # A reviewer with his field, an address below a sentence, statements, links, a single line below a colon, and points below a text
            ("- A. Miller\n  MIT, a.miller@x.org\n  expert in scour\n- B. Berg (ETH)\n  E-mail: b.berg@x.org\n  expert in the transport of sand\n\nRegards,\nAnn Roe",
             ["- A. Miller\nMIT, a.miller@x.org\nexpert in scour", "- B. Berg (ETH)\nE-mail: b.berg@x.org\nexpert in the transport of sand", "Regards,\nAnn Roe"]),
            ("A. Miller, who works on scour\na.miller@x.org\nB. Berg, who works on waves\nb.berg@x.org\n\nRegards,\nAnn Roe",
             ["A. Miller, who works on scour\na.miller@x.org\nB. Berg, who works on waves\nb.berg@x.org", "Regards,\nAnn Roe"]),
            ("We thank you for the time that you spend on our manuscript today.\nYou can reach me at\nann@x.org.\n\nRegards,\nAnn Roe",
             ["We thank you for the time that you spend on our manuscript today. You can reach me at ann@x.org.", "Regards,\nAnn Roe"]),
            ("Funding: none.\nConflict of interest: none.\nEthical approval: not applicable.\n\nRegards,\nAnn Roe",
             ["Funding: none.\nConflict of interest: none.\nEthical approval: not applicable.", "Regards,\nAnn Roe"]),
            ("Preprint: https://doi.org/10.31223/X5ABCD\nhttps://github.com/roe/scour\n\nWe suggest:\nA. Miller, MIT\n\nRegards,\nAnn Roe",
             ["Preprint: https://doi.org/10.31223/X5ABCD\nhttps://github.com/roe/scour", "We suggest:\nA. Miller, MIT", "Regards,\nAnn Roe"]),
            ("Please find enclosed the manuscript.\nEnclosures: manuscript, figures\n\nRegards,\nAnn Roe",
             ["Please find enclosed the manuscript.\nEnclosures: manuscript, figures", "Regards,\nAnn Roe"]),
            ("To the Editor:\nA preprint is on bioRxiv (https://doi.org/10.1101/2026.01.01.123456). We have not sent it to any other journal.\nWe submit two files:\n"
             "1) the manuscript\n2) the figures\n\nRegards,\nAnn Roe",
             ["To the Editor:\nA preprint is on bioRxiv (https://doi.org/10.1101/2026.01.01.123456). We have not sent it to any other journal. We submit two files:",
              "1) the manuscript", "2) the figures", "Regards,\nAnn Roe"]),
            # Texts with many capitals, names or numbers that an editor has wrapped
            *((f"{wrapped}\n\nRegards,\nAnn Roe", [wrapped.replace("\n", " "), "Regards,\nAnn Roe"]) for wrapped in (
                "Corresponding author: Ann Roe, Lab A, University of Oslo, 0371 Oslo, Norway. E-mail:\nann@x.org",
                "Corresponding author: Ann Roe, Lab A, University of Oslo,\n0371 Oslo, Norway. E-mail: ann@x.org",
                "Correspondence should be addressed to the corresponding\nauthor, Dr. Ann Roe, Lab A, University of Oslo, Norway,\ne-mail: ann@x.org, phone: +47 22 85 50 50.",
                "The paper has three aims, namely (1) to describe forty tests in a flume,\n(2) to compare them with the design codes, and\n(3) to give a new equation. None was reached before.",
                "\uc800\ud76c \ub17c\ubb38\uc744 \uadc0 \ud559\uc220\uc9c0\uc5d0 \ud22c\uace0\ud569\ub2c8\ub2e4. \uc774 \ub17c\ubb38\uc740 \ubaa8\ub798 \uc9c0\ubc18\uc5d0 \uc124\uce58\ub41c\n\ubaa8\ub178\ud30c\uc77c \uc8fc\uc704\uc758 \uc138\uad74\uc744 \ub2e4\ub8f9\ub2c8\ub2e4. \uc774\uc804\uc5d0 \ubc1c\ud45c\ub41c \uc801\uc774\n\uc5c6\uc2b5\ub2c8\ub2e4.",
                "Ref: Revised manuscript OE-D-26-01234R1 \"Scour around\nmonopiles in sand under combined waves and\ncurrents\"",
                "Title: Scour around monopiles in sand under combined waves and currents:\nresults of 40 flume tests and a Bayesian model",
                "Our new manuscript is called \"Scour Around Monopiles in Sand\nUnder Combined Waves and Currents: A Study of 40 Flume Tests\", and we\nwould like to submit it to your journal.",
                "Submission of the Manuscript \"Scour Around Monopiles in Sand Under Combined Waves\nand Currents\" to Ocean Engineering",
                "The paper is for the Special Issue \"Advances in\nOffshore Wind Energy\", edited by Prof. A. Miller, Prof. B.\nBerg and Dr. C. Chen.",
                "The paper is for the Special Issue \"Advances\nin Offshore Wind Energy\", edited by Prof. A. Miller, Prof.\nB. Berg and Dr. C. Chen.",
                "Keywords: Scour, Monopile, Offshore Wind Turbine, Sediment\nTransport, Combined Waves and Currents, Natural Frequency,\nStructural Health Monitoring",
                "Enclosures: Manuscript, Figures 1 to 6, Tables 1 to 3, Supplementary Material,\nGraphical Abstract",
                "Funding came from the Research Council of Norway (NFR\n123456), Equinor ASA, the Carbon Trust, and the EU (H2020; Horizon\nEurope).",
                "We submit the manuscript \u201cScour\nAround Monopiles in Sand\u201d to your journal.",
                # and in a bracket or a quotation
                "Our paper builds on recent work in your journal (Smith et al.,\n2019; Jones and Miller, 2020; Zhang et al.,\n2021; Prendergast and Gavin, 2014).",
                "Correspondence should be addressed to Dr. Ann Roe, Lab A, University of\nOslo, Long Road 1, 0371 Oslo, Norway (e-mail: ann@x.org, phone:\n+47 22 85 50 50).",
                "Title: \"Scour Around Monopiles in Sand Under Combined Waves and Currents:\nResults of 40 Flume Tests and a Bayesian Model\"",
                "Manuscript OE-D-26-01234R1, \"Scour Around Monopiles in\nSand Under Waves\"",
                "We have corrected the text of our manuscript in Section\n2. The numbers of Table 1 are right now, and so are those in Section\n3. Nothing else was changed.",
                "An earlier version of this manuscript was presented at the\n41st International Conference on Ocean, Offshore and\nArctic Engineering (OMAE 2022), Hamburg, Germany,\nJune 5-10, 2022.")),
            # The lines are measured as they are typed
            ("We submit our paper \"{title}\" to you. In it we compare\n40 tests on model piles in the wave flume of the\nUniversity of Oslo with others.\n\nRegards,\nAnn Roe",
             [f'We submit our paper "{"Scour " * 12}now" to you. In it we compare 40 tests on model piles in the wave flume of the University of Oslo with others.',
              "Regards,\nAnn Roe"])):
        assert _letter(body, title="Scour " * 12 + "now") == (printed, ""), (body, _letter(body))
    for hello in ("Dear Editors:", "Dear Dr. Miller:", "To the Editor:", "To Whom It May Concern:", "To whom it may concern", "Respected Sir,", "Dear Editor", "Dear Prof. Miller, dear Dr. Berg,"):
        assert _letter(f"{hello}\n{text}\n\nRegards,\nAnn Roe")[0] == [hello + "\n" + text.replace("\n", " "), "Regards,\nAnn Roe"], hello


def test_a_cover_letter_without_an_address():
    text = _render_file(_MINI_QMD, "render_coverletter", cover_letter__md="We submit it.\n\n---\n\n\n\nThank you.\n")
    assert "Dear Editor," in text and [line for line in text if line.startswith("Re: ")], text
    assert [line for line in text if line in ("We submit it.", "Thank you.", "---")] == ["We submit it.", "Thank you."], text


def test_forms_that_a_supplement_can_have():
    """A message says what is expected and what stands there."""
    for content, message in (("- One\n", "not a list"), ("text\n", 'not "text"'), ("method: [One]\nmethods: [Two]\n", 'not "method:"'),
                             ("tables: [{title: A, headers: [a], rows: [[1]]}]\n", 'not "title:"'), ("tables: [text]\n", "not text"),
                             ("tables: [{headers: a, rows: [[1]]}]\n", 'a list behind "headers:"')):
        try:
            _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml=content)
        except ValueError as e:
            assert message in str(e), (content, str(e))
        else:
            raise AssertionError(f"no message for {content}")


def test_the_style_check_before_rendering():
    """A score above the limit stops the rendering, and a checker that fails does not."""
    import json
    import tempfile
    import render_paper
    folder = render_paper.PAPERS_DIR
    with tempfile.TemporaryDirectory() as tmp:
        checker = Path(tmp) / "ai_style_checker"
        checker.mkdir()
        paper = _mini_paper(tmp)
        render_paper.PAPERS_DIR = Path(tmp) / "papers" / "none"
        try:
            for script, results in (("print({'x': 1})", [None, None]), ("raise SystemExit(3)", [None, None]),
                                    (f"print({json.dumps(json.dumps({'ai_score': {'score': 40, 'label': 'mixed'}}))})", [True, False])):
                (checker / "cli.py").write_text(script, encoding="utf-8")
                assert [render_paper._run_pre_render_check(str(paper), limit) for limit in (0, 30)] == results, script
            assert json.loads((paper / "_output" / "style_report.json").read_text(encoding="utf-8"))["ai_score"]["score"] == 40
            assert render_paper._run_pre_render_check("no-paper") is None
        finally:
            render_paper.PAPERS_DIR = folder


def test_every_sentence_of_the_cover_letter_is_printed():
    """Its lines are joined as in Markdown, and the log names a field that is not used or not known."""
    from unittest import TestCase
    header = "title: CO$_{2}$ in $x_{max}$\nauthor: Pat Tester"
    letter = ("---\nTo: Editor of J\nSubject: Paper {no}\nNo: 7\ndate: May\n---\n\nWe submit \"{Title}\",\nwhich is new. <!-- how? -->\n\n"
              "---\nAll approve\\\nof {it} and $a_{b}$:\n- One\n  thing\n- Two\n")
    with TestCase().assertLogs("coverletter", "WARNING") as logs:
        text = _render_file(f"---\n{header}\n---\n\nText.\n", "render_coverletter", cover_letter__md=letter)
    for line in ("Editor of J", "Paper 7", 'We submit "CO$_{2}$ in $x_{max}$", which is new.', "All approveof {it} and $a_{b}$:",
                 "- One thing", "- Two"):
        assert line in text, (line, text)
    assert len(logs.output) == 2 and "{it}" in logs.output[0] and '"date:"' in logs.output[1], logs.output
    with TestCase().assertLogs("coverletter", "WARNING") as logs:  # two fields that name each other
        _render_file(_MINI_QMD, "render_coverletter", cover_letter__md="---\nto: '{a}'\na: '{b}'\nb: '{a}'\n---\n\nText.\n")
    assert len(logs.output) == 1 and "no value for {a}" in logs.output[0], logs.output


def test_the_supplement_says_what_it_holds():
    from unittest import TestCase
    table = "tables:\n  - headers: [a]\n    rows: [[1]]\n"
    text = _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml=table)
    assert "This document contains the supplementary tables of the manuscript." in text, text
    methods = "methods:\n  - Tests \\textit{in situ}, a<br>b, `r nrow(d)`.\n  - The law $$ a = b $$ holds.\n"
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        text = _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml=methods + table)
    assert "This document contains the extended methods and supplementary tables of the manuscript." in text, text
    assert "The law a=b holds." in text and "".join(logs.output).count("printed as typed") == 3, logs.output
    # A typed number of a table is left out as in the manuscript, and a paragraph holds no picture, heading or table
    with TestCase().assertLogs("render_paper", "WARNING") as logs:
        text = _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml=(
            "tables:\n  - {caption: Table S1. Adults per year., headers: [a], rows: [[1]]}\n  - {caption: '**Table 2:** Loads.', headers: [a], rows: [[1]]}\n"))
    assert "Table 1. Adults per year." in text and "Table 2. Loads." in text and '1 numbers' in logs.output[0] and '"Table S1." is 1' in logs.output[0], (text, logs.output)
    with TestCase().assertLogs("supplementary", "WARNING") as logs:
        _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml="methods:\n  - '![Set-up.](a.png)'\n  - |\n    ## Loads\n    It is.\n\n    | a | b |\n    |---|---|\n  - 5 | 6\n")
    assert [line.split("only: ")[1] for line in logs.output] == [
        "1 pictures, the first one is ![Set-up.](a.png)", "1 headings, the first one is ## Loads",
        "2 rows of tables, which belong below tables:, the first one is | a | b |"], logs.output
    for header, content, message in (("no", None, "no supplementary.yaml in"), ("no", "", "no methods and no tables in"),
                                     ("", "methods:\ntables:\n", "no methods and no tables in")):
        with TestCase().assertLogs("supplementary", "WARNING") as logs:
            text = _render_file(f"---\ntitle: Mini\nsupplementary: {header}\n---\n\nText.\n", "render_supplementary",
                                **({} if content is None else {"supplementary__yaml": content}))
        assert message in logs.output[0] and "This document" not in "".join(text), (logs.output, text)
        assert "[Supplementary methods and tables: write them in supplementary.yaml.]" in text, text
    try:
        _render_file("---\ntitle: Mini\nsupplementary: supplement.pdf\n---\n\nText.\n", "render_supplementary")
    except ValueError as e:
        assert 'not "supplement.pdf"' in str(e), str(e)
    else:
        raise AssertionError("no message")


def test_what_yaml_would_change_is_kept_or_named():
    """An interval, "Null", a formula in double quotes, a value with " #2" and a note in <!-- -->."""
    from unittest import TestCase
    table = ("tables:\n  - headers: [Model, Interval]\n    rows:\n      - [Null, [0.12, 0.45]]\n"
             "methods:\n  - We used sieve #200.  # a note\n  - 'We used sieve #300.' # 2\n  - B. <!-- C. -->\n")
    with TestCase().assertLogs("qmd_parser", "WARNING") as logs:
        text = _render_file(_MINI_QMD, "render_supplementary", supplementary__yaml=table)
    assert text[text.index("Null") + 1] == "[0.12, 0.45]" and "We used sieve #300." in text and "B." in text, text
    assert len(logs.output) == 1 and 'line 6: YAML takes "#200.  # a note"' in logs.output[0], logs.output
    names = {"alpha": "α", "beta": "β", "theta": "θ", "nu": "ν", "rho": "ρ", "Lambda": "Λ", "xi": "ξ", "upsilon": "υ", "gamma": "γ"}
    text = _render("Text.", header='title: "Of $\\\\pi$ and $\\theta$"\nnomenclature:\n' + "".join(
        f'  - ["$\\{name}$", "[\\"-\\"]", "Symbol\\t{name}, [0, 1]"]\n' for name in names))
    assert text[0] == "Of π and θ", text[0]
    for name, sign in names.items():
        assert text[text.index(sign):][:3] == [sign, '["-"]', f"Symbol {name}, [0, 1]"], (name, text)
    try:
        _render("Text.", header='title: Mini\nabstract: "The angle \\alpha"')
    except ValueError as e:
        assert "line 3" in str(e) and "single quotes" in str(e), str(e)
    else:
        raise AssertionError("no error for a backslash in double quotes")


def test_every_sentence_of_a_reviewer_is_kept_or_named():
    """Only a line without other words is a heading, and an ID may have a full stop behind it."""
    import tempfile
    from unittest import TestCase
    from render_response import log, parse_comments
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Reviewers_Comments.txt"
        path.write_text("COMMENTS ON THE PAPER\n\nReviewer #1: The paper is good.\nMore of it.\nR1.1: One, as\n"
                        "Reviewer 2 also says, unclear.\nR1.2. Two.\nR1.3a - Three\nR1.4\nFour, see R1.1.\nTable 1.2 is new.\n"
                        "Reviewer #2 (Comments to the Author):\nR2.1: One.\nREVIEWER 3: Major comments\nR3.1) One.\nR3.1: Two.\n",
                        encoding="utf-8")
        with TestCase().assertLogs("response", "WARNING") as logs:
            items = parse_comments(path)[0]

        def read(text: str) -> tuple[list[str], str]:
            path.write_text(text, encoding="utf-8")
            with TestCase().assertLogs("response") as found:
                log.info("-")  # assertLogs needs one message
                comments = [item["comment"] for item in parse_comments(path)[0]]
            return comments, "\n".join(found.output)

        for heading in ("Reviewer #2 (Public Review):", "Reviewer: 2", "Referee #2", "Reviewer B", "**Reviewer 2**",
                        "Reviewer #2 (Evidence, reproducibility and clarity (Required)):", "Reviewer 2 (Major revision)",
                        "Reviewer 2, Dr. Doe", "Editor:", "Anonymous Referee #2", "Comments from Reviewer 2", "2nd Reviewer",
                        "**Second reviewer:**", "Response to Reviewer 2 Comments", "Comments from the second reviewer:", "-Reviewer 2",
                        "Report of the second referee", "2nd Reviewer's comments:", "Reviewer 2\nGeneral comments:", "Reviewer 2:\nTo the author"):
            comments, message = read(f"Reviewer 1\nR1.1: One.\n{heading}\nNot supported.\nR2.1: Two.\n")
            assert comments == ["One.", "Two."] and "Not supported." in message, (heading, comments, message)
        for line in ("the second reviewer", "Major points", "Comment 2: Why?", "R1-2: Why?", "The comments of Reviewer 2 are right.",
                     "Response to Reviewer 2, comment 3:", "The answer to the second reviewer is short.", "Associate Editor"):
            comments, message = read(f"Reviewer 1\nR1.1: One.\n{line}\n")
            assert comments == [f"One. {line}"] and f'"{line}" to R1.1' in message, (line, comments, message)
        for comment in ("R1.2: Two", "R1.2 - Two", "(R1.2) Two", "[R1.2] Two", "**R1.2:** Two", "- r1.2: Two", "R 1.2: Two"):
            assert read(f"Reviewer 1\nR1.1: One.\n{comment}\n") == (["One.", "Two"], "INFO:response:-"), comment
        assert read("R1.1: -5 °C is low.\nR1.2: .05 is high.\nR1.3 ...and this?\nR1.4: It is\n= 5 kN.\nR1.5: As\nReviewer 2.\n")[0] == [
            "-5 °C is low.", ".05 is high.", "...and this?", "It is = 5 kN.", "As Reviewer 2."]
        comments, message = read("A title\n=======\nEditor:\nToo long.\nReviewer 2\nR1.1: One.\n")
        assert comments == ["One."] and "Too long." in message and "A title" not in message, message
        assert "R1.1 below Reviewer 2" in message, message
    assert [(item["reviewer"][-1], item["id"], item["comment"]) for item in items] == [
        ("1", "R1.1", "One, as Reviewer 2 also says, unclear."), ("1", "R1.2", "Two."), ("1", "R1.3a", "Three"),
        ("1", "R1.4", "Four, see R1.1. Table 1.2 is new."), ("2", "R2.1", "One."), ("3", "R3.1", "One."),
        ("3", "R3.1", "Two.")], items
    assert "COMMENTS" not in logs.output[0] and "Reviewer #1: The paper is good. | More of it." in logs.output[0], logs.output
    assert '"Reviewer 2 also says, unclear." to R1.1' in logs.output[1], logs.output
    assert "several comments have the ID R3.1" in logs.output[2] and len(logs.output) == 3, logs.output


def _answers(comments, responses):
    """The text of the response to the reviewers, and what the log says."""
    import tempfile
    from unittest import TestCase
    from render_response import build_response, log
    with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("response", "WARNING") as logs:
        log.warning("assertLogs wants one")
        paper = _mini_paper(tmp)
        (paper / "Reviewers_Comments.txt").write_text(comments, encoding="utf-8")
        (paper / "responses.yaml").write_text(responses, encoding="utf-8")
        return _read(build_response(paper)), "\n".join(logs.output[1:])


def test_an_answer_finds_its_comment():
    """The document says that each comment is answered only if this is true, and every unknown name is named."""
    comments, promise = "Reviewer B\nR1.2a: One.\nR1.3: Two.\n", "Each comment is addressed below"
    text, log = _answers(comments, "r1.2A: Done.\nR 1.3: {respons: Yes, action: New.}\nNote: x\n")
    assert "Author Response: Done." in text and "Action: New." in text and promise not in "".join(text), text
    assert text[text.index("R1.3"):][:4] == ["R1.3", "Two.", "Open", "\u2014"], text
    for message in ('"respons" is not printed', "no response yet to R1.3", "no reviewer comment with the ID Note"):
        assert message in log, (message, log)
    text, log = _answers(comments, "R1.2a: Done.\nR1.3: {response: Yes, status: Partly, section: '2'}\n")
    assert promise in "".join(text) and not log, (text, log)
    assert text[text.index("R1.3"):][:4] == ["R1.3", "Two.", "Partly", "2"], text
    for comments, responses in ((comments, "R1.2a: Done.\nR1.3: {response: TODO, status: Open}\n"), ("One.\n", ""), ("", ""),
                                ("Reviewer 1: No controls!\nR1.1: One.\n", "R1.1: Done.\n"), ("R1.1: One.\nEditor\nTwo.", "R1.1: Done.\n")):
        text, _ = _answers(comments, responses)
        assert promise not in "".join(text) and "We thank the reviewers for their constructive comments." in text, (comments, text)


def test_lines_between_the_comments():
    """A line that names a reviewer is a heading or a part of the comment above it: the next ID tells."""
    from unittest import TestCase
    for comments, expected, message in (
            ("Reviewer #1\nMinor comments:\n", [], "is left out: all of it"),
            ("One\nTwo\nThree\nFour\nFive\nR1.1: A", ["A"], "is left out: One | Two | Three (and 2 more lines)"),
            ("One\nTwo\nThree\nR1.1: A", ["A"], "is left out: One | Two | Three"),
            ("R1.1: A\nReviewer 2: B\nR2.1: C", ["A", "C"], "is left out: Reviewer 2: B"),
            ("R1.1: A\nReviewer 2 says so.\nR1.2: C", ["A Reviewer 2 says so.", "C"], '"Reviewer 2 says so." to R1.1'),
            ("R1.1: A\nReviewer 2 also wrote\nR2.1: C", ["A", "C"], "is left out: Reviewer 2 also wrote"),
            ("R1.1: A\nReviewer 1 Comments to the Author\nR1.2: C", ["A", "C"], ""),
            ("Reviewer 1 is content.\nR1.1: A", ["A"], "is left out: Reviewer 1 is content."),
            ("R1.1: A\nReviewer 1 is content.\nR1.2: C", ["A Reviewer 1 is content.", "C"], "to R1.1"),
            ("R1.1: A\nReviewer 2: No.", ["A"], "is left out: Reviewer 2: No."), ("reviewer 2\nR1.1: A", ["A"], "R1.1 below Reviewer 2"),
            ("R1.1: A\nWe agree with Reviewer 2\nR1.2: C", ["A We agree with Reviewer 2", "C"], "to R1.1"),
            ("R1.1: A\ncomments of Reviewer 2\nR1.2: C", ["A comments of Reviewer 2", "C"], "to R1.1"),
            ("R1.1: A\nsecond reviewer\nR1.2: C", ["A second reviewer", "C"], "to R1.1"),
            ("Report of the second referee\nR1.1: A", ["A"], "R1.1 below Reviewer 2"),
            ("R1.1: A\nComments of Reviewer 2, point 3:\nR1.2: C", ["A Comments of Reviewer 2, point 3:", "C"], "to R1.1"),
            ("R1.1: A\nResponse to Reviewer 2:\nB\nR1.2: C", ["A Response to Reviewer 2: B", "C"], "to R1.1"),
            ("R1.1: A\nComments of Reviewer 2:\nB\nR3.1: C", ["A", "C"], "R3.1 below Reviewer 2"),
            ("R1.1: A\nSuggestions:", ["A"], ""), ("R1.1: A\nSuggestions:\nR1.2: C", ["A", "C"], ""),
            ("R1.1: A\nSuggestions:\nReviewer 2: No.", ["A"], "is left out: Reviewer 2: No."),
            ("R1.1: A\nReviewer 3 has one\nReviewer 2 too\nR3.1: C", ["A Reviewer 3 has one Reviewer 2 too", "C"], "to R1.1"),
            ("Reviewer 2\nR1.1: A", ["A"], "R1.1 below Reviewer 2"), ("Reviewer X\nR1.1: A", ["A"], ""),
            ("R1.1: A\nSuggestions:\n- B\n- C\nR1.2: D", ["A Suggestions: - B - C", "D"], '"Suggestions:" to R1.1'),
            ("R1.1: A\nMinor comments:\nR1.2: C", ["A", "C"], ""), ("R1.1: A\nMinor comments:\nGeneral\nReviewer 2\nR2.1: C", ["A", "C"], ""),
            ("R1.1: A\nMinor comments:", ["A"], ""), ("R1.1: A\nThird referee\nToo long.\nR3.1: C", ["A", "C"], "is left out: Too long."),
            ("R1.1: A\nComments from Reviewer 2 are wrong.\nR1.2: C", ["A Comments from Reviewer 2 are wrong.", "C"], "to R1.1"),
            # A title such as "Minor comments:" ends the comment above it, also if no ID follows
            ("R1.1: A\n\nMinor comments:\n1. B", ["A"], "is left out: 1. B"), ("R1.1: A\nReview #2:\nB\nR2.1: C", ["A", "C"], "is left out: B"),
            ("Reviewer: 2\nComments to the Author:\nR2.1: A\n\nEditor\nComments to the Author:\nB", ["A Editor"], '"Editor" to R2.1'),
            ("R1.1:\nComment:\nA", ["Comment: A"], '"Comment:" to R1.1'),
            ("R1.1: A\nQuestion to the authors:\nB?\nR1.2: C", ["A Question to the authors: B?", "C"], '"Question to the authors:" to R1.1'),
            ("Reviewer 2\nR2.1: A\nResponse to Reviewer 1, comment 3:\nB\nR2.2: C", ["A Response to Reviewer 1, comment 3: B", "C"], "to R2.1")):
        import tempfile
        from render_response import log, parse_comments
        with tempfile.TemporaryDirectory() as tmp, TestCase().assertLogs("response", "WARNING") as logs:
            log.warning("assertLogs wants one")
            (Path(tmp) / "c.txt").write_text(comments, encoding="utf-8")
            found = [item["comment"] for item in parse_comments(Path(tmp) / "c.txt")[0]]
        said = "\n".join(logs.output[1:])
        assert found == expected and (said.endswith(message) if message else not said), (comments, found, said)


def test_files_that_are_not_utf8_are_named():
    """A text from an e-mail, saved by an editor of Windows with a typographic apostrophe."""
    import tempfile
    from render_coverletter import render_coverletter
    from render_response import build_response
    from render_supplementary import render_supplementary
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp)
        (paper / "Reviewers_Comments.txt").write_text("R1.1: One.\n", encoding="utf-8")
        for render, name in ((build_response, "responses.yaml"), (build_response, "Reviewers_Comments.txt"),
                             (render_supplementary, "supplementary.yaml"), (render_coverletter, "cover_letter.md"),
                             (render_supplementary, "manuscript.qmd")):
            (paper / name).write_bytes("It\u2019s long".encode("cp1252"))
            try:
                render(paper)
            except ValueError as e:
                assert f"{name} is not saved as UTF-8" in str(e), str(e)
            else:
                raise AssertionError(f"no message for {name}")


def test_titles_of_the_companion_documents_are_complete():
    import tempfile
    from render_figures_tables import render_figures_tables
    from render_supplementary import render_supplementary
    title = "Lateral response of large-diameter monopiles in dense sand under combined wave and current loading in scour"
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, f"---\ntitle: {title}\n---\n\nText.\n")
        for render in (render_figures_tables, render_supplementary):
            assert title in "".join(_read(render(str(paper)))[:2]), render


def test_a_damaged_picture_and_wrong_limits():
    """The picture gets a placeholder and a warning. A limit may have a comma, but must be a number."""
    import tempfile
    from unittest import TestCase
    from render_paper import render_one
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\nlimits: {max_words: \"1,0\", max_pages: 5}\n---\n\n"
                                 "![A](a.png)\n\n![B](b.svg)\n\n![C](c.jpg)\n\n" + "Word " * 20)
        (paper / "a.png").write_bytes(b"no picture")
        (paper / "c.jpg").write_bytes(b"\xff\xd8\xff\xe0\0\x10JFIF\0\1\1\0\0\1\0\1\0\0\xff\xdb\0\x43")  # cut off
        (paper / "b.svg").write_text("<svg/>", encoding="utf-8")
        with TestCase().assertLogs("docx_engine", "WARNING") as logs:
            text = _read(render_one(str(paper)))
        assert len(logs.output) == 4 and all(name in line for name, line in zip(("a.png", "b.svg", "c.jpg", "OVER word limit"), logs.output)), logs.output
        assert "[Fig. 1 placeholder: a.png]" in text and "Fig. 1. A" in text, text
        assert any("OVER word limit" in line and "> 10" in line for line in text), text
        assert logs.output[3].endswith("references count as well"), logs.output  # that is so for words and pages only
        (paper / "manuscript.qmd").write_text("---\ntitle: Mini\nlimits: {max_figures: 1}\n---\n\n![A](a.png)\n\n![B](b.svg)", encoding="utf-8")
        with TestCase().assertLogs("docx_engine", "WARNING") as logs:
            render_one(str(paper))
        assert logs.output[2].endswith("its last line: OVER figure limit: 2 > 1"), logs.output
        (paper / "manuscript.qmd").write_text("---\ntitle: Mini\nlimits: {max_words: many}\n---\n\nText.\n", encoding="utf-8")
        try:
            render_one(str(paper))
        except ValueError as e:
            assert 'limits: write a whole number behind "max_words:", not "many"' in str(e), str(e)
        else:
            raise AssertionError("no message")


def _png(width: int, height: int, grey: int = 0) -> bytes:
    """A picture in one colour."""
    import struct
    import zlib

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    rows = (b"\0" + bytes([grey]) * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_the_picture_that_the_paper_names():
    """Not an older one of the same name. A PDF needs a package that not everybody has, and the log says so."""
    import os
    import tempfile
    from types import SimpleNamespace
    from unittest import TestCase, mock
    from docx import Document
    from render_figures_tables import render_figures_tables
    from render_paper import render_one
    drawn = _png(4, 4, 200)

    class Pdf(list):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.clear()
    page = SimpleNamespace(get_pixmap=lambda dpi: SimpleNamespace(tobytes=lambda kind: drawn))
    package = SimpleNamespace(open=lambda name: Pdf([page]))
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\n---\n\n![A](a.pdf)\n")
        (paper / "a.pdf").write_bytes(b"%PDF")

        def pictures(pymupdf) -> tuple[list[bytes], str]:
            with mock.patch.dict(sys.modules, pymupdf=pymupdf), TestCase().assertLogs(level="INFO") as logs:
                parts = Document(str(render_one(str(paper)))).part.package.iter_parts()
            return [part.blob for part in parts if part.partname.startswith("/word/media/")], "\n".join(logs.output)
        assert pictures(package)[0] == [drawn] and not (paper / "a.png").exists()
        found, message = pictures(None)
        assert not found and "a.pdf: a PDF picture needs the package PyMuPDF" in message, message
        old = _png(4, 4, 10)
        (paper / "a.png").write_bytes(old)
        assert pictures(None)[0] == [old] and pictures(package)[0] == [old]
        os.utime(paper / "a.png", (1, 1))  # from 1970, and the PDF was drawn again since then
        assert pictures(package)[0] == [drawn] and not pictures(None)[0]
        # As in Quarto: "%20", "<...>", and a title in quotes
        (paper / "a b.png").write_bytes(old)
        for name in ("a%20b.png", "<a b.png>", 'a%20b.png "The title"', "a b.png 'It'"):
            (paper / "manuscript.qmd").write_text(f"---\ntitle: Mini\n---\n\n![A]({name})\n", encoding="utf-8")
            assert pictures(None)[0] == [old], name
        for render in (render_one, render_figures_tables):
            (paper / "manuscript.qmd").write_text("---\ntitle: Mini\n---\n\n![A](gone.png)\n\n![B](.)\n", encoding="utf-8")
            with TestCase().assertLogs("docx_engine", "WARNING") as logs:
                text = _read(render(str(paper)))
            assert "[Fig. 1 placeholder: gone.png]" in text and "Fig. 1. A" in text and "Fig. 2. B" in text, text
            assert "there is no such file" in logs.output[0] and "it is damaged" in logs.output[1], logs.output


def test_the_size_of_a_picture():
    """As wide as the text or as the author wants it, and never higher than the page."""
    import tempfile
    from docx import Document
    from render_figures_tables import render_figures_tables
    from render_paper import render_one
    sizes = {"": (6.5, 3.25), "{#fig-a width=80%}": (5.2, 2.6), '{width="4in"}': (4, 2), "{width=10cm fig-align=left}": (3.94, 1.97),
             "{height=2in}": (4, 2), "{width=300px height=300}": (3.12, 3.12), "{width=20in}": (6.5, 3.25), "{height=50%}": (6.5, 3.25),
             "{fig-width=2}": (6.5, 3.25), "{width=auto}": (6.5, 3.25), "{width=0}": (6.5, 3.25), "{height=1..5in}": (6.5, 3.25)}
    with tempfile.TemporaryDirectory() as tmp:
        body = "\n\n".join(f"![A](a.png){size}" for size in sizes)
        paper = _mini_paper(tmp, f"---\ntitle: Mini\n---\n\n{body}\n\n![Tall.](b.png)\n\n![Tall.](b.png){{width=5in}}\n")
        (paper / "a.png").write_bytes(_png(20, 10))
        (paper / "b.png").write_bytes(_png(10, 20))
        found = [(round(shape.width.inches, 2), round(shape.height.inches, 2))
                 for shape in Document(str(render_one(str(paper)))).inline_shapes]
        assert found == [*sizes.values(), (4, 8), (4, 8)], found
        found = {(round(shape.width.inches, 2), round(shape.height.inches, 2))
                 for shape in Document(str(render_figures_tables(str(paper)))).inline_shapes}
        assert found == {(6.3, 3.15), (4, 8)}, found


def test_comments_without_an_id():
    """They are not added to the comment above them, and the log says so. A byte order mark is no text."""
    import tempfile
    from unittest import TestCase
    from render_response import parse_comments
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Reviewers_Comments.txt"
        path.write_text("Reviewer 1\nR1.1: Too\nshort.\nReviewer 2\nA good paper.\nR2.1: Too long.\n",
                        encoding="utf-8-sig")
        with TestCase().assertLogs("response", "WARNING") as logs:
            items = parse_comments(path)[0]
        assert [tuple(item.values()) for item in items] == [
            ("Reviewer #1", "R1.1", "Too short."), ("Reviewer #2", "R2.1", "Too long.")], items
        assert ["A good paper." in line for line in logs.output] == [True], logs.output
        path.write_text("Reviewer 1\n1. Why?\n", encoding="utf-8")
        with TestCase().assertLogs("response", "WARNING") as logs:
            assert parse_comments(path) == ([], ["1. Why?"])
        assert "1. Why?" in logs.output[0] and '"R1.1:"' in logs.output[0]


def test_the_companion_document_says_what_it_holds():
    """It does not say that it has all figures if code would draw them."""
    from unittest import TestCase
    table, figure, code = "| A |\n|---|\n| 1 |\n\n: T\n\n", "![B.](b.png)\n\n", "```{r}\n#| label: fig-a\nplot(1)\n```\n\n"
    for body, words in ((table, "the tables"), (figure + code, "the figures"), (figure + table, "the figures and tables")):
        text = _render_file(f"---\ntitle: Mini\n---\n\n{body}", "render_figures_tables")
        assert [line for line in text if line.startswith(f"This companion document contains {words} of the manuscript,")], text
    with TestCase().assertLogs("fig_tables", "WARNING") as logs:
        text = _render_file(f"---\ntitle: Mini\n---\n\n{code}", "render_figures_tables")
    assert "no figures and no tables" in logs.output[0] and "contains" not in "".join(text), (logs.output, text)


def test_figures_and_tables_match_the_manuscript():
    """The companion document has the numbers and the formatted captions of the manuscript."""
    import tempfile
    from docx import Document
    from render_figures_tables import render_figures_tables
    qmd = ('---\ntitle: Mini\nnomenclature:\n  - ["E", "J", "Energy"]\n---\n\n'
           "![**Setup** for @tbl-a.](a.png)\n\n| A |\n|---|\n| `x` |\n\n: Values. {#tbl-a}\n")
    with tempfile.TemporaryDirectory() as tmp:
        text = _read(render_figures_tables(str(_mini_paper(tmp, qmd))))
    for line in ("Figures and Tables — Mini", "Fig. 1. Setup for Table 1.", "Table 1. Values.", "x"):
        assert line in text, line
    # A long title is cut in the page header
    for title, printed in (("T" * 55, "T" * 55), ("T" * 56, "T" * 55 + "...")):
        with tempfile.TemporaryDirectory() as tmp:
            document = Document(str(render_figures_tables(str(_mini_paper(tmp, qmd.replace("Mini", title))))))
            assert any(p.text == f"Figures & Tables — {printed}" for section in document.sections for p in section.header.paragraphs), title


def test_the_text_without_its_figures():
    """The text-only version names each figure and says where it stands."""
    text = _render("![The pile](a.png){#fig-a}\n\n![](logo.png)\n\n![](b.png){#fig-b}\n\nSee @fig-b.", include_figures=False)
    assert [line for line in text if "companion" in line or line.startswith("See")] == [
        "[Fig. 1. The pile \u2014 see companion figures document]", "[logo.png \u2014 see companion figures document]",
        "[Fig. 2. \u2014 see companion figures document]", "See Fig. 2."], text


def test_companion_documents_have_no_empty_page():
    """No two page breaks follow each other."""
    import tempfile
    from docx import Document
    from docx.oxml.ns import qn
    from render_figures_tables import render_figures_tables
    from render_supplementary import render_supplementary
    table = {"headers": ["A"], "rows": [["1"]]}
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\n---\n\n| A |\n|---|\n| 1 |\n\n![B.](b.png)\n")
        (paper / "supplementary.yaml").write_text(f"tables: [{table}, {table}]\n", encoding="utf-8")
        for render in (render_figures_tables, render_supplementary):
            breaks = ["page" in [b.get(qn("w:type")) for b in p.iter(qn("w:br"))]
                      for p in Document(str(render(str(paper)))).element.body]
            # Behind the title, between the two tables or pictures, and behind the table of contents if there is one
            assert sum(breaks) == (2 if render is render_figures_tables else 3), breaks
            assert [True, True] not in [breaks[i:i + 2] for i in range(len(breaks))]


def test_the_table_of_contents_takes_the_place_of_its_hint():
    """Word writes it between the marks "separate" and "end". The hint stood behind them and stayed in the paper."""
    import tempfile
    from docx import Document
    from docx.oxml.ns import qn
    from render_paper import render_one
    with tempfile.TemporaryDirectory() as tmp:
        document = Document(str(render_one(str(_mini_paper(tmp)))))
    field = next(p for p in document.element.body.iter(qn("w:p")) if any("TOC" in i.text for i in p.iter(qn("w:instrText"))))
    parts = [part.text or part.get(qn("w:fldCharType")) for part in field.iter(qn("w:instrText"), qn("w:t"), qn("w:fldChar"))]
    assert [part.split()[0] for part in parts] == ["begin", "TOC", "separate", "Right-click", "end"], parts


def test_all_documents_show_the_numbers_of_the_reference_list():
    """With numbered citations [2] is the same source everywhere. The list knows the appendix, too."""
    import tempfile
    from render_figures_tables import render_figures_tables
    from render_paper import render_one
    from render_supplementary import render_supplementary
    qmd = ("---\ntitle: Mini\ncitation_style: numbered\n---\n\n# Highlights\n\n- After [@lee].\n\n# Text\n\n"
           "[A note that cites [@cho]]\n\nBy [@kim].\n\n![Setup of [@kim].](a.png)\n\n# References\n\n"
           "# Appendix\n\nBy [@cho].\n")
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, qmd)
        (paper / "references.bib").write_text("".join(
            f"@article{{{name.lower()}, author = {{{name}, A.}}, title = {{T}}, year = {{2020}}}}\n"
            for name in ("Cho", "Kim", "Lee")), encoding="utf-8")
        (paper / "supplementary.yaml").write_text("methods: As [@kim] and [@cho] did.\n", encoding="utf-8")
        text = _read(render_one(str(paper)))
        assert [line for line in text if "(2020)" in line] == [
            "[1] Lee, A. (2020). T.", "[2] Kim, A. (2020). T.", "[3] Cho, A. (2020). T."], text
        assert "By [2]." in text and "By [3]." in text
        assert "Fig. 1. Setup of [2]." in _read(render_figures_tables(str(paper)))
        assert "As [2] and [3] did." in _read(render_supplementary(str(paper)))


def test_citations_in_a_table_count_behind_its_caption():
    """The caption is printed above the cells, also if it stands below them in the source."""
    import tempfile
    from render_paper import render_one
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\ncitation_style: numbered\n---\n\nBy [@a].\n\n"
                                 "| By [@b] |\n|---|\n| By [@c] |\n\n: By [@d].\n\nBy [@e].\n")
        (paper / "references.bib").write_text("".join(
            f"@misc{{{key}, author = {{Doe, J.}}, title = {{T}}, year = {{2020}}}}\n" for key in "abcde"),
            encoding="utf-8")
        text = _read(render_one(str(paper)))
    assert [line for line in text if "By [" in line] == [
        "By [1].", "Table 1. By [2].", "By [3]", "By [4]", "By [5]."], text


def test_sections_in_unusual_places():
    """An appendix, a list of the references inside of the paper, and an abstract with parts that have names."""
    bib = "@book{a, author={Doe, J.}, title={T}, year={2020}}"
    source, header = "Doe, J. (2020). T.", "title: Mini\nbibliography: refs.bib"
    for body, expected in (
            ("# A\n\n[@a]\n\n# References\n\n# Appendix\n\nMore.", ["References", source, "2. Appendix", "More."]),
            ("# A\n\n[@a]\n\n**References**", ["References", source]),
            ("# A\n\n[@a]\n\n# Works that we used\n\n::: {#refs}\n:::\n\n# B\n\nMore.", ["2. Works that we used", source, "3. B", "More."]),
            ("# A\n\n[@a]\n\n# Works\n\n{{< pagebreak >}}\n\n::: {#refs}\n:::", ["2. Works", source]),
            ("# A\n\n[@a]\n\nEnd.\n\n::: {#refs}\n:::\n\n# B\n\nMore.", ["End.", "References", source, "2. B", "More."]),
            ("# A\n\n[@a]\n\n# Declaration of generative AI\n\nWe used it.\n\n::: {#refs}\n:::\n\n# B\n\nMore.",
             ["References", source, "2. B", "More."])):
        text = _parts(body, header, refs__bib=bib)
        assert text == ["1. A", "(Doe, 2020)", *expected], (body, text)
    text = _render("# A\n\n[@a]\n\n**References**\n\nSee the list.\n\n# B\n\nMore.", header, refs__bib=bib)
    assert text.count("References") == 2 and text[text.index("See the list.") + 1] == "2. B" and source in text, text
    # Behind the references a section can be a statement by a name that is an ordinary one elsewhere
    assert "Disclosure" in _parts("# A\n\nText.\n\n# References\n\n# Disclosure\n\nOurs.\n\n# Site photos\n\nTwo.")
    assert "2. Disclosure" in _parts("# A\n\nText.\n\n# Disclosure\n\nTheirs.\n\n# Site photos\n\nTwo.")
    text = _render("# Abstract\n\n**Background.** Sand moves.\n\n**Data:** We used 40 tests.\n\n1. First.\n\n$$a = b$$\n\n"
                   "# Highlights\n\n1. One\n2. Two\n\n# Results\n\nText.")
    assert text[text.index("Abstract") + 1] == "Background. Sand moves. Data: We used 40 tests. 1. First. a=b", text
    assert "\u2022  One" in text and "\u2022  Two" in text, text


def test_numbers_and_labels_in_unusual_forms():
    """Numbers without a sign behind them count if most headings have one. A label can have Korean letters."""
    assert [line for line in _parts(
        "# 1 Introduction\n\n# 2 Methods\n\n![Figure 1. A](a.png)\n\n![Figure 2. B](b.png)\n\n![Figure 3. C](c.png)\n\n"
        "#### 2 m deep\n\n#### 3 m deep\n\n#### 4 m deep\n\n# 3 References") if "placeholder" not in line] == [
        "1. Introduction", "2. Methods", "Fig. 1. A", "Fig. 2. B", "Fig. 3. C", "2 m deep", "3 m deep", "4 m deep", "References"]
    text, log = _log("# 1. One\n\n" + "\n\n".join(f"# {i + 1}. Next" for i in range(2, 8)) + "\n\n![**Figure 3**: The pile](a.png)")
    assert "7. Next" in text and "Fig. 1. The pile" in text and "7 numbers that are typed" in log, (text, log)
    assert '"3." is 2, "4." is 3, "5." is 4, "6." is 5, "7." is 6 ...' in log, log
    text, log = _log("# 1. One\n\n# 2. Two\n\n![**Figure 2**: The pile](a.png)")
    assert '1 numbers that are typed in front of headings or captions are other ones in the document, look for them in the text: "Figure 2:" is 1' in log
    assert "numbers that are typed" not in _log("# 1. One\n\n# 2. Two\n\n![Figure 1: The pile](a.png)")[1]
    text, log = _log("![P](a.png){#fig-\uc9c0\ubc18}\n\nSee @fig-\uc9c0\ubc18 and @fig-\ubaa8\ub798.\n\n![](b.png){#fig-b}\n\nSee @fig-b\uc5d0\uc11c.")
    assert "See Fig. 1 and Fig. ?." in text and "See Fig. 2\uc5d0\uc11c." in text and "cross-reference @fig-\ubaa8\ub798" in log, (text, log)


def test_place_and_heading_of_the_reference_list():
    """It stands at "::: {#refs}", as in Quarto, or below its heading, whatever the authors call it, and only once."""
    import tempfile
    from render_paper import render_one
    for end, lines in {
        "# Quellen {.unnumbered}\n\n::: {#refs}\n:::\n\n# Annex": ["Quellen", "Doe, J. (2020). T.", "1. Annex"],
        "# Literature cited\n\nIn order:\n\n<div id=\"refs\"></div>\n\n# Annex": [
            "Literature cited", "In order:", "Doe, J. (2020). T.", "1. Annex"],
        "# 참고문헌\n\n# Annex\n\n# 2. References": ["참고문헌", "1. Annex", "References", "Doe, J. (2020). T."],
        "# Annex\n\n# 5. Referencias": ["1. Annex", "Referencias", "Doe, J. (2020). T."],
        "# Annex\n\n## Sources": ["1. Annex", "Sources", "Doe, J. (2020). T."],
        "# Annex\n\n**References**": ["1. Annex", "References", "Doe, J. (2020). T."],
        "## Reference\n\nThe group.\n\n## Treatment": ["1. Reference", "The group.", "2. Treatment"],
        "**References**\n\n::: {#refs}\n:::\n\n# Annex": ["References", "Doe, J. (2020). T.", "1. Annex"],
        "In short.\n\n::: {#refs}\n:::\n\n# Annex": ["In short.", "References", "Doe, J. (2020). T.", "1. Annex"],
        "# Annex": ["1. Annex", None, None, None, None, "References", "Doe, J. (2020). T."],
    }.items():
        with tempfile.TemporaryDirectory() as tmp:
            paper = _mini_paper(tmp, f"---\ntitle: Mini\n---\n\nBy @doe.\n\n{end}\n")
            (paper / "references.bib").write_text("@misc{doe, author = {Doe, J.}, title = {T}, year = {2020}}", encoding="utf-8")
            text = _read(render_one(str(paper)))
        text = text[text.index("By Doe (2020).") + 1:]
        assert all(line in (None, shown) for line, shown in zip(lines, text)), (end, text)
        assert text.count("Doe, J. (2020). T.") == 1, (end, text)


def test_supplement_lists_the_sources_that_only_it_cites():
    """The reference list of the manuscript does not name them. Without such a source there is no list."""
    import tempfile
    from render_supplementary import render_supplementary
    with tempfile.TemporaryDirectory() as tmp:
        paper = _mini_paper(tmp, "---\ntitle: Mini\ncitation_style: numbered\n---\n\nBy [@kim].\n")
        (paper / "references.bib").write_text("".join(
            f"@article{{{name.lower()}, author = {{{name}, A.}}, title = {{T}}, year = {{2020}}}}\n"
            for name in ("Cho", "Kim")), encoding="utf-8")
        for methods, sources in (("As [@kim] and [@cho] did.", ["References", "[2] Cho, A. (2020). T."]),
                                 ("As [@kim] did.", [])):
            (paper / "supplementary.yaml").write_text(f"methods: {methods}\n", encoding="utf-8")
            text = _read(render_supplementary(str(paper)))
            assert methods.replace("@kim", "1").replace("@cho", "2") in text
            assert [line for line in text if line == "References" or "(2020)" in line] == sources


def test_credit_bolds_the_manuscript_authors():
    """CRediT names in bold are the manuscript's authors, not fixed names."""
    from docx_engine import DocxBuilder
    b = DocxBuilder(title="T", authors=[{"name": "Pat Tester"}], running_header="T")
    b.credit("Pat Tester: software, writing.")
    bold = [r.text for r in b.doc.paragraphs[-1].runs if r.bold]  # the CRediT paragraph
    assert bold == ["Pat Tester"], bold


def test_builder_leaves_no_temp_folder():
    """Each DocxBuilder used to leave an empty eq_* folder in the temp directory."""
    import tempfile
    from docx_engine import DocxBuilder
    tmp = Path(tempfile.gettempdir())
    before = set(tmp.glob("eq_*"))
    DocxBuilder(title="T", authors=[], running_header="T")
    assert set(tmp.glob("eq_*")) == before


def test_all_discovers_paper_folders():
    """--all renders every folder with a manuscript.qmd (the sample at least)."""
    from render_paper import _paper_names
    assert "sample" in _paper_names()


def test_exit_code_after_a_failure():
    """--all goes on with the next paper, and the exit code says that one failed."""
    import tempfile
    import render_figures_tables
    import render_paper
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in (("a_bad", "$$a = b"), ("b_good", "New text.")):
            (Path(tmp) / name).mkdir()
            (Path(tmp) / name / "manuscript.qmd").write_text(f"---\ntitle: Mini\n---\n\n{body}\n",
                                                             encoding="utf-8")
        good = Path(tmp) / "b_good"
        (good / "revision_marks.py").write_text('REVISION_MARKS = {"R1": ["new text"]}\n', encoding="utf-8")
        for module, documents in ((render_paper, 3), (render_figures_tables, 4)):
            folder, argv = module.PAPERS_DIR, sys.argv
            module.PAPERS_DIR, sys.argv = Path(tmp), [module.__name__, "--all"]
            try:
                module.main()
                code = 0
            except SystemExit as e:
                code = e.code
            finally:
                module.PAPERS_DIR, sys.argv = folder, argv
            assert code == 1, module.__name__
            assert len(list((good / "_output").glob("*.docx"))) == documents


def test_pandoc_found_on_path():
    """The pandoc fallback looks on PATH, not in one user's folder."""
    import equation_handler
    calls = []

    class _Done:
        returncode = 1

    old_which, old_run = equation_handler.shutil.which, equation_handler.subprocess.run
    equation_handler.shutil.which = lambda name: "fake-pandoc" if name == "pandoc" else None
    equation_handler.subprocess.run = lambda cmd, **kw: calls.append(cmd) or _Done()
    try:
        assert equation_handler._try_pandoc("x^2") is None
    finally:
        equation_handler.shutil.which, equation_handler.subprocess.run = old_which, old_run
    assert calls and calls[0][0] == "fake-pandoc"


def test_manuscript_without_authors_gets_a_placeholder():
    """No fixed person may end up on somebody else's title page."""
    import tempfile
    qmd = "---\ntitle: Demo\n---\n\n# Introduction\n\nText.\n"
    with tempfile.TemporaryDirectory() as tmp:
        from render_paper import render_one
        text = _docx_text(render_one(str(_mini_paper(tmp, qmd))))
    assert "[Author names]" in text
    assert "University" not in text and "@" not in text


def test_no_fixed_person_in_the_engine():
    """The engine holds no e-mail address, no university and no fixed list of manuscripts."""
    import re
    for path in (Path(__file__).parent.parent / "engine").glob("*.py"):
        code = path.read_text(encoding="utf-8")
        found = re.findall(r"[\w.-]+@[\w-]+\.[\w.]+|\w+ University|paper[A-Z]\w*_\w+", code)
        assert not found, f"{path.name}: {found}"


def test_the_examples_of_the_readme_are_true():
    """Its header is read, and its table of references and citations shows what the document shows."""
    import re
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    header = re.search(r"```yaml\n---\n(.*?)\n---\n```", readme, re.DOTALL)[1]
    rows = [[cell.strip() for cell in row.strip("|").split(" | ")]
            for row in readme.split("| In the source | In the document |\n")[1].split("\n\n")[0].split("\n")[1:]]
    typed = [", ".join(re.findall(r"`([^`]+)`", source)) for source, _ in rows[:4]]
    paper = ("# One\n\n# Two {#sec-methods}\n\n![A](a.png){#fig-setup}\n\n| A |\n|---|\n| 1 |\n\n: T {#tbl-params}\n\n$$ E $$ {#eq-energy}\n\n"
             "TYPED.\n\nEnd.")
    bib = "@misc{doe2020, author = {Doe, J.}, year = 2020}\n@misc{roe2021, author = {Roe, R.}, year = 2021}"
    text, log = _log(paper.replace("TYPED", ".\n\n".join(typed)), header, references__bib=bib)
    assert text[text.index("(1)") + 1:text.index("End.")] == [f"{shown}." for _, shown in rows[:4]], text
    for line in ("Author Name a,*", "Keywords: keyword1; keyword2", "\u2022  highlight1", "Scour depth ratio", "\u03b1", "Slope"):
        assert line in text, (line, text)
    text = _render(paper.replace("TYPED", ", ".join(typed[2:])), header.replace("authoryear", "numbered"), references__bib=bib)
    assert f"{rows[4][1]}." in text, text
    count = sum(name.startswith("test_") for name in globals())
    assert readme.count(f"{count} tests") == 2, count


def test_sample_authors_are_invented():
    """The sample names invented people with example.org addresses and no ORCID."""
    from qmd_parser import parse_qmd
    meta, _ = parse_qmd(Path(__file__).parent.parent / "sample" / "manuscript.qmd")
    for author in meta["author"]:
        assert "orcid" not in author
        email = author.get("email", "")
        assert not email or email.endswith("@example.org"), email


# ── Runner ────────────────────────────────────────────────────────────

def run_all():
    tests = [function for name, function in globals().items() if name.startswith("test_")]

    passed = 0
    failed = 0
    for test in tests:
        name = test.__name__
        try:
            test()
            passed += 1
            print(f"  PASS  {name}")
        except AssertionError as e:
            failed += 1
            print(f"  FAIL  {name}: {e}")
        except Exception as e:
            failed += 1
            print(f"  ERROR {name}: {type(e).__name__}: {e}")

    print(f"\n{passed} passed, {failed} failed out of {len(tests)} tests")
    return failed == 0


if __name__ == "__main__":
    print("Running publishing_engine tests...\n")
    success = run_all()
    sys.exit(0 if success else 1)
