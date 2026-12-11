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

import copy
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
# after resolution. Slot morphologicalRules is a set: IMoInflAffixSlot.Affixes is an LCM
# reference collection (HCLoader.LoadAffixTemplate enumerates it), so its order is
# creation order, not data (fpc diacritic-segments: the witness projects a slot's two
# rules in the reverse of the grammar.xml order). Which rules a slot holds still
# matters and is compared. Ordered ones are NOT here and keep their order: Stratum
# phonologicalRules / morphologicalRules (rule order) and otherMorphemes /
# otherAllomorphs (adjacency is read against the listed order). A Stratum's
# morphologicalRules is a set only when its morphologicalRuleOrder is "unordered" (every
# HCLoader stratum is). Template slot order is the order of the Slot elements and is kept.
UNORDERED_ATTRS = frozenset("""
    symbolValues features partsOfSpeech requiredPartsOfSpeech requiredMPRFeatures
    excludedMPRFeatures requiredSubcategorizedRules subcategorizations ruleFeatures
    obligatoryHeadFeatures obligatoryFootFeatures outputSubcategorization
    outputObligatoryFeatures headPartsOfSpeech nonHeadPartsOfSpeech
    headSubcategorizedRules nonHeadSubcategorizedRules headProdRestrictionsMprFeatures
    nonHeadProdRestrictionsMprFeatures outputProdRestrictionsMprFeatures MPRFeatures
""".split())
SLOT_RULES = ("Slot", "morphologicalRules")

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
        self.bases = {}
        self.groups = {}

    def ref(self, ident, where):
        el = self.by_id.get(ident)
        if el is None:
            raise ValueError("unresolved reference %r in %s" % (ident, where))
        return self.key(el)

    def _index(self, el):
        sibs = [c for c in self.parent[el] if c.tag == el.tag]
        return sibs.index(el)

    def _local(self, el):
        """The element's own label, from its content (no other element's key, except
        through a reference to an unrelated tree) and its context parent, if any:
        returns (label, context element or None)."""
        t = el.tag
        par = self.parent.get(el)
        if t == "SegmentDefinition":
            return "seg:" + _first_rep(el), None
        if t == "BoundaryDefinition":
            return "bdry:" + _first_rep(el), None
        if t == "CharacterDefinitionTable":
            return "table:" + _text(el, "Name"), None
        if t == "PartOfSpeech":
            return "pos:" + _text(el, "Name"), None
        if t == "SymbolicFeature":
            return "feat:" + _text(el, "Name"), None
        if t == "ComplexFeature":
            return "cfeat:" + _text(el, "Name"), None
        if t == "Symbol":
            return "sym:%s.%s" % (_text(self.parent[par], "Name"), (el.text or "").strip()), None
        if t == "StemName":
            return "sn:" + _text(el, "Name"), None
        if t == "MorphologicalPhonologicalRuleFeature":
            return "mpr:" + (el.text or "").strip(), None
        if t in ("FeatureNaturalClass", "SegmentNaturalClass"):
            return "nc:" + _text(el, "Name"), None
        if t == "PhonologicalRule":
            return "prule:" + _text(el, "Name"), None
        if t == "MetathesisRule":
            return "meta:" + _text(el, "Name"), None
        if t == "VariableFeature":
            return "var:" + self.ref(el.get("phonologicalFeature"),
                                     "VariableFeature@phonologicalFeature"), self.parent[par]
        if t in ("MorphologicalRule", "RealizationalRule", "CompoundingRule"):
            return "mrule:" + _text(el, "Name"), None
        if t in ("MorphologicalSubrule", "CompoundingSubrule"):
            # Labelled by what it inserts, not by position: twins with the same output are
            # told apart by what refers to them (see key()).
            shapes = ",".join((n.text or "").strip() for n in el.iter("PhoneticShape"))
            return "msub:" + shapes, self.parent[par]
        if t == "LexicalEntry":
            ident = _text(el, "MorphemeId") or _text(el, "Gloss")
            first = el.find("Allomorphs/Allomorph")
            shape = _text(first, "PhoneticShape") if first is not None else ""
            pos = self.ref(el.get("partOfSpeech"), "LexicalEntry@partOfSpeech") \
                if el.get("partOfSpeech") else "-"
            # POS and first form keep same-named entries apart without relying on order.
            return "entry:%s:%s:%s" % (ident, pos, shape), None
        if t == "Allomorph":
            return "allo:" + _text(el, "PhoneticShape"), self.parent[par]
        if t == "Family":
            return "family:" + (el.text or "").strip(), None
        if t == "SyntacticRule":
            return "syn:" + (el.text or "").strip(), None
        # Anything else with an id (PhoneticSequence, SimpleContext, Segment, ...) is
        # keyed by its tag and position under the nearest keyed ancestor.
        anc = par
        while anc is not None and anc.get("id") is None:
            anc = self.parent.get(anc)
        return "%s:%d" % (t, self._index(el)), anc

    def _coarse(self, el):
        """A short content label that needs no other key (so it cannot recurse)."""
        txt = (_first_rep(el) or _text(el, "Name") or _text(el, "PhoneticShape")
               or _text(el, "MorphemeId") or _text(el, "Gloss") or (el.text or "").strip())
        return "%s:%s" % (el.tag, txt)

    def _signature(self, el):
        """What points at ``el``, as a label that does not depend on document order."""
        sig = []
        for r in self.root.iter():
            hit = False
            parts = []
            for k, v in sorted(r.attrib.items()):
                if k not in IDREF_ATTRS:
                    continue
                toks = []
                for t in v.split():
                    if t == el.get("id"):
                        hit = True
                        toks.append("SELF")
                    elif t in self.by_id:
                        toks.append(self._coarse(self.by_id[t]))
                    else:
                        toks.append(t)
                parts.append((k, tuple(toks)))
            if hit:
                sig.append((r.tag, tuple(parts)))
        return tuple(sorted(sig))

    def base(self, el):
        """The key before tie-breaking: the label, qualified by the context's key."""
        b = self.bases.get(el)
        if b is None:
            label, ctx = self._local(el)
            b = label if ctx is None else "%s@%s" % (label, self.key(ctx))
            self.bases[el] = b
        return b

    def key(self, el):
        k = self.cache.get(el)
        if k is not None:
            return k
        label, ctx = self._local(el)
        group = self.groups.get((label, ctx))
        if group is None:
            group = self.groups[(label, ctx)] = [
                e for e in self.root.iter()
                if e.tag == el.tag and e.get("id") is not None
                and self._local(e) == (label, ctx)]
        base = self.base(el)
        if len(group) > 1:
            # Elements of identical content are told apart by what refers to them, and
            # only then by document order, so a swap of interchangeable twins is not a
            # diff but a change of who points at which twin is.
            order = sorted(range(len(group)), key=lambda i: (self._signature(group[i]), i))
            for rank, i in enumerate(order):
                self.cache[group[i]] = base if rank == 0 else "%s#%d" % (base, rank + 1)
        else:
            self.cache[el] = base
        return self.cache[el]


def _blank(el):
    """Serialisation of ``el`` without any generated key (ids and CopyFromInput indices)."""
    c = copy.deepcopy(el)
    c.tail = None
    for e in c.iter():
        e.attrib.pop("id", None)
        if e.tag == "CopyFromInput":
            e.attrib.pop("index", None)
    return ET.tostring(c, encoding="unicode")


def _order_twins(root):
    """Siblings identical in everything but their keys are interchangeable (two
    subrules of one rule that differ only in who points at them); a list keeps its
    order, but such twins are put in key order so their swap is not a diff while
    the references to them still are."""
    for par in list(root.iter()):
        kids = list(par)
        runs = {}
        for i, c in enumerate(kids):
            if c.get("id") is not None:
                runs.setdefault(_blank(c), []).append(i)
        for idxs in runs.values():
            if len(idxs) > 1:
                ordered = sorted((kids[i] for i in idxs), key=lambda e: e.get("id"))
                for i, c in zip(idxs, ordered):
                    kids[i] = c
        par[:] = kids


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
                unordered = (k in UNORDERED_ATTRS or (el.tag, k) == SLOT_RULES
                             or (el.tag == "Stratum" and k == "morphologicalRules"
                                 and el.get("morphologicalRuleOrder") == "unordered"))
                el.set(k, " ".join(sorted(out) if unordered else out))
    _order_twins(root)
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
