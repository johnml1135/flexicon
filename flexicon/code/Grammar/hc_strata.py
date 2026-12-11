#
#   hc_strata.py
#
#   Module: LCM side of HermitCrab strata authoring
#           Reads what HCLoader will load (names, homes), calls the pure
#           planner in strata_layout.py and writes HC/Strata into
#           MorphologicalDataOA.ParserParameters.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
Reads a project the way FieldWorks' ``HCLoader`` does, to decide which items
a stratum layout must place, and writes the ``HC/Strata`` string.

The classification mirrors ``HCLoader.Load`` (``IsValidLexEntryForm``,
``IsValidRuleForm``, ``IsCliticType``, ``LoadMorphologicalRule``, the
template and phonological-rule loops) at FieldWorks commit 936ae91fe7. It is
deliberately conservative: where the loader's exact rule (for example the
environment checks on bracketed affix forms) is not mirrored, an item the
loader would skip is treated as loaded, and an unlisted one is refused.
"""

import logging
import xml.etree.ElementTree as ET

from SIL.LCModel import MoMorphTypeTags

from ..exceptions import (
    FP_StrataCompoundingError,
    FP_StrataItemKindError,
    FP_ParameterError,
)
from .strata_layout import (
    CLITICS,
    ENTRY,
    MORPHOLOGY,
    PHONOLOGICAL_RULE,
    RULE,
    SLOTTED,
    TEMPLATE,
    InventoryItem,
    StratumRequest,
    plan_strata,
    to_strata_string,
)

logger = logging.getLogger(__name__)

_STEM_TYPES = {
    str(g)
    for g in (
        MoMorphTypeTags.kguidMorphRoot,
        MoMorphTypeTags.kguidMorphStem,
        MoMorphTypeTags.kguidMorphBoundRoot,
        MoMorphTypeTags.kguidMorphBoundStem,
        MoMorphTypeTags.kguidMorphPhrase,
    )
}
_CLITIC_TYPES = {
    str(g)
    for g in (
        MoMorphTypeTags.kguidMorphClitic,
        MoMorphTypeTags.kguidMorphEnclitic,
        MoMorphTypeTags.kguidMorphProclitic,
        MoMorphTypeTags.kguidMorphParticle,
    )
}
_AFFIX_TYPES = {
    str(g)
    for g in (
        MoMorphTypeTags.kguidMorphPrefix,
        MoMorphTypeTags.kguidMorphPrefixingInterfix,
        MoMorphTypeTags.kguidMorphSuffix,
        MoMorphTypeTags.kguidMorphSuffixingInterfix,
        MoMorphTypeTags.kguidMorphInfix,
        MoMorphTypeTags.kguidMorphInfixingInterfix,
        MoMorphTypeTags.kguidMorphProclitic,
        MoMorphTypeTags.kguidMorphEnclitic,
    )
}

_ALLOWED_KEYS = {"label", "entries", "rules", "phonological_rules", "templates",
                 "order", "cyclic", "table"}


def _text(tss_or_multistring):
    """BestAnalysisAlternative text of a MultiUnicode/MultiString, '' if none."""
    try:
        return tss_or_multistring.BestAnalysisAlternative.Text or ""
    except Exception:
        return ""


def _form_text(form):
    try:
        text = form.Form.VernacularDefaultWritingSystem.Text or ""
    except Exception:
        text = ""
    return text.replace("◌", "")  # dotted circle, RemoveDottedCircles


def _morph_type(form):
    mt = form.MorphTypeRA
    return str(mt.Guid) if mt is not None else None


def _entry_roles(entry):
    """
    Which roles an entry plays in HCLoader: a set of
    (kind, home) with home MORPHOLOGY or CLITICS, plus whether it has
    unslotted affix rules.

    Returns:
        list[tuple[str, str]]: ``(ENTRY|RULE, MORPHOLOGY|CLITICS|SLOTTED)``.
    """
    roles = set()
    forms = list(entry.AlternateFormsOS)
    if entry.LexemeFormOA is not None:
        forms.append(entry.LexemeFormOA)
    for form in forms:
        mtype = _morph_type(form)
        if mtype is None:
            continue
        cls = form.ClassName
        text = _form_text(form)
        if cls == "MoStemAllomorph" and not form.IsAbstract and text and (
            mtype in _STEM_TYPES or mtype in _CLITIC_TYPES
        ):
            roles.add((ENTRY, CLITICS if mtype in _CLITIC_TYPES else MORPHOLOGY))
        is_rule_form = False
        if cls == "MoAffixProcess":
            is_rule_form = form.InputOS.Count > 1 or form.OutputOS.Count > 1
        elif not form.IsAbstract and text and (mtype in _AFFIX_TYPES):
            is_rule_form = True
        if is_rule_form:
            home = CLITICS if mtype in _CLITIC_TYPES else MORPHOLOGY
            roles.add((RULE, home))
    if (RULE, MORPHOLOGY) in roles:
        # LoadMorphologicalRule: an inflectional MSA with slots gets no stratum.
        msas = list(entry.MorphoSyntaxAnalysesOC)
        affix = [m for m in msas if m.ClassName in ("MoDerivAffMsa", "MoInflAffMsa", "MoUnclassifiedAffixMsa")]
        unslotted = [
            m for m in affix
            if not (m.ClassName == "MoInflAffMsa" and m.SlotsRC.Count > 0)
        ]
        if affix and not unslotted:
            roles.discard((RULE, MORPHOLOGY))
            roles.add((RULE, SLOTTED))
    return sorted(roles)


def build_inventory(project):
    """
    Every item HCLoader will load into Morphology or Clitics, with its
    comparison name.

    Args:
        project: The open ``FLExProject``.

    Returns:
        list[InventoryItem]
    """
    lp = project.lp
    inventory = []
    for entry in lp.LexDbOA.Entries:
        roles = _entry_roles(entry)
        if not roles:
            continue
        name = entry.ShortName  # m_entryName / AffixProcessRule.Name
        for kind, home in roles:
            inventory.append(InventoryItem(kind, str(entry.Guid), name, name, home))
    for template in _all_templates(project):
        if template.Disabled:
            continue
        slots = list(template.SuffixSlotsRS) + list(template.PrefixSlotsRS)
        if not any(slot.Affixes.Count > 0 for slot in slots):
            continue
        name = _text(template.Name)
        inventory.append(InventoryItem(TEMPLATE, str(template.Guid), name, name, MORPHOLOGY))
    phon = lp.PhonologicalDataOA
    for rule in (phon.PhonRulesOS if phon is not None else []):
        if rule.Disabled:
            continue
        loaded = False
        if rule.ClassName == "PhRegularRule":
            loaded = rule.StrucDescOS.Count > 0 or any(
                rhs.StrucChangeOS.Count > 0 for rhs in rule.RightHandSidesOS
            )
        elif rule.ClassName == "PhMetathesisRule":
            loaded = rule.LeftSwitchIndex != -1 and rule.RightSwitchIndex != -1
        if loaded:
            name = _text(rule.Name)
            inventory.append(InventoryItem(PHONOLOGICAL_RULE, str(rule.Guid), name, name, MORPHOLOGY))
    return inventory


def _all_templates(project):
    result = []
    for pos in project.lp.AllPartsOfSpeech:
        result.extend(pos.AffixTemplatesOS)
    return result


def requests_from_spec(project, strata, resolve):
    """
    Turn the caller's stratum dictionaries into ``StratumRequest`` tuples.

    Args:
        strata: list of dicts with keys ``label``, ``entries``, ``rules``,
            ``phonological_rules``, ``templates`` (lists of LCM objects,
            HVOs or GUIDs), ``order``, ``cyclic``, ``table``.
        resolve: callable ``(obj_or_key, class_name) -> object``.

    Raises:
        FP_ParameterError: Not a list of dicts, or an unknown key.
        FP_StrataItemKindError: A listed object is of the wrong class.
    """
    if not isinstance(strata, (list, tuple)) or not all(isinstance(s, dict) for s in strata):
        raise FP_ParameterError("strata must be a list of dicts, one per stratum")
    requests = []
    for index, spec in enumerate(strata):
        unknown = set(spec) - _ALLOWED_KEYS
        if unknown:
            raise FP_ParameterError(
                f"stratum {index + 1} has unknown keys {sorted(unknown)}; allowed: {sorted(_ALLOWED_KEYS)}"
            )
        items = []
        for key, kind, cls in (
            ("entries", ENTRY, "LexEntry"),
            ("rules", RULE, "LexEntry"),
            ("phonological_rules", PHONOLOGICAL_RULE, "PhSegmentRule"),
            ("templates", TEMPLATE, "MoInflAffixTemplate"),
        ):
            for obj in spec.get(key, ()):
                try:
                    resolved = resolve(obj, cls)
                except FP_ParameterError as exc:
                    raise FP_StrataItemKindError(
                        f"stratum {index + 1}: '{key}' entry is not a {cls}: {exc}"
                    ) from exc
                items.append((kind, str(resolved.Guid)))
        requests.append(
            StratumRequest(
                spec.get("label") or f"stratum {index + 1}",
                spec.get("order", "unordered"),
                bool(spec.get("cyclic", False)),
                spec.get("table"),
                items,
            )
        )
    return requests


def _parameters_root(morph):
    text = morph.ParserParameters
    if not text or not text.strip():
        return ET.Element("ParserParameters")
    return ET.fromstring(text)


def write_strata(project, requests, transaction, set_no_default_compounding=False):
    """
    Plan the layout and write ``HC/Strata`` into ``ParserParameters``.

    Nothing is written unless the whole layout is expressible. Other
    ParserParameters content is kept. ``transaction`` is a context manager
    wrapping the single write.

    Returns:
        str: The ``HC/Strata`` string written.
    """
    morph = project.lp.MorphologicalDataOA
    groups = plan_strata(requests, build_inventory(project))
    root = _parameters_root(morph)
    hc = root.find("HC")
    if hc is None:
        hc = ET.SubElement(root, "HC")
    no_default = (hc.findtext("NoDefaultCompounding") or "false").strip().lower() == "true"
    live_compound = [r for r in morph.CompoundRulesOS if not r.Disabled]
    if live_compound:
        raise FP_StrataCompoundingError(
            f"{len(live_compound)} enabled compound rule(s) would stay in the Morphology "
            "stratum and add a stratum ahead of the listed ones; HC/Strata cannot place "
            "them by name here. Disable or remove them first."
        )
    if not no_default:
        if not set_no_default_compounding:
            raise FP_StrataCompoundingError(
                "HC/NoDefaultCompounding is not true, so HCLoader adds its default "
                "compounding rules to Morphology and a stray Morphology stratum would "
                "result. Pass set_no_default_compounding=True to set it (this also "
                "removes default compounding from the parse)."
            )
        elem = hc.find("NoDefaultCompounding")
        if elem is None:
            elem = ET.SubElement(hc, "NoDefaultCompounding")
        elem.text = "true"
    strata = hc.find("Strata")
    if strata is None:
        strata = ET.SubElement(hc, "Strata")
    text = to_strata_string(groups)
    strata.text = text
    value = ET.tostring(root, encoding="unicode")
    with transaction:
        morph.ParserParameters = value
    return text
