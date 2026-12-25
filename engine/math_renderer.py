# This file comes from markdocx 10.0.2 (https://pypi.org/project/markdocx/), markdocx/math_renderer.py.
# Changed here: _clean_latex with the shortcuts \R, \N, \Z, \Q, \C, the signs inside \text{...} and commands that
# latex2mathml does not know; _prepare and _put_in_brackets are new; in the built-in converter, groups are no longer
# nested, letters are upright, bold or italic as in the source, and accents, lines and texts above a sign have
# elements of their own.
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
from lxml import etree

import latex2mathml.converter

logger = logging.getLogger(__name__)

# ── XSLT stylesheet to convert MathML → OMML ───────────────────────
# Microsoft's MML2OMML transformation (minimal embedded version)
# We load it once at module level for performance.
_OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MATHML_NS = "http://www.w3.org/1998/Math/MathML"


_TEXT = re.compile(r"(\\(?:text(?!style)\w*|[hmf]box)\s*\{)([^{}]*)\}")
# Signs of a text that latex2mathml does not escape or takes for a comment, and what stands for them meanwhile
_SIGNS = {"<": "\ue000", "&": "\ue001", "%": "\ue002"}


def _clean_text(m):
    """\\text{...} with its signs as they are printed, and with a formula in $...$ outside of the text."""
    parts = []
    for i, part in enumerate(re.split(r"(?<!\\)\$([^$]+)(?<!\\)\$", m[2])):
        if i % 2:
            parts.append("{" + part + "}")
        elif part:
            part = re.sub(r"\\([&%_#$])", r"\1", re.sub(r"\\[ ,;]|~", " ", part))
            parts.append(m[1] + part.translate(str.maketrans(_SIGNS)) + "}")
    return parts[0] if len(parts) == 1 else "{" + "".join(parts) + "}" if parts else m[0]


def _clean_latex(latex_str):
    """
    Clean/normalize LaTeX string for latex2mathml compatibility.
    """
    s = latex_str.strip()

    # What latex2mathml does not know: a label is not printed, and a sign behind \\big or \\middle has its usual size
    s = re.sub(r"\\label\s*\{[^{}]*\}|\\(?:nonumber|notag)(?![A-Za-z])", "", s)
    s = re.sub(r"\\[bB]igg?[lrm]?(?=\s*\\)|\\middle(?![A-Za-z])", "", s)
    s = re.sub(r"\\AA(?![A-Za-z])", "\u00c5", s)
    s = re.sub(r"\\arg(?![A-Za-z])", r"\\operatorname{arg}", s)
    s = re.sub(r"\\sym(bf|rm|it|cal|bb|frak|sf|tt)(?![A-Za-z])", r"\\math\1", s)
    s = s.replace(r"\operatorname*", r"\operatorname")
    s = re.sub(r"\\textbf(?=\s*\{\s*[A-Za-z0-9]+\s*\})", r"\\mathbf", s)  # a matrix or a vector stays bold
    s = s.replace("{aligned}", "{split}")
    # The number of an equation stands below it. The rows of "align" would have numbers of their own
    s = re.sub(r"\{(?:align|flalign|eqnarray)\*?\}|\{alignat\*?\}(?:\s*\{\d+\})?", "{align*}", s)
    s = _TEXT.sub(_clean_text, s)

    # Normalize common shortcuts, but not the first letter of a command such as \Rightarrow
    return re.sub(r"\\([RNZQC])(?![A-Za-z])", r"\\mathbb{\1}", s)


_SPACES = {"0.167em": "\u2009", "0.222em": "\u2005", "0.278em": "\u2005", "0.333em": "\u2004", "0.5em": "\u2002",
           "1em": "\u2003", "2em": "\u2003\u2003"}
# Signs above a letter, and the signs that Word sets as an accent
_ACCENTS = {"^": "\u0302", "~": "\u0303", "\u02d9": "\u0307", "\u00a8": "\u0308", "\u2192": "\u20d7",
            "\u02c7": "\u030c", "\u02d8": "\u0306", "\u00b4": "\u0301", "`": "\u0300", "\u02da": "\u030a"}
_BRACKETS = {("(", ")"), ("[", "]"), ("{", "}"), ("|", "|"), ("\u2016", "\u2016")}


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


def _prepare(mathml):
    """Write in another way what the step from MathML to OMML would lose or draw wrongly."""
    # latex2mathml writes the upright d of \\mathrm{d} as a number
    mathml = re.sub(r"<mi>(&#x000[4-7][0-9A-F];)</mi>", r'<mi mathvariant="normal">\1</mi>', mathml)
    root = etree.fromstring(mathml)
    for el in root.iter():
        el.text = (el.text or "").translate(str.maketrans({other: sign for sign, other in _SIGNS.items()}))
    for el in list(root.iter()):
        tag, text, before, after = _local(el.tag), el.text or "", el.getprevious(), el.getnext()
        if tag == "mspace" and el.get("width") in _SPACES:
            el.text = _SPACES[el.attrib.pop("width")]
            el.tag = f"{{{_MATHML_NS}}}mtext"
        elif tag == "mtext":  # several spaces, or the end of a line, are one space as in LaTeX
            el.text = re.sub(r"\s+", "\u00a0", text)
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
    return etree.tostring(root, encoding="unicode")


def latex_to_mathml(latex_str):
    """
    Convert LaTeX math string to MathML XML string.

    Args:
        latex_str: LaTeX math expression (without $ delimiters)

    Returns:
        MathML XML string, or None on failure
    """
    if not latex_str or not latex_str.strip():
        return None

    cleaned = _clean_latex(latex_str)

    try:
        return _prepare(latex2mathml.converter.convert(cleaned))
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
        return result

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
        return omml
    except Exception as e:
        logger.warning(f"MathML→OMML conversion failed: {e}")
        return None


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

    elif tag in ("mi", "mn", "mo", "mtext"):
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
        # nary (summation, product, integral, etc.) or limLow+sup
        base_text = _get_text(children[0])
        nary_chars = {"∑", "∏", "∫", "∬", "∭", "⋃", "⋂", "⋁", "⋀"}
        if base_text in nary_chars:
            nary = etree.Element(f"{{{_OMML_NS}}}nary")
            naryPr = etree.SubElement(nary, f"{{{_OMML_NS}}}naryPr")
            chr_el = etree.SubElement(naryPr, f"{{{_OMML_NS}}}chr")
            chr_el.set(f"{{{_OMML_NS}}}val", base_text)
            sub = etree.SubElement(nary, f"{{{_OMML_NS}}}sub")
            sub_c = _convert_mathml_element(children[1])
            if sub_c is not None:
                sub.append(sub_c)
            sup = etree.SubElement(nary, f"{{{_OMML_NS}}}sup")
            sup_c = _convert_mathml_element(children[2])
            if sup_c is not None:
                sup.append(sup_c)
            e_elem = etree.SubElement(nary, f"{{{_OMML_NS}}}e")
            return nary
        else:
            # Generic: use limLow then wrap in sSup
            limLow = etree.Element(f"{{{_OMML_NS}}}limLow")
            e_elem = etree.SubElement(limLow, f"{{{_OMML_NS}}}e")
            base = _convert_mathml_element(children[0])
            if base is not None:
                e_elem.append(base)
            lim = etree.SubElement(limLow, f"{{{_OMML_NS}}}lim")
            lim_c = _convert_mathml_element(children[1])
            if lim_c is not None:
                lim.append(lim_c)
            # Wrap in sSup for the overscript
            sSup = etree.Element(f"{{{_OMML_NS}}}sSup")
            e2 = etree.SubElement(sSup, f"{{{_OMML_NS}}}e")
            e2.append(limLow)
            sup = etree.SubElement(sSup, f"{{{_OMML_NS}}}sup")
            sup_c = _convert_mathml_element(children[2])
            if sup_c is not None:
                sup.append(sup_c)
            return sSup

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
        # An em space, but no gap for a line break, a depth or a negative width
        return _omml_run("\u2003") if re.match(r"[\d.]", elem.get("width", "")) else None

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
        # Treat as grouping
        group = etree.Element(f"{{{_OMML_NS}}}oMath")
        for child in elem:
            result = _convert_mathml_element(child)
            if result is not None:
                _append_flattened(group, result)
        return group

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


def latex_to_omml(latex_str):
    """
    Convert LaTeX math to an OMML element that can be inserted into a DOCX paragraph.

    Args:
        latex_str: LaTeX math expression (without $ delimiters)

    Returns:
        lxml Element (OMML oMath), or None on failure
    """
    mathml = latex_to_mathml(latex_str)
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
    omath = latex_to_omml(latex_str)
    if omath is None:
        return None

    # Wrap in oMathPara for block display
    oMathPara = etree.Element(f"{{{_OMML_NS}}}oMathPara")
    oMathPara.append(omath)
    return oMathPara
