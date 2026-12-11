#
#   hc_head_grammar.py
#
#   Test helper (no tests): the rich HermitCrab grammar plus head features,
#   stem names, head-feature structures on rules and entries and stem names on
#   allomorphs and rules. Used by the fx-11 offline and live tests.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import xml.etree.ElementTree as ET

import hc_rich_grammar as rich

HEAD_FEATURES = """<HeadFeatures>
  <SymbolicFeature id="hfNum"><Name>number</Name><Symbols>
    <Symbol id="hsSg">sg</Symbol><Symbol id="hsPl">pl</Symbol></Symbols></SymbolicFeature>
  <SymbolicFeature id="hfTense"><Name>tense</Name><Symbols>
    <Symbol id="hsPast">past</Symbol><Symbol id="hsPres">pres</Symbol></Symbols></SymbolicFeature>
  <ComplexFeature id="hfAgr"><Name>agr</Name></ComplexFeature>
</HeadFeatures>"""

STEM_NAMES = """<StemNames>
  <StemName id="snPl" partsOfSpeech="posN"><Name>plural stem</Name><Regions>
    <Region><AssignedHeadFeatures><FeatureValue feature="hfNum" symbolValues="hsPl" /></AssignedHeadFeatures></Region>
    <Region><AssignedHeadFeatures><FeatureValue feature="hfTense" symbolValues="hsPast" /></AssignedHeadFeatures></Region>
  </Regions></StemName>
  <StemName id="snSg" partsOfSpeech="posN"><Name>singular stem</Name><Regions>
    <Region><AssignedHeadFeatures><FeatureValue feature="hfNum" symbolValues="hsSg" /></AssignedHeadFeatures></Region>
  </Regions></StemName>
</StemNames>"""


def fv(feature, symbol):
    return '<FeatureValue feature="%s" symbolValues="%s" />' % (feature, symbol)


def _after(root, parent_xpath, anchor_tag, xml):
    parent = root.find(parent_xpath)
    kids = list(parent)
    idx = max(i for i, k in enumerate(kids) if k.tag == anchor_tag) + 1
    parent.insert(idx, ET.fromstring(xml))


def with_head(extra=None):
    """The rich grammar with head features, stem names and structures in every place the
    importer maps: mrDer (derivational: required, output, requiredStemName), mrSuf (slot:
    required), the entry (assigned, allomorph stemName) and subSuf (subrule required)."""
    root = rich.tree()
    _after(root, "Language", "PartsOfSpeech", HEAD_FEATURES)
    _after(root, "Language", "MorphologicalPhonologicalRuleFeatures", STEM_NAMES)
    der = root.find(".//MorphologicalRule[@id='mrDer']")
    der.set("requiredStemName", "snPl")
    der.insert(1, ET.fromstring("<RequiredHeadFeatures>%s%s</RequiredHeadFeatures>" % (
        fv("hfNum", "hsPl"), fv("hfTense", "hsPast"))))
    der.insert(2, ET.fromstring("<OutputHeadFeatures>%s</OutputHeadFeatures>" % fv("hfTense", "hsPres")))
    suf = root.find(".//MorphologicalRule[@id='mrSuf']")
    suf.insert(1, ET.fromstring("<RequiredHeadFeatures>%s</RequiredHeadFeatures>" % fv("hfNum", "hsSg")))
    suf.find(".//MorphologicalSubrule").append(
        ET.fromstring("<RequiredHeadFeatures>%s</RequiredHeadFeatures>" % fv("hfTense", "hsPres")))
    entry = root.find(".//LexicalEntry[@id='eRoot']")
    entry.insert(1, ET.fromstring("<AssignedHeadFeatures>%s</AssignedHeadFeatures>" % fv("hfNum", "hsPl")))
    entry.find(".//Allomorph[@id='aR2']").set("stemName", "snPl")
    # the rich grammar's own affix shapes use segments it does not declare; a live import
    # needs shapes HCLoader can segment (it declares only p, b, a)
    root.find(".//MorphologicalSubrule[@id='subPre']//PhoneticShape").text = "pa+"
    root.find(".//MorphologicalSubrule[@id='subSuf']//PhoneticShape").text = "+ab"
    if extra:
        extra(root)
    return root
