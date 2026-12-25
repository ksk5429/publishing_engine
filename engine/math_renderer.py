# This file comes from markdocx 10.0.2 (https://pypi.org/project/markdocx/), markdocx/math_renderer.py.
# Changed here: _clean_latex with the shortcuts \R, \Z, \Q, \C, the signs inside \text{...} and commands and
# environments that latex2mathml does not know; _prepare, _put_in_brackets and _finish are new; display equations are
# converted as such; in the built-in converter, groups are no longer nested, letters are upright, bold or italic as in
# the source, and accents, lines, boxes, sums and texts above a sign have elements of their own.
#
# MIT License
#
# Copyright (c) 2026 shynneri
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""
Math formula renderer.
Chuyển đổi công thức LaTeX thành OMML (Office Math Markup Language)
để hiển thị native trong Word. Sử dụng latex2mathml + XSLT.
"""

import logging
import re
import unicodedata
from lxml import etree

import latex2mathml.converter

logger = logging.getLogger(__name__)

# ── XSLT stylesheet to convert MathML → OMML ───────────────────────
# Microsoft's MML2OMML transformation (minimal embedded version)
# We load it once at module level for performance.
_OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MATHML_NS = "http://www.w3.org/1998/Math/MathML"


# What stands in a pair of braces, with other pairs in it
_INSIDE = r"((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)"
_TEXT = re.compile(r"(\\(?:text(?!style|color)\w*|[hmf]box)\s*\{)" + _INSIDE + r"\}")
# Signs of a text that latex2mathml does not escape or takes for a comment, and what stands for them meanwhile
_SIGNS = {"<": "\ue000", "&": "\ue001", "%": "\ue002"}


def _clean_text(m):
    """\\text{...} with its signs as they are printed, and with the formulas in it outside of the text."""
    parts = []
    for i, part in enumerate(re.split(r"(?<!\\)\$([^$]+)(?<!\\)\$", m[2])):
        if i % 2:
            parts.append("{" + part + "}")
            continue
        # The braces, and the commands in front of them such as \clap or \textbf, are not printed
        part = re.sub(r"\\[A-Za-z]+\s*(?=\{)|(?<!\\)[{}]", "", re.sub(r"(\\[A-Za-z]+)\s*\}", r"\1 ", part))
        for n, piece in enumerate(re.split(r"(\\[A-Za-z]+)\s*", part)):  # a sign such as \mu
            if n % 2:
                parts.append("{" + piece + "}")
            elif piece:
                piece = re.sub(r"\\([&%_#${}])", r"\1", re.sub(r"\\[ ,;]|~", " ", piece))
                for typed, sign in (("---", "\u2014"), ("--", "\u2013"), ("``", "\u201c"), ("''", "\u201d")):
                    piece = piece.replace(typed, sign)
                parts.append(m[1] + piece.translate(str.maketrans(_SIGNS)) + "}")
    return parts[0] if len(parts) == 1 else "{" + "".join(parts) + "}" if parts else m[0]


_ROWS = r"(\\(?:begin|end)\s*)\{"
# What latex2mathml does not know or reads in another way, and what stands for it. The order counts
_CHANGES = [(re.compile(old), new) for old, new in (
    (r"(?<!\\)%", r"\\%"),  # not a comment: the parser has taken those out
    (r"(?<!\\)\\$", r"\\ "),  # a space at the end
    # A label is not printed, and a sign behind \big or \middle has its usual size
    (r"\\label\s*\{[^{}]*\}|\\(?:nonumber|notag)(?![A-Za-z])", ""),
    (r"\\[bB]igg?[lrm]?(?:(?=\s*\\)|\s*\{([^{}]+)\})|\\(?:middle|ensuremath)(?![A-Za-z])", r"\1"),
    (r"(\\(?:under|over)bracket)\s*(?:\[[^\[\]]*\])+", r"\1"),
    (r"\\AA(?![A-Za-z])", "\u00c5"),
    (r"\\arg(?![A-Za-z])", r"\\operatorname{arg}"),
    (r"\\operatorname\*", r"\\operatorname"),
    (r"(\\operatorname\s*\{[A-Za-z]+)(?:\\[,;: ]|~)(?=[A-Za-z]+\})", "\\1\u2006"),
    (r"\\genfrac\s*\{\}\s*\{\}\s*\{0pt\}\s*\{\d?\}\s*\{" + _INSIDE + r"\}\s*\{" + _INSIDE + r"\}",
     r"{{\1} \\atop {\2}}"),
    (r"\\genfrac\s*\{\(\}\s*\{\)\}\s*\{0pt\}\s*\{\d?\}", r"\\binom"),
    (r"\\sym(bf|rm|it|cal|bb|frak|sf|tt)(?![A-Za-z])", r"\\math\1"),
    (r"\\mathscr(?![A-Za-z])", r"\\mathcal"),
    (r"\\textbf(?=\s*\{[A-Za-z0-9]+\})", r"\\mathbf"),  # a matrix or a vector stays bold
    (r"\\([RZQC])(?![A-Za-z])", r"\\mathbb{\1}"),  # but not the first letter of a command such as \Rightarrow
    (r"\\(?:short)?intertext\s*\{" + _INSIDE + r"\}", r"\\text{\1} \\\\ "),
    # The number of an equation stands below it: the rows of "align" would have numbers of their own
    (_ROWS + r"(?:aligned|alignedat|split)\}(?:\s*\[[tcb]\]|\s*\{\d+\})?", r"\1{split}"),
    (_ROWS + r"(?:align|alignat|flalign)\*?\}(?:\s*\{\d+\})?", r"\1{align*}"),
    (_ROWS + r"(?:gather|multline)(?:e?d|\*)?\}(?:\s*\[[tcb]\])?", r"\1{matrix}"),
    (r"\\begin\s*\{eqnarray\*?\}", r"\\begin{array}{rcl}"),
    (r"\\end\s*\{eqnarray\*?\}", r"\\end{array}"),
    (r"\\begin\s*\{d?rcases\*?\}", r"\\left.\\begin{array}{ll}"),
    (r"\\end\s*\{d?rcases\*?\}", r"\\end{array}\\right\\}"),
    (_ROWS + r"d?cases\*?\}", r"\1{cases}"),
    (_ROWS + r"([pbvBV]?matrix)\*\}(?:\s*\[[lcr]\])?", r"\1{\2}"),
    # The distance behind the end of a row, an empty cell at the end of the last one, and a "[" at the beginning
    (r"\\\\\*?(?:\s*\[\s*-?[\d.]+\s*[a-z]+\s*\])?", r"\\\\ "),
    (r"&\s*(?=\\end\s*\{)", r"&{} "),
    (r"(\\begin\s*\{(?:align\*|split|cases|[pbvBV]?matrix)\})\s*(?=\[)", r"\1{}"),
)]
# The columns of a table, without what stands between them: {@{}l|r@{}}
_COLUMNS = re.compile(r"(\\begin\s*\{array\}\s*(?:\[[tcb]\]\s*)?\{)" + _INSIDE + r"(?=\})")
# An environment or a pair of braces without another one in it
_INNERMOST = re.compile(r"\\begin\s*\{[^{}]*\}(?:(?!\\begin|\\end).)*\\end\s*\{[^{}]*\}|\\[&{}]|(?<!\\begin)(?<!\\end)\{[^{}]*\}",
                        re.DOTALL)


def _clean_latex(latex_str, display=False):
    """
    Clean/normalize LaTeX string for latex2mathml compatibility.
    """
    s = latex_str.strip()
    for old, new in _CHANGES:
        s = old.sub(new, s)
    s = _COLUMNS.sub(lambda m: m[1] + re.sub(r"[@!<>]\s*\{[^{}]*\}", "", m[2]), s)
    s = _TEXT.sub(_clean_text, s)
    if display:  # rows without an environment stand below each other as well
        outside, before = s, ""
        while outside != before:
            outside, before = _INNERMOST.sub("", outside), outside
        if "&" in outside or re.search(r"\\\\\s*\S", outside):
            name = "split" if "&" in outside else "matrix"
            s = rf"\begin{{{name}}}{s}\end{{{name}}}"
    return s


_SPACES = {"0.167em": "\u2009", "0.222em": "\u2005", "0.278em": "\u2005", "0.333em": "\u2004", "0.5em": "\u2002",
           "1em": "\u2003", "2em": "\u2003\u2003"}
# Signs above a letter, and the signs that Word sets as an accent
_ACCENTS = {"^": "\u0302", "~": "\u0303", "\u02d9": "\u0307", "\u00a8": "\u0308", "\u2192": "\u20d7",
            "\u02c7": "\u030c", "\u02d8": "\u0306", "\u00b4": "\u0301", "`": "\u0300", "\u02da": "\u030a"}
_BRACKETS = {("(", ")"), ("[", "]"), ("{", "}"), ("|", "|"), ("\u2016", "\u2016")}
# Names with their limits below them in a display equation
_LIMITS = {"lim", "limsup", "liminf", "max", "min", "sup", "inf", "argmax", "argmin", "det", "gcd", "Pr"}


def _put_in_brackets(opening, closing):
    """Put what stands between two signs into brackets that grow with it. Without a closing sign, up to the end."""
    row = opening.getparent()
    first, last = row.index(opening), len(row) if closing is None else row.index(closing)
    fenced = etree.Element(f"{{{_MATHML_NS}}}mfenced", open=opening.text or "", separators="",
                           close="" if closing is None else closing.text or "")
    etree.SubElement(fenced, f"{{{_MATHML_NS}}}mrow").extend(row[first + 1:last])
    row.remove(opening)
    if closing is not None:
        row.remove(closing)
    row.insert(first, fenced)


def _is_name(el):
    """Whether it is a name such as log or max, and not a variable or a sign."""
    return el.tag == f"{{{_MATHML_NS}}}mi" and len(el.text or "") > 1 and el.text.replace("\u2006", "").isalpha()


def _set_names_apart(root):
    """A thin space between a name and the letter or number beside it, as LaTeX has it in "2 log x"."""
    for name in [el for el in root.iter() if _is_name(el)]:
        whole = name
        while whole.getparent() is not None and _local(whole.getparent().tag)[:4] in ("msub", "msup", "mund", "move") \
                and whole.getparent()[0] is whole:  # its limits belong to it
            whole = whole.getparent()
        for beside, at in ((whole.getnext(), -1), (whole.getprevious(), 0)):
            step = 0 if at else -1
            while beside is not None and len(beside) and _local(beside.tag) not in ("mtable", "mfenced"):
                beside = beside[step]
            if beside is not None and _local(beside.tag) in ("mi", "mn") and beside.text and (at or not _is_name(beside)):
                space = etree.Element(f"{{{_MATHML_NS}}}mtext")
                space.text = "\u2009"
                whole.addnext(space) if at else whole.addprevious(space)


def _prepare(mathml, display=False):
    """Write in another way what the step from MathML to OMML would lose or draw wrongly."""
    # latex2mathml writes the upright d of \\mathrm{d} as a number
    mathml = re.sub(r"<mi>(&#x000[4-7][0-9A-F];)</mi>", r'<mi mathvariant="normal">\1</mi>', mathml)
    root = etree.fromstring(mathml)
    for el in root.iter():
        el.text = (el.text or "").translate(str.maketrans({other: sign for sign, other in _SIGNS.items()}))
    for el in list(root.iter()):
        tag, text, before, after = _local(el.tag), el.text or "", el.getprevious(), el.getnext()
        if tag == "msub" and display and re.sub(r"\s", "", "".join(el[0].itertext())) in _LIMITS:
            el.tag = f"{{{_MATHML_NS}}}munder"
        if tag == "mpadded" and "".join(el.itertext()) == "\u29f8" and after is not None and after.text:  # \not
            after.text = unicodedata.normalize("NFC", after.text[0] + "\u0338" + after.text[1:])
            el.getparent().remove(el)
        elif tag == "mspace" and el.get("width") in _SPACES:
            el.text = _SPACES[el.attrib.pop("width")]
            el.tag = f"{{{_MATHML_NS}}}mtext"
        elif tag == "mtext":  # several spaces, or the end of a line, are one space as in LaTeX
            el.text = re.sub(r"\s+", "\u00a0", text)
        elif tag == "mi" and text == "~":  # \sim, a relation with spaces around it
            el.tag, el.text = f"{{{_MATHML_NS}}}mo", "\u223c"
        elif tag == "mi" and "\u0391" <= text <= "\u03a9" and not el.get("mathvariant"):  # as in LaTeX
            el.set("mathvariant", "normal")
        elif tag == "mo" and len(text) > 1 and text.replace("\u2006", "").isalpha():  # a name such as lim or max
            el.tag = f"{{{_MATHML_NS}}}mi"
            el.attrib.clear()
        elif tag == "mover" and _local(el[1].tag) == "mo" and el[1].text in _ACCENTS:
            el.set("accent", "true")
            el[1].text = _ACCENTS[el[1].text]
        elif tag == "mo" and text == "\u2015":  # the line of \overline and \underline
            el.text = "\u00af" if _local(el.getparent().tag) == "mover" else "\u0332"
        elif tag == "mo" and el.get("fence") == "true" and el.get("form") == "prefix":  # \left
            last = el.getparent()[-1]
            _put_in_brackets(el, last if last.get("form") == "postfix" else None)
        elif (tag == "mtable" or tag == "mfrac" and el.get("linethickness") == "0") \
                and before is not None and after is not None and (before.text, after.text) in _BRACKETS:
            _put_in_brackets(before, after)
    _set_names_apart(root)
    return etree.tostring(root, encoding="unicode")


def latex_to_mathml(latex_str, display=False):
    """
    Convert LaTeX math string to MathML XML string.

    Args:
        latex_str: LaTeX math expression (without $ delimiters)
        display: whether it is a display equation, with the limits of a sum above and below the sign

    Returns:
        MathML XML string, or None on failure
    """
    if not latex_str or not latex_str.strip():
        return None

    cleaned = _clean_latex(latex_str, display)

    try:
        return _prepare(latex2mathml.converter.convert(cleaned, display="block" if display else "inline"), display)
    except Exception as e:
        logger.warning(f"latex2mathml failed for: {latex_str!r} → {e}")
        return None


# ── Try to load Microsoft's MML2OMML.XSL for best-quality conversion ────
_MS_XSLT_TRANSFORM = None
_MS_XSLT_PATHS = [
    r"C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL",
    r"C:\Program Files (x86)\Common Files\microsoft shared\EQUATION\MML2OMML.XSL",
    r"C:\Program Files\Microsoft Office\Office16\MML2OMML.XSL",
    r"C:\Program Files\Common Files\microsoft shared\EQUATION\MML2OMML.XSL",
]

def _load_ms_xslt():
    """Try to load Microsoft's MML2OMML.XSL transform (once)."""
    global _MS_XSLT_TRANSFORM
    if _MS_XSLT_TRANSFORM is not None:
        return _MS_XSLT_TRANSFORM
    import os
    for path in _MS_XSLT_PATHS:
        if os.path.isfile(path):
            try:
                xslt_tree = etree.parse(path)
                _MS_XSLT_TRANSFORM = etree.XSLT(xslt_tree)
                logger.info(f"Loaded Microsoft MML2OMML.XSL from {path}")
                return _MS_XSLT_TRANSFORM
            except Exception as e:
                logger.debug(f"Failed to load XSLT from {path}: {e}")
    _MS_XSLT_TRANSFORM = False  # Mark as unavailable
    return False


def _mathml_to_omml_xslt(mathml_str):
    """Convert MathML to OMML using Microsoft's official XSLT (if available)."""
    transform = _load_ms_xslt()
    if not transform:
        return None
    try:
        if 'xmlns' not in mathml_str:
            mathml_str = mathml_str.replace('<math>', f'<math xmlns="{_MATHML_NS}">')
        mathml_tree = etree.fromstring(mathml_str.encode('utf-8'))
        result = transform(mathml_tree)
        return result.getroot()
    except Exception as e:
        logger.debug(f"MS XSLT conversion failed: {e}")
        return None


def _mathml_to_omml(mathml_str):
    """
    Convert MathML XML string to OMML (Office Math Markup Language) element.
    Uses Microsoft's MML2OMML.XSL if available on the system,
    otherwise falls back to our custom recursive converter.
    """
    # Try Microsoft's XSLT first (produces best results)
    result = _mathml_to_omml_xslt(mathml_str)
    if result is not None:
        return _finish(result, mathml_str)

    # Fallback: custom converter
    try:
        # Parse the MathML
        # latex2mathml output may have namespace declaration
        if 'xmlns' not in mathml_str:
            mathml_str = mathml_str.replace('<math>', f'<math xmlns="{_MATHML_NS}">')

        root = etree.fromstring(mathml_str.encode('utf-8'))
        # Build OMML
        omml = _convert_mathml_element(root)
        # Word does not open a file with a formula inside a formula: their content takes the place of the inner ones
        for inner in [group for group in omml.iter(f"{{{_OMML_NS}}}oMath") if group is not omml]:
            parent = inner.getparent()
            at = parent.index(inner)
            parent[at:at + 1] = list(inner)
        return _finish(omml, mathml_str)
    except Exception as e:
        logger.warning(f"MathML→OMML conversion failed: {e}")
        return None


def _finish(omml, mathml_str):
    """What neither of the two ways to OMML does: columns as in "align", and braces as wide as what they span."""
    tables = [table for table in etree.fromstring(mathml_str.encode("utf-8")).iter(f"{{{_MATHML_NS}}}mtable")
              if len(table[0]) > 1]
    matrices = [matrix for matrix in omml.iter(f"{{{_OMML_NS}}}m")
                if len(matrix.find(f"{{{_OMML_NS}}}mr")) > 1]
    for table, matrix in zip(tables, matrices) if len(tables) == len(matrices) else ():
        columns = matrix.find(f".//{{{_OMML_NS}}}mcs")
        columns[:] = [_make_omml("mc") for _ in table[0]]
        if [cell.get("columnalign") for cell in table[0]] == ["right", "left"]:  # as wide as in "a = b"
            for name, value in (("cGpRule", "3"), ("cGp", "60")):
                gap = _make_omml(name)
                gap.set(f"{{{_OMML_NS}}}val", value)
                columns.addprevious(gap)
        for column, cell in zip(columns, table[0]):
            properties = etree.SubElement(column, f"{{{_OMML_NS}}}mcPr")
            for name, value in (("count", "1"), ("mcJc", cell.get("columnalign", "center"))):
                etree.SubElement(properties, f"{{{_OMML_NS}}}{name}").set(f"{{{_OMML_NS}}}val", value)
    for name, sign, place, other in (("limLow", "\u23df", "bot", "top"), ("limUpp", "\u23de", "top", "bot")):
        for limit in list(omml.iter(f"{{{_OMML_NS}}}{name}")):
            base, around = limit.find(f"{{{_OMML_NS}}}e"), limit.find(f"{{{_OMML_NS}}}lim")
            if "".join(around.itertext()).strip() == sign:
                limit.tag = f"{{{_OMML_NS}}}groupChr"
                properties = _make_omml("groupChrPr")
                for part, value in (("chr", sign), ("pos", place), ("vertJc", other)):
                    etree.SubElement(properties, f"{{{_OMML_NS}}}{part}").set(f"{{{_OMML_NS}}}val", value)
                limit[:] = [properties, base]
    return omml


def _make_omml(tag, text=None):
    """Create an OMML element with optional text."""
    el = etree.SubElement(etree.Element("dummy"), f"{{{_OMML_NS}}}{tag}")
    el = etree.Element(f"{{{_OMML_NS}}}{tag}")
    if text is not None:
        el.text = text
    return el


def _omml_run(text):
    """Create an OMML run <m:r> containing <m:t>text</m:t>."""
    r = etree.Element(f"{{{_OMML_NS}}}r")
    t = etree.SubElement(r, f"{{{_OMML_NS}}}t")
    t.text = text
    return r


def _append_flattened(parent, child):
    """Append child to parent, flattening nested oMath groups.
    
    Word doesn't support nested m:oMath inside m:oMath.
    When a child is itself an oMath group (used as container for mrow etc.),
    we flatten it by appending its children directly to the parent.
    """
    if _local(child.tag) == "oMath" and _local(parent.tag) == "oMath":
        for sub in list(child):
            parent.append(sub)
    else:
        parent.append(child)


def _local(tag):
    """Strip namespace from tag."""
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag


def _convert_mathml_element(elem):
    """
    Recursively convert a MathML element tree to OMML element tree.
    Supports: mrow, mi, mn, mo, mfrac, msqrt, mroot, msup, msub,
    msubsup, mover, munder, munderover, mtable, mtr, mtd, mtext,
    mfenced (pmatrix, bmatrix, cases, vmatrix...), mspace.
    """
    tag = _local(elem.tag)

    if tag == "math":
        omath = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(omath, result)
        return omath

    elif tag == "mrow":
        # Detect matrix pattern: mo(delimiter) + mtable + mo(delimiter)
        # latex2mathml produces this for pmatrix, bmatrix, vmatrix, etc.
        children = list(elem)
        child_tags = [_local(c.tag) for c in children]

        # Pattern 1: mo + mtable + mo  (pmatrix, bmatrix, vmatrix, Bmatrix, Vmatrix)
        if child_tags == ["mo", "mtable", "mo"]:
            open_delim = _get_text(children[0]) or "("
            close_delim = _get_text(children[2]) or ")"
            d = etree.Element(f"{{{_OMML_NS}}}d")
            dPr = etree.SubElement(d, f"{{{_OMML_NS}}}dPr")
            begChr = etree.SubElement(dPr, f"{{{_OMML_NS}}}begChr")
            begChr.set(f"{{{_OMML_NS}}}val", open_delim)
            endChr = etree.SubElement(dPr, f"{{{_OMML_NS}}}endChr")
            endChr.set(f"{{{_OMML_NS}}}val", close_delim)
            e_elem = etree.SubElement(d, f"{{{_OMML_NS}}}e")
            mtable_omml = _convert_mathml_element(children[1])
            if mtable_omml is not None:
                e_elem.append(mtable_omml)
            return d

        # Pattern 2: mo + mtable  (cases — only opening delimiter)
        if child_tags == ["mo", "mtable"]:
            open_delim = _get_text(children[0]) or "{"
            d = etree.Element(f"{{{_OMML_NS}}}d")
            dPr = etree.SubElement(d, f"{{{_OMML_NS}}}dPr")
            begChr = etree.SubElement(dPr, f"{{{_OMML_NS}}}begChr")
            begChr.set(f"{{{_OMML_NS}}}val", open_delim)
            endChr = etree.SubElement(dPr, f"{{{_OMML_NS}}}endChr")
            endChr.set(f"{{{_OMML_NS}}}val", "")
            e_elem = etree.SubElement(d, f"{{{_OMML_NS}}}e")
            mtable_omml = _convert_mathml_element(children[1])
            if mtable_omml is not None:
                e_elem.append(mtable_omml)
            return d

        # Pattern 3: mixed content containing mo + mtable (e.g. I = (matrix))
        # Detect mtable surrounded by mo delimiters within a larger mrow
        mtable_idx = None
        for i, t in enumerate(child_tags):
            if t == "mtable":
                mtable_idx = i
                break

        if mtable_idx is not None:
            # Check for delimiter mo before and/or after the mtable
            has_open = (mtable_idx > 0 and child_tags[mtable_idx - 1] == "mo")
            has_close = (mtable_idx < len(child_tags) - 1 and child_tags[mtable_idx + 1] == "mo")

            if has_open or has_close:
                group = etree.Element(f"{{{_OMML_NS}}}oMath")
                # Convert children before the opening delimiter
                start = (mtable_idx - 1) if has_open else mtable_idx
                for child in children[:start]:
                    result = _convert_mathml_element(child)
                    if result is not None:
                        _append_flattened(group, result)

                # Build the delimiter-wrapped matrix
                open_delim = _get_text(children[mtable_idx - 1]) if has_open else ""
                close_delim = _get_text(children[mtable_idx + 1]) if has_close else ""

                d = etree.Element(f"{{{_OMML_NS}}}d")
                dPr = etree.SubElement(d, f"{{{_OMML_NS}}}dPr")
                begChr = etree.SubElement(dPr, f"{{{_OMML_NS}}}begChr")
                begChr.set(f"{{{_OMML_NS}}}val", open_delim or "")
                endChr_el = etree.SubElement(dPr, f"{{{_OMML_NS}}}endChr")
                endChr_el.set(f"{{{_OMML_NS}}}val", close_delim or "")
                e_elem = etree.SubElement(d, f"{{{_OMML_NS}}}e")
                mtable_omml = _convert_mathml_element(children[mtable_idx])
                if mtable_omml is not None:
                    e_elem.append(mtable_omml)
                group.append(d)

                # Convert children after the closing delimiter
                end = (mtable_idx + 2) if has_close else (mtable_idx + 1)
                for child in children[end:]:
                    result = _convert_mathml_element(child)
                    if result is not None:
                        _append_flattened(group, result)
                return group

        # Default: group — just convert children sequentially
        group = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in children:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(group, result)
        return group

    elif tag in ("mi", "mn", "mo", "mtext") and not len(elem):  # \mathrel{...} is an "mo" with other elements in it
        text = (elem.text or "").strip(" \t\r\n")  # other spaces belong to the formula
        if not text:
            return None
        r = etree.Element(f"{{{_OMML_NS}}}r")
        # Word shows letters without a mark in italic type
        variant = elem.get("mathvariant")
        rPr = etree.SubElement(r, f"{{{_OMML_NS}}}rPr")
        if tag == "mtext":
            etree.SubElement(rPr, f"{{{_OMML_NS}}}nor")
        else:
            sty = etree.SubElement(rPr, f"{{{_OMML_NS}}}sty")
            upright = tag != "mi" or len(text) > 1 or text.isdigit() or variant == "normal"
            sty.set(f"{{{_OMML_NS}}}val", {"bold": "b", "bold-italic": "bi"}.get(variant, "p" if upright else "i"))
        t = etree.SubElement(r, f"{{{_OMML_NS}}}t")
        t.text = text
        return r

    elif tag == "mfrac":
        children = list(elem)
        if len(children) < 2:
            return None
        f = etree.Element(f"{{{_OMML_NS}}}f")
        fPr = etree.SubElement(f, f"{{{_OMML_NS}}}fPr")
        # Check for line (displaystyle fraction vs inline)
        if elem.get("linethickness") == "0":
            type_el = etree.SubElement(fPr, f"{{{_OMML_NS}}}type")
            type_el.set(f"{{{_OMML_NS}}}val", "noBar")

        num = etree.SubElement(f, f"{{{_OMML_NS}}}num")
        num_content = _convert_mathml_element(children[0])
        if num_content is not None:
            num.append(num_content)

        den = etree.SubElement(f, f"{{{_OMML_NS}}}den")
        den_content = _convert_mathml_element(children[1])
        if den_content is not None:
            den.append(den_content)
        return f

    elif tag == "msqrt":
        rad = etree.Element(f"{{{_OMML_NS}}}rad")
        radPr = etree.SubElement(rad, f"{{{_OMML_NS}}}radPr")
        degHide = etree.SubElement(radPr, f"{{{_OMML_NS}}}degHide")
        degHide.set(f"{{{_OMML_NS}}}val", "1")
        deg = etree.SubElement(rad, f"{{{_OMML_NS}}}deg")
        e_elem = etree.SubElement(rad, f"{{{_OMML_NS}}}e")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                e_elem.append(result)
        return rad

    elif tag == "mroot":
        children = list(elem)
        rad = etree.Element(f"{{{_OMML_NS}}}rad")
        radPr = etree.SubElement(rad, f"{{{_OMML_NS}}}radPr")
        deg = etree.SubElement(rad, f"{{{_OMML_NS}}}deg")
        if len(children) > 1:
            deg_content = _convert_mathml_element(children[1])
            if deg_content is not None:
                deg.append(deg_content)
        e_elem = etree.SubElement(rad, f"{{{_OMML_NS}}}e")
        if children:
            base_content = _convert_mathml_element(children[0])
            if base_content is not None:
                e_elem.append(base_content)
        return rad

    elif tag in ("msub", "msup", "msubsup", "munder", "mover", "munderover") and _get_text(elem[0]) in _NARY:
        # A sum, a product or an integral: the limits stand beside the sign, or above and below it
        nary = etree.Element(f"{{{_OMML_NS}}}nary")
        naryPr = etree.SubElement(nary, f"{{{_OMML_NS}}}naryPr")
        parts = dict(zip(("sub", "sup") if tag in ("msubsup", "munderover") else
                         ("sub",) if tag in ("msub", "munder") else ("sup",), list(elem)[1:]))
        for name, value in (("chr", _get_text(elem[0])), ("limLoc", "undOvr" if tag[1] in "uo" else "subSup"), ("grow", "1"),
                            ("subHide", "0" if "sub" in parts else "1"), ("supHide", "0" if "sup" in parts else "1")):
            etree.SubElement(naryPr, f"{{{_OMML_NS}}}{name}").set(f"{{{_OMML_NS}}}val", value)
        for name in ("sub", "sup"):
            part = etree.SubElement(nary, f"{{{_OMML_NS}}}{name}")
            content = _convert_mathml_element(parts[name]) if name in parts else None
            if content is not None:
                part.append(content)
        etree.SubElement(nary, f"{{{_OMML_NS}}}e")
        return nary

    elif tag == "msup":
        children = list(elem)
        if len(children) < 2:
            return None
        sSup = etree.Element(f"{{{_OMML_NS}}}sSup")
        e_elem = etree.SubElement(sSup, f"{{{_OMML_NS}}}e")
        base = _convert_mathml_element(children[0])
        if base is not None:
            e_elem.append(base)
        sup = etree.SubElement(sSup, f"{{{_OMML_NS}}}sup")
        sup_content = _convert_mathml_element(children[1])
        if sup_content is not None:
            sup.append(sup_content)
        return sSup

    elif tag == "msub":
        children = list(elem)
        if len(children) < 2:
            return None
        sSub = etree.Element(f"{{{_OMML_NS}}}sSub")
        e_elem = etree.SubElement(sSub, f"{{{_OMML_NS}}}e")
        base = _convert_mathml_element(children[0])
        if base is not None:
            e_elem.append(base)
        sub = etree.SubElement(sSub, f"{{{_OMML_NS}}}sub")
        sub_content = _convert_mathml_element(children[1])
        if sub_content is not None:
            sub.append(sub_content)
        return sSub

    elif tag == "msubsup":
        children = list(elem)
        if len(children) < 3:
            return None
        sSubSup = etree.Element(f"{{{_OMML_NS}}}sSubSup")
        e_elem = etree.SubElement(sSubSup, f"{{{_OMML_NS}}}e")
        base = _convert_mathml_element(children[0])
        if base is not None:
            e_elem.append(base)
        sub = etree.SubElement(sSubSup, f"{{{_OMML_NS}}}sub")
        sub_c = _convert_mathml_element(children[1])
        if sub_c is not None:
            sub.append(sub_c)
        sup = etree.SubElement(sSubSup, f"{{{_OMML_NS}}}sup")
        sup_c = _convert_mathml_element(children[2])
        if sup_c is not None:
            sup.append(sup_c)
        return sSubSup

    elif tag == "mover":
        children = list(elem)
        if len(children) < 2:
            return None
        # An accent (hat, vec, etc.), a line over the whole base, or something else above it
        over_text = _get_text(children[1])
        if over_text in _ACCENTS.values():
            over = etree.Element(f"{{{_OMML_NS}}}acc")
            accPr = etree.SubElement(over, f"{{{_OMML_NS}}}accPr")
            etree.SubElement(accPr, f"{{{_OMML_NS}}}chr").set(f"{{{_OMML_NS}}}val", over_text)
        elif over_text == "\u00af":
            over = etree.Element(f"{{{_OMML_NS}}}bar")
            barPr = etree.SubElement(over, f"{{{_OMML_NS}}}barPr")
            etree.SubElement(barPr, f"{{{_OMML_NS}}}pos").set(f"{{{_OMML_NS}}}val", "top")
        else:
            over = etree.Element(f"{{{_OMML_NS}}}limUpp")
        e_elem = etree.SubElement(over, f"{{{_OMML_NS}}}e")
        base = _convert_mathml_element(children[0])
        if base is not None:
            e_elem.append(base)
        if _local(over.tag) == "limUpp":
            lim = etree.SubElement(over, f"{{{_OMML_NS}}}lim")
            above = _convert_mathml_element(children[1])
            if above is not None:
                lim.append(above)
        return over

    elif tag == "munder":
        children = list(elem)
        if len(children) < 2:
            return None
        if _get_text(children[1]) == "\u0332":  # \underline
            bar = etree.Element(f"{{{_OMML_NS}}}bar")
            barPr = etree.SubElement(bar, f"{{{_OMML_NS}}}barPr")
            etree.SubElement(barPr, f"{{{_OMML_NS}}}pos").set(f"{{{_OMML_NS}}}val", "bot")
            e_elem = etree.SubElement(bar, f"{{{_OMML_NS}}}e")
            base = _convert_mathml_element(children[0])
            if base is not None:
                e_elem.append(base)
            return bar
        # Use limLow for underscript
        limLow = etree.Element(f"{{{_OMML_NS}}}limLow")
        e_elem = etree.SubElement(limLow, f"{{{_OMML_NS}}}e")
        base = _convert_mathml_element(children[0])
        if base is not None:
            e_elem.append(base)
        lim = etree.SubElement(limLow, f"{{{_OMML_NS}}}lim")
        lim_c = _convert_mathml_element(children[1])
        if lim_c is not None:
            lim.append(lim_c)
        return limLow

    elif tag == "munderover":
        children = list(elem)
        if len(children) < 3:
            return None
        # Something below the base, and something above both
        limLow = etree.Element(f"{{{_OMML_NS}}}limLow")
        limUpp = etree.Element(f"{{{_OMML_NS}}}limUpp")
        for limit, child in ((limLow, children[1]), (limUpp, children[2])):
            e_elem = etree.SubElement(limit, f"{{{_OMML_NS}}}e")
            base = _convert_mathml_element(children[0]) if limit is limLow else limLow
            if base is not None:
                e_elem.append(base)
            lim = etree.SubElement(limit, f"{{{_OMML_NS}}}lim")
            content = _convert_mathml_element(child)
            if content is not None:
                lim.append(content)
        return limUpp

    elif tag == "mfenced":
        # Delimiters: parentheses, brackets, braces, cases, etc.
        open_delim = elem.get("open", "(")
        close_delim = elem.get("close", ")")
        separators = elem.get("separators", ",")

        d = etree.Element(f"{{{_OMML_NS}}}d")
        dPr = etree.SubElement(d, f"{{{_OMML_NS}}}dPr")
        # Without a sign Word draws a round bracket, so an empty one is written, too
        etree.SubElement(dPr, f"{{{_OMML_NS}}}begChr").set(f"{{{_OMML_NS}}}val", open_delim)
        if separators.strip():
            etree.SubElement(dPr, f"{{{_OMML_NS}}}sepChr").set(f"{{{_OMML_NS}}}val", separators.strip()[0])
        etree.SubElement(dPr, f"{{{_OMML_NS}}}endChr").set(f"{{{_OMML_NS}}}val", close_delim)

        for child in elem:
            e_elem = etree.SubElement(d, f"{{{_OMML_NS}}}e")
            result = _convert_mathml_element(child)
            if result is not None:
                e_elem.append(result)
        return d

    elif tag == "mtable":
        # Matrix/table
        m = etree.Element(f"{{{_OMML_NS}}}m")
        mPr = etree.SubElement(m, f"{{{_OMML_NS}}}mPr")
        # baseJc and plcHide are required for proper rendering
        baseJc = etree.SubElement(mPr, f"{{{_OMML_NS}}}baseJc")
        baseJc.set(f"{{{_OMML_NS}}}val", "center")
        plcHide = etree.SubElement(mPr, f"{{{_OMML_NS}}}plcHide")
        plcHide.set(f"{{{_OMML_NS}}}val", "on")
        # Count columns from first row
        first_row = elem.find(f"{{{_MATHML_NS}}}mtr")
        if first_row is None:
            first_row = elem.find("mtr")
        if first_row is not None:
            num_cols = len(list(first_row))
            mcs = etree.SubElement(mPr, f"{{{_OMML_NS}}}mcs")
            mc = etree.SubElement(mcs, f"{{{_OMML_NS}}}mc")
            mcPr = etree.SubElement(mc, f"{{{_OMML_NS}}}mcPr")
            count = etree.SubElement(mcPr, f"{{{_OMML_NS}}}count")
            count.set(f"{{{_OMML_NS}}}val", str(num_cols))
            mcJc = etree.SubElement(mcPr, f"{{{_OMML_NS}}}mcJc")
            mcJc.set(f"{{{_OMML_NS}}}val", "center")

        for row_elem in elem:
            if _local(row_elem.tag) == "mtr":
                mr = etree.SubElement(m, f"{{{_OMML_NS}}}mr")
                for cell_elem in row_elem:
                    if _local(cell_elem.tag) == "mtd":
                        e_elem = etree.SubElement(mr, f"{{{_OMML_NS}}}e")
                        for cell_child in cell_elem:
                            result = _convert_mathml_element(cell_child)
                            if result is not None:
                                _append_flattened(e_elem, result)
                        # If mtd has direct text
                        if cell_elem.text and cell_elem.text.strip():
                            e_elem.append(_omml_run(cell_elem.text.strip()))
        return m

    elif tag == "mspace":
        # Spaces of about this width, but no gap for a line break, a depth or a negative width
        width = re.match(r"([\d.]+)\s*([a-z]+)", elem.get("width", ""))
        ems = float(width[1]) * _EMS.get(width[2], 1) if width else 0
        spaces = "\u2003" * round(ems) or ("\u2002" if ems > 0.35 else "\u2009" if ems else "")
        return _omml_run(spaces) if spaces else None

    elif tag == "mpadded":
        # Just process children
        group = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(group, result)
        return group

    elif tag == "mstyle":
        # Just process children (ignore style attrs for now)
        group = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(group, result)
        return group

    elif tag == "menclose":
        # \boxed, or \cancel: a box without its sides and with a line through it
        box = etree.Element(f"{{{_OMML_NS}}}borderBox")
        boxPr = etree.SubElement(box, f"{{{_OMML_NS}}}borderBoxPr")
        notation = elem.get("notation", "")
        for name, there in (*((side, "box" not in notation) for side in ("hideTop", "hideBot", "hideLeft", "hideRight")),
                            ("strikeH", "horizontalstrike" in notation), ("strikeBLTR", "updiagonalstrike" in notation),
                            ("strikeTLBR", "downdiagonalstrike" in notation)):
            if there:
                etree.SubElement(boxPr, f"{{{_OMML_NS}}}{name}").set(f"{{{_OMML_NS}}}val", "1")
        e_elem = etree.SubElement(box, f"{{{_OMML_NS}}}e")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                e_elem.append(result)
        return box

    elif tag == "mphantom":
        # \phantom: the space that something takes, without a sign
        phantom = etree.Element(f"{{{_OMML_NS}}}phant")
        phantomPr = etree.SubElement(phantom, f"{{{_OMML_NS}}}phantPr")
        etree.SubElement(phantomPr, f"{{{_OMML_NS}}}show").set(f"{{{_OMML_NS}}}val", "0")
        e_elem = etree.SubElement(phantom, f"{{{_OMML_NS}}}e")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                e_elem.append(result)
        return phantom

    else:
        # Unknown tag — try to process children or text
        if elem.text and elem.text.strip():
            return _omml_run(elem.text.strip())
        group = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(group, result)
        if len(group):
            return group
        return None


_NARY = {"∑", "∏", "∐", "∫", "∬", "∭", "∮", "⋃", "⋂", "⋁", "⋀", "⨁", "⨂", "⨀"}
_EMS = {"em": 1, "ex": 0.43, "mu": 1 / 18, "pt": 0.1, "px": 0.075, "mm": 0.285, "cm": 2.85, "in": 7.2}


def _get_text(elem):
    """Get all text content from a MathML element recursively."""
    texts = []
    if elem.text:
        texts.append(elem.text)
    for child in elem:
        texts.append(_get_text(child))
        if child.tail:
            texts.append(child.tail)
    return "".join(texts).strip()


def latex_to_omml(latex_str, display=False):
    """
    Convert LaTeX math to an OMML element that can be inserted into a DOCX paragraph.

    Args:
        latex_str: LaTeX math expression (without $ delimiters)
        display: whether it is a display equation

    Returns:
        lxml Element (OMML oMath), or None on failure
    """
    mathml = latex_to_mathml(latex_str, display)
    if mathml is None:
        return None

    omml = _mathml_to_omml(mathml)
    return omml


def latex_to_omml_para(latex_str):
    """
    Convert LaTeX math to an OMML oMathPara element (for display/block math).

    Args:
        latex_str: LaTeX math expression

    Returns:
        lxml Element (OMML oMathPara), or None on failure
    """
    omath = latex_to_omml(latex_str, display=True)
    if omath is None:
        return None

    # Wrap in oMathPara for block display
    oMathPara = etree.Element(f"{{{_OMML_NS}}}oMathPara")
    oMathPara.append(omath)
    return oMathPara
