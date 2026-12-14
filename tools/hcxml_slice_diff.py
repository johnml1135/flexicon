#
#   hcxml_slice_diff.py
#
#   Tool: compare the affix-process subrules, the head-feature / stem-name facts
#         (fx-11) and the compound rules (fx-12) and MPR feature groups (fx-13) of a HermitCrab grammar.xml with
#         the same parts of an HCLoader projection of the imported project.
#
#         fpc has no FieldWorks witness for most grammars (none at all for
#         affix processes), so there is nothing to run tools/hcxml_norm_diff.py
#         against. grammar.xml itself cannot stand in for a whole witness
#         (HCLoader adds strata, boundary definitions, null-boundary quantifiers
#         around stem patterns, ...), but the input and output of an affix
#         PROCESS is not rewritten by HCLoader: each input part and each output
#         action is read back as it was authored (HCLoader.cs 1383-1489). This
#         tool therefore compares just those, strictly: every id and IDREF is
#         first resolved to a content key by hcxml_norm_diff (a wrong natural
#         class, segment or copy index is a diff), the copy/modify index becomes
#         the position of the input part it names. Each process subrule is keyed
#         by its rule (the rule's content key from hcxml_norm_diff, i.e. its
#         name as resolved there, with the "-" affix marks HCLoader adds to an
#         affix rule's name, which is the entry's headword, removed on both
#         sides) and by its ordinal
#         among that rule's subrules, so a process moved to another rule, texts
#         swapped between rules, and reordered subrules are all differences.
#         The keyed slices are then compared as a sorted list.
#
#         A subrule is a process subrule when it is not "insert one affix form
#         around the whole stem": it has several input parts or an output other
#         than InsertSegments + CopyFromInput. The same predicate is applied to
#         both sides.
#
#         What this does NOT compare (it proves the process slice and nothing
#         wider): the lexical entry, its MorphemeId and gloss (a projection
#         carries no MorphemeId on a rule, so only the rule name identifies it);
#         isActive; slot, template and stratum membership and slot
#         direction; MPR feature groups, head/foot features and stem names on
#         the rule or MSA; every non-process subrule and its environments
#         (plain affix forms in a process rule); phonology, natural classes,
#         parts of speech outside the rule's POS pair; morph types other than
#         the prefix/suffix reduplication hint; and anything HCLoader adds. A
#         rule renamed on both sides alike is not seen.
#
#         Calibrated on the FieldWorks witnesses: applied to a witness
#         projection against its own grammar.xml it reports no process
#         subrule and no difference (see the tests).
#
#   Platform: Python (imports flexicon.importers.hermitcrab_parse for env_abbreviation)
#
#   Copyright 2026
#

import collections
import copy
import difflib
import sys
import unicodedata
import xml.etree.ElementTree as ET

import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hcxml_norm_diff as nd  # noqa: E402


def _is_process(sub):
    inp = sub.find("MorphologicalInput")
    out = sub.find("MorphologicalOutput")
    seqs = inp.findall("PhoneticSequence")
    names = [k.tag for k in out]
    return not (len(seqs) == 1 and names in (["InsertSegments", "CopyFromInput"],
                                              ["CopyFromInput", "InsertSegments"]))


def _strip_ids(el):
    for e in el.iter():
        e.attrib.pop("id", None)
    return el


def slices(root):
    """The process subrules of an already normalised tree, one string each: the rule's
    categories, the input parts, and the output actions with a copy or modify index
    replaced by the position of the part it names."""
    out = []
    for rule in root.iter("MorphologicalRule"):
        for ordinal, sub in enumerate(rule.iter("MorphologicalSubrule")):
            if not _is_process(sub):
                continue
            inp = copy.deepcopy(sub.find("MorphologicalInput"))
            outp = copy.deepcopy(sub.find("MorphologicalOutput"))
            ids = [q.get("id") for q in sub.find("MorphologicalInput").findall("PhoneticSequence")]
            for k in outp:
                if k.get("index") is not None:
                    k.set("index", "part%d" % ids.index(k.get("index")))
            _strip_ids(inp)
            _strip_ids(outp)
            # The rule's identity is its key from hcxml_norm_diff (its content key, built from
            # the rule's name with the affix marks of its morph type removed, tied apart by what
            # refers to it); the subrule's identity within it is its position (order decides
            # which subrule becomes the lexeme form and which the alternates). A projection
            # carries no MorphemeId for a rule, so the name is the only identity both sides share.
            head = "rule %s subrule#%d requiredPartsOfSpeech=%s outputPartOfSpeech=%s" % (
                rule.get("id"), ordinal,
                rule.get("requiredPartsOfSpeech"), rule.get("outputPartOfSpeech"))
            out.append("\n".join([head, ET.tostring(inp, encoding="unicode").strip(),
                                  ET.tostring(outp, encoding="unicode").strip()]))
    return out


def _as_loaded(root):
    """Make a grammar.xml name its natural classes the way the imported project's
    projection does, so the two key alike. Two facts, both of the import and the loader
    and not of the grammar: (1) the importer writes each class's abbreviation with
    env_abbreviation(name) ("_" is the environment separator in FieldWorks) and HCLoader
    names a class by its abbreviation (HCLoader.cs 2874); (2) HCLoader always adds its own
    featureless class "Any" before any other (HCLoader.cs 213), which is why an authored
    class of that name is keyed "Any#2"."""
    from flexicon.importers.hermitcrab_parse import env_abbreviation
    ncs = root.find(".//NaturalClasses")
    if ncs is None:
        ncs = ET.SubElement(root.find("Language"), "NaturalClasses")
    for nc in ncs:
        n = nc.find("Name")
        n.text = env_abbreviation((n.text or "").strip())
    own = ET.Element("FeatureNaturalClass", {"id": "hcloaderAny"})
    ET.SubElement(own, "Name").text = "Any"
    ncs.insert(0, own)
    _variables_as_loaded(root)


def _variables_as_loaded(root):
    """A process input part that is one optional run, min 0 max -1, of one featureless natural
    class is what the importer authors as an IPhVariable (hermitcrab_parse, ``ProcPart("any")``).
    HCLoader loads a variable as ``AnyStar()`` (HCLoader.cs 1340-1345, 2306-2312): the null
    boundary run, any segment zero or more times with its own "Any" class, the null boundary run,
    whatever the grammar named the class. grammar.xml written by hand omits that wrap, so the
    grammar side is written the way the loaded project shows it; a part that already carries the
    wrap (grammar.xml FieldWorks wrote) is three children and is left alone."""
    NULL_REPS = ["^0", "*0", "&0", "\u2205"]
    featureless = {nc.get("id") for nc in root.iter("FeatureNaturalClass")
                   if nc.find("FeatureValue") is None}
    ids = {}
    for b in root.iter("BoundaryDefinition"):
        reps = [(r.text or "") for r in b.findall("Representations/Representation")]
        if reps == NULL_REPS:
            ids.setdefault("null", b.get("id"))
        elif reps == ["+"]:
            ids.setdefault("plus", b.get("id"))
    made = None

    def boundary(kind, reps):
        nonlocal made
        if kind not in ids:
            if made is None:
                table = root.find(".//CharacterDefinitionTable")
                made = table.find("BoundaryDefinitions")
                if made is None:
                    made = ET.SubElement(table, "BoundaryDefinitions")
            d = ET.SubElement(made, "BoundaryDefinition", {"id": "hcloader" + kind})
            rs = ET.SubElement(d, "Representations")
            for r in reps:
                ET.SubElement(rs, "Representation").text = r
            ids[kind] = d.get("id")
        return ids[kind]

    def run(first, second):
        o = ET.Element("OptionalSegmentSequence", {"min": "0", "max": "-1"})
        for k in (first, second):
            ET.SubElement(o, "BoundaryMarker", {"boundary": boundary(k, NULL_REPS if k == "null" else ["+"])})
        return o

    for inp in root.iter("MorphologicalInput"):
        for seq in inp.findall("PhoneticSequence"):
            kids = list(seq)
            if len(kids) != 1 or kids[0].tag != "OptionalSegmentSequence":
                continue
            oss = kids[0]
            inner = list(oss)
            if (oss.get("min"), oss.get("max")) != ("0", "-1") or len(inner) != 1 or \
                    inner[0].tag != "SimpleContext" or inner[0].get("naturalClass") not in featureless:
                continue
            inner[0].set("naturalClass", "hcloaderAny")
            seq.insert(0, run("null", "plus"))
            seq.append(run("plus", "null"))


def load(path, grammar=False):
    root = ET.parse(path).getroot()
    for n in root.findall(".//MorphologicalRule/Name"):    # HCLoader names an affix rule by its
        n.text = (n.text or "").strip().strip("-")         # entry's headword, "-x-", "x-" or "-x"
    if grammar:
        _as_loaded(root)
        _name_as_loaded(root)
    nd.canon_tree(root)            # normalises in place (ids and references to content keys)
    return root


def _name_as_loaded(root):
    """HCLoader names an affix rule by its entry's headword, which is the lexeme form: the LAST
    subrule. When that subrule is a plain affix form (not a process) the headword is its inserted
    shape, so a rule whose last subrule is plain is named so on the grammar side too (the importer
    gives the lexeme form that shape, and a process lexeme form the rule's own name)."""
    for rule in root.iter("MorphologicalRule"):
        subs = rule.findall("MorphologicalSubrules/MorphologicalSubrule")
        if subs and not _is_process(subs[-1]):
            ins = subs[-1].find("MorphologicalOutput/InsertSegments/PhoneticShape")
            if ins is not None and (ins.text or "").strip():
                rule.find("Name").text = (ins.text or "").strip().strip("+-")


def diff(grammar_xml, projection_xml):
    """Unified diff lines between the grammar's and the projection's process subrules
    (empty when they hold the same multiset)."""
    if not has_process(grammar_xml):
        # nothing to compare, but the project must not have grown a process either
        return ["projection holds a process subrule that grammar.xml does not"] \
            if has_process(projection_xml) else []
    want = sorted(slices(load(grammar_xml, True)))
    got = sorted(slices(load(projection_xml)))
    if want == got:
        return []
    return list(difflib.unified_diff(
        "\n---\n".join(want).splitlines(), "\n---\n".join(got).splitlines(),
        "grammar.xml", "projection", lineterm="", n=2))


def has_process(grammar_xml):
    """True when the raw grammar.xml has a process subrule (no normalising: it is cheap, and
    lets a caller skip the comparison of a big grammar that has none)."""
    return any(_is_process(sub) for sub in ET.parse(grammar_xml).getroot().iter("MorphologicalSubrule"))


def count(grammar_xml):
    return len(slices(load(grammar_xml, True))) if has_process(grammar_xml) else 0


# ------------------------------------------------------------------ head features and stem names (fx-11)
#
# Second slice: the head-feature and stem-name parts of a grammar, which HCLoader also reads back
# verbatim (feature system 2699-2713, regions 219-236, MSA structures 758, 819, 982-993, 1037,
# allomorph required structure 1173-1177, allomorph StemNameRA 880, FromStemNameRA 1009).
#
# Every fact is keyed by the OWNING object, never by content alone: an entry is
# (gloss, part of speech, its forms), a rule is (gloss, its inserted shapes), a subrule
# or allomorph adds its position and shape, a stem name is (name, part of speech), a feature is
# its name. References inside a fact (features, symbols, stem names, parts of speech) are
# resolved to content keys by hcxml_norm_diff, so a feature structure moved to another rule,
# entry, subrule or allomorph, a stem name on the wrong allomorph or rule, a value swapped
# between two same-named entries' structures, or a changed region is a diff.
#
# WHAT THIS PROVES: for the constructs below, the imported project's HCLoader projection says what
# grammar.xml says, owner by owner. WHAT IT DOES NOT PROVE: that FieldWorks' own parser or UI
# treats the authored structures the way a FieldWorks-authored project would (no witness exists
# for any of these grammars; whole-project comparison is impossible because HCLoader adds strata,
# boundary quantifiers and its own "Any" class). NOT COMPARED: foot features and complex-feature
# type declarations (refused or not written), the part-of-speech structure HCLoader adds to each
# stem name region, the order of stem name regions and of feature values (sets in LCM), twins
# (two owners with the same key) beyond their multiset, and everything outside the list above
# (the process slice above and hcxml_norm_diff cover other parts).

HEAD_TAGS = ("RequiredHeadFeatures", "OutputHeadFeatures", "AssignedHeadFeatures")


def _fs(el):
    """A canonical string for the FeatureValue children of ``el`` ("" when none)."""
    if el is None:
        return ""
    parts = []
    for fv in el.findall("FeatureValue"):
        value = _fs(fv) if fv.find("FeatureValue") is not None else fv.get("symbolValues")
        parts.append("%s=%s" % (fv.get("feature"), value))
    return "{" + ",".join(sorted(parts)) + "}"


def _owner_keys(root, grammar):
    """Owner keys for entries, rules, subrules and allomorphs, computed BEFORE normalisation
    (they use content and the raw ids only for the importer's own gloss fallback)."""
    pos = {p.get("id"): (p.findtext("Name") or "").strip() for p in root.iter("PartOfSpeech")}
    keys = {}

    def gloss(el):
        g = (el.findtext("Gloss") or "").strip()
        if grammar and not g:
            g = (el.findtext("MorphemeId") or "").strip() or el.get("id")   # the importer's fallback
        return g

    def shapes(el):
        # HCLoader writes the morph boundary into an affix shape ("+ka"); the grammar may not.
        return ",".join(sorted((n.text or "").strip().strip("+") for n in el.iter("PhoneticShape")))

    for e in root.iter("LexicalEntry"):
        k = "entry|%s|%s|%s" % (gloss(e), pos.get(e.get("partOfSpeech"), "-"), shapes(e))
        keys[e] = k
        for i, a in enumerate(e.findall("Allomorphs/Allomorph")):
            keys[a] = "%s|allo%d:%s" % (k, i, (a.findtext("PhoneticShape") or "").strip().strip("+"))
    for r in root.iter("MorphologicalRule"):
        # not the rule's Name: HCLoader names a rule by its entry's headword ("-ka")
        k = "rule|%s|%s" % (gloss(r), shapes(r))
        keys[r] = k
        for i, s in enumerate(r.findall("MorphologicalSubrules/MorphologicalSubrule")):
            keys[s] = "%s|sub%d:%s" % (k, i, shapes(s))
    return keys


def head_slices(root, keys):
    """The head-feature and stem-name facts of a normalised tree, one string each."""
    out = []
    for hf in root.findall(".//HeadFeatures/*"):
        syms = ",".join(sorted((s.text or "").strip() for s in hf.findall("Symbols/Symbol")))
        out.append("headfeature|%s|%s|%s" % (hf.tag, (hf.findtext("Name") or "").strip(), syms))
    for sn in root.findall(".//StemNames/StemName"):
        regions = sorted(_fs(r.find("AssignedHeadFeatures")) for r in sn.findall("Regions/Region"))
        out.append("stemname|%s|pos=%s|regions=%s" % (
            (sn.findtext("Name") or "").strip(), sn.get("partsOfSpeech"), ";".join(regions)))
    for e in root.iter("LexicalEntry"):
        out.append("%s|assigned=%s" % (keys[e], _fs(e.find("AssignedHeadFeatures"))))
        for a in e.findall("Allomorphs/Allomorph"):
            out.append("%s|stemName=%s" % (keys[a], a.get("stemName") or "-"))
    for r in root.iter("MorphologicalRule"):
        out.append("%s|required=%s|output=%s|requiredStemName=%s" % (
            keys[r], _fs(r.find("RequiredHeadFeatures")), _fs(r.find("OutputHeadFeatures")),
            r.get("requiredStemName") or "-"))
        for s in r.findall("MorphologicalSubrules/MorphologicalSubrule"):
            out.append("%s|required=%s" % (keys[s], _fs(s.find("RequiredHeadFeatures"))))
    # FieldWorks stores text decomposed (NFD), grammar.xml may be composed: compare normalised
    return [unicodedata.normalize("NFD", x) for x in out]


def _has_head(root):
    """Any head-feature or stem-name construct at all (cheap; lets a grammar without any skip the
    quadratic id resolution of canon_tree, which a 10k-entry lexicon otherwise pays twice)."""
    return (root.find(".//HeadFeatures/*") is not None or root.find(".//StemNames/*") is not None
            or any(root.find(".//" + t + "/FeatureValue") is not None
                   for t in ("AssignedHeadFeatures", "RequiredHeadFeatures", "OutputHeadFeatures"))
            or root.find(".//*[@stemName]") is not None or root.find(".//*[@requiredStemName]") is not None)


def load_head(path, grammar=False):
    root = ET.parse(path).getroot()
    if not _has_head(root):
        return root, None
    if grammar:
        _as_loaded(root)
    keys = _owner_keys(root, grammar)
    nd.canon_tree(root)
    return root, keys


def head_slice_list(path, grammar=False):
    root, keys = load_head(path, grammar)
    if keys is None:                # no head construct: nothing to list
        return []
    return sorted(head_slices(root, keys))


def diff_head(grammar_xml, projection_xml):
    """Unified diff of the head-feature / stem-name facts, grammar.xml vs projection ([] = same)."""
    want, got = head_slice_list(grammar_xml, True), head_slice_list(projection_xml)
    if want == got:
        return []
    return list(difflib.unified_diff(want, got, "grammar.xml", "projection", lineterm="", n=0))


def count_head(grammar_xml):
    """How many head-feature / stem-name constructs the grammar has (0 = nothing to check)."""
    root = ET.parse(grammar_xml).getroot()
    n = len(root.findall(".//HeadFeatures/*")) + len(root.findall(".//StemNames/StemName"))
    for tag in HEAD_TAGS:
        n += len(list(root.iter(tag)))
    for e in root.iter():
        n += sum(1 for a in ("stemName", "requiredStemName") if e.get(a))
    return n


# ------------------------------------------------------------------ compound rules (fx-12)
#
# Third slice: the compound rules of a grammar. HCLoader reads an IMoEndoCompound / IMoExoCompound
# into CompoundingRule(s) whose parts it builds itself (HCLoader.cs 1891-2049): name; head and
# non-head required part of speech (each the PartOfSpeechRA of the right or left MSA, by HeadLast);
# head and non-head production restrictions (ProdRestrictRC); the output part of speech (the
# overriding / to MSA); the repeat limit (CompoundRules in ParserParameters, endocentric only);
# one subrule whose members are Any+ and whose output is the two members in order with one "+"
# between them. A compound rule is therefore compared whole, by these facts, as a MULTISET keyed by
# the rule's name and its facts (a rule carries no id the two sides share):
#   name | head POS | non-head POS | output POS | head prods | non-head prods | order | cap |
#   member shapes | output text.
# References are resolved to names raw (no canon_tree: nothing here needs its tie-breaking).
#
# The default-compounding mismatch is part of the check: when the project has no compound rule and
# NoDefaultCompounding is unset HCLoader adds two POS-less default rules (HCLoader.cs 248-250). The
# slice is a multiset on BOTH sides, so a projection holding a rule grammar.xml does not (a default
# rule that slipped in) is a difference, as is a grammar rule the projection lacks. A rule that
# grammar.xml marks isActive="no" is a Disabled rule in the project and HCLoader skips it (254), so
# the grammar side drops it (and counts it, see count_compound).
#
# WHAT THIS PROVES: the loaded compound rules are the grammar.xml's, rule by rule, in every fact
# above (including which member is the head and each side's part of speech and restrictions). WHAT IT
# DOES NOT PROVE: that FieldWorks (its parser, UI) agrees (no FieldWorks witness has a compound
# rule); which stratum holds a rule; the order of rules; the grammar's own "+" (HCLoader always
# writes one, so a grammar that omits it compares as if it had it); the linker (HCLoader never reads
# LinkerOA); an exocentric rule is two projected rules, so an exocentric pair and two endocentric
# rules that mirror each other compare equal (they load identically).

def _compound_facts(root, grammar):
    pos = {p.get("id"): (p.findtext("Name") or "").strip() for p in root.iter("PartOfSpeech")}
    mpr = {m.get("id"): (m.text or "").strip()
           for m in root.iter("MorphologicalPhonologicalRuleFeature")}
    ncs = {nc.get("id"): (nc.tag == "FeatureNaturalClass" and nc.find("FeatureValue") is None)
           for nc in root.iter() if nc.tag in ("FeatureNaturalClass", "SegmentNaturalClass")}

    def names(table, value):
        return ",".join(sorted(table.get(i, "?" + i) for i in (value or "").split()))

    NULL_REPS = ["^0", "*0", "&0", "\u2205"]
    bdry_rep = {}
    for b in root.iter("BoundaryDefinition"):
        bdry_rep[b.get("id")] = [(r.text or "") for r in b.findall("Representations/Representation")]
    null_ids = {i for i, reps in bdry_rep.items() if reps == NULL_REPS}
    plus_ids = {i for i, reps in bdry_rep.items() if reps == ["+"]}

    def run_of(k, first, second):
        """k is HCLoader's PrefixNull / SuffixNull run (HCLoader.cs 2330-2346): an optional run
        min=0 max=-1 of exactly two boundary markers, (null, morpheme) or (morpheme, null)."""
        if k.tag != "OptionalSegmentSequence" or (k.get("min"), k.get("max")) != ("0", "-1"):
            return False
        ms = list(k)
        return (len(ms) == 2 and all(m.tag == "BoundaryMarker" for m in ms)
                and ms[0].get("boundary") in first and ms[1].get("boundary") in second)

    def member(seq):
        # HCLoader wraps a member in PrefixNull (null then morpheme boundary) first and SuffixNull
        # (morpheme boundary then null) last (AnyPlus, cs 2348-2353): not part of what grammar.xml
        # says, so exactly those two, at exactly those places, are dropped before comparing. Any
        # other optional boundary run stays in the member's text and is a difference.
        kids = list(seq)
        if kids and run_of(kids[0], null_ids, plus_ids):
            kids = kids[1:]
        if kids and run_of(kids[-1], plus_ids, null_ids):
            kids = kids[:-1]
        if len(kids) == 1 and kids[0].tag == "OptionalSegmentSequence" and \
                (kids[0].get("min"), kids[0].get("max")) == ("1", "-1") and len(kids[0]) == 1 \
                and kids[0][0].tag == "SimpleContext" and \
                ncs.get(kids[0][0].get("naturalClass")) and \
                kids[0][0].find("AlphaVariables") is None:
            return "any+"
        return "other:" + ET.tostring(seq, encoding="unicode").strip()

    facts = []
    for r in root.iter("CompoundingRule"):
        if grammar and r.get("isActive") == "no":
            continue
        subs = r.findall("CompoundingSubrules/CompoundingSubrule")
        shape = ["subrules=%d" % len(subs)]
        for sub in subs:
            h = sub.find("HeadMorphologicalInput/PhoneticSequence")
            n = sub.find("NonHeadMorphologicalInput/PhoneticSequence")
            hid, nid = h.get("id"), n.get("id")
            out = []
            for k in sub.find("MorphologicalOutput"):
                if k.tag == "CopyFromInput":
                    out.append({hid: "head", nid: "nonhead"}.get(k.get("index"), "?"))
                elif k.tag == "InsertSegments":
                    out.append("'%s'" % (k.findtext("PhoneticShape") or "").strip())
                else:
                    out.append(k.tag)
            if grammar and "'+'" not in out and len(out) == 2:
                out.insert(1, "'+'")             # HCLoader always writes the boundary
            shape.append("head=%s nonhead=%s out=%s outMPR=%s" % (
                member(h), member(n), " ".join(out),
                names(mpr, sub.find("MorphologicalOutput").get("MPRFeatures")) or "-"))
        facts.append("compound|%s|head=%s|nonhead=%s|out=%s|headprod=%s|nonheadprod=%s|cap=%s|%s" % (
            (r.findtext("Name") or "").strip(), pos.get(r.get("headPartsOfSpeech"), "-"),
            pos.get(r.get("nonHeadPartsOfSpeech"), "-"), pos.get(r.get("outputPartOfSpeech"), "-"),
            names(mpr, r.get("headProdRestrictionsMprFeatures")),
            names(mpr, r.get("nonHeadProdRestrictionsMprFeatures")),
            r.get("multipleApplication") or "1", " ; ".join(shape)))
    return sorted(unicodedata.normalize("NFD", f) for f in facts)


def diff_compound(grammar_xml, projection_xml):
    """Unified diff of the compound rules, grammar.xml vs projection ([] = same)."""
    want = _compound_facts(ET.parse(grammar_xml).getroot(), True)
    got = _compound_facts(ET.parse(projection_xml).getroot(), False)
    if want == got:
        return []
    return list(difflib.unified_diff(want, got, "grammar.xml", "projection", lineterm="", n=0))


def count_compound(grammar_xml):
    """How many compound rules HCLoader will load from the grammar (inactive rules are skipped)."""
    return len(_compound_facts(ET.parse(grammar_xml).getroot(), True))


# ------------------------------------------------------------------ MPR feature groups and their use sites (fx-13)
#
# Fourth slice: the MPR features of a grammar, the three groups HCLoader builds from them
# (HCLoader.cs 181-205: inflClasses = Any group of every inflection class, exceptionFeatures = All
# group of every exception feature, lexEntryInflTypes = All group of every inflectional variant
# type), and where each feature is used, owner by owner:
#   group|name|matchType|member names (sorted)
#   <entry key>|mpr=names                      (a lexical entry's ruleFeatures)
#   <subrule key>|required=names|out=names     (an affix subrule's MorphologicalInput / Output)
#   phon|<rule name>|sub<i>|required=..|excluded=..    (a phonological subrule)
# plus the compound rules' restrictions and output feature, which _compound_facts reads by name.
# Features are compared BY NAME (HCLoader names an MPR feature by its short name), the ids of the two
# documents being unrelated. Entries and affix subrules are keyed as in the head slice.
#
# WHAT THIS PROVES: the imported project's HCLoader projection puts the same features in the same
# groups and uses them in the same places as grammar.xml, for the constructs above. WHAT IT DOES NOT
# PROVE: that a grammar.xml with a feature in no group, or a class hierarchy (a subclass expansion of a
# requirement is part of what grammar.xml lists), was reproduced as FieldWorks would hold it; that
# FieldWorks' own UI or parser agrees (no FieldWorks witness has an MPR group but two, which hold the
# default inflectional variant types); the order of features in a group; outputType (HCLoader's
# groups always overwrite); phonological rules with the same name beyond their multiset.


DEFAULT_INFL_TYPES = ("Irregular Inflectional Variant", "Past Variant", "Plural Variant")


def _mpr_facts(root, grammar):
    names = {m.get("id"): (m.text or "").strip()
             for m in root.iter("MorphologicalPhonologicalRuleFeature")}

    def nm(value):
        return ",".join(sorted(names.get(i, "?" + i) for i in (value or "").split()))

    keys = _owner_keys(root, grammar)
    out = []
    for g in root.iter("MorphologicalPhonologicalRuleFeatureGroup"):
        out.append("group|%s|%s|%s" % ((g.findtext("Name") or "").strip(),
                                       g.get("matchType") or "any",     # the DTD default
                                       nm(g.get("features"))))
    if grammar and not any(f.startswith("group|lexEntryInflTypes|") for f in out):
        # a FieldWorks project always holds its three default inflectional variant types, which
        # HCLoader projects as this group; a grammar that does not list it is not asked to remove them
        out.append("group|lexEntryInflTypes|all|%s" % ",".join(sorted(DEFAULT_INFL_TYPES)))
    for e in root.iter("LexicalEntry"):
        out.append("%s|mpr=%s" % (keys[e], nm(e.get("ruleFeatures"))))
    for r in root.iter("MorphologicalRule"):
        for sub in r.findall("MorphologicalSubrules/MorphologicalSubrule"):
            inp, outp = sub.find("MorphologicalInput"), sub.find("MorphologicalOutput")
            out.append("%s|required=%s|excluded=%s|out=%s" % (
                keys[sub], nm(inp.get("requiredMPRFeatures")), nm(inp.get("excludedMPRFeatures")),
                nm(outp.get("MPRFeatures"))))
    for pr in root.iter("PhonologicalRule"):
        for i, sub in enumerate(pr.findall("PhonologicalSubrules/PhonologicalSubrule")):
            out.append("phon|%s|sub%d|required=%s|excluded=%s" % (
                (pr.findtext("Name") or "").strip(), i, nm(sub.get("requiredMPRFeatures")),
                nm(sub.get("excludedMPRFeatures"))))
    for r in root.iter("CompoundingRule"):
        if grammar and r.get("isActive") == "no":
            continue
        sub = r.find("CompoundingSubrules/CompoundingSubrule/MorphologicalOutput")
        out.append("compound|%s|headprod=%s|nonheadprod=%s|out=%s" % (
            (r.findtext("Name") or "").strip(), nm(r.get("headProdRestrictionsMprFeatures")),
            nm(r.get("nonHeadProdRestrictionsMprFeatures")),
            nm(sub.get("MPRFeatures")) if sub is not None else ""))
    return sorted(unicodedata.normalize("NFD", x) for x in out)


def diff_mpr(grammar_xml, projection_xml):
    """Unified diff of the MPR groups and their use sites, grammar.xml vs projection ([] = same)."""
    want = _mpr_facts(ET.parse(grammar_xml).getroot(), True)
    got = _mpr_facts(ET.parse(projection_xml).getroot(), False)
    if want == got:
        return []
    return list(difflib.unified_diff(want, got, "grammar.xml", "projection", lineterm="", n=0))


def count_mpr(grammar_xml):
    """How many MPR features the grammar declares (0 = nothing to check)."""
    return len(ET.parse(grammar_xml).getroot().findall(".//MorphologicalPhonologicalRuleFeature"))


def diff_all(grammar_xml, projection_xml):
    """The four slices (affix processes, head features / stem names, compound rules, MPR groups)."""
    return (diff(grammar_xml, projection_xml) + diff_head(grammar_xml, projection_xml)
            + diff_compound(grammar_xml, projection_xml) + diff_mpr(grammar_xml, projection_xml))


if __name__ == "__main__":
    d = diff_all(sys.argv[1], sys.argv[2])
    print("\n".join(d) if d else "NO DIFFERENCES in %d process subrules, %d head-feature / "
          "stem-name constructs, %d compound rules and %d MPR features"
          % (count(sys.argv[1]), count_head(sys.argv[1]), count_compound(sys.argv[1]),
             count_mpr(sys.argv[1])))
    sys.exit(1 if d else 0)
