#
#   hc_compound_grammar.py
#
#   Test helper (no tests): the rich HermitCrab grammar plus compound rules in
#   every shape the importer maps: endocentric head last and head first, an
#   exocentric pair, a recurring (capped) rule and a disabled one. Used by the
#   fx-12 offline and live tests.
#
#   Platform: pure Python
#   Copyright 2026
#

import xml.etree.ElementTree as ET

import hc_rich_grammar as rich


def rule(rid, name, head=None, nonhead=None, out=None, head_last=True, boundary=False,
         head_mpr=None, nonhead_mpr=None, cap=None, active=True):
    attrs = ['id="%s"' % rid]
    for k, v in (("headPartsOfSpeech", head), ("nonHeadPartsOfSpeech", nonhead),
                 ("outputPartOfSpeech", out), ("headProdRestrictionsMprFeatures", head_mpr),
                 ("nonHeadProdRestrictionsMprFeatures", nonhead_mpr),
                 ("multipleApplication", cap)):
        if v is not None:
            attrs.append('%s="%s"' % (k, v))
    if not active:
        attrs.append('isActive="no"')
    h, n = rid + "h", rid + "n"
    seq = ('<PhoneticSequence id="%s"><OptionalSegmentSequence min="1" max="-1">'
           '<SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence>')
    copies = ['<CopyFromInput index="%s" />' % (n if head_last else h)]
    if boundary:
        copies.append("<InsertSegments><PhoneticShape>+</PhoneticShape></InsertSegments>")
    copies.append('<CopyFromInput index="%s" />' % (h if head_last else n))
    return ('<CompoundingRule %s><Name>%s</Name><CompoundingSubrules><CompoundingSubrule>'
            '<HeadMorphologicalInput>%s</HeadMorphologicalInput>'
            '<NonHeadMorphologicalInput>%s</NonHeadMorphologicalInput>'
            '<MorphologicalOutput>%s</MorphologicalOutput>'
            '</CompoundingSubrule></CompoundingSubrules></CompoundingRule>'
            % (" ".join(attrs), name, seq % h, seq % n, "".join(copies)))


RULES = [
    # endocentric, head last (right), head N with mprA, non-head V with mprB, result V, cap 3
    rule("crLast", "HeadLast", head="posN", nonhead="posV", out="posV", head_last=True,
         boundary=True, head_mpr="mprA", nonhead_mpr="mprB", cap="3"),
    # endocentric, head first (left), no result part of speech, no boundary spelled
    rule("crFirst", "HeadFirst", head="posV", nonhead="posN", head_last=False),
    # exocentric pair (same name, mirrored): the right member heads the first half
    rule("crXR", "Exo", head="posV", nonhead="posN", out="posN", head_last=True,
         head_mpr="mprB"),
    rule("crXL", "Exo", head="posN", nonhead="posV", out="posN", head_last=False,
         nonhead_mpr="mprB"),
    # a disabled rule: kept (it also keeps HCLoader from loading its defaults), not loaded
    rule("crOff", "Off", head="posN", nonhead="posN", active=False),
]


def with_compounds(extra=None, rules=None):
    root = rich.tree()
    defs = root.find(".//MorphologicalRuleDefinitions")
    for i, xml in enumerate(RULES if rules is None else rules):
        defs.insert(i, ET.fromstring(xml))
    st = root.find(".//Stratum")
    ids = [r.get("id") for r in defs if r.tag == "CompoundingRule"]
    st.set("morphologicalRules", " ".join(ids + st.get("morphologicalRules").split()))
    # shapes HCLoader can segment (it declares only p, b, a), as in hc_head_grammar
    root.find(".//MorphologicalSubrule[@id='subPre']//PhoneticShape").text = "pa+"
    root.find(".//MorphologicalSubrule[@id='subSuf']//PhoneticShape").text = "+ab"
    if extra:
        extra(root)
    return root


NULL_RUN_BEFORE = '<OptionalSegmentSequence min="0" max="-1"><BoundaryMarker boundary="%s" /><BoundaryMarker boundary="bPlus" /></OptionalSegmentSequence>'
NULL_RUN_AFTER = '<OptionalSegmentSequence min="0" max="-1"><BoundaryMarker boundary="bPlus" /><BoundaryMarker boundary="%s" /></OptionalSegmentSequence>'


def add_null_boundary(root, ident="bNull"):
    """The null boundary HCLoader adds to every table (cs 2759), spelled as FieldWorks writes it."""
    defs = root.find(".//BoundaryDefinitions")
    if defs.find("BoundaryDefinition[@id='%s']" % ident) is None:
        defs.append(ET.fromstring(
            '<BoundaryDefinition id="%s"><Representations><Representation>^0</Representation>'
            "<Representation>*0</Representation><Representation>&amp;0</Representation>"
            "<Representation>∅</Representation></Representations></BoundaryDefinition>" % ident))


def wrap_member(seq, ident="bNull"):
    """Wrap a member in HCLoader's PrefixNull and SuffixNull runs (cs 2330-2346, 2348-2353)."""
    seq.insert(0, ET.fromstring(NULL_RUN_BEFORE % ident))
    seq.append(ET.fromstring(NULL_RUN_AFTER % ident))


def hcloader_shaped(root):
    """Every compound member in ``root`` wrapped as FieldWorks / HCLoader writes it."""
    add_null_boundary(root)
    for r in root.iter("CompoundingRule"):
        for seq in r.iter("PhoneticSequence"):
            wrap_member(seq)
    return root
