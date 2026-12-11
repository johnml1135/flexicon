#
#   hcxml_norm_diff.py
#
#   Tool: normalise two projected HermitCrab XML files and diff them.
#         Used to compare a project authored by the HermitCrab importer
#         with an fpc witness, both projected with HCLoader.
#
#         Normalisation: segment ids -> representation, POS ids -> name,
#         FieldWorks object-id properties dropped, character table sorted,
#         morphological rules and lexical entries ordered by content (ids
#         follow load order, which is not meaningful).
#
#   Platform: Python (no FieldWorks needed)
#
#   Copyright 2026
#

import difflib
import re
import sys
import xml.etree.ElementTree as ET


def canon(path):
    root = ET.parse(path).getroot()
    seg = {s.get("id"): s.findtext("Representations/Representation")
           for s in root.iter("SegmentDefinition")}
    pos = {p.get("id"): p.findtext("Name") for p in root.iter("PartOfSpeech")}
    for el in root.iter():
        for k in ("segment", "id", "partOfSpeech"):
            v = el.get(k)
            if v is None:
                continue
            if k == "segment" and v in seg:
                el.set(k, "seg:" + seg[v])
            elif k == "id" and el.tag == "SegmentDefinition":
                el.set(k, "seg:" + seg[v])
            elif k in ("id", "partOfSpeech") and v in pos:
                el.set(k, "pos:" + pos[v])
    # POS ids inside id-list attributes (requiredPartsOfSpeech, headPartsOfSpeech, ...).
    for el in root.iter():
        for k, v in list(el.attrib.items()):
            toks = v.split()
            if toks and all(t in pos for t in toks) and k not in ("id", "partOfSpeech"):
                el.set(k, " ".join(sorted("pos:" + pos[t] for t in toks)))
    for par in root.iter():
        for ch in list(par):
            if ch.tag == "Property" and ch.get("name") == "ID":
                par.remove(ch)
    for tbl in root.iter("SegmentDefinitions"):
        tbl[:] = sorted(tbl, key=lambda e: e.get("id"))
    # Drop generated ids (ids follow load order) from everything else, then order
    # sibling rules and entries by content so load order does not show as a diff.
    generated = re.compile(r"^(?!seg:|pos:)[A-Za-z]+\d+$")
    idmap = {}
    for el in root.iter():
        i = el.get("id")
        if i is not None and generated.match(i):
            idmap[i] = el.tag
    for el in root.iter():
        for k, v in list(el.attrib.items()):
            if k in ("id",) and v in idmap:
                del el.attrib[k]
            elif k in ("phonologicalRules", "morphologicalRules", "slots") or v in idmap \
                    or (v.split() and all(t in idmap for t in v.split())):
                el.set(k, " ".join(sorted(idmap.get(t, t) for t in v.split())))
    for tag in ("MorphologicalRuleDefinitions", "LexicalEntries", "AffixTemplates",
                "MorphemeCoOccurrenceRules", "AllomorphCoOccurrenceRules"):
        for par in root.iter(tag):
            par[:] = sorted(par, key=lambda e: ET.tostring(e, encoding="unicode"))
    # Symbols and class members are unordered collections in LCM (guid order).
    for tag in ("Symbols", "SegmentNaturalClass"):
        for par in root.iter(tag):
            kids = list(par)
            fixed = [k for k in kids if k.tag in ("Name",)]
            rest = sorted((k for k in kids if k.tag not in ("Name",)),
                          key=lambda e: ET.tostring(e, encoding="unicode"))
            par[:] = fixed + rest
    for tag in ("SymbolicFeature", "MprFeature"):
        parents = {}
        for par in root.iter():
            if any(c.tag == tag for c in par):
                parents[id(par)] = par
        for par in parents.values():
            kids = [c for c in par if c.tag == tag]
            others = [c for c in par if c.tag != tag]
            kids.sort(key=lambda e: ET.tostring(e, encoding="unicode"))
            par[:] = others + kids if False else kids + others
    for el in root.iter():
        for k in ("id", "index"):
            if el.get(k) and re.fullmatch(r"msubrule\d+_stem", el.get(k)):
                el.set(k, "msubrule_stem")
    for el in list(root.iter("Language")) + list(root.iter("CharacterDefinitionTable")):
        n = el.find("Name")
        if n is not None:
            n.text = "-"
    ET.indent(root)
    return ET.tostring(root, encoding="unicode").splitlines()


def diff(a_path, b_path):
    a, b = canon(a_path), canon(b_path)
    return list(difflib.unified_diff(a, b, "witness", "flexicon", lineterm="", n=1))


if __name__ == "__main__":
    d = diff(sys.argv[1], sys.argv[2])
    print("\n".join(d) if d else "NO DIFFERENCES after normalisation")
    sys.exit(1 if d else 0)
