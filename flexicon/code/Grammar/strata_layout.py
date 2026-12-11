#
#   strata_layout.py
#
#   Module: Strata layout planning (pure logic)
#           Decides whether a requested set of strata is one FieldWorks'
#           HermitCrab loader (HCLoader) can build, and writes the
#           ParserParameters HC/Strata string for it.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
Strata layout planning for the HermitCrab loader.

FieldWorks has no stratum object that the HermitCrab parser reads.
``HCLoader`` always builds three strata, Morphology, Clitics and Surface, all
unordered and sharing one character table. The ``HC/Strata`` string in
``MorphologicalDataOA.ParserParameters`` then moves items out of Morphology
and Clitics into new strata, **by name**:

- each parenthesised group becomes one stratum, named by its first member and
  inserted before Clitics in group order (``CreateStrata``), always unordered;
- every name in a group moves every item of that name from both Morphology and
  Clitics (``MoveRule``): stem entries by ``ILexEntry.ShortName``, affix rules
  by the ShortName of their entry, phonological rules and affix templates by
  ``Name.BestAnalysisAlternative.Text``;
- an inflectional affix rule that has slots is in no stratum (it is reached
  through its template) and an unslotted one is in the stratum of its name;
- empty strata are dropped.

A layout is therefore expressible only if stratum membership is a function of
those names. This module takes the names, checks that, and raises a named
``FP_StrataLayoutError`` subclass for anything the string cannot say. It
touches no LCM type, so it is testable without FieldWorks; the LCM side
(reading names and objects, writing the string) is ``Strata.SetHCLayout``.

Citations are to FieldWorks ``Src/LexText/ParserCore/HCLoader.cs`` (commit
936ae91fe7; names of functions, because line numbers move): ``CreateStrata``,
``MoveRule``, ``MoveMatchingItems``, ``ParseStrataString``,
``LoadMorphologicalRule`` (slotted rules get no stratum), ``LoadLexEntries``
(``entry.ShortName``), ``LoadAffixProcessRule`` (``Name = entry.ShortName``),
``LoadRewriteRule`` and ``LoadAffixTemplate``
(``Name.BestAnalysisAlternative.Text``).
"""

from collections import namedtuple

from ..exceptions import (
    FP_StrataHCLoaderDefectError,
    FP_StrataCliticItemError,
    FP_StrataCliticsNotLastError,
    FP_StrataDuplicateItemError,
    FP_StrataEmptyError,
    FP_StrataItemKindError,
    FP_StrataNameClashError,
    FP_StrataNameError,
    FP_StrataOrderError,
    FP_StrataSlottedRuleError,
    FP_StrataTableError,
    FP_StrataUnlistedItemError,
)

#: Kinds of item a stratum can hold.
ENTRY = "stem entry"
RULE = "affix rule"
PHONOLOGICAL_RULE = "phonological rule"
TEMPLATE = "affix template"

#: Where HCLoader puts an item before any stratum string is applied.
MORPHOLOGY = "morphology"
CLITICS = "clitics"
SLOTTED = "slotted"

#: Words HCLoader reads in a group as a built-in stratum, not an item name.
RESERVED_NAMES = ("Clitics", "CompoundRules", "Morphology", "Phonology", "Templates")

#: One item HCLoader loads. ``key`` identifies the object (a GUID string);
#: ``label`` is how error messages show it; ``name`` is the text HCLoader
#: compares; ``home`` is MORPHOLOGY, CLITICS or SLOTTED.
InventoryItem = namedtuple("InventoryItem", "kind key label name home")

#: One requested stratum. ``label`` is for messages only (HCLoader names a
#: stratum after its first member); ``keys`` are ``(kind, key)`` pairs.
StratumRequest = namedtuple("StratumRequest", "label order cyclic table items")


def _where(request, index):
    return f'stratum {index + 1} ("{request.label}")'


def refuse_hcloader_defect(strata):
    """
    Refuse any layout that moves items, before the project is read or written.

    ``HCLoader.MoveMatchingItems`` (HCLoader.cs, Strata section) adds each
    moved item to the target stratum and then removes it from the source;
    SIL.Machine's ``Stratum`` handlers (Stratum.cs ``EntriesChanged``,
    ``MorphologicalRulesChanged``, ``TemplatesChanged``) null ``Stratum`` on
    remove, so the item ends with ``Stratum == null``.

    Raises:
        FP_StrataHCLoaderDefectError: Always, naming the defect and the fix.
    """
    count = sum(
        1 for s in (strata if isinstance(strata, (list, tuple)) else ())
        if isinstance(s, dict) and s.get("label") != "Clitics"
    )
    raise FP_StrataHCLoaderDefectError(
        f"HC/Strata layout ({count} non-Clitics stratum(s)) refused: FieldWorks' HCLoader "
        "MoveMatchingItems does target.Add(item); source.Remove(item), and SIL.Machine's "
        "Stratum collection handlers null Stratum on remove, so every moved entry, rule "
        "and template ends with Stratum == null (a moved entry throws a "
        "NullReferenceException at parse and at XmlLanguageWriter.Save; a moved rule "
        "throws at save). Fix: Remove before Add in MoveMatchingItems. Run-verified on "
        "Machine 3.8.2 and 3.9.6. Nothing was written."
    )


def plan_strata(requests, inventory):
    """
    Check a requested layout against what HCLoader loads and return the
    stratum name groups for the HC/Strata string.

    Args:
        requests (list[StratumRequest]): The strata in order, Clitics last
            (a request labelled ``"Clitics"`` must be last and hold nothing).
            ``items`` is a list of ``(kind, key)``.
        inventory (list[InventoryItem]): Every item HCLoader will load, with
            its name and home.

    Returns:
        list[list[str]]: One list of distinct names per stratum, in order.

    Raises:
        FP_StrataEmptyError: No strata, or a stratum with no items.
        FP_StrataOrderError: A stratum asks for non-unordered rule order or
            cyclic application.
        FP_StrataTableError: A stratum asks for its own character table.
        FP_StrataCliticsNotLastError: Clitics is not last.
        FP_StrataItemKindError: A listed item is not a loaded item of that
            kind.
        FP_StrataCliticItemError: A clitic item is listed.
        FP_StrataSlottedRuleError: A slotted affix rule is listed.
        FP_StrataDuplicateItemError: An item is listed twice.
        FP_StrataUnlistedItemError: A Morphology item is in no stratum.
        FP_StrataNameError: A name the string cannot carry.
        FP_StrataNameClashError: Two strata (or one and Clitics) share a name.
    """
    requests = list(requests)
    by_key = {(item.kind, item.key): item for item in inventory}

    # HCLoader keeps Clitics last and makes it from the default; a request
    # for it is only accepted as an empty final marker.
    custom = []
    for index, request in enumerate(requests):
        if request.label == "Clitics":
            if index != len(requests) - 1:
                raise FP_StrataCliticsNotLastError(
                    f'Clitics is stratum {index + 1} of {len(requests)}; HCLoader '
                    "always puts Clitics last (CreateStrata inserts each stratum "
                    "before it), so no stratum can follow it."
                )
            if request.items:
                raise FP_StrataCliticItemError(
                    "Clitics lists items; clitic entries and rules stay in Clitics "
                    "and are not listed (they cannot be placed by name). Note FieldWorks "
                    "can also emit a rule-only clitic (an enclitic-typed MoAffixAllomorph "
                    "on an entry with a stem MSA, no clitic stem copy) that the PanGloss "
                    "author does not build."
                )
            continue
        custom.append((index, request))
    if not custom:
        raise FP_StrataEmptyError(
            "No strata to write: a layout needs at least one non-Clitics stratum."
        )

    for index, request in custom:
        where = _where(request, index)
        if request.order != "unordered":
            raise FP_StrataOrderError(
                f'{where} asks for rule order "{request.order}"; HCLoader makes '
                "every stratum unordered (CreateStrata sets MorphologicalRuleOrder."
                "Unordered) and the HC/Strata string cannot change that."
            )
        if request.cyclic:
            raise FP_StrataOrderError(
                f"{where} asks to be cyclic; HCLoader never sets cyclicity "
                "(CreateStrata), so the HC/Strata string cannot express it."
            )
        if request.table is not None:
            raise FP_StrataTableError(
                f'{where} asks for character table "{request.table}"; HCLoader '
                "gives every stratum the one project table (CreateStrata)."
            )
        if not request.items:
            raise FP_StrataEmptyError(
                f"{where} lists no items; HCLoader drops empty strata, so it "
                "cannot be built."
            )

    placed = {}
    for index, request in custom:
        where = _where(request, index)
        for kind, key in request.items:
            item = by_key.get((kind, key))
            if item is None:
                raise FP_StrataItemKindError(
                    f"{where} lists a {kind} ({key}) that HCLoader does not load "
                    "as one (it may be disabled, empty, abstract, or the wrong kind)."
                )
            if item.home == CLITICS:
                raise FP_StrataCliticItemError(
                    f'{where} lists the {kind} "{item.label}", which is a clitic; '
                    "HCLoader keeps clitic items in Clitics."
                )
            if item.home == SLOTTED:
                raise FP_StrataSlottedRuleError(
                    f'{where} lists the {kind} "{item.label}", which has slots; '
                    "HCLoader puts a slotted rule in no stratum (LoadMorphologicalRule), "
                    "it is reached through its template, so list the template."
                )
            if (kind, key) in placed:
                first_index = placed[(kind, key)]
                raise FP_StrataDuplicateItemError(
                    f'the {kind} "{item.label}" is listed in '
                    f"{_where(requests[first_index], first_index)} and again in {where}."
                )
            placed[(kind, key)] = index

    unlisted = [
        item for item in inventory if item.home == MORPHOLOGY and (item.kind, item.key) not in placed
    ]
    if unlisted:
        shown = ", ".join(f'{i.kind} "{i.label}"' for i in unlisted[:8])
        more = f" and {len(unlisted) - 8} more" if len(unlisted) > 8 else ""
        raise FP_StrataUnlistedItemError(
            f"{len(unlisted)} item(s) are in no stratum: {shown}{more}. HCLoader "
            "would leave them in a stray Morphology stratum ahead of the listed ones."
        )

    stratum_of = {}
    for index, request in custom:
        for kind, key in request.items:
            stratum_of[(kind, key)] = index
    first_seen = {}
    for item in inventory:
        if item.home == SLOTTED:
            continue
        index = stratum_of.get((item.kind, item.key), -1)
        if index >= 0:
            _check_name(item, requests[index], index)
        earlier = first_seen.setdefault(item.name, (item, index))
        if earlier[1] != index:
            a, b = earlier[0], item
            a_where = "Clitics" if earlier[1] < 0 else _where(requests[earlier[1]], earlier[1])
            b_where = "Clitics" if index < 0 else _where(requests[index], index)
            raise FP_StrataNameClashError(
                f'the {a.kind} "{a.label}" ({a_where}) and the {b.kind} "{b.label}" '
                f'({b_where}) both have the name "{item.name}"; HC/Strata moves every '
                "item of a name together out of Morphology and Clitics (MoveRule), so "
                "they cannot sit in different strata."
            )

    groups = []
    for index, request in custom:
        names = []
        for kind, key in request.items:
            name = by_key[(kind, key)].name
            if name not in names:
                names.append(name)
        groups.append(names)
    return groups


def _check_name(item, request, index):
    name = item.name
    where = _where(request, index)
    if not name or not name.strip() or name != name.strip():
        raise FP_StrataNameError(
            f'{where}: the {item.kind} "{item.label}" has the name "{name}", which '
            "is empty or has edge spaces; ParseStrataString trims every token."
        )
    if any(ch in name for ch in ",()"):
        raise FP_StrataNameError(
            f'{where}: the {item.kind} "{item.label}" has the name "{name}", which '
            "contains a comma or parenthesis; ParseStrataString splits on them."
        )
    if name in RESERVED_NAMES:
        raise FP_StrataNameError(
            f'{where}: the {item.kind} "{item.label}" is named "{name}", which '
            "CreateStrata reads as a built-in stratum, not an item name."
        )


def to_strata_string(groups):
    """
    The ``HC/Strata`` text for name groups: each stratum a parenthesised list,
    comma separated (the format ``ParseStrataString`` reads).

    Args:
        groups (list[list[str]]): The result of :func:`plan_strata`.

    Returns:
        str: e.g. ``"(pa, ta), (ka)"``.
    """
    return ", ".join("(" + ", ".join(names) + ")" for names in groups)
