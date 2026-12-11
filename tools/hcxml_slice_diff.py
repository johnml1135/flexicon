#
#   hcxml_slice_diff.py
#
#   Tool: compare the affix-process subrules of a HermitCrab grammar.xml with
#         the same subrules in an HCLoader projection of the imported project.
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


def load(path, grammar=False):
    root = ET.parse(path).getroot()
    for n in root.findall(".//MorphologicalRule/Name"):    # HCLoader names an affix rule by its
        n.text = (n.text or "").strip().strip("-")         # entry's headword, "-x-", "x-" or "-x"
    if grammar:
        _as_loaded(root)
    nd.canon_tree(root)            # normalises in place (ids and references to content keys)
    return root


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


if __name__ == "__main__":
    d = diff(sys.argv[1], sys.argv[2])
    print("\n".join(d) if d else "NO DIFFERENCES in %d process subrules" % count(sys.argv[1]))
    sys.exit(1 if d else 0)
