#
#   hc_rich_grammar.py
#
#   Test helper (no tests): a HermitCrabInput grammar that uses every element
#   the importer covers, plus helpers to mutate one element or attribute and
#   write the result for parse_grammar.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import xml.etree.ElementTree as ET

RICH = """<?xml version="1.0" encoding="utf-8"?>
<HermitCrabInput>
  <Language isActive="yes">
    <Name>Rich</Name>
    <PartsOfSpeech>
      <PartOfSpeech id="posN"><Name>n</Name></PartOfSpeech>
      <PartOfSpeech id="posV"><Name>v</Name></PartOfSpeech>
    </PartsOfSpeech>
    <PhonologicalFeatureSystem isActive="yes">
      <SymbolicFeature id="featVoice" isActive="yes"><Name>voice</Name><Symbols>
        <Symbol id="vcPlus">+vc</Symbol><Symbol id="vcMinus">-vc</Symbol></Symbols></SymbolicFeature>
    </PhonologicalFeatureSystem>
    <MorphologicalPhonologicalRuleFeatures>
      <MorphologicalPhonologicalRuleFeature id="mprA" isActive="yes">A</MorphologicalPhonologicalRuleFeature>
      <MorphologicalPhonologicalRuleFeature id="mprB">B</MorphologicalPhonologicalRuleFeature>
      <MorphologicalPhonologicalRuleFeatureGroup isActive="yes" matchType="all" outputType="overwrite" features="mprA mprB"><Name>exceptionFeatures</Name></MorphologicalPhonologicalRuleFeatureGroup>
    </MorphologicalPhonologicalRuleFeatures>
    <CharacterDefinitionTable id="tbl" isActive="yes">
      <Name>Main</Name>
      <SegmentDefinitions>
        <SegmentDefinition id="cP" isActive="yes"><Representations><Representation>p</Representation></Representations><FeatureValue isActive="yes" feature="featVoice" symbolValues="vcMinus" /></SegmentDefinition>
        <SegmentDefinition id="cB"><Representations><Representation>b</Representation></Representations><FeatureValue feature="featVoice" symbolValues="vcPlus" /></SegmentDefinition>
        <SegmentDefinition id="cA"><Representations><Representation>a</Representation></Representations></SegmentDefinition>
      </SegmentDefinitions>
      <BoundaryDefinitions>
        <BoundaryDefinition id="bPlus" isActive="yes"><Representations><Representation>+</Representation></Representations></BoundaryDefinition>
        <BoundaryDefinition id="bHash"><Representations><Representation>#</Representation></Representations></BoundaryDefinition>
      </BoundaryDefinitions>
    </CharacterDefinitionTable>
    <NaturalClasses>
      <SegmentNaturalClass id="ncC" isActive="yes"><Name>Cons</Name><Segment segment="cP" /><Segment segment="cB" /></SegmentNaturalClass>
      <FeatureNaturalClass id="ncVoiced" isActive="yes"><Name>Voiced</Name><FeatureValue feature="featVoice" symbolValues="vcPlus" /></FeatureNaturalClass>
      <FeatureNaturalClass id="ncAny"><Name>Any</Name></FeatureNaturalClass>
    </NaturalClasses>
    <PhonologicalRuleDefinitions>
      <PhonologicalRule id="prVoice" isActive="yes" multipleApplicationOrder="leftToRightIterative">
        <Name>voice</Name>
        <VariableFeatures><VariableFeature id="varV" name="&#945;" phonologicalFeature="featVoice" /></VariableFeatures>
        <PhoneticInput><PhoneticSequence><SimpleContext naturalClass="ncC"><AlphaVariables><AlphaVariable variableFeature="varV" polarity="plus" /></AlphaVariables></SimpleContext></PhoneticSequence></PhoneticInput>
        <PhonologicalSubrules>
          <PhonologicalSubrule isActive="yes" requiredPartsOfSpeech="posN" requiredMPRFeatures="mprA" excludedMPRFeatures="mprB">
            <PhoneticOutput><PhoneticSequence><SimpleContext naturalClass="ncVoiced" /></PhoneticSequence></PhoneticOutput>
            <Environment>
              <LeftEnvironment><PhoneticTemplate initialBoundaryCondition="true"><PhoneticSequence><Segment segment="cA" /></PhoneticSequence></PhoneticTemplate></LeftEnvironment>
              <RightEnvironment><PhoneticTemplate finalBoundaryCondition="true"><PhoneticSequence><BoundaryMarker boundary="bPlus" /><Segment segment="cA" /></PhoneticSequence></PhoneticTemplate></RightEnvironment>
            </Environment>
          </PhonologicalSubrule>
        </PhonologicalSubrules>
      </PhonologicalRule>
    </PhonologicalRuleDefinitions>
    <Strata>
      <Stratum isActive="yes" characterDefinitionTable="tbl" cyclicity="noncyclic" phonologicalRuleOrder="linear" morphologicalRuleOrder="unordered" phonologicalRules="prVoice" morphologicalRules="mrDer">
        <Name>Main</Name>
        <MorphologicalRuleDefinitions>
          <MorphologicalRule id="mrPre" isActive="yes" blockable="true" multipleApplication="1" partial="false" requiredPartsOfSpeech="posN" outputPartOfSpeech="posN">
            <Name>pre</Name>
            <MorphologicalSubrules>
              <MorphologicalSubrule id="subPre" isActive="yes">
                <MorphologicalInput requiredMPRFeatures="mprA"><PhoneticSequence id="stemPre"><OptionalSegmentSequence min="1" max="-1"><SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence></MorphologicalInput>
                <MorphologicalOutput redupMorphType="implicit"><InsertSegments><PhoneticShape>ta+</PhoneticShape></InsertSegments><CopyFromInput index="stemPre" /></MorphologicalOutput>
                <RequiredEnvironments><Environment><RightEnvironment><PhoneticTemplate><PhoneticSequence><SimpleContext naturalClass="ncC" /></PhoneticSequence></PhoneticTemplate></RightEnvironment></Environment></RequiredEnvironments>
              </MorphologicalSubrule>
            </MorphologicalSubrules>
            <MorphemeId>PRE</MorphemeId><Gloss>pre</Gloss>
          </MorphologicalRule>
          <MorphologicalRule id="mrSuf" requiredPartsOfSpeech="posN">
            <Name>suf</Name>
            <MorphologicalSubrules>
              <MorphologicalSubrule id="subSuf">
                <MorphologicalInput><PhoneticSequence id="stemSuf"><OptionalSegmentSequence min="1" max="-1"><SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence></MorphologicalInput>
                <MorphologicalOutput><CopyFromInput index="stemSuf" /><InsertSegments><PhoneticShape>+ed</PhoneticShape></InsertSegments></MorphologicalOutput>
              </MorphologicalSubrule>
            </MorphologicalSubrules>
            <MorphemeId>SUF</MorphemeId>
          </MorphologicalRule>
          <MorphologicalRule id="mrDer" requiredPartsOfSpeech="posN" outputPartOfSpeech="posV">
            <Name>der</Name>
            <MorphologicalSubrules>
              <MorphologicalSubrule id="subDer">
                <MorphologicalInput><PhoneticSequence id="stemDer"><OptionalSegmentSequence min="1" max="-1"><SimpleContext naturalClass="ncAny" /></OptionalSegmentSequence></PhoneticSequence></MorphologicalInput>
                <MorphologicalOutput><CopyFromInput index="stemDer" /><InsertSegments><PhoneticShape>+ba</PhoneticShape></InsertSegments></MorphologicalOutput>
              </MorphologicalSubrule>
            </MorphologicalSubrules>
            <MorphemeId>DER</MorphemeId>
          </MorphologicalRule>
        </MorphologicalRuleDefinitions>
        <AffixTemplates>
          <AffixTemplate isActive="yes" final="true" requiredPartsOfSpeech="posN">
            <Name>nounTemplate</Name>
            <Slot isActive="yes" optional="true" morphologicalRules="mrPre"><Name>s1</Name></Slot>
            <Slot optional="false" morphologicalRules="mrSuf"><Name>s2</Name></Slot>
          </AffixTemplate>
        </AffixTemplates>
        <LexicalEntries>
          <LexicalEntry id="eRoot" isActive="yes" partOfSpeech="posN" ruleFeatures="mprA" partial="false">
            <Allomorphs>
              <Allomorph id="aR1" isActive="yes" isBound="false"><PhoneticShape>pab</PhoneticShape>
                <RequiredEnvironments><Environment><LeftEnvironment><PhoneticTemplate initialBoundaryCondition="true"><PhoneticSequence><SimpleContext naturalClass="ncC" /></PhoneticSequence></PhoneticTemplate></LeftEnvironment></Environment></RequiredEnvironments></Allomorph>
              <Allomorph id="aR2"><PhoneticShape>pap</PhoneticShape></Allomorph>
            </Allomorphs>
            <MorphemeId>ROOT</MorphemeId><Gloss>root</Gloss>
          </LexicalEntry>
        </LexicalEntries>
      </Stratum>
    </Strata>
    <MorphemeCoOccurrenceRules>
      <MorphemeCoOccurrenceRule isActive="yes" type="exclude" primaryMorpheme="eRoot" otherMorphemes="mrSuf" adjacency="anywhere" />
    </MorphemeCoOccurrenceRules>
    <AllomorphCoOccurrenceRules>
      <AllomorphCoOccurrenceRule isActive="yes" type="exclude" primaryAllomorph="aR1" otherAllomorphs="subSuf" adjacency="adjacentToLeft" />
    </AllomorphCoOccurrenceRules>
  </Language>
</HermitCrabInput>
"""


def tree():
    return ET.fromstring(RICH)


def write(tmp_path, root, name="grammar.xml"):
    p = tmp_path / name
    ET.ElementTree(root).write(str(p), encoding="utf-8", xml_declaration=True)
    return str(p)


def mutated(root, xpath, attr=None, value=None, remove=False):
    """A deep copy of ``root`` with one element's attribute set (or the element
    removed). ``xpath`` must match exactly one element."""
    r = copy.deepcopy(root)
    found = r.findall(xpath)
    assert len(found) == 1, "%s matched %d elements" % (xpath, len(found))
    el = found[0]
    if remove:
        parent = next(p for p in r.iter() if el in list(p))
        parent.remove(el)
    elif value is None:
        del el.attrib[attr]
    else:
        el.set(attr, value)
    return r


def add_default_infl_types(root):
    """HCLoader's projection of any FieldWorks project: the three default inflectional variant
    types are MPR features of the group "lexEntryInflTypes" (fx-13), unless the grammar lists it."""
    import xml.etree.ElementTree as ET
    box = root.find(".//MorphologicalPhonologicalRuleFeatures")
    if box is None or any(g.findtext("Name") == "lexEntryInflTypes"
                          for g in box.findall("MorphologicalPhonologicalRuleFeatureGroup")):
        return root
    ids = []
    for i, n in enumerate(("Irregular Inflectional Variant", "Past Variant", "Plural Variant")):
        ET.SubElement(box, "MorphologicalPhonologicalRuleFeature", {"id": "dflt%d" % i}).text = n
        ids.append("dflt%d" % i)
    g = ET.SubElement(box, "MorphologicalPhonologicalRuleFeatureGroup",
                      {"matchType": "all", "features": " ".join(ids)})
    ET.SubElement(g, "Name").text = "lexEntryInflTypes"
    return root
