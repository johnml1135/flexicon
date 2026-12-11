#
#   hermitcrab_parse.py
#
#   Module: hermitcrab_parse
#           Reads a HermitCrabInput grammar.xml (the DTD the fieldworks-
#           parser-conformance fixtures use) into a validated in-memory model
#           that flexicon/importers/hermitcrab.py writes into a new project.
#
#           Pure Python: nothing here touches LCM, so a refused grammar never
#           leaves a project behind. Every construct the importer cannot
#           represent is a HermitCrabImportRefusal naming the element path,
#           in document order, the same discipline as PanGloss's
#           xample-projector `author` (exit 7).
#
#   Platform: Python.NET, FieldWorks Version 9+ (this module needs neither)
#
#   Copyright 2026
#

"""
Parser and validator for HermitCrabInput ``grammar.xml``.

``parse_grammar(path)`` returns a ``GrammarModel``; anything outside the
supported subset raises ``HermitCrabImportRefusal`` whose message starts with
the element path, e.g.::

    Language/Strata/Stratum[S1]/LexicalEntries/LexicalEntry[e1]: partial="true"
    is unsupported

The supported subset is exactly what ``HCLoader`` can read back from a
FieldWorks project, so a grammar that imports and projects is a grammar
FieldWorks can hold. See ``docs/HERMITCRAB_IMPORT.md`` for the table of
covered, refused and not-yet constructs.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


class HermitCrabImportRefusal(Exception):
    """A grammar.xml construct the importer refuses, with its element path."""

    def __init__(self, path, message):
        self.path = path
        self.reason = message
        super().__init__("%s: %s" % (path, message))


# ----------------------------------------------------------------- model

@dataclass
class Feature:
    id: str
    name: str
    symbols: list          # [(symbol_id, text)]


@dataclass
class Phoneme:
    id: str
    representations: list
    values: list           # [(feature_id, symbol_id)]


@dataclass
class SegClass:
    id: str
    name: str
    segment_ids: list


@dataclass
class FeatClass:
    id: str
    name: str
    values: list


@dataclass
class Variable:
    id: str
    name: str
    feature_id: str


@dataclass
class Ctx:
    """One position of a rule or environment context."""
    kind: str              # seg | nc | bdry | opt
    seg: str = None
    nc: str = None
    bdry: str = None       # boundary representation, "+" or "#"
    plus: tuple = ()
    minus: tuple = ()
    min: int = 0
    max: int = -1
    members: tuple = ()
    element_id: str = None


@dataclass
class Template:
    initial: bool = False
    final: bool = False
    contexts: list = field(default_factory=list)

    @property
    def is_empty(self):
        return not self.initial and not self.final and not self.contexts


@dataclass
class PhonSubrule:
    output: list
    left: Template = None
    right: Template = None
    pos_ids: list = field(default_factory=list)
    required_mpr: list = field(default_factory=list)
    excluded_mpr: list = field(default_factory=list)


@dataclass
class PhonRule:
    id: str
    name: str
    order: str
    variables: list
    input: list
    subrules: list
    metathesis: bool = False


@dataclass
class EnvTerm:
    nc: str = None
    seg: str = None
    optional: bool = False


@dataclass
class Env:
    left: list = field(default_factory=list)
    left_anchored: bool = False
    right: list = field(default_factory=list)
    right_anchored: bool = False


@dataclass
class Subrule:
    id: str
    prefix: bool
    shape: str
    required_mpr: list
    environments: list


@dataclass
class MorphRule:
    id: str
    required_pos: str
    output_pos: str
    morpheme_id: str
    gloss: str
    subrules: list
    derivational: bool = False


@dataclass
class Slot:
    name: str
    optional: bool
    prefix: bool
    rule_ids: list


@dataclass
class Template_:
    name: str
    pos_id: str
    slots: list


@dataclass
class Allomorph:
    id: str
    shape: str
    environments: list


@dataclass
class Entry:
    id: str
    pos_id: str
    morpheme_id: str
    gloss: str
    allomorphs: list
    mpr_ids: list


@dataclass
class CoOccurrence:
    primary: str
    others: list
    adjacency: str
    active: bool
    allomorph: bool


@dataclass
class GrammarModel:
    name: str = None
    pos: list = field(default_factory=list)          # [(id, name)]
    features: list = field(default_factory=list)
    phonemes: list = field(default_factory=list)
    boundaries: list = field(default_factory=list)   # [(id, "+" | "#")]
    seg_classes: list = field(default_factory=list)
    feat_classes: list = field(default_factory=list)
    mpr: list = field(default_factory=list)          # [(id, text)]
    phon_rules: list = field(default_factory=list)
    morph_rules: dict = field(default_factory=dict)
    templates: list = field(default_factory=list)
    entries: list = field(default_factory=list)
    morpheme_co: list = field(default_factory=list)
    allomorph_co: list = field(default_factory=list)
    unmapped: list = field(default_factory=list)

    @property
    def needs_word_boundary(self):
        for r in self.phon_rules:
            for s in r.subrules:
                if (s.left and s.left.initial) or (s.right and s.right.final):
                    return True
        return False


# ---------------------------------------------------------------- attribute audit

# Attributes the DTD allows that the importer maps nowhere. A grammar may carry the
# DTD default (the value HCLoader produces); any other value is refused by named path,
# never dropped (no silent fallback). Each entry: (element, attribute) ->
# (default value, why it cannot be imported).
UNMAPPED_DEFAULTS = {
    ("AffixTemplate", "final"): (
        "true", "FieldWorks' IMoInflAffixTemplate.Final is what HCLoader reads "
                "(HCLoader.cs:1678) but flexicon has no setter for it"),
    ("Stratum", "phonologicalRuleOrder"): (
        "linear", "HCLoader never sets a stratum's phonological rule order "
                  "(a projected project always has the default)"),
    ("MorphologicalRule", "blockable"): (
        "true", "HCLoader never sets blockable (a projected project always has "
                "the default)"),
}

# isActive="no" is refused on every element except these: the importer maps a
# co-occurrence rule's inactivity to FieldWorks' Disabled flag.
_INACTIVE_MAPPED = ("MorphemeCoOccurrenceRule", "AllomorphCoOccurrenceRule")

# ---------------------------------------------------------------- helpers

_ID_RE = re.compile(r"\s+")


def _split(value):
    return [] if not value else _ID_RE.split(value.strip())


def _name(el):
    t = el.findtext("Name")
    return None if t is None else t.strip()


class _Walker:
    """Element-path bookkeeping: the parent map gives every element a path."""

    def __init__(self, root):
        self.parent = {c: p for p in root.iter() for c in p}

    def path(self, el):
        parts = []
        while el is not None:
            label = el.tag
            ident = el.get("id")
            if ident is None and el.tag in ("Stratum", "AffixTemplate", "Slot",
                                            "PartOfSpeech"):
                ident = el.findtext("Name")
            if ident is not None:
                label += "[%s]" % ident
            parts.append(label)
            el = self.parent.get(el)
        return "/".join(reversed(parts))


class _Parser:
    def __init__(self, root):
        self.root = root
        self.w = _Walker(root)
        self.seen = {}

    # -- refusals
    def refuse(self, el, message, attr=None):
        p = self.w.path(el)
        if attr:
            p += "/@" + attr
        raise HermitCrabImportRefusal(p, message + " (unsupported)")

    def refuse_inactive(self, el):
        if el.get("isActive") == "no":
            self.refuse(el, 'isActive="no" cannot be imported (a FieldWorks '
                        "object is deleted or kept, HCLoader reads no inactive flag)")

    def refuse_present(self, parent, child, why):
        c = parent.find(child)
        if c is not None:
            self.refuse(c, why)

    def register(self, el, ident, kind):
        if ident in self.seen:
            self.refuse(el, 'id "%s" is used by both a %s and a %s (one '
                        "document-global id space)" % (ident, self.seen[ident], kind))
        self.seen[ident] = kind

    # -- top level
    def parse(self):
        langs = self.root.findall("Language")
        if len(langs) != 1:
            raise HermitCrabImportRefusal(
                "HermitCrabInput",
                "expected exactly 1 Language element, found %d (unsupported)"
                % len(langs))
        lang = langs[0]
        m = GrammarModel(name=_name(lang))
        for tag, why in (
                ("FootFeatures", "foot features have no FieldWorks counterpart "
                                 "(HCLoader writes none)"),
                ("Families", "families have no FieldWorks counterpart"),
                ("SyntacticRules", "syntactic rules have no FieldWorks counterpart")):
            el = lang.find(tag)
            if el is not None and (len(el) > 0 or (el.text or "").strip()):
                self.refuse(el, why)
        el = lang.find("HeadFeatures")
        if el is not None and len(el) > 0:
            self.refuse(el, "head features are not yet imported (flexicon has the "
                            "authoring from fx-07; the importer mapping is not written)")
        el = lang.find("StemNames")
        if el is not None and len(el) > 0:
            self.refuse(el, "stem names are not yet imported (flexicon has the "
                            "authoring from fx-07; the importer mapping is not written)")

        self.parse_pos(lang, m)
        self.parse_features(lang, m)
        self.parse_mpr(lang, m)

        strata_el = lang.find("Strata")
        strata = strata_el.findall("Stratum") if strata_el is not None else []
        stratum = self.pick_stratum(lang, strata)
        m_table = self.table_of(lang, stratum)
        self.main_table = m_table.get("id")
        self.parse_table(m_table, m)
        self.parse_classes(lang, m)
        self.parse_phon_rules(lang, stratum, m)
        self.parse_morph_rules(stratum, m)
        self.parse_templates(stratum, m)
        self.classify_rules(stratum, m)
        self.parse_entries(stratum, m)
        self.parse_cooccurrence(lang, m)
        self.audit_attributes()
        return m

    def audit_attributes(self):
        """Catch-all after the specific checks: every attribute the importer maps
        nowhere must hold its default, and no element may be inactive, else it is
        refused by named path (nothing is silently dropped)."""
        for el in self.root.iter():
            if el.tag not in _INACTIVE_MAPPED:
                self.refuse_inactive(el)
            for attr, value in el.attrib.items():
                entry = UNMAPPED_DEFAULTS.get((el.tag, attr))
                if entry is not None and value != entry[0]:
                    self.refuse(el, '%s="%s" is not imported (default "%s"; %s)'
                                % (attr, value, entry[0], entry[1]), attr)

    # -- parts of speech, features, mpr
    def parse_pos(self, lang, m):
        container = lang.find("PartsOfSpeech")
        if container is None:
            self.refuse(lang, "no PartsOfSpeech element")
        for el in container.findall("PartOfSpeech"):
            ident = el.get("id")
            self.register(el, ident, "PartOfSpeech")
            m.pos.append((ident, _name(el)))

    def parse_features(self, lang, m):
        systems = lang.findall("PhonologicalFeatureSystem")
        if not systems:
            return
        if len(systems) > 1:
            self.refuse(systems[1], "more than one PhonologicalFeatureSystem "
                                    "(the project has one)")
        system = systems[0]
        self.refuse_inactive(system)
        for el in system:
            if el.tag != "SymbolicFeature":
                self.refuse(el, "only SymbolicFeature maps to a closed feature")
            ident = el.get("id")
            self.register(el, ident, "SymbolicFeature")
            self.refuse_inactive(el)
            if el.get("defaultSymbol") is not None:
                self.refuse(el, "defaultSymbol (a closed feature has no default "
                                "value and HCLoader ignores one)", "defaultSymbol")
            name = _name(el)
            if not name:
                self.refuse(el, "empty Name")
            symbols = []
            for sym in el.findall("Symbols/Symbol"):
                sid = sym.get("id")
                self.register(sym, sid, "Symbol")
                text = (sym.text or "").strip()
                if not text:
                    self.refuse(sym, "empty symbol text")
                symbols.append((sid, text))
            if not symbols:
                self.refuse(el, "no Symbol elements")
            m.features.append(Feature(ident, name, symbols))

    def parse_mpr(self, lang, m):
        container = lang.find("MorphologicalPhonologicalRuleFeatures")
        if container is None:
            return
        ids = set()
        for el in container.findall("MorphologicalPhonologicalRuleFeature"):
            ident = el.get("id")
            self.register(el, ident, "MorphologicalPhonologicalRuleFeature")
            self.refuse_inactive(el)
            m.mpr.append((ident, (el.text or "").strip()))
            ids.add(ident)
        grouped = {}
        for g in container.findall("MorphologicalPhonologicalRuleFeatureGroup"):
            if g.get("matchType") != "all":
                self.refuse(g, "matchType %r (HCLoader builds an Any group only from "
                               "inflection classes; MPR features load as an All group)"
                            % g.get("matchType"), "matchType")
            if g.get("outputType") not in (None, "overwrite"):
                self.refuse(g, "outputType %r (HCLoader groups overwrite)"
                            % g.get("outputType"), "outputType")
            members = _split(g.get("features"))
            if not members:
                self.refuse(g, "names no features")
            for mem in members:
                if mem not in ids:
                    self.refuse(g, 'features names unknown feature "%s"' % mem)
                if mem in grouped:
                    self.refuse(g, 'feature "%s" is already in group "%s"'
                                % (mem, grouped[mem]))
                grouped[mem] = _name(g)
            # HCLoader builds its groups from FieldWorks' own lists (exception features,
            # inflection classes, variant types), so a group cannot be authored: the
            # one every projection has is "exceptionFeatures", holding all of them.
            if _name(g) != "exceptionFeatures":
                self.refuse(g, 'group "%s" is not importable: HCLoader derives its groups '
                               "(only exceptionFeatures, all exception features, can be "
                               "reproduced)" % _name(g))
            if set(members) != ids:
                self.refuse(g, "the group lists %d of the %d declared features (HCLoader's "
                               "exceptionFeatures group holds every one)"
                            % (len(set(members)), len(ids)), "features")

    # -- strata
    def pick_stratum(self, lang, strata):
        """HCLoader's layout is Morphology, Clitics, Surface; strata moves are
        refused (HCLoader.MoveMatchingItems nulls Stratum, hcloader-strata-defect)."""
        if not strata:
            self.refuse(lang, "no Stratum")
        surface = None
        if len(strata) >= 2 and re.match(r"^Surface(_|$)", _name(strata[-1]) or ""):
            surface = strata[-1]
            strata = strata[:-1]
        if len(strata) > 1:
            self.refuse(
                strata[1],
                "the grammar has %d strata besides Surface (%s); only one is "
                "importable: the HC/Strata layout moves items with "
                "HCLoader.MoveMatchingItems, which leaves every moved entry and "
                "rule with no Stratum (hcloader-strata-defect), and a Clitics "
                "stratum needs the enclitic pairing, not yet imported"
                % (len(strata), ", ".join(_name(s) or "?" for s in strata)))
        stratum = strata[0]
        if re.match(r"^Clitics(_|$)", _name(stratum) or ""):
            self.refuse(stratum, "the only stratum is Clitics (enclitics are not yet imported)")
        self.refuse_inactive(stratum)
        if stratum.get("cyclicity") == "cyclic":
            self.refuse(stratum, "cyclicity=cyclic (HCLoader never sets it)", "cyclicity")
        if surface is not None:
            self.refuse_inactive(surface)
            if surface.get("characterDefinitionTable") != stratum.get("characterDefinitionTable"):
                self.refuse(surface, "characterDefinitionTable differs from the first "
                                     "Stratum's (HCLoader gives every stratum one table)")
            for a in ("morphologicalRules", "phonologicalRules"):
                if _split(surface.get(a)):
                    self.refuse(surface, "%s is not empty (HCLoader's Surface stratum "
                                         "is always empty)" % a, a)
            for ch in surface:
                if ch.tag != "Name" and (len(ch) > 0 or (ch.text or "").strip()):
                    self.refuse(ch, "the Surface stratum holds nothing in FieldWorks")
        return stratum

    def table_of(self, lang, stratum):
        tid = stratum.get("characterDefinitionTable")
        for t in lang.findall("CharacterDefinitionTable"):
            if t.get("id") == tid:
                self.register(t, tid, "CharacterDefinitionTable")
                self.refuse_inactive(t)
                return t
        self.refuse(stratum, 'characterDefinitionTable="%s" was not found' % tid,
                    "characterDefinitionTable")

    # -- phonemes, boundaries
    def feature_values(self, parent, m):
        values = []
        feats = {f.id: f for f in m.features}
        for fv in parent.findall("FeatureValue"):
            self.refuse_inactive(fv)
            fid = fv.get("feature")
            if len(fv):
                self.refuse(fv, "nested FeatureValue (the phonological system has "
                                "only symbolic features)")
            if fid not in feats:
                self.refuse(fv, 'feature="%s" is not a SymbolicFeature' % fid, "feature")
            syms = _split(fv.get("symbolValues"))
            if len(syms) != 1:
                self.refuse(fv, "symbolValues must name exactly one symbol (a closed "
                                "value holds one), found %d" % len(syms), "symbolValues")
            if syms[0] not in [s for s, _ in feats[fid].symbols]:
                self.refuse(fv, 'symbol "%s" is not a symbol of that feature' % syms[0],
                            "symbolValues")
            if any(v[0] == fid for v in values):
                self.refuse(fv, "two values for one feature")
            values.append((fid, syms[0]))
        return values

    def parse_table(self, table, m):
        defs = table.find("SegmentDefinitions")
        for el in (defs if defs is not None else []):
            if el.tag != "SegmentDefinition":
                continue
            ident = el.get("id")
            self.register(el, ident, "SegmentDefinition")
            self.refuse_inactive(el)
            reps = [(r.text or "") for r in el.findall("Representations/Representation")]
            if not reps:
                self.refuse(el, "no Representation")
            m.phonemes.append(Phoneme(ident, reps, self.feature_values(el, m)))
        null_bdry = [["^0", "*0", "&0", "\u2205"]]
        for el in table.findall("BoundaryDefinitions/BoundaryDefinition"):
            ident = el.get("id")
            self.register(el, ident, "BoundaryDefinition")
            self.refuse_inactive(el)
            reps = [(r.text or "") for r in el.findall("Representations/Representation")]
            # HCLoader adds the null boundary and "." itself to every table.
            if reps in null_bdry or reps == ["."]:
                continue
            if len(reps) != 1 or reps[0] not in ("+", "#"):
                self.refuse(el, 'representation %r is not "+" or "#" (only the '
                                "well-known morpheme and word boundaries)" % ",".join(reps))
            m.boundaries.append((ident, reps[0]))

    def parse_classes(self, lang, m):
        container = lang.find("NaturalClasses")
        self.featureless = set()
        if container is None:
            return
        seg_ids = {p.id for p in m.phonemes}
        for el in container:
            ident = el.get("id")
            if el.tag == "FeatureNaturalClass":
                self.register(el, ident, "FeatureNaturalClass")
                self.refuse_inactive(el)
                if el.findall("FeatureValue"):
                    m.feat_classes.append(FeatClass(ident, _name(el),
                                                    self.feature_values(el, m)))
                else:
                    self.featureless.add(ident)
            elif el.tag == "SegmentNaturalClass":
                self.register(el, ident, "SegmentNaturalClass")
                self.refuse_inactive(el)
                ids = [s.get("segment") for s in el.findall("Segment")]
                for sid in ids:
                    if sid not in seg_ids:
                        self.refuse(el, 'segment "%s" does not name a SegmentDefinition' % sid)
                m.seg_classes.append(SegClass(ident, _name(el), ids))
            else:
                self.refuse(el, "unsupported natural class element")
        abbrevs = {}
        for c in list(m.seg_classes) + list(m.feat_classes):
            a = env_abbreviation(c.name)
            if a in abbrevs:
                self.refuse(container, 'natural classes "%s" and "%s" share the '
                                       'environment abbreviation "%s" (HCLoader '
                                       "resolves an environment class by abbreviation)"
                            % (abbrevs[a], c.id, a))
            abbrevs[a] = c.id

    # -- phonological rules
    def parse_phon_rules(self, lang, stratum, m):
        listed = _split(stratum.get("phonologicalRules"))
        defs = lang.find("PhonologicalRuleDefinitions")
        if defs is None:
            if listed:
                self.refuse(stratum, 'phonologicalRules lists "%s" but there are no '
                                     "PhonologicalRuleDefinitions" % listed[0],
                            "phonologicalRules")
            return
        by_id = {}
        for el in defs:
            if el.tag == "MetathesisRule":
                self.refuse(el, "metathesis rules are not yet imported (flexicon has "
                                "no authoring for PhMetathesisRule)")
            if el.tag != "PhonologicalRule":
                self.refuse(el, "unsupported element")
            ident = el.get("id")
            self.register(el, ident, "PhonologicalRule")
            self.refuse_inactive(el)
            by_id[ident] = self.rewrite_rule(el, ident, m)
        seen = set()
        for ident in listed:
            if ident not in by_id:
                self.refuse(stratum, 'phonologicalRules lists "%s", which is not a '
                                     "defined phonological rule" % ident, "phonologicalRules")
            if ident in seen:
                self.refuse(stratum, 'phonologicalRules lists "%s" twice' % ident,
                            "phonologicalRules")
            seen.add(ident)
        for ident in by_id:
            if ident not in seen:
                self.refuse(defs, 'phonological rule "%s" is defined but not listed in '
                                  "the Stratum's phonologicalRules (HCLoader applies "
                                  "every rule of the project)" % ident)
        m.phon_rules = [by_id[i] for i in listed]

    def variables(self, container, m):
        out = []
        if container is None:
            return out
        feats = {f.id for f in m.features}
        for el in container.findall("VariableFeature"):
            ident = el.get("id")
            fid = el.get("phonologicalFeature")
            if any(v.id == ident for v in out):
                self.refuse(el, 'VariableFeature "%s" is declared twice' % ident)
            if fid not in feats:
                self.refuse(el, 'phonologicalFeature "%s" is not a SymbolicFeature' % fid)
            if any(v.feature_id == fid for v in out):
                self.refuse(el, "two variables on feature %s (the rule holds one "
                                "constraint per feature)" % fid)
            out.append(Variable(ident, el.get("name"), fid))
        return out

    def rewrite_rule(self, el, ident, m):
        order = el.get("multipleApplicationOrder", "leftToRightIterative")
        if order not in ("leftToRightIterative", "rightToLeftIterative", "simultaneous"):
            self.refuse(el, "multipleApplicationOrder %r" % order, "multipleApplicationOrder")
        variables = self.variables(el.find("VariableFeatures"), m)
        seq = el.find("PhoneticInput/PhoneticSequence")
        inp = self.sequence(seq, variables, m, allow_optional=False) if seq is not None else []
        subs = []
        sub_els = el.findall("PhonologicalSubrules/PhonologicalSubrule")
        if not sub_els:
            self.refuse(el, "no PhonologicalSubrule")
        for s in sub_els:
            subs.append(self.phon_subrule(s, variables, m))
        if not inp and all(not s.output for s in subs):
            self.refuse(el, "empty input and no subrule output (HCLoader drops such a rule)")
        return PhonRule(ident, _name(el), order, variables, inp, subs)

    def phon_subrule(self, el, variables, m):
        self.refuse_inactive(el)
        for tag in ("PreviousWord", "NextWord"):
            if el.find(tag) is not None:
                self.refuse(el.find(tag), "a rewrite subrule has no word context "
                                          "(HCLoader.LoadRewriteRule reads none)")
        out_seq = el.find("PhoneticOutput/PhoneticSequence")
        out = self.sequence(out_seq, variables, m, allow_optional=False) if out_seq is not None else []
        left = right = None
        env = el.find("Environment")
        if env is not None:
            left = self.side(env.find("LeftEnvironment"), variables, m, True)
            right = self.side(env.find("RightEnvironment"), variables, m, False)
        pos_ids = [p for p in _split(el.get("requiredPartsOfSpeech"))]
        known = {p for p, _ in m.pos}
        for p in pos_ids:
            if p not in known:
                self.refuse(el, 'requiredPartsOfSpeech names "%s", not a PartOfSpeech' % p,
                            "requiredPartsOfSpeech")
        mprs = {i for i, _ in m.mpr}
        req = _split(el.get("requiredMPRFeatures"))
        exc = _split(el.get("excludedMPRFeatures"))
        for ident in req + exc:
            if ident not in mprs:
                self.refuse(el, 'MPR feature "%s" is not declared' % ident)
        return PhonSubrule(out, left, right, pos_ids, req, exc)

    def side(self, side, variables, m, is_left):
        tmpl = side.find("PhoneticTemplate") if side is not None else None
        if tmpl is None:
            return None
        t = Template(tmpl.get("initialBoundaryCondition") == "true",
                     tmpl.get("finalBoundaryCondition") == "true")
        seq = tmpl.find("PhoneticSequence")
        if seq is not None:
            t.contexts = self.sequence(seq, variables, m, allow_optional=True)
        if (is_left and t.final) or (not is_left and t.initial):
            self.refuse(tmpl, "boundary condition on the wrong side (HCLoader reads "
                              "a left environment's initial and a right one's final "
                              "anchor only)")
        return None if t.is_empty else t

    def sequence(self, seq, variables, m, allow_optional):
        return [self.context(c, variables, m, allow_optional) for c in seq]

    def context(self, el, variables, m, allow_optional):
        seg_ids = {p.id for p in m.phonemes}
        if el.tag == "Segment":
            sid = el.get("segment")
            if sid not in seg_ids:
                self.refuse(el, 'segment "%s" does not name a SegmentDefinition' % sid, "segment")
            return Ctx("seg", seg=sid)
        if el.tag == "BoundaryMarker":
            b = dict(m.boundaries).get(el.get("boundary"))
            if b is None:
                self.refuse(el, 'boundary "%s" does not name a BoundaryDefinition'
                            % el.get("boundary"), "boundary")
            if b != "+":
                self.refuse(el, "a word boundary node (HCLoader reads a word boundary "
                                "only as a rule's first or last context; use the "
                                "template's boundary condition)")
            return Ctx("bdry", bdry="+")
        if el.tag == "SimpleContext":
            ncid = el.get("naturalClass")
            if ncid in self.featureless:
                self.refuse(el, 'natural class "%s" declares no features (it is not '
                                'authored; HCLoader builds its own "Any" class)' % ncid,
                            "naturalClass")
            if ncid not in {c.id for c in m.seg_classes} | {c.id for c in m.feat_classes}:
                self.refuse(el, 'natural class "%s" is not declared' % ncid, "naturalClass")
            plus, minus = [], []
            for a in el.findall("AlphaVariables/AlphaVariable"):
                vid = a.get("variableFeature")
                if all(v.id != vid for v in variables):
                    self.refuse(a, 'variable "%s" is not declared by the rule' % vid)
                if vid in plus or vid in minus:
                    self.refuse(a, 'variable "%s" twice on one context' % vid)
                (minus if a.get("polarity", "plus") == "minus" else plus).append(vid)
            return Ctx("nc", nc=ncid, plus=tuple(plus), minus=tuple(minus))
        if el.tag == "OptionalSegmentSequence":
            self.refuse(el, "an optional or iterated context in a phonological rule "
                            "is not yet imported (flexicon's rule contexts hold "
                            "simple contexts only; iteration exists for affix "
                            "processes)")
        self.refuse(el, "unsupported context element (Segments and nested sequences)")

    # -- morphological rules
    def parse_morph_rules(self, stratum, m):
        defs = stratum.find("MorphologicalRuleDefinitions")
        if defs is None:
            return
        for el in defs:
            if el.tag != "MorphologicalRule":
                self.refuse(el, "only MorphologicalRule is imported (realizational "
                                "and compounding rules are not yet imported)")
            r = self.morph_rule(el, m)
            m.morph_rules[r.id] = r

    def morph_rule(self, el, m):
        ident = el.get("id")
        self.register(el, ident, "MorphologicalRule")
        self.refuse_inactive(el)
        for a, why in (
                ("partial", None),
                ("isCliticRule", "HCLoader never sets it"),
                ("requiredStemName", "stem names are not yet imported"),
                ("requiredSubcategorizedRules", "syntactic rules are not imported"),
                ("outputSubcategorization", "syntactic rules are not imported"),
                ("outputObligatoryFeatures", "head features are not yet imported")):
            v = el.get(a)
            if v is not None and not (a == "partial" and v == "false"):
                self.refuse(el, "%s=%r%s" % (a, v, " (%s)" % why if why else ""), a)
        for tag in ("OutputSubcategorizationOverrides", "OutputHeadFeatures",
                    "OutputFootFeatures", "RequiredHeadFeatures", "RequiredFootFeatures",
                    "Properties"):
            c = el.find(tag)
            if c is not None:
                self.refuse(c, "not yet imported (head and foot features, syntactic "
                               "overrides and properties are not written)")
        limit = (el.get("multipleApplication") or "1").strip()
        if limit != "1":
            self.refuse(el, 'multipleApplication="%s" (HCLoader reads a repeat limit '
                            "only for compounding rules; an affix rule applies once)" % limit,
                        "multipleApplication")
        pos_ids = {p for p, _ in m.pos}
        req = el.get("requiredPartsOfSpeech")
        out = el.get("outputPartOfSpeech") or None
        for attr, v in (("requiredPartsOfSpeech", req), ("outputPartOfSpeech", out)):
            if v is not None and v not in pos_ids:
                self.refuse(el, '%s="%s" is not a PartOfSpeech' % (attr, v), attr)
        subs = [self.subrule(s, ident, m) for s in
                el.findall("MorphologicalSubrules/MorphologicalSubrule")]
        if not subs:
            self.refuse(el, "no MorphologicalSubrule")
        if len({tuple(sorted(s.required_mpr)) for s in subs}) > 1:
            self.refuse(el, "requiredMPRFeatures differ across subrules (FieldWorks' "
                            "FromProdRestrictRC applies to the whole affix)")
        return MorphRule(ident, req, out, (el.findtext("MorphemeId") or None),
                         (el.findtext("Gloss") or None), subs)

    def subrule(self, el, rule_id, m):
        ident = el.get("id")
        self.register(el, ident, "MorphologicalSubrule")
        self.refuse_inactive(el)
        for tag in ("VariableFeatures", "RequiredHeadFeatures", "RequiredFootFeatures",
                    "ExcludedEnvironments", "Properties"):
            c = el.find(tag)
            if c is not None:
                self.refuse(c, "not importable on an affix subrule (FieldWorks has no "
                               "such field HCLoader reads)")
        inp = el.find("MorphologicalInput")
        if inp.get("excludedMPRFeatures") is not None:
            self.refuse(inp, "excludedMPRFeatures", "excludedMPRFeatures")
        req_mpr = _split(inp.get("requiredMPRFeatures"))
        mprs = {i for i, _ in m.mpr}
        for f in req_mpr:
            if f not in mprs:
                self.refuse(inp, 'requiredMPRFeatures names unknown feature "%s"' % f)
        seqs = inp.findall("PhoneticSequence")
        if len(seqs) != 1:
            self.refuse(inp, "MorphologicalInput has %d PhoneticSequence parts (an "
                             "affix process, reduplication or infix, is not yet "
                             "imported)" % len(seqs))
        out = el.find("MorphologicalOutput")
        if out.get("MPRFeatures") is not None:
            self.refuse(out, "MPRFeatures on an affix output (an inflectional affix "
                             "cannot set MPR features in FieldWorks)", "MPRFeatures")
        if out.get("redupMorphType") not in (None, "implicit"):
            self.refuse(out, "redupMorphType", "redupMorphType")
        kids = list(out)
        names = [k.tag for k in kids]
        if names == ["InsertSegments", "CopyFromInput", "InsertSegments"]:
            self.refuse(out, "a circumfix output is not yet imported")
        if names == ["InsertSegments", "CopyFromInput"]:
            prefix, ins = True, kids[0]
        elif names == ["CopyFromInput", "InsertSegments"]:
            prefix, ins = False, kids[1]
        else:
            self.refuse(out, "output shape %s (only InsertSegments+CopyFromInput or "
                             "CopyFromInput+InsertSegments; other outputs are affix "
                             "processes, not yet imported)" % "+".join(names))
        copy = next(k for k in kids if k.tag == "CopyFromInput")
        if copy.get("index") != seqs[0].get("id"):
            self.refuse(copy, 'index="%s" is not the MorphologicalInput\'s own '
                              "PhoneticSequence (an affix copies its whole stem)"
                        % copy.get("index"), "index")
        table = ins.get("characterDefinitionTable")
        if table is not None and table != self.main_table:
            self.refuse(ins, 'characterDefinitionTable="%s" is not the stratum\'s table'
                        % table, "characterDefinitionTable")
        shape = ins.findtext("PhoneticShape") or ""
        form = affix_form(shape, prefix)
        if form is None:
            self.refuse(ins, 'inserted shape "%s" is not one affix form plus the '
                             "morph boundary HCLoader adds at the attaching edge" % shape)
        envs = []
        for e in el.findall("RequiredEnvironments/Environment"):
            envs.append(self.environment(e, m))
        stem = self.stem_pattern(seqs[0], prefix, m)
        if stem is not None:
            if len(envs) > 1:
                self.refuse(el, "a stem pattern with context and several "
                                "RequiredEnvironments")
            if envs:
                o = envs[0]
                if (prefix and (o.right or o.right_anchored)) or \
                        (not prefix and (o.left or o.left_anchored)):
                    self.refuse(el, "the stem pattern carries a context and "
                                    "RequiredEnvironments also has one on that side")
                if prefix:
                    o.right, o.right_anchored = stem.right, stem.right_anchored
                else:
                    o.left, o.left_anchored = stem.left, stem.left_anchored
            else:
                envs.append(stem)
        return Subrule(ident, prefix, shape, req_mpr, envs)

    def stem_pattern(self, seq, prefix, m):
        kids = list(seq)
        if len(kids) == 1 and kids[0].tag == "OptionalSegmentSequence":
            oss = kids[0]
            if oss.get("min") == "1" and oss.get("max") == "-1":
                inner = list(oss)
                if len(inner) != 1 or inner[0].tag != "SimpleContext" or \
                        inner[0].get("naturalClass") not in self.featureless:
                    self.refuse(oss, "the any-stem pattern must wrap one featureless "
                                     "natural class")
                return None

        def any_star(e):
            return (e.tag == "OptionalSegmentSequence" and e.get("min") == "0"
                    and e.get("max") == "-1" and len(e) == 1 and e[0].tag == "SimpleContext"
                    and e[0].get("naturalClass") in self.featureless)

        has_star = bool(kids) and any_star(kids[-1] if prefix else kids[0])
        ctx_nodes = kids[:len(kids) - (1 if has_star else 0)] if prefix \
            else kids[(1 if has_star else 0):]
        if not ctx_nodes:
            self.refuse(seq, "unsupported stem pattern")
        terms = self.env_terms(ctx_nodes, m, strict=True)
        if prefix:
            return Env(right=terms, right_anchored=not has_star)
        return Env(left=terms, left_anchored=not has_star)

    def environment(self, el, m):
        env = Env()
        for side, left in (("LeftEnvironment", True), ("RightEnvironment", False)):
            s = el.find(side)
            if s is None:
                continue
            tmpl = s.find("PhoneticTemplate")
            seq = tmpl.find("PhoneticSequence")
            terms = self.env_terms(list(seq), m, strict=False)
            anchored = tmpl.get("initialBoundaryCondition" if left else
                                "finalBoundaryCondition") == "true"
            if left:
                env.left, env.left_anchored = terms, anchored
            else:
                env.right, env.right_anchored = terms, anchored
        return env

    def env_terms(self, nodes, m, strict):
        seg_ids = {p.id for p in m.phonemes}
        seg_rep = {p.id: p.representations[0] for p in m.phonemes}
        cls_ids = {c.id for c in m.seg_classes}
        terms = []

        def one(el, optional):
            if el.tag == "SimpleContext":
                ncid = el.get("naturalClass")
                if ncid not in cls_ids:
                    self.refuse(el, 'natural class "%s" is not a SegmentNaturalClass '
                                    "(an environment names segment classes)" % ncid,
                                "naturalClass")
                return EnvTerm(nc=ncid, optional=optional)
            if el.tag == "Segment":
                sid = el.get("segment")
                if sid not in seg_ids:
                    self.refuse(el, 'segment "%s" is not declared' % sid, "segment")
                if not env_safe(seg_rep[sid]):
                    self.refuse(el, 'segment "%s" is written %r, which an environment '
                                    "string cannot hold" % (sid, seg_rep[sid]), "segment")
                return EnvTerm(seg=sid, optional=optional)
            self.refuse(el, "unsupported environment element")

        for n in nodes:
            if n.tag == "OptionalSegmentSequence":
                inner = list(n)
                if len(inner) != 1:
                    self.refuse(n, "an environment optional term must wrap one term")
                if strict and (n.get("min") != "0" or n.get("max") != "1"):
                    self.refuse(n, "a stem-pattern optional term must be min=0 max=1")
                terms.append(one(inner[0], True))
            else:
                terms.append(one(n, False))
        return terms

    # -- templates
    def parse_templates(self, stratum, m):
        container = stratum.find("AffixTemplates")
        self.referenced = set()
        if container is None:
            return
        for te in container.findall("AffixTemplate"):
            name = _name(te)
            self.refuse_inactive(te)
            self.register(te, name, "AffixTemplate")
            if te.get("requiredSubcategorizedRules") is not None:
                self.refuse(te, "requiredSubcategorizedRules", "requiredSubcategorizedRules")
            pos = te.get("requiredPartsOfSpeech")
            if pos is None or len(_split(pos)) != 1 or _split(pos)[0] not in {p for p, _ in m.pos}:
                self.refuse(te, "requiredPartsOfSpeech must name exactly one declared "
                                "PartOfSpeech (a template belongs to one category)",
                            "requiredPartsOfSpeech")
            slots = []
            for se in te.findall("Slot"):
                sname = _name(se)
                self.refuse_inactive(se)
                self.register(se, sname, "Slot")
                rids = _split(se.get("morphologicalRules"))
                if not rids:
                    self.refuse(se, "a slot with no morphologicalRules has no rule to "
                                    "read its direction from")
                for rid in rids:
                    if rid not in m.morph_rules:
                        self.refuse(se, 'references unknown MorphologicalRule "%s"' % rid,
                                    "morphologicalRules")
                    self.referenced.add(rid)
                dirs = {m.morph_rules[r].subrules[0].prefix for r in rids}
                if len(dirs) > 1:
                    self.refuse(se, "mixes prefix and suffix rules")
                slots.append(Slot(sname, se.get("optional") == "true", dirs.pop(), rids))
            m.templates.append(Template_(name, _split(pos)[0], slots))

    def classify_rules(self, stratum, m):
        listed = _split(stratum.get("morphologicalRules"))
        order = stratum.get("morphologicalRuleOrder")
        for rid, rule in m.morph_rules.items():
            if rid in self.referenced:
                continue
            if rid not in listed:
                self.refuse(stratum, 'rule "%s" is in no template slot and not listed '
                                     "in the Stratum's morphologicalRules (FieldWorks "
                                     "applies every derivational affix, so a rule no "
                                     "stratum lists cannot be authored)" % rid)
            if order not in (None, "unordered"):
                self.refuse(stratum, 'unslotted rule "%s" in a stratum with '
                                     'morphologicalRuleOrder="%s" (FieldWorks\' '
                                     "Morphology stratum is unordered)" % (rid, order),
                            "morphologicalRuleOrder")
            if not rule.required_pos:
                self.refuse(stratum, 'derivational rule "%s" has no requiredPartsOfSpeech '
                                     "(flexicon's MSA.CreateDerivAff needs the input "
                                     "category)" % rule.id)
            rule.derivational = True
        for rule in m.morph_rules.values():
            if not rule.derivational and rule.output_pos and \
                    rule.required_pos != rule.output_pos:
                self.refuse(stratum, 'slot rule "%s": requiredPartsOfSpeech != '
                                     "outputPartOfSpeech (an inflectional affix cannot "
                                     "change the category)" % rule.id)

    # -- lexical entries
    def parse_entries(self, stratum, m):
        container = stratum.find("LexicalEntries")
        if container is None:
            return
        pos_ids = {p for p, _ in m.pos}
        mprs = {i for i, _ in m.mpr}
        for el in container.findall("LexicalEntry"):
            ident = el.get("id")
            self.register(el, ident, "LexicalEntry")
            self.refuse_inactive(el)
            for a, why in (("partial", None), ("family", "families"),
                           ("subcategorizations", "syntactic rules"),
                           ("obligatoryHeadFeatures", "head features"),
                           ("obligatoryFootFeatures", "foot features"),
                           ("morphologicalRules", None)):
                v = el.get(a)
                if v is not None and not (a == "partial" and v == "false"):
                    self.refuse(el, "%s=%r" % (a, v), a)
            pos = el.get("partOfSpeech")
            if pos is not None and pos not in pos_ids:
                self.refuse(el, 'partOfSpeech="%s" is not a PartOfSpeech' % pos, "partOfSpeech")
            mpr_ids = _split(el.get("ruleFeatures"))
            for f in mpr_ids:
                if f not in mprs:
                    self.refuse(el, 'ruleFeatures names unknown feature "%s"' % f, "ruleFeatures")
            for tag in ("AssignedHeadFeatures", "AssignedFootFeatures", "Properties"):
                c = el.find(tag)
                if c is not None:
                    self.refuse(c, "not yet imported")
            allos = []
            for ae in el.findall("Allomorphs/Allomorph"):
                aid = ae.get("id")
                self.register(ae, aid, "Allomorph")
                self.refuse_inactive(ae)
                if ae.get("stemName") is not None:
                    self.refuse(ae, "stemName (stem names are not yet imported)", "stemName")
                if ae.get("isBound") == "true":
                    self.refuse(ae, 'isBound="true" (FieldWorks has no bound-root flag '
                                    "on an allomorph HCLoader reads)", "isBound")
                for tag in ("ExcludedEnvironments", "Properties"):
                    c = ae.find(tag)
                    if c is not None:
                        self.refuse(c, "not importable (HCLoader writes no excluded "
                                       "environment or allomorph property)")
                shape = ae.findtext("PhoneticShape") or ""
                envs = [self.environment(e, m)
                        for e in ae.findall("RequiredEnvironments/Environment")]
                allos.append(Allomorph(aid, shape, envs))
            if not allos:
                self.refuse(el, "no Allomorph")
            m.entries.append(Entry(ident, pos, el.findtext("MorphemeId") or None,
                                   el.findtext("Gloss") or None, allos, mpr_ids))

    # -- co-occurrence
    def parse_cooccurrence(self, lang, m):
        morph_ids = set(m.morph_rules) | {e.id for e in m.entries}
        allo_ids = {s.id for r in m.morph_rules.values() for s in r.subrules} | \
            {a.id for e in m.entries for a in e.allomorphs}
        for tag, child, pa, oa, ids, is_allo, out in (
                ("MorphemeCoOccurrenceRules", "MorphemeCoOccurrenceRule",
                 "primaryMorpheme", "otherMorphemes", morph_ids, False, m.morpheme_co),
                ("AllomorphCoOccurrenceRules", "AllomorphCoOccurrenceRule",
                 "primaryAllomorph", "otherAllomorphs", allo_ids, True, m.allomorph_co)):
            c = lang.find(tag)
            if c is None:
                continue
            for el in c:
                if el.tag != child:
                    self.refuse(el, "unsupported element")
                if (el.get("type") or "exclude") != "exclude":
                    self.refuse(el, 'type="%s" (HCLoader builds exclude constraints '
                                    "only)" % el.get("type"), "type")
                adj = el.get("adjacency") or "anywhere"
                if adj not in ADJACENCY:
                    self.refuse(el, 'adjacency="%s"' % adj, "adjacency")
                primary = el.get(pa)
                others = _split(el.get(oa))
                for i in [primary] + others:
                    if i not in ids:
                        self.refuse(el, 'names unknown id "%s"' % i)
                active = el.get("isActive") != "no"
                if not active:
                    m.unmapped.append(
                        '%s: isActive="no" is imported as a Disabled prohibition, which '
                        "HCLoader skips, so it is invisible in the projection"
                        % self.w.path(el))
                out.append(CoOccurrence(primary, others, adj, active, is_allo))


ADJACENCY = {"anywhere": 0, "somewhereToLeft": 1, "somewhereToRight": 2,
             "adjacentToLeft": 3, "adjacentToRight": 4}

_RESERVED = "_#[]()"


def env_abbreviation(name):
    """The abbreviation a natural class is authored with: environment text splits
    on '_', '#', '[' and '(' (HCLoader.SplitEnvironment/TokenizeContext)."""
    return "".join("-" if c in _RESERVED else c for c in name)


def env_safe(rep):
    return bool(rep) and not any(c in _RESERVED or c == " " for c in rep)


def affix_form(shape, prefix):
    """The form to author for an inserted shape: HCLoader adds the morph boundary
    at the attaching edge (a trailing '+' for a prefix, leading for a suffix), so
    the fixture's own one is stripped; any other '+' or an empty core is refused."""
    core = shape or ""
    if prefix and core.endswith("+"):
        core = core[:-1]
    elif not prefix and core.startswith("+"):
        core = core[1:]
    if "+" in core or not core:
        return None
    return core


def parse_grammar(path):
    """Parse and validate a HermitCrabInput file; returns a ``GrammarModel``."""
    try:
        text = open(path, "r", encoding="utf-8").read()
    except OSError as e:
        raise HermitCrabImportRefusal(str(path), "cannot read the file: %s" % e)
    # The DTD is not fetched or enforced: strip the DOCTYPE the way DtdProcessing.Ignore does.
    text = re.sub(r"<!DOCTYPE[^>\[]*(\[[^\]]*\])?\s*>", "", text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise HermitCrabImportRefusal(str(path), "not well-formed XML: %s" % e)
    if root.tag != "HermitCrabInput":
        raise HermitCrabImportRefusal(root.tag, "root element is not HermitCrabInput (unsupported)")
    return _Parser(root).parse()


__all__ = ["HermitCrabImportRefusal", "GrammarModel", "parse_grammar",
           "affix_form", "env_abbreviation"]
