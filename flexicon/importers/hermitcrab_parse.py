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

from flexicon.code.Shared.string_utils import normalize_match_key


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
class HeadFeature:
    """A head feature of the syntactic feature system (``Language/HeadFeatures``): a
    closed feature with symbols, or a complex feature whose value is a nested structure."""
    id: str
    name: str
    symbols: list          # [(symbol_id, text)]; empty for a complex feature
    complex: bool = False


@dataclass
class StemNameDef:
    """``Language/StemNames/StemName``: owned by one part of speech, one region each
    ``Region/AssignedHeadFeatures``. A feature structure (``fs``) is a list of
    ``(feature_id, value)``, the value a symbol id or, for a complex feature, a nested list."""
    id: str
    name: str
    pos_id: str
    regions: list          # [fs]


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
class ProcPart:
    """One input part of an affix process (one PhoneticSequence of the input)."""
    kind: str              # any | ctx | seq | iter
    items: tuple = ()      # the Ctx elements: one for ctx and iter, several for seq
    min: int = 0
    max: int = -1


@dataclass
class ProcAction:
    """One output action of an affix process."""
    kind: str              # copy | insert | insertnc | modify
    index: int = None      # copy, modify: the input part (0-based)
    items: tuple = ()      # insert: ("seg", segment id) or ("bdry", "+")
    nc: str = None         # insertnc, modify: the natural class id


@dataclass
class Process:
    inputs: list
    outputs: list
    redup: str = "implicit"   # MorphologicalOutput@redupMorphType


@dataclass
class Subrule:
    id: str
    prefix: bool           # None for an affix process whose direction the grammar does not give
    shape: str
    required_mpr: list
    environments: list
    process: Process = None
    required_head: list = field(default_factory=list)   # RequiredHeadFeatures fs (affix allomorph)
    required_classes: list = field(default_factory=list)  # inflection classes the allomorph needs
    out_mpr: list = field(default_factory=list)           # MorphologicalOutput MPRFeatures


@dataclass
class MorphRule:
    id: str
    required_pos: str
    output_pos: str
    morpheme_id: str
    gloss: str
    subrules: list
    derivational: bool = False
    name: str = None
    required_head: list = field(default_factory=list)   # RequiredHeadFeatures fs
    output_head: list = field(default_factory=list)     # OutputHeadFeatures fs
    required_stem_name: str = None                      # requiredStemName id

    @property
    def is_process(self):
        return any(s.process is not None for s in self.subrules)

    @property
    def direction(self):
        """True for a prefix, False for a suffix, None when the subrules give none."""
        known = {s.prefix for s in self.subrules if s.prefix is not None}
        return known.pop() if len(known) == 1 else None


@dataclass
class CompoundRule:
    """A compound rule as FieldWorks holds it (``IMoEndoCompound`` / ``IMoExoCompound``).

    ``ids`` are the grammar rule ids it stands for: one for an endocentric rule, two for an
    exocentric one (HCLoader reads an ``IMoExoCompound`` as two ``CompoundingRule``s of the same
    name, HCLoader.cs 1997-2049). Parts of speech and exception features are keyed by the
    FieldWorks side, left or right member, not by head and non-head."""
    ids: list
    name: str
    exo: bool
    head_last: bool            # endocentric: the head is the right-hand member
    left_pos: str = None
    right_pos: str = None
    result_pos: str = None     # the overriding MSA (endo) or the to-MSA (exo)
    left_mpr: list = field(default_factory=list)
    right_mpr: list = field(default_factory=list)
    out_class: str = None      # the output MSA's inflection class (an MPR feature id, cs 1949-1950)
    max_apps: int = 1          # endocentric only (HCLoader.cs 1944)
    active: bool = True
    boundary: bool = False     # the grammar spelled the "+" HCLoader writes between the members

    @property
    def id(self):
        return self.ids[0]


@dataclass
class _RawCompound:
    """One grammar.xml ``CompoundingRule``, before endocentric / exocentric pairing."""
    id: str
    el: object
    name: str
    head_pos: str
    nonhead_pos: str
    out_pos: str
    head_mpr: list
    nonhead_mpr: list
    head_last: bool
    cap: int
    active: bool
    boundary: bool
    out_class: str = None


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
    stem_name: str = None       # stemName id


@dataclass
class Entry:
    id: str
    pos_id: str
    morpheme_id: str
    gloss: str
    allomorphs: list
    mpr_ids: list
    assigned_head: list = field(default_factory=list)   # AssignedHeadFeatures fs
    infl_class: str = None                               # the stem MSA's inflection class (an MPR id)


@dataclass
class CoOccurrence:
    primary: str
    others: list
    adjacency: str
    active: bool
    allomorph: bool


MPR_GROUPS = {"inflClasses": ("class", "any"), "exceptionFeatures": ("exception", "all"),
              "lexEntryInflTypes": ("infltype", "all")}
MPR_KIND_NAME = {"exception": "an exception feature", "class": "an inflection class",
                 "infltype": "an inflectional variant type (LexEntryInflType)"}
# Why HCLoader cannot read a kind of feature back at a place, by (kind, place).
_VARIANT_WHY = ("HCLoader gives such a feature to an entry only for a variant entry of that "
                "type (HCLoader.cs 782-795, with glosses from the type) and to a rule only "
                "through the slots the type names (1751-1832); the importer authors neither")
MPR_WHY = {
    ("infltype", "ruleFeatures"): _VARIANT_WHY,
    ("infltype", "requiredMPRFeatures"): _VARIANT_WHY,
    ("infltype", "excludedMPRFeatures"): _VARIANT_WHY,
    ("infltype", "MPRFeatures"): _VARIANT_WHY,
    ("infltype", "compound"): _VARIANT_WHY,
    ("infltype", "phonological"): (
        "HCLoader.LoadMprFeatures (cs 2659-2670) reads a rule feature only when its item is "
        "an inflection class or a plain possibility, so a variant type is dropped"),
    ("exception", "compound-output"): (
        "HCLoader writes a compound's output feature only from the output MSA's inflection "
        "class (cs 1949-1950, 2011, 2038), never an exception feature"),
    ("infltype", "compound-output"): _VARIANT_WHY,
    ("class", "compound"): ("a compound member's restrictions are ProdRestrict possibilities "
                            "(cs 1963-1968), never inflection classes"),
    ("class", "excludedMPRFeatures"): (
        "HCLoader writes an affix's excluded features only from the slots of a variant type "
        "(cs 1751-1777)"),
    ("exception", "excludedMPRFeatures"): (
        "HCLoader writes an affix's excluded features only from the slots of a variant type "
        "(cs 1751-1777)"),
    ("exception", "MPRFeatures"): (
        "an affix's output features come only from a derivational MSA's ToProdRestrict "
        "(cs 1007), which the importer does not write"),
    ("class", "MPRFeatures"): (
        "an affix's output class comes only from a derivational MSA's ToInflectionClass "
        "(cs 1002-1004), which flexicon cannot set"),
}


@dataclass
class GrammarModel:
    name: str = None
    pos: list = field(default_factory=list)          # [(id, name)]
    features: list = field(default_factory=list)
    head_features: list = field(default_factory=list)
    stem_names: list = field(default_factory=list)
    phonemes: list = field(default_factory=list)
    boundaries: list = field(default_factory=list)   # [(id, "+" | "#")]
    seg_classes: list = field(default_factory=list)
    feat_classes: list = field(default_factory=list)
    mpr: list = field(default_factory=list)          # [(id, text)]
    mpr_kind: dict = field(default_factory=dict)     # id -> "exception" | "class" | "infltype"
    class_pos: dict = field(default_factory=dict)    # class id -> id of the part of speech owning it
    phon_rules: list = field(default_factory=list)
    morph_rules: dict = field(default_factory=dict)
    compound_rules: list = field(default_factory=list)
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
    ("CompoundingRule", "blockable"): (
        "true", "HCLoader never sets blockable (a projected project always has "
                "the default)"),
}

# isActive="no" is refused on every element except these: the importer maps a
# co-occurrence rule's and a compound rule's inactivity to FieldWorks' Disabled flag
# (HCLoader skips a disabled compound rule, HCLoader.cs 254).
_INACTIVE_MAPPED = ("MorphemeCoOccurrenceRule", "AllomorphCoOccurrenceRule",
                    "CompoundingRule")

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
        self.rule_els = {}
        self.compound_els = {}
        self.null_boundaries = set()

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
        self.parse_pos(lang, m)
        self.parse_head_features(lang, m)
        self.parse_stem_names(lang, m)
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
        self.assign_class_owners(m)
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

    # -- head features (HCLoader.LoadFeatureSystem over MsFeatureSystemOA, cs 2699-2713)
    def parse_head_features(self, lang, m):
        el = lang.find("HeadFeatures")
        if el is None:
            return
        names = {}
        for f in el:
            if f.tag not in ("SymbolicFeature", "ComplexFeature"):
                self.refuse(f, "unsupported head feature element")
            ident = f.get("id")
            self.register(f, ident, f.tag)
            self.refuse_inactive(f)
            name = _name(f)
            if not name:
                self.refuse(f, "empty Name")
            if name.lower() in names:
                self.refuse(f, 'head feature name "%s" is already used by "%s" (a feature '
                               "system names its features uniquely)" % (name, names[name.lower()]))
            names[name.lower()] = ident
            if f.tag == "ComplexFeature":
                m.head_features.append(HeadFeature(ident, name, [], True))
                continue
            if f.get("defaultSymbol") is not None:
                self.refuse(f, "defaultSymbol (a closed feature has no default "
                               "value and HCLoader ignores one)", "defaultSymbol")
            symbols = []
            for sym in f.findall("Symbols/Symbol"):
                sid = sym.get("id")
                self.register(sym, sid, "Symbol")
                text = (sym.text or "").strip()
                if not text:
                    self.refuse(sym, "empty symbol text")
                if text in [t for _, t in symbols]:
                    self.refuse(sym, 'symbol text "%s" is used twice in one feature' % text)
                symbols.append((sid, text))
            if not symbols:
                self.refuse(f, "no Symbol elements")
            m.head_features.append(HeadFeature(ident, name, symbols))

    def head_fs(self, parent, m):
        """The ``FeatureValue`` children of ``parent`` as a head feature structure: a
        list of ``(feature id, symbol id | nested list)``. A closed value holds exactly
        one symbol and a complex one a nested structure (``IFsClosedValue`` /
        ``IFsComplexValue``, read back by ``HCLoader.LoadFeatureStruct``, cs 2549-2578)."""
        feats = {f.id: f for f in m.head_features}
        if parent.find("FeatureValue") is None:
            self.refuse(parent, "no FeatureValue (an empty structure assigns nothing, and "
                                "HCLoader ignores one)")
        return self._head_fs(parent.findall("FeatureValue"), feats)

    def _head_fs(self, nodes, feats):
        out, seen = [], set()
        for fv in nodes:
            fid = fv.get("feature")
            if fid not in feats:
                self.refuse(fv, 'feature="%s" is not a head feature (a head feature '
                                "structure names HeadFeatures)" % fid, "feature")
            if fid in seen:
                self.refuse(fv, "two values for one feature")
            seen.add(fid)
            feat = feats[fid]
            syms = _split(fv.get("symbolValues"))
            if feat.complex:
                kids = fv.findall("FeatureValue")
                if syms or not kids:
                    self.refuse(fv, "a complex feature takes nested FeatureValues and no "
                                    "symbolValues")
                out.append((fid, self._head_fs(kids, feats)))
                continue
            if len(fv):
                self.refuse(fv, "nested FeatureValue on a symbolic feature")
            if len(syms) != 1:
                self.refuse(fv, "symbolValues must name exactly one symbol (a closed "
                                "value holds one), found %d" % len(syms), "symbolValues")
            if syms[0] not in [sid for sid, _ in feat.symbols]:
                self.refuse(fv, 'symbol "%s" is not a symbol of that feature' % syms[0],
                            "symbolValues")
            out.append((fid, syms[0]))
        return out

    # -- stem names (HCLoader.cs 219-236)
    def parse_stem_names(self, lang, m):
        container = lang.find("StemNames")
        if container is None:
            return
        pos_ids = {p for p, _ in m.pos}
        for el in container:
            if el.tag != "StemName":
                self.refuse(el, "unsupported element")
            ident = el.get("id")
            self.register(el, ident, "StemName")
            name = _name(el)
            if not name:
                self.refuse(el, "empty Name")
            poses = _split(el.get("partsOfSpeech"))
            if len(poses) != 1:
                self.refuse(el, "a stem name belongs to one part of speech in FieldWorks "
                                "(IPartOfSpeech.StemNamesOC), found %d" % len(poses),
                            "partsOfSpeech")
            if poses[0] not in pos_ids:
                self.refuse(el, 'partsOfSpeech="%s" is not a PartOfSpeech' % poses[0],
                            "partsOfSpeech")
            regions = []
            for r in el.findall("Regions/Region"):
                if r.find("AssignedFootFeatures") is not None:
                    self.refuse(r.find("AssignedFootFeatures"),
                                "foot features have no FieldWorks counterpart")
                head = r.find("AssignedHeadFeatures")
                if head is None:
                    self.refuse(r, "a region with no AssignedHeadFeatures (HCLoader drops "
                                   "empty regions, cs 223)")
                regions.append(self.head_fs(head, m))
            if not regions:
                self.refuse(el, "no Region (HCLoader drops a stem name with no region, "
                                "cs 231)")
            m.stem_names.append(StemNameDef(ident, name, poses[0], regions))

    def parse_mpr(self, lang, m):
        """MPR features and the three groups HCLoader builds (HCLoader.cs 181-205): the
        ``inflClasses`` Any group of every inflection class of every part of speech, the
        ``exceptionFeatures`` All group of every exception feature (ProdRestrict possibility)
        and the ``lexEntryInflTypes`` All group of every LexEntryInflType (variant type of an
        inflected form). A group names the FieldWorks object each of its features comes from,
        so each feature is authored as that object; a feature in no group, a group HCLoader
        never builds, or a group of another match type cannot come from a project."""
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
        names = set()
        for g in container.findall("MorphologicalPhonologicalRuleFeatureGroup"):
            gname = _name(g)
            if gname not in MPR_GROUPS:
                self.refuse(g, 'group "%s" is not importable: HCLoader builds only the groups '
                               "inflClasses, exceptionFeatures and lexEntryInflTypes "
                               "(HCLoader.cs 181-205)" % gname)
            kind, match = MPR_GROUPS[gname]
            if (g.get("matchType") or "any") != match:           # the DTD default is "any"
                self.refuse(g, "matchType %r on group %s (HCLoader builds it as %s, cs %s)"
                            % (g.get("matchType") or "any", gname, match.upper(),
                               {"inflClasses": "181", "exceptionFeatures": "192",
                                "lexEntryInflTypes": "201"}[gname]), "matchType")
            if gname in names:
                self.refuse(g, 'group "%s" appears twice (HCLoader builds each once)' % gname)
            names.add(gname)
            if g.get("outputType") not in (None, "overwrite"):
                self.refuse(g, "outputType %r (HCLoader groups overwrite)"
                            % g.get("outputType"), "outputType")
            members = _split(g.get("features"))
            if not members:
                self.refuse(g, "names no features (HCLoader adds a group only when it has "
                               "a feature)")
            for mem in members:
                if mem not in ids:
                    self.refuse(g, 'features names unknown feature "%s"' % mem)
                if mem in grouped:
                    self.refuse(g, 'feature "%s" is already in group "%s"' % (mem, grouped[mem]))
                grouped[mem] = gname
                m.mpr_kind[mem] = kind
        for ident, text in m.mpr:
            if ident not in grouped:
                self.refuse(container, 'MPR feature "%s" is in no group (HCLoader puts every '
                                       "feature in inflClasses, exceptionFeatures or "
                                       "lexEntryInflTypes)" % ident)

    def mpr_split(self, el, ids, where, m, allow, place=None):
        """``ids`` (MPR feature ids) split by kind into (exceptions, classes); a kind not in
        ``allow`` is refused, naming the kind and why HCLoader cannot read it back there."""
        out = {"exception": [], "class": [], "infltype": []}
        for f in ids:
            k = m.mpr_kind[f]
            if k not in allow:
                self.refuse(el, 'MPR feature "%s" is %s: %s' % (
                    f, MPR_KIND_NAME[k], MPR_WHY[(k, place or where)]), where)
            out[k].append(f)
        return out["exception"], out["class"]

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
            if reps in null_bdry:
                self.null_boundaries.add(ident)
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
        for attr, ids in (("requiredMPRFeatures", req), ("excludedMPRFeatures", exc)):
            self.mpr_split(el, ids, attr, m, ("exception", "class"), "phonological")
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
        raw = []
        for el in defs:
            if el.tag == "CompoundingRule":
                raw.append(self.compound_rule(el, m))
                self.compound_els[el.get("id")] = el
                continue
            if el.tag != "MorphologicalRule":
                self.refuse(el, "only MorphologicalRule and CompoundingRule are imported "
                                "(realizational rules are not yet imported)")
            r = self.morph_rule(el, m)
            m.morph_rules[r.id] = r
        for c in self.pair_compounds(raw):
            m.compound_rules.append(c)
            if not c.active:
                m.unmapped.append(
                    '%s: isActive="no" is imported as a Disabled compound rule, which '
                    "HCLoader skips (HCLoader.cs 254), so it is invisible in the projection"
                    % self.w.path(self.compound_els[c.id]))

    # -- compound rules (HCLoader.LoadEndoCompoundingRule / LoadExoCompoundingRule,
    #    HCLoader.cs 1891-2049)
    def compound_rule(self, el, m):
        """One ``CompoundingRule``, checked against what HCLoader can read back.

        HCLoader never reads the grammar's subrule: it builds one subrule of its own, head
        and non-head each ``Any+``, output the two members in order with one ``+`` boundary
        between (1947-1959). So the subrule must be exactly that shape, and the only
        choice it carries is the order (head last or first)."""
        ident = el.get("id")
        self.register(el, ident, "CompoundingRule")
        pos_ids = {p for p, _ in m.pos}
        mprs = {i for i, _ in m.mpr}
        for a, why in (
                ("headSubcategorizedRules", "syntactic rules are not imported"),
                ("nonHeadSubcategorizedRules", "syntactic rules are not imported"),
                ("outputSubcategorization", "syntactic rules are not imported"),
                ("outputProdRestrictionsMprFeatures",
                 "HCLoader sets no output production restriction (1947-1960; "
                 "fieldworks-cannot-say row 10)"),
                ("outputObligatoryFeatures", "HCLoader reads no obligatory features")):
            if el.get(a) is not None:
                self.refuse(el, "%s=%r (%s)" % (a, el.get(a), why), a)
        for tag, why in (
                ("OutputSubcategorizationOverrides", "syntactic rules are not imported"),
                ("OutputFootFeatures", "foot features have no FieldWorks counterpart"),
                ("HeadRequiredFootFeatures", "foot features have no FieldWorks counterpart"),
                ("NonHeadRequiredFootFeatures", "foot features have no FieldWorks counterpart"),
                ("OutputHeadFeatures", "HCLoader reads the output of a compound from its "
                                       "part of speech alone (1923-1924, 1982-1983; "
                                       "fieldworks-cannot-say row 24)"),
                ("HeadRequiredHeadFeatures", "HCLoader selects a compound member by part of "
                                             "speech and exception features alone "
                                             "(1897-1921, 1973-1981; fieldworks-cannot-say "
                                             "row 24)"),
                ("NonHeadRequiredHeadFeatures", "HCLoader selects a compound member by part "
                                                "of speech and exception features alone "
                                                "(1897-1921, 1973-1981; fieldworks-cannot-say "
                                                "row 24)")):
            c = el.find(tag)
            if c is not None:
                self.refuse(c, "not importable (%s)" % why)
        poses = {}
        for attr, tag in (("headPartsOfSpeech", "head"), ("nonHeadPartsOfSpeech", "non-head"),
                          ("outputPartOfSpeech", "output")):
            ids = _split(el.get(attr))
            if len(ids) > 1:
                self.refuse(el, "%s names %d parts of speech (an IMoStemMsa holds one "
                                "PartOfSpeechRA, read at 1899-1913, 1974-1983)"
                            % (attr, len(ids)), attr)
            if ids and ids[0] not in pos_ids:
                self.refuse(el, '%s="%s" is not a PartOfSpeech' % (attr, ids[0]), attr)
            poses[tag] = ids[0] if ids else None
        restr = {}
        for attr, tag in (("headProdRestrictionsMprFeatures", "head"),
                          ("nonHeadProdRestrictionsMprFeatures", "non-head")):
            ids = _split(el.get(attr))
            for f in ids:
                if f not in mprs:
                    self.refuse(el, '%s names unknown feature "%s"' % (attr, f), attr)
            self.mpr_split(el, ids, attr, m, ("exception",), "compound")
            if len(set(ids)) != len(ids):
                self.refuse(el, "%s repeats a feature" % attr, attr)
            restr[tag] = ids
        cap = (el.get("multipleApplication") or "1").strip()
        if cap not in tuple("0123456789"):
            self.refuse(el, 'multipleApplication="%s" is not 0 to 9' % cap,
                        "multipleApplication")
        subs = el.findall("CompoundingSubrules/CompoundingSubrule")
        if len(subs) != 1:
            self.refuse(el, "%d CompoundingSubrule elements (HCLoader builds exactly one "
                            "subrule for a compound rule, 1947-1959)" % len(subs))
        sub = subs[0]
        self.refuse_inactive_sub(sub)
        head_head, boundary, out_class = self.compound_subrule(sub, m)
        if out_class is not None and poses["output"] is None:
            self.refuse(sub.find("MorphologicalOutput"),
                        "an output inflection class with no outputPartOfSpeech (HCLoader "
                        "reads the class from the output MSA, which needs a part of speech "
                        "to be authored, 1923-1950)", "MPRFeatures")
        return _RawCompound(ident, el, _name(el), poses["head"], poses["non-head"],
                            poses["output"], restr["head"], restr["non-head"],
                            head_head, int(cap), el.get("isActive") != "no", boundary,
                            out_class)

    def refuse_inactive_sub(self, sub):
        if sub.get("isActive") == "no":
            self.refuse(sub, 'isActive="no" cannot be imported (a compound rule has no '
                             "subrule flag; HCLoader reads none)")

    def strip_null_runs(self, m, kids):
        """HCLoader's own grammar.xml wraps each member in PrefixNull / SuffixNull (cs 2330-2346):
        a first optional run (min 0, max unbounded) of the null boundary then the morpheme
        boundary, a last one of the morpheme boundary then the null boundary. Those two, at
        those places, are dropped; any other optional boundary run stays and is refused."""
        plus = {i for i, rep in m.boundaries if rep == "+"}

        def run(k, first, second):
            ms = list(k)
            return (k.tag == "OptionalSegmentSequence"
                    and (k.get("min"), k.get("max")) == ("0", "-1") and len(ms) == 2
                    and all(x.tag == "BoundaryMarker" for x in ms)
                    and ms[0].get("boundary") in first and ms[1].get("boundary") in second)
        if kids and run(kids[0], self.null_boundaries, plus):
            kids = kids[1:]
        if kids and run(kids[-1], plus, self.null_boundaries):
            kids = kids[:-1]
        return kids

    def compound_subrule(self, sub, m):
        """Validate a compound subrule; returns ``(head_last, boundary)``."""
        if sub.find("VariableFeatures") is not None:
            self.refuse(sub.find("VariableFeatures"), "alpha variables on a compound "
                                                     "subrule (HCLoader builds none)")
        seq_ids = {}
        for tag, side in (("HeadMorphologicalInput", "head"),
                          ("NonHeadMorphologicalInput", "non-head")):
            inp = sub.find(tag)
            for a in ("requiredMPRFeatures", "excludedMPRFeatures"):
                if inp.get(a) is not None:
                    self.refuse(inp, "%s on the compound %s (HCLoader sets no head-input "
                                     "MPR feature, 1947-1959; fieldworks-cannot-say "
                                     "row 10)" % (a, side), a)
            seqs = inp.findall("PhoneticSequence")
            if len(seqs) != 1:
                self.refuse(inp, "%d PhoneticSequence elements (HCLoader's member pattern "
                                 "is one Any+ run)" % len(seqs))
            kids = self.strip_null_runs(m, list(seqs[0]))
            ok = (len(kids) == 1 and kids[0].tag == "OptionalSegmentSequence"
                  and kids[0].get("min") == "1" and kids[0].get("max") == "-1"
                  and len(kids[0]) == 1 and kids[0][0].tag == "SimpleContext"
                  and kids[0][0].get("naturalClass") in self.featureless
                  and not kids[0][0].findall("AlphaVariables/AlphaVariable"))
            if not ok:
                self.refuse(seqs[0], "the compound %s member must be one featureless "
                                     "any-segment run of one or more (HCLoader writes "
                                     "AnyPlus for both members, 1923-1931 and 1947-1948)"
                            % side)
            seq_ids[side] = seqs[0].get("id")
        if seq_ids["head"] is None or seq_ids["non-head"] is None or \
                seq_ids["head"] == seq_ids["non-head"]:
            self.refuse(sub, "the head and non-head PhoneticSequence need two distinct ids "
                             "for the output to name them")
        out = sub.find("MorphologicalOutput")
        out_class = None
        if out.get("MPRFeatures") is not None:
            # HCLoader writes one only from the result MSA's inflection class (1949-1950,
            # 2011, 2038): exactly one feature, an inflection class.
            ids = _split(out.get("MPRFeatures"))
            for f in ids:
                if f not in m.mpr_kind:
                    self.refuse(out, 'MPRFeatures names unknown feature "%s"' % f, "MPRFeatures")
            _exc, classes = self.mpr_split(out, ids, "MPRFeatures", m, ("class",), "compound-output")
            if len(classes) != 1:
                self.refuse(out, "MPRFeatures on a compound output names %d features (HCLoader "
                                 "writes the one inflection class of the output MSA, 1949-1950)"
                            % len(classes), "MPRFeatures")
            out_class = classes[0]
        if out.get("redupMorphType") is not None:
            self.refuse(out, "redupMorphType on a compound output", "redupMorphType")
        kids = list(out)
        names = [k.tag for k in kids]
        if names not in (["CopyFromInput", "CopyFromInput"],
                         ["CopyFromInput", "InsertSegments", "CopyFromInput"]):
            self.refuse(out, "a compound output must be the two members in order with at "
                             "most one '+' between them (HCLoader writes exactly head, '+', "
                             "non-head or non-head, '+', head, 1955-1957; "
                             "fieldworks-cannot-say row 30)")
        boundary = len(kids) == 3
        if boundary:
            ins = kids[1]
            shape = (ins.findtext("PhoneticShape") or "").strip()
            if shape != "+":
                self.refuse(ins, 'inserted shape "%s" between the members (HCLoader writes '
                                 "only the '+' morpheme boundary there; "
                                 "fieldworks-cannot-say row 30)" % shape)
            if ins.get("characterDefinitionTable") not in (None, self.main_table):
                self.refuse(ins, "characterDefinitionTable is not the stratum's table",
                            "characterDefinitionTable")
        copies = [k.get("index") for k in kids if k.tag == "CopyFromInput"]
        if sorted(copies) != sorted([seq_ids["head"], seq_ids["non-head"]]) or \
                len(set(copies)) != 2:
            self.refuse(out, "the output must copy the head member once and the non-head "
                             "member once (CopyFromInput@index names each input "
                             "PhoneticSequence)")
        return copies[0] == seq_ids["non-head"], boundary, out_class

    def pair_compounds(self, raw):
        """Raw rules to ``CompoundRule``s. FieldWorks writes an exocentric rule as two
        ``CompoundingRule`` elements of one name, the right member as head first and the left
        as head second (HCLoader.cs 1997-2049); adjacent such a pair is one ``IMoExoCompound``.
        Any other rule is one ``IMoEndoCompound``: the head is the member that heads the
        output order, its side given by the order."""
        out, i = [], 0
        while i < len(raw):
            a = raw[i]
            b = raw[i + 1] if i + 1 < len(raw) else None
            if b is not None and a.name == b.name and a.head_last and not b.head_last \
                    and a.cap == 1 and b.cap == 1 and a.active == b.active \
                    and a.out_pos == b.out_pos and a.out_class == b.out_class \
                    and (a.head_pos, a.head_mpr) == (b.nonhead_pos, b.nonhead_mpr) \
                    and (a.nonhead_pos, a.nonhead_mpr) == (b.head_pos, b.head_mpr) \
                    and a.boundary == b.boundary:
                out.append(CompoundRule(
                    [a.id, b.id], a.name, True, True, left_pos=a.nonhead_pos,
                    right_pos=a.head_pos, result_pos=a.out_pos, left_mpr=a.nonhead_mpr,
                    right_mpr=a.head_mpr, out_class=a.out_class, active=a.active,
                    boundary=a.boundary))
                i += 2
                continue
            if a.cap == 0:
                self.refuse(a.el, 'multipleApplication="0" (the Parser Parameters dialog '
                                  "accepts 1 to 9; fieldworks-cannot-say row 23)",
                            "multipleApplication")
            if a.head_last:
                left, right, lm, rm = a.nonhead_pos, a.head_pos, a.nonhead_mpr, a.head_mpr
            else:
                left, right, lm, rm = a.head_pos, a.nonhead_pos, a.head_mpr, a.nonhead_mpr
            out.append(CompoundRule([a.id], a.name, False, a.head_last, left_pos=left,
                                    right_pos=right, result_pos=a.out_pos, left_mpr=lm,
                                    right_mpr=rm, out_class=a.out_class, max_apps=a.cap,
                                    active=a.active, boundary=a.boundary))
            i += 1
        return out

    def morph_rule(self, el, m):
        ident = el.get("id")
        self.register(el, ident, "MorphologicalRule")
        self.refuse_inactive(el)
        for a, why in (
                ("partial", None),
                ("isCliticRule", "HCLoader never sets it"),
                ("requiredSubcategorizedRules", "syntactic rules are not imported"),
                ("outputSubcategorization", "syntactic rules are not imported"),
                ("outputObligatoryFeatures", "HCLoader reads no obligatory features "
                                             "(an MSA has no such field)")):
            v = el.get(a)
            if v is not None and not (a == "partial" and v == "false"):
                self.refuse(el, "%s=%r%s" % (a, v, " (%s)" % why if why else ""), a)
        for tag in ("OutputSubcategorizationOverrides", "OutputFootFeatures",
                    "RequiredFootFeatures", "Properties"):
            c = el.find(tag)
            if c is not None:
                self.refuse(c, "not importable (foot features, syntactic overrides and "
                               "properties have no FieldWorks counterpart HCLoader reads)")
        req_head = out_head = []
        if el.find("RequiredHeadFeatures") is not None:
            req_head = self.head_fs(el.find("RequiredHeadFeatures"), m)
        if el.find("OutputHeadFeatures") is not None:
            out_head = self.head_fs(el.find("OutputHeadFeatures"), m)
        stem_name = el.get("requiredStemName")
        if stem_name is not None and stem_name not in {s.id for s in m.stem_names}:
            self.refuse(el, 'requiredStemName="%s" is not a StemName' % stem_name,
                        "requiredStemName")
        self.rule_els[ident] = el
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
                         (el.findtext("Gloss") or None), subs, name=_name(el),
                         required_head=req_head, output_head=out_head,
                         required_stem_name=stem_name)

    def subrule(self, el, rule_id, m):
        ident = el.get("id")
        self.register(el, ident, "MorphologicalSubrule")
        self.refuse_inactive(el)
        for tag in ("VariableFeatures", "RequiredFootFeatures",
                    "ExcludedEnvironments", "Properties"):
            c = el.find(tag)
            if c is not None:
                self.refuse(c, "not importable on an affix subrule (FieldWorks has no "
                               "such field HCLoader reads)")
        sub = self.subrule_body(el, m)
        head = el.find("RequiredHeadFeatures")
        if head is not None:
            if sub.process is not None:
                self.refuse(head, "RequiredHeadFeatures on an affix process (HCLoader reads "
                                  "an allomorph's required head features, MsEnvFeaturesOA, "
                                  "only from a MoAffixAllomorph, cs 1173-1177)")
            sub.required_head = self.head_fs(head, m)
        return sub

    def subrule_body(self, el, m):
        ident = el.get("id")
        inp = el.find("MorphologicalInput")
        if inp.get("excludedMPRFeatures") is not None:
            self.mpr_split(inp, _split(inp.get("excludedMPRFeatures")),
                           "excludedMPRFeatures", m, ())
            self.refuse(inp, "excludedMPRFeatures", "excludedMPRFeatures")
        req_all = _split(inp.get("requiredMPRFeatures"))
        mprs = {i for i, _ in m.mpr}
        for f in req_all:
            if f not in mprs:
                self.refuse(inp, 'requiredMPRFeatures names unknown feature "%s"' % f)
        # exception features are the MSA's (FromProdRestrictRC, applied to every allomorph,
        # cs 1000, 1044), inflection classes the allomorph's own (InflectionClassesRC, cs
        # 1104-1172)
        req_mpr, req_classes = self.mpr_split(inp, req_all, "requiredMPRFeatures", m,
                                              ("exception", "class"))
        seqs = inp.findall("PhoneticSequence")
        out = el.find("MorphologicalOutput")
        out_mpr = _split(out.get("MPRFeatures"))
        for f in out_mpr:
            if f not in mprs:
                self.refuse(out, 'MPRFeatures names unknown feature "%s"' % f, "MPRFeatures")
        self.mpr_split(out, out_mpr, "MPRFeatures", m, ("exception", "class"))
        kids = list(out)
        names = [k.tag for k in kids]
        plain_shapes = (["InsertSegments", "CopyFromInput"], ["CopyFromInput", "InsertSegments"])
        plain = (len(seqs) == 1 and names in plain_shapes and
                 next(k for k in kids if k.tag == "CopyFromInput").get("index")
                 == seqs[0].get("id"))
        if not plain:
            if len(seqs) == 1 and names == ["InsertSegments", "CopyFromInput", "InsertSegments"]:
                self.refuse(out, "a circumfix output is not yet imported")
            return self.process_subrule(el, ident, inp, seqs, out, kids, req_mpr, m, req_classes,
                                        out_mpr)
        if out.get("redupMorphType") not in (None, "implicit"):
            self.refuse(out, "redupMorphType", "redupMorphType")
        if names == ["InsertSegments", "CopyFromInput"]:
            prefix, ins = True, kids[0]
        else:
            prefix, ins = False, kids[1]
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
        return Subrule(ident, prefix, shape, req_mpr, envs, required_classes=list(req_classes),
                       out_mpr=list(out_mpr))

    # -- affix processes (HCLoader.LoadAffixProcessAllomorph, HCLoader.cs 1383-1489)
    def process_subrule(self, el, ident, inp, seqs, out, kids, req_mpr, m, req_classes=(),
                        out_mpr=()):
        """A subrule that is not "insert an affix form around the whole stem": a
        multi-part input and/or a richer output. flexicon authors it as a
        ``MoAffixProcess`` allomorph (``AllomorphOperations.CreateAffixProcess``).

        HCLoader reads such an allomorph as follows: each input part (``InputOS``)
        becomes one ``Pattern`` named by its 1-based position; a variable
        (``IPhVariable``) is ``AnyStar`` and any other part goes through
        ``LoadPatternNode`` (cs 1383-1407, 2362-2440). Each output action (``OutputOS``)
        is read by its class: ``IMoInsertNC``, ``IMoCopyFromInput`` (named by the
        content's ``IndexInOwner`` + 1), ``IMoInsertPhones`` (the first code of
        each member, re-segmented), ``IMoModifyFromInput`` (cs 1409-1470). The
        morph type decides the reduplication hint (cs 1472-1486). Nothing else of
        the allomorph is read: no environment (so ``RequiredEnvironments`` cannot be
        imported), and a process with one input part and one output action is not
        loaded at all (``IsValidRuleForm``, cs 551-553).
        """
        if el.find("RequiredEnvironments") is not None:
            self.refuse(el.find("RequiredEnvironments"),
                        "an affix process carries no environment (HCLoader.LoadAffixProcess"
                        "Allomorph reads none)")
        redup = out.get("redupMorphType") or "implicit"
        if redup not in ("implicit", "prefix", "suffix"):
            self.refuse(out, "redupMorphType %r" % redup, "redupMorphType")
        if not seqs:
            self.refuse(inp, "MorphologicalInput has no PhoneticSequence")
        ids = [q.get("id") for q in seqs]
        if len(set(ids)) != len(ids) or None in ids:
            self.refuse(inp, "the input parts need distinct ids (CopyFromInput names a part)")
        parts = [self.process_part(q, m) for q in seqs]
        actions = []
        for k in kids:
            if k.tag == "CopyFromInput":
                idx = k.get("index")
                if idx not in ids:
                    self.refuse(k, 'index="%s" names no PhoneticSequence of this '
                                   "subrule's input" % idx, "index")
                actions.append(ProcAction("copy", index=ids.index(idx)))
            elif k.tag == "InsertSegments":
                table = k.get("characterDefinitionTable")
                if table is not None and table != self.main_table:
                    self.refuse(k, 'characterDefinitionTable="%s" is not the stratum\'s table'
                                % table, "characterDefinitionTable")
                shape = k.findtext("PhoneticShape") or ""
                items = self.shape_items(k, shape, m)
                if not items:
                    self.refuse(k, "an empty inserted shape (HCLoader adds no action for it, "
                                   "and flexicon refuses an empty InsertPhones)")
                actions.append(ProcAction("insert", items=tuple(items)))
            elif k.tag == "InsertSimpleContext":
                actions.append(ProcAction("insertnc", nc=self.defined_class(k, m, "naturalClass")))
            elif k.tag == "ModifyFromInput":
                idx = k.get("index")
                if idx not in ids:
                    self.refuse(k, 'index="%s" names no PhoneticSequence of this '
                                   "subrule's input" % idx, "index")
                sc = k.find("SimpleContext")
                if sc is None or len(k) != 1:
                    self.refuse(k, "ModifyFromInput must hold one SimpleContext")
                cid = self.defined_class(sc, m, "naturalClass")
                if cid not in {c.id for c in m.feat_classes}:
                    self.refuse(sc, 'natural class "%s" is not a FeatureNaturalClass (a '
                                    "modification is a set of feature values)" % cid,
                                "naturalClass")
                if sc.find("AlphaVariables") is not None:
                    self.refuse(sc, "alpha variables in a modification are not imported")
                actions.append(ProcAction("modify", index=ids.index(idx), nc=cid))
            else:
                self.refuse(k, "unsupported output action")
        if not actions:
            self.refuse(out, "MorphologicalOutput has no action")
        if len(parts) <= 1 and len(actions) <= 1:
            self.refuse(el, "an affix process with one input part and one output action: "
                            "HCLoader does not load it (IsValidRuleForm needs more than "
                            "one part or action), so the rule would silently vanish")
        prefix = {"prefix": True, "suffix": False}.get(redup)
        return Subrule(ident, prefix, "", req_mpr, [], Process(parts, actions, redup),
                       required_classes=list(req_classes), out_mpr=list(out_mpr))

    def defined_class(self, el, m, attr):
        ncid = el.get(attr)
        if ncid in self.featureless:
            self.refuse(el, 'natural class "%s" declares no features (it is not authored; '
                            'HCLoader builds its own "Any" class)' % ncid, attr)
        if ncid not in {c.id for c in m.seg_classes} | {c.id for c in m.feat_classes}:
            self.refuse(el, 'natural class "%s" is not declared' % ncid, attr)
        return ncid

    def process_part(self, seq, m):
        """One input PhoneticSequence as an affix-process part: any material, one
        context, a sequence of contexts or one iterated context."""
        kids = list(seq)
        if not kids:
            self.refuse(seq, "an empty input part")

        def one(c):
            if c.tag == "Segment":
                sid = c.get("segment")
                if sid not in {p.id for p in m.phonemes}:
                    self.refuse(c, 'segment "%s" does not name a SegmentDefinition' % sid,
                                "segment")
                return Ctx("seg", seg=sid)
            if c.tag == "BoundaryMarker":
                b = dict(m.boundaries).get(c.get("boundary"))
                if b != "+":
                    self.refuse(c, "only the morpheme boundary is an input context (HCLoader "
                                   "cannot load a word boundary there, cs 2397-2409)",
                                "boundary")
                return Ctx("bdry", bdry="+")
            if c.tag == "SimpleContext":
                self.defined_class(c, m, "naturalClass")
                if c.find("AlphaVariables") is not None:
                    self.refuse(c, "alpha variables in an affix process input are not "
                                   "authored")
                return Ctx("nc", nc=c.get("naturalClass"))
            self.refuse(c, "unsupported input context (an input part holds segments, "
                           "classes and the morpheme boundary)")

        if len(kids) == 1 and kids[0].tag == "OptionalSegmentSequence":
            oss = kids[0]
            inner = list(oss)
            lo, hi = oss.get("min"), oss.get("max")
            if len(inner) == 1 and inner[0].tag == "SimpleContext" and \
                    inner[0].get("naturalClass") in self.featureless:
                if (lo, hi) == ("0", "-1"):
                    return ProcPart("any")
                self.refuse(oss, 'min="%s" max="%s" of any material: only any-number '
                                 "(min 0, max -1, an IPhVariable) can be authored" % (lo, hi))
            if len(inner) != 1:
                self.refuse(oss, "an iterated group of several contexts (an iteration holds "
                                 "one context)")
            try:
                lo_i, hi_i = int(lo), int(hi)
            except (TypeError, ValueError):
                self.refuse(oss, "min and max must be integers")
            return ProcPart("iter", (one(inner[0]),), lo_i, hi_i)
        ctxs = tuple(one(c) for c in kids)
        return ProcPart("ctx", ctxs) if len(ctxs) == 1 else ProcPart("seq", ctxs)

    def shape_items(self, el, shape, m):
        """An inserted PhoneticShape as ``("seg", id)`` / ``("bdry", "+")`` items.

        HCLoader re-reads an ``IMoInsertPhones`` by concatenating the first code of
        each member and segmenting it again (cs 1437-1456). The shape is therefore
        refused unless it has exactly ONE segmentation and the first codes of its
        items re-segment to the same items."""
        reps = {}                         # text -> item
        for ph in m.phonemes:
            for r in ph.representations:
                if r in reps and reps[r] != ("seg", ph.id):
                    self.refuse(el, 'representation "%s" belongs to two segments' % r)
                reps[r] = ("seg", ph.id)
        if "+" in reps:
            self.refuse(el, 'a segment is written "+", which is the morpheme boundary')
        reps["+"] = ("bdry", "+")
        first = {("seg", ph.id): ph.representations[0] for ph in m.phonemes}
        first[("bdry", "+")] = "+"

        def segmentations(text, limit=2):
            """Up to ``limit`` segmentations of ``text`` (lists of items)."""
            found = []

            def go(pos, acc):
                if len(found) >= limit:
                    return
                if pos == len(text):
                    found.append(list(acc))
                    return
                for r in sorted((r for r in reps if text.startswith(r, pos)),
                                key=len, reverse=True):
                    acc.append(reps[r])
                    go(pos + len(r), acc)
                    acc.pop()
            go(0, [])
            return found

        found = segmentations(shape)
        if not found:
            self.refuse(el, 'inserted shape "%s" is not made of declared segments and the '
                            "morpheme boundary" % shape)
        if len(found) > 1:
            self.refuse(el, 'inserted shape "%s" can be segmented in more than one way' % shape)
        items = found[0]
        again = segmentations("".join(first[i] for i in items))
        if again != [items]:
            self.refuse(el, 'inserted shape "%s": the first representation of its segments '
                            "does not read back as the same segments" % shape)
        return items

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
                dirs = {m.morph_rules[r].direction for r in rids}
                if None in dirs:
                    self.refuse(se, "a slot holds an affix process whose direction the "
                                    "grammar does not give (redupMorphType is implicit): "
                                    "FieldWorks places a slot's rules before or after the stem")
                if len(dirs) > 1:
                    self.refuse(se, "mixes prefix and suffix rules")
                slots.append(Slot(sname, se.get("optional") == "true", dirs.pop(), rids))
            m.templates.append(Template_(name, _split(pos)[0], slots))

    def classify_rules(self, stratum, m):
        listed = _split(stratum.get("morphologicalRules"))
        order = stratum.get("morphologicalRuleOrder")
        for c in m.compound_rules:
            for rid in c.ids:
                if rid not in listed:
                    self.refuse(stratum, 'compound rule "%s" is not listed in the Stratum\'s '
                                         "morphologicalRules (FieldWorks applies every "
                                         "compound rule in its Morphology stratum, so a rule "
                                         "no stratum lists cannot be authored)" % rid)
                if order not in (None, "unordered"):
                    self.refuse(stratum, 'compound rule "%s" in a stratum with '
                                         'morphologicalRuleOrder="%s" (FieldWorks\' '
                                         "Morphology stratum is unordered)" % (rid, order),
                                "morphologicalRuleOrder")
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
        stem_pos = {sn.id: sn.pos_id for sn in m.stem_names}
        for rule in m.morph_rules.values():
            el = self.rule_els[rule.id]
            if not rule.derivational and rule.output_head:
                self.refuse(el.find("OutputHeadFeatures"),
                            "OutputHeadFeatures on an inflectional (slotted) rule: FieldWorks' "
                            "inflectional affix has one feature structure, InflFeatsOA, which "
                            "HCLoader reads as the REQUIRED structure (cs 1034-1040) and "
                            "gives the rule no output structure")
            if rule.required_stem_name is not None:
                if not rule.derivational:
                    self.refuse(el, "requiredStemName on an inflectional (slotted) rule: "
                                    "HCLoader reads a required stem name only from a "
                                    "derivational affix, FromStemNameRA (cs 1009-1011)",
                                "requiredStemName")
                if stem_pos[rule.required_stem_name] != rule.required_pos:
                    self.refuse(el, 'requiredStemName="%s" belongs to another part of speech '
                                    "than the rule's requiredPartsOfSpeech (FromStemNameRA "
                                    "must belong to the from-POS)" % rule.required_stem_name,
                                "requiredStemName")
        for rule in m.morph_rules.values():
            self.check_rule_mpr(stratum, rule, m)
        for rule in m.morph_rules.values():
            if not rule.derivational and rule.output_pos and \
                    rule.required_pos != rule.output_pos:
                self.refuse(stratum, 'slot rule "%s": requiredPartsOfSpeech != '
                                     "outputPartOfSpeech (an inflectional affix cannot "
                                     "change the category)" % rule.id)

    def assign_class_owners(self, m):
        """Every inflection class belongs to one part of speech in FieldWorks, and a stem MSA
        may hold only a class of its own part of speech or an ancestor's. grammar.xml gives
        a class no part of speech, so a class is owned by the part of speech of the entries
        that carry it (they must agree); a class no entry carries has no observable owner
        (HCLoader names classes by their short name alone, cs 523-527) and goes to the
        grammar's first part of speech. Classes are all top level: HCLoader expands a
        requirement of a class into its subclasses (2642-2653), and a grammar.xml lists the
        expansion, so a flat list loads identically."""
        owner = {}
        for e in m.entries:
            if e.infl_class is None:
                continue
            if owner.setdefault(e.infl_class, e.pos_id) != e.pos_id:
                raise HermitCrabImportRefusal(
                    "HermitCrabInput/Language/MorphologicalPhonologicalRuleFeatures",
                    'inflection class "%s" is carried by entries of parts of speech "%s" '
                    'and "%s" (a class belongs to one part of speech) (unsupported)'
                    % (e.infl_class, owner[e.infl_class], e.pos_id))
        for ident, kind in m.mpr_kind.items():
            if kind != "class":
                continue
            if ident not in owner:
                if not m.pos:
                    raise HermitCrabImportRefusal(
                        "HermitCrabInput/Language/MorphologicalPhonologicalRuleFeatures",
                        'inflection class "%s" and no part of speech to own it '
                        "(unsupported)" % ident)
                owner[ident] = m.pos[0][0]
        # InflectionClassCreate refuses a sibling of the same name, case-folded
        seen = {}
        texts = dict(m.mpr)
        for ident in owner:
            key = (owner[ident], normalize_match_key(texts[ident], casefold=True))
            if seen.setdefault(key, ident) != ident:
                raise HermitCrabImportRefusal(
                    "HermitCrabInput/Language/MorphologicalPhonologicalRuleFeatures",
                    'inflection classes "%s" and "%s" have the same name ("%s" and "%s", '
                    'compared without case) under part of speech "%s" (a part of speech '
                    "holds one class of a name) (unsupported)"
                    % (seen[key], ident, texts[seen[key]], texts[ident], key[0]))
        m.class_pos = owner

    def check_rule_mpr(self, stratum, rule, m):
        """Where each kind of MPR feature of an affix rule is read by HCLoader. A
        derivational MSA holds one From and one To inflection class and the From / To
        exception features (cs 995-1007), all applied to every allomorph; an inflectional
        MSA holds exception features only (1042-1044) and each allomorph its own classes
        (1104-1172, read only for an inflectional MSA)."""
        subs = rule.subrules
        if rule.derivational:
            for attr, label in (("required_classes", "requiredMPRFeatures"),
                                ("out_mpr", "MPRFeatures")):
                if len({tuple(sorted(getattr(s, attr))) for s in subs}) > 1:
                    self.refuse(stratum, 'derivational rule "%s": %s differ across subrules '
                                         "(FromProdRestrict / ToProdRestrict / the inflection "
                                         "classes belong to the MSA, which every allomorph "
                                         "shares)" % (rule.id, label), label)
            if len(subs[0].required_classes) > 1:
                self.refuse(stratum, 'derivational rule "%s" requires %d inflection classes '
                                     "(an MSA holds one FromInflectionClassRA, cs 995)"
                            % (rule.id, len(subs[0].required_classes)), "requiredMPRFeatures")
            exc, cls = self.mpr_split(stratum, subs[0].out_mpr, "MPRFeatures", m,
                                      ("exception", "class"))
            if len(cls) > 1:
                self.refuse(stratum, 'derivational rule "%s" outputs %d inflection classes '
                                     "(an MSA holds one ToInflectionClassRA, cs 1002)"
                            % (rule.id, len(cls)), "MPRFeatures")
        elif any(s.out_mpr for s in subs):
            self.refuse(stratum, 'inflectional rule "%s" has MPRFeatures on its output (an '
                                 "inflectional MSA has no ToProdRestrict or ToInflectionClass; "
                                 "HCLoader writes no output feature for it, cs 1036-1050)"
                        % rule.id, "MPRFeatures")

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
            mpr_ids, classes = self.mpr_split(el, mpr_ids, "ruleFeatures", m,
                                              ("exception", "class"))
            if len(classes) > 1:
                self.refuse(el, "ruleFeatures names %d inflection classes (a stem MSA holds "
                                "one InflectionClassRA, HCLoader.cs 745-746)" % len(classes),
                            "ruleFeatures")
            if classes and pos is None:
                self.refuse(el, "an inflection class on an entry with no part of speech "
                                "(a class belongs to a part of speech)", "ruleFeatures")
            for tag in ("AssignedFootFeatures", "Properties"):
                c = el.find(tag)
                if c is not None:
                    self.refuse(c, "not importable (foot features and properties have no "
                                   "FieldWorks counterpart HCLoader reads)")
            assigned = []
            if el.find("AssignedHeadFeatures") is not None:
                assigned = self.head_fs(el.find("AssignedHeadFeatures"), m)
            allos = []
            for ae in el.findall("Allomorphs/Allomorph"):
                aid = ae.get("id")
                self.register(ae, aid, "Allomorph")
                self.refuse_inactive(ae)
                sn = ae.get("stemName")
                if sn is not None:
                    owner = {x.id: x.pos_id for x in m.stem_names}
                    if sn not in owner:
                        self.refuse(ae, 'stemName="%s" is not a StemName' % sn, "stemName")
                    if owner[sn] != pos:
                        self.refuse(ae, 'stemName="%s" belongs to another part of speech '
                                        "than the entry's (FieldWorks lets an allomorph use "
                                        "its own POS's or an ancestor's stem names)" % sn,
                                    "stemName")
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
                allos.append(Allomorph(aid, shape, envs, sn))
            if not allos:
                self.refuse(el, "no Allomorph")
            m.entries.append(Entry(ident, pos, el.findtext("MorphemeId") or None,
                                   el.findtext("Gloss") or None, allos, mpr_ids,
                                   assigned, classes[0] if classes else None))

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
