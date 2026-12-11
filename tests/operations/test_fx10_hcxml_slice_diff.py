#
#   test_fx10_hcxml_slice_diff.py
#
#   Offline calibration of tools/hcxml_slice_diff.py: a projection that holds
#   the grammar's process subrules compares equal, and a projection that
#   differs in any one of the things the slice claims to check (an input
#   part's natural class, a repetition bound, the inserted text, which part a
#   copy names, the action order, a missing subrule) is reported.
#
#   Platform: pure Python
#   Copyright 2026
#

import copy
import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import hc_rich_grammar as rich  # noqa: E402
import hcxml_slice_diff as sd  # noqa: E402
from test_fx10_affix_process_offline import with_process  # noqa: E402


def files(tmp_path, mutate=None):
    g = with_process()
    p = copy.deepcopy(g)                                   # the "projection": same content ...
    ncs = p.find(".//NaturalClasses")                      # ... plus HCLoader's own Any class
    own = ET.Element("FeatureNaturalClass", {"id": "hcAny"})
    ET.SubElement(own, "Name").text = "Any"
    ncs.insert(0, own)
    if mutate:
        mutate(p)
    return (rich.write(tmp_path, g, "g.xml"), rich.write(tmp_path, p, "p.xml"))


def test_equal_when_the_projection_holds_the_same_process(tmp_path):
    g, p = files(tmp_path)
    assert sd.count(g) == 1
    assert sd.diff(g, p) == []


def sub(p):
    return p.find(".//MorphologicalSubrule[@id='subProc']")


MUTATIONS = {
    "part class": lambda p: sub(p).findall(".//PhoneticSequence")[1].find("SimpleContext").set("naturalClass", "ncVoiced"),
    "repetition bound": lambda p: sub(p).findall(".//OptionalSegmentSequence")[1].set("max", "3"),
    "inserted text": lambda p: sub(p).find(".//PhoneticShape").__setattr__("text", "ba+"),
    "copy names another part": lambda p: sub(p).findall(".//CopyFromInput")[0].set("index", "p2"),
    "action order": lambda p: (lambda out: out.insert(0, out[1]))(sub(p).find("MorphologicalOutput")),
    "subrule missing": lambda p: sub(p).getparent().remove(sub(p)) if hasattr(sub(p), "getparent") else
        [x for x in p.iter() if sub(p) in list(x)][0].remove(sub(p)),
}


@pytest.mark.parametrize("what", sorted(MUTATIONS))
def test_a_difference_in_what_the_slice_checks_is_reported(tmp_path, what):
    g, p = files(tmp_path, MUTATIONS[what])
    assert sd.diff(g, p), what
