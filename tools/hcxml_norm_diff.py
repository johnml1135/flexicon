#
#   hcxml_norm_diff.py
#
#   Tool: normalise two projected HermitCrab XML files and diff them.
#         Used to compare a project authored by the HermitCrab importer
#         with an fpc witness, both projected with HCLoader.
#
#         Every id and every IDREF/IDREFS value is resolved to a STABLE
#         KEY built from content (name, gloss, form, MorphemeId, with an
#         index only to break ties), never to the element tag, so a rule
#         that points at the wrong natural class, MPR feature, allomorph,
#         morpheme, slot rule or phonological rule shows up as a diff. A
#         reference that resolves to nothing is an error, not a skip.
#
#         Order is kept wherever it is meaningful (rules in a slot, slots
#         in a template, subrules, contexts, a stratum's rule lists,
#         co-occurrence member lists). Only genuinely unordered
#         collections are sorted; each is named in UNORDERED_* below.
#
#   Platform: Python (no FieldWorks needed)
#
#   Copyright 2026
#

import difflib
import sys
import xml.etree.ElementTree as ET

# Every attribute the DTD declares IDREF or IDREFS (HermitCrabInput.dtd).
IDREF_ATTRS = frozenset("""
    defaultSymbol feature symbolValues features partsOfSpeech requiredPartsOfSpeech
    requiredMPRFeatures excludedMPRFeatures leftSwitch rightSwitch characterDefinitionTable
    phonologicalRules morphologicalRules requiredSubcategorizedRules family partOfSpeech
    subcategorizations ruleFeatures obligatoryHeadFeatures obligatoryFootFeatures stemName
    requiredStemName outputPartOfSpeech outputSubcategorization outputObligatoryFeatures
    headPartsOfSpeech nonHeadPartsOfSpeech headSubcategorizedRules nonHeadSubcategorizedRules
    headProdRestrictionsMprFeatures nonHeadProdRestrictionsMprFeatures
    outputProdRestrictionsMprFeatures MPRFeatures index phonologicalFeature
    inputSubcategorization segment boundary naturalClass variableFeature primaryMorpheme
    otherMorphemes primaryAllomorph otherAllomorphs
""".split())

# IDREFS attributes whose token order carries no meaning (they are sets): sorted
# after resolution. Ordered ones are NOT here and keep their order: Stratum
# phonologicalRules / morphologicalRules (rule order), Slot morphologicalRules
# (the DTD says "these are ordered") and otherMorphemes / otherAllomorphs
# (adjacency is read against the listed order).
UNORDERED_ATTRS = frozenset("""
    symbolValues features partsOfSpeech requiredPartsOfSpeech requiredMPRFeatures
    excludedMPRFeatures requiredSubcategorizedRules subcategorizations ruleFeatures
    obligatoryHeadFeatures obligatoryFootFeatures outputSubcategorization
    outputObligatoryFeatures headPartsOfSpeech nonHeadPartsOfSpeech
    headSubcategorizedRules nonHeadSubcategorizedRules headProdRestrictionsMprFeatures
    nonHeadProdRestrictionsMprFeatures outputProdRestrictionsMprFeatures MPRFeatures
""".split())

# Collections whose child order is load order, not meaning (LCM keeps these as guid-
# ordered sets), so their children are sorted by resolved content. Everything else
# (PhonologicalRuleDefinitions, PhonologicalSubrules, MorphologicalSubrules, Slot lists
# of a template, phonetic sequences) keeps document order.
UNORDERED_CHILDREN = ("MorphologicalRuleDefinitions", "LexicalEntries", "AffixTemplates",
                      "MorphemeCoOccurrenceRules", "AllomorphCoOccurrenceRules",
                      "Symbols", "SegmentNaturalClass", "MorphologicalPhonologicalRuleFeatures",
                      "PhonologicalFeatureSystem", "NaturalClasses", "PartsOfSpeech",
                      "SegmentDefinitions", "BoundaryDefinitions")

UNORDERED_SIBLINGS = ("SymbolicFeature", "MorphologicalPhonologicalRuleFeature", "FeatureValue")


def _text(el, child):
    n = el.find(child)
    return (n.text or "").strip() if n is not None else ""


def _first_rep(el):
    return (el.findtext("Representations/Representation") or "").strip()


class _Keys:
    """id -> stable content key for every element carrying an id."""

    def __init__(self, root):
        self.root = root
        self.parent = {c: p for p in root.iter() for c in p}
        self.by_id = {}
        for el in root.iter():
            i = el.get("id")
            if i is None:
                continue
            if i in self.by_id:
                raise ValueError("duplicate id %r (%s)" % (i, el.tag))
            self.by_id[i] = el
        self.cache = {}
        self.used = {}

    def ref(self, ident, where):
        el = self.by_id.get(ident)
        if el is None:
            raise ValueError("unresolved reference %r in %s" % (ident, where))
        return self.key(el)

    def _index(self, el):
        sibs = [c for c in self.parent[el] if c.tag == el.tag]
        return sibs.index(el)

    def _base(self, el):
        t = el.tag
        par = self.parent.get(el)
        if t == "SegmentDefinition":
            return "seg:" + _first_rep(el)
        if t == "BoundaryDefinition":
            return "bdry:" + _first_rep(el)
        if t == "CharacterDefinitionTable":
            return "table:" + _text(el, "Name")
        if t == "PartOfSpeech":
            return "pos:" + _text(el, "Name")
        if t == "SymbolicFeature":
            return "feat:" + _text(el, "Name")
        if t == "ComplexFeature":
            return "cfeat:" + _text(el, "Name")
        if t == "Symbol":
            return "sym:%s.%s" % (_text(self.parent[par], "Name"),
                                  (el.text or "").strip())
        if t == "MorphologicalPhonologicalRuleFeature":
            return "mpr:" + (el.text or "").strip()
        if t in ("FeatureNaturalClass", "SegmentNaturalClass"):
            return "nc:" + _text(el, "Name")
        if t == "PhonologicalRule":
            return "prule:" + _text(el, "Name")
        if t == "MetathesisRule":
            return "meta:" + _text(el, "Name")
        if t == "VariableFeature":
            rule = self.parent[par]
            return "var:%s:%s" % (self.key(rule), self.ref(el.get("phonologicalFeature"),
                                                            "VariableFeature@phonologicalFeature"))
        if t in ("MorphologicalRule", "RealizationalRule", "CompoundingRule"):
            return "mrule:" + _text(el, "Name")
        if t in ("MorphologicalSubrule", "CompoundingSubrule"):
            return "msub:%s:%d" % (self.key(self.parent[par]), self._index(el))
        if t == "LexicalEntry":
            ident = _text(el, "MorphemeId") or _text(el, "Gloss")
            if not ident:
                ident = _text(el.find("Allomorphs/Allomorph"), "PhoneticShape")
            return "entry:" + ident
        if t == "Allomorph":
            return "allo:%s:%s" % (self.key(self.parent[par]), _text(el, "PhoneticShape"))
        if t == "Family":
            return "family:" + (el.text or "").strip()
        if t == "SyntacticRule":
            return "syn:" + (el.text or "").strip()
        # Anything else with an id (PhoneticSequence, SimpleContext, Segment, ...) is
        # keyed by its tag and position under the nearest keyed ancestor.
        anc = par
        while anc is not None and anc.get("id") is None:
            anc = self.parent.get(anc)
        return "%s:%s:%d" % (t, self.key(anc) if anc is not None else "-", self._index(el))

    def key(self, el):
        k = self.cache.get(el)
        if k is None:
            base = self._base(el)
            n = self.used.get(base, 0) + 1
            self.used[base] = n
            k = base if n == 1 else "%s#%d" % (base, n)   # index only breaks ties
            self.cache[el] = k
        return k


def canon_tree(root):
    """Normalise a parsed projection in place and return its text lines."""
    for el in list(root.iter("Language")) + list(root.iter("CharacterDefinitionTable")):
        n = el.find("Name")
        if n is not None:
            n.text = "-"                      # project / table names are not semantics
    for par in root.iter():                   # FieldWorks object ids: not semantics
        for ch in list(par):
            if ch.tag == "Property" and ch.get("name") == "ID":
                par.remove(ch)
    keys = _Keys(root)
    for el in root.iter():                    # key every id-bearing element, document order
        if el.get("id") is not None:
            keys.key(el)
    for el in root.iter():
        where = "%s@" % el.tag
        for k, v in list(el.attrib.items()):
            if k == "id":
                el.set(k, keys.key(el))
            elif k in IDREF_ATTRS:
                toks = v.split()
                if not toks:
                    raise ValueError("empty reference in %s%s" % (where, k))
                out = [keys.ref(t, where + k) for t in toks]
                el.set(k, " ".join(sorted(out) if k in UNORDERED_ATTRS else out))
    # Sort innermost collections first so an outer sort sees already-sorted children.
    depth = {}

    def walk(el, d):
        depth[el] = d
        for c in el:
            walk(c, d + 1)
    walk(root, 0)
    for par in sorted(root.iter(), key=lambda e: -depth[e]):
        if par.tag in UNORDERED_CHILDREN:
            fixed = [c for c in par if c.tag == "Name"]
            rest = sorted((c for c in par if c.tag != "Name"),
                          key=lambda e: ET.tostring(e, encoding="unicode"))
            par[:] = fixed + rest
        # Feature definitions and the feature values of a segment or class are sets
        # (LCM stores them in guid order), even where they share a parent with others.
        for tag in UNORDERED_SIBLINGS:
            kids = [c for c in par if c.tag == tag]
            if len(kids) > 1:
                others = [c for c in par if c.tag != tag]
                kids.sort(key=lambda e: ET.tostring(e, encoding="unicode"))
                par[:] = kids + others
    ET.indent(root)
    return ET.tostring(root, encoding="unicode").splitlines()


def canon(path):
    return canon_tree(ET.parse(path).getroot())


def diff_lines(a, b):
    return list(difflib.unified_diff(a, b, "witness", "flexicon", lineterm="", n=1))


def diff(a_path, b_path):
    return diff_lines(canon(a_path), canon(b_path))


if __name__ == "__main__":
    d = diff(sys.argv[1], sys.argv[2])
    print("\n".join(d) if d else "NO DIFFERENCES after normalisation")
    sys.exit(1 if d else 0)
