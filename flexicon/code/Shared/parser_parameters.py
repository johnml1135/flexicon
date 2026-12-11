#
#   parser_parameters.py
#
#   Module: Pure-Python read/modify/write of the ``MoMorphData.ParserParameters``
#           XML string (no CLR, no LCM).
#
#   Platform: Python (no pythonnet needed for this module)
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
``ILangProject.MorphologicalDataOA.ParserParameters`` is one XML string. Its
shape, and what reads it:

* ``<HC>`` children, read by HermitCrab's loader
  (FieldWorks ``Src/LexText/ParserCore/HCLoader.cs`` lines 105-115):
  ``NoDefaultCompounding``, ``NotOnClitics``, ``AcceptUnspecifiedGraphemes``
  and ``Strata``. HCLoader reads the whole element unconditionally
  (``XElement.Parse(ParserParameters)``, line 105), so a null string makes
  ``HCLoader`` throw ``ArgumentNullException``.
* ``<CompoundRules>`` with ``<CompoundRule guid=".." maxApps="..">`` children
  (HCLoader.cs lines 117-125).
* The remaining ``<HC>`` children (``DelReapps``, ``MaxRoots``,
  ``MaxAlternatives``, ``GuessRoots``, ``MergeAnalyses``, ``MergeMSAs``,
  ``MakePartialsFinal``) and the ``<XAmple>`` block are the ones FieldWorks'
  Parser Parameters dialog edits
  (``Src/LexText/ParserUI/ParserParametersDlg.cs`` constants lines 30-52,
  defaults ``LoadParserData`` lines 297-330, bounds ``ValidateValues`` lines
  225-240). Their defaults and bounds are copied from there.
* ``<ActiveParser>`` names the parser FieldWorks runs.

Everything here preserves elements it does not know about, as the FieldWorks
dialog preserves ``ActiveParser`` and ``CompoundRules``.
"""

import xml.etree.ElementTree as ET

from ..exceptions import FP_ParameterError

# name -> (type, default). Order is the order FieldWorks' dialog adds them.
HC_FIELDS = {
    "DelReapps": (int, 0),
    "NoDefaultCompounding": (bool, False),
    "MaxRoots": (int, 2),
    "MaxAlternatives": (int, 0),
    "NotOnClitics": (bool, True),
    "AcceptUnspecifiedGraphemes": (bool, False),
    "GuessRoots": (bool, True),
    "MergeAnalyses": (bool, True),
    "MergeMSAs": (bool, True),
    "MakePartialsFinal": (bool, False),
    "Strata": (str, ""),
}

# name -> (min, max); the FieldWorks dialog clamps to these.
HC_BOUNDS = {
    "DelReapps": (0, 10),
    "MaxRoots": (1, 10),
    "MaxAlternatives": (0, 1000000000),
}

XAMPLE_FIELDS = {
    "MaxNulls": int,
    "MaxPrefixes": int,
    "MaxInfixes": int,
    "MaxRoots": int,
    "MaxSuffixes": int,
    "MaxInterfixes": int,
    "MaxAnalysesToReturn": int,
}

XAMPLE_BOUNDS = {
    "MaxNulls": (0, 10),
    "MaxPrefixes": (0, 25),
    "MaxSuffixes": (0, 25),
    "MaxInfixes": (0, 7),
    "MaxInterfixes": (0, 7),
    "MaxRoots": (0, 10),
    "MaxAnalysesToReturn": (-1, 10000),
}

PARSER_NAMES = ("XAmple", "HC")


def _to_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _from_text(text, kind):
    text = (text or "").strip()
    if kind is bool:
        return text.lower() in ("true", "1")
    if kind is int:
        try:
            return int(text)
        except ValueError:
            return text  # keep an unparseable value visible rather than guess
    return text if kind is str else text


def _coerce(parser, name, value, fields, bounds):
    """Validate one value; return it in its declared type."""
    if name not in fields:
        raise FP_ParameterError(
            f"Unknown {parser} parser parameter {name!r}. Known: {sorted(fields)}"
        )
    kind = fields[name][0] if isinstance(fields[name], tuple) else fields[name]
    if kind is bool:
        if not isinstance(value, bool):
            raise FP_ParameterError(f"{parser}.{name} must be a bool, got {value!r}")
    elif kind is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise FP_ParameterError(f"{parser}.{name} must be an int, got {value!r}")
        lo, hi = bounds.get(name, (None, None))
        if lo is not None and not lo <= value <= hi:
            raise FP_ParameterError(
                f"{parser}.{name}={value} is outside {lo}..{hi} (FieldWorks' Parser "
                "Parameters dialog would clamp it)"
            )
    elif kind is str:
        if not isinstance(value, str):
            raise FP_ParameterError(f"{parser}.{name} must be a str, got {value!r}")
    return value


def _root(xml_text):
    if xml_text is None or not str(xml_text).strip():
        return ET.Element("ParserParameters")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise FP_ParameterError(f"ParserParameters is not well-formed XML: {e}")
    if root.tag != "ParserParameters":
        raise FP_ParameterError(
            f"ParserParameters root element is <{root.tag}>, expected <ParserParameters>"
        )
    return root


# FieldWorks' new-project template (Templates/NewLangProj.fwdata, MoMorphData
# ParserParameters, lines 4420-4429) holds only an <XAmple> block, no <HC> and
# no <ActiveParser>. HCLoader treats a missing <HC> as all defaults
# (HCLoader.cs lines 106-109), and ``parse_parameters`` reports the same.
TEMPLATE_XAMPLE = {
    "MaxPrefixes": 5,
    "MaxInfixes": 1,
    "MaxSuffixes": 5,
    "MaxInterfixes": 0,
    "MaxNulls": 1,
    "MaxAnalysesToReturn": 10,
}


def default_xml():
    """The XML a new project is seeded with: the one FieldWorks' template holds."""
    root = ET.Element("ParserParameters")
    xa = ET.SubElement(root, "XAmple")
    for name, value in TEMPLATE_XAMPLE.items():
        ET.SubElement(xa, name).text = str(value)
    return ET.tostring(root, encoding="unicode")


def parse_parameters(xml_text):
    """
    Read the parameters into a dict.

    Returns ``{"HC": {...}, "XAmple": {...}, "CompoundRules": {guid: maxApps},
    "ActiveParser": str or None}``. ``HC`` always carries every field, with
    FieldWorks' default for any the XML lacks (HCLoader applies the same
    defaults); ``XAmple`` carries only the fields present.
    """
    root = _root(xml_text)
    hc_elem = root.find("HC")
    hc = {}
    for name, (kind, default) in HC_FIELDS.items():
        child = hc_elem.find(name) if hc_elem is not None else None
        hc[name] = default if child is None else _from_text(child.text, kind)
    xample = {}
    xa_elem = root.find("XAmple")
    if xa_elem is not None:
        for name, kind in XAMPLE_FIELDS.items():
            child = xa_elem.find(name)
            if child is not None:
                xample[name] = _from_text(child.text, kind)
    compound = {}
    cr_elem = root.find("CompoundRules")
    if cr_elem is not None:
        for rule in cr_elem:
            compound[rule.get("guid")] = _from_text(rule.get("maxApps"), int)
    active = root.find("ActiveParser")
    return {
        "HC": hc,
        "XAmple": xample,
        "CompoundRules": compound,
        "ActiveParser": None if active is None else (active.text or "").strip(),
    }


def apply_parameters(xml_text, hc=None, xample=None, compound_rules=None, active_parser=None):
    """
    Return new XML with the given values merged into ``xml_text``.

    Values not named are left as they are; unknown elements are preserved.
    When ``xml_text`` is empty or None a new ``<ParserParameters>`` is built.
    An ``<HC>`` element is always present in the result and any missing HC
    field is added with its default, as FieldWorks' dialog does on load.

    Raises:
        FP_ParameterError: unknown field name, wrong type, value outside the
            bounds FieldWorks enforces, or malformed existing XML.
    """
    root = _root(xml_text)
    hc = dict(hc or {})
    xample = dict(xample or {})
    for name, value in hc.items():
        _coerce("HC", name, value, HC_FIELDS, HC_BOUNDS)
    for name, value in xample.items():
        _coerce("XAmple", name, value, XAMPLE_FIELDS, XAMPLE_BOUNDS)
    if active_parser is not None and active_parser not in PARSER_NAMES:
        raise FP_ParameterError(
            f"active_parser must be one of {PARSER_NAMES}, got {active_parser!r}"
        )

    hc_elem = root.find("HC")
    if hc_elem is None:
        hc_elem = ET.SubElement(root, "HC")
    for name, (kind, default) in HC_FIELDS.items():
        child = hc_elem.find(name)
        if name in hc:
            if child is None:
                child = ET.SubElement(hc_elem, name)
            child.text = _to_text(hc[name])
        elif child is None:
            ET.SubElement(hc_elem, name).text = _to_text(default)

    if xample:
        xa_elem = root.find("XAmple")
        if xa_elem is None:
            xa_elem = ET.SubElement(root, "XAmple")
        for name, value in xample.items():
            child = xa_elem.find(name)
            if child is None:
                child = ET.SubElement(xa_elem, name)
            child.text = _to_text(value)

    if compound_rules:
        cr_elem = root.find("CompoundRules")
        if cr_elem is None:
            cr_elem = ET.SubElement(root, "CompoundRules")
        for guid, max_apps in compound_rules.items():
            if isinstance(max_apps, bool) or not isinstance(max_apps, int) or max_apps < 0:
                raise FP_ParameterError(
                    f"CompoundRules[{guid!r}] maxApps must be a non-negative int, got {max_apps!r}"
                )
            rule = None
            for existing in cr_elem:
                if (existing.get("guid") or "").lower() == str(guid).lower():
                    rule = existing
            if rule is None:
                rule = ET.SubElement(cr_elem, "CompoundRule", guid=str(guid))
            rule.set("maxApps", str(max_apps))

    if active_parser is not None:
        active = root.find("ActiveParser")
        if active is None:
            active = ET.SubElement(root, "ActiveParser")
        active.text = active_parser

    return ET.tostring(root, encoding="unicode")
