#
#   project_seed.py
#
#   Module: The raw LCM seeding a blank project lacks and HermitCrab needs:
#           a phoneme set, the '+' and '#' boundary markers, and a
#           ParserParameters string.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
``LcmCache.CreateCacheWithNewBlankLangProj`` makes a project with no phoneme
set, no boundary markers and a null ``ParserParameters``. A project made by
FieldWorks' New Project dialog (``LcmCache.CreateNewLangProj``, called from
``FwNewLangProjectModel.CreateNewLangProj``, FwNewLangProjectModel.cs line 269)
starts from FieldWorks' template instead, which holds a default phoneme set
with the morpheme ('+') and word ('#') boundary markers
(``LcmCache.AssignVernacularWritingSystemToDefaultPhPhonemes``,
LcmCache.cs lines 795-820, shows the template's markers carry a Name and a
code in the vernacular writing system). ``HCLoader`` fails on the blank form:

* ``ParserParameters`` null: ``XElement.Parse`` throws (HCLoader.cs line 105);
* no phoneme set: ``PhonemeSetsOS[0]`` is out of range (line ~204);
* no '+' marker: the boundary lookup raises ``KeyNotFoundException``
  (line ~2712).

These helpers take an ``LcmCache`` (or anything with the same
``LangProject``/``ServiceLocator``/``DefaultVernWs`` surface) and must be
called **inside a unit of work**. They are idempotent. They are shared by the
public Operations and by ``FLExProject.CreateProject``, which seeds before the
first save.
"""

from SIL.LCModel import (
    IPhPhonemeSetFactory,
    IPhPhonDataFactory,
    IPhBdryMarkerFactory,
    IPhCodeFactory,
    IMoMorphDataFactory,
    LangProjectTags,
)
from SIL.LCModel.Core.Text import TsStringUtils

from . import parser_parameters

# FieldWorks' template (Templates/NewLangProj.fwdata, PhPhonemeSet at line 5655)
# gives the set Name and Description "Main phoneme set" in ws "en", the
# analysis ws; its guid is be7fe79c-ea5e-11de-8151-0013722f8dec, which
# IPhPhonemeSetFactory has no overload to set.
DEFAULT_PHONEME_SET_NAME = "Main phoneme set"

# kind -> (well-known guid, default representation, description). Template
# PhBdryMarker objects: NewLangProj.fwdata lines 489-500 ('+', "Morpheme
# boundary") and 1055-1066 ('#', "Word boundary"); Name and the PhCode
# Representation (lines 5694-5703) are the character, Description is English
# text in the analysis ws. LcmCache.AssignVernacularWritingSystemToDefaultPhPhonemes
# moves Name and code to the vernacular ws on project creation.
BOUNDARY_KINDS = {
    "morpheme": (LangProjectTags.kguidPhRuleMorphBdry, "+", "Morpheme boundary"),
    "word": (LangProjectTags.kguidPhRuleWordBdry, "#", "Word boundary"),
}


def ensure_phonological_data(cache):
    """Return ``LangProject.PhonologicalDataOA``, creating it when null."""
    lp = cache.LangProject
    if lp.PhonologicalDataOA is None:
        lp.PhonologicalDataOA = cache.ServiceLocator.GetService(
            IPhPhonDataFactory
        ).Create()
    return lp.PhonologicalDataOA


def ensure_phoneme_set(cache):
    """
    Return ``PhonemeSetsOS[0]``, creating a default phoneme set when the
    project has none. Returns ``(phoneme_set, created)``.
    """
    phon_data = ensure_phonological_data(cache)
    if phon_data.PhonemeSetsOS.Count > 0:
        return phon_data.PhonemeSetsOS[0], False
    phoneme_set = cache.ServiceLocator.GetService(IPhPhonemeSetFactory).Create()
    phon_data.PhonemeSetsOS.Add(phoneme_set)
    ws = cache.DefaultAnalWs
    text = TsStringUtils.MakeString(DEFAULT_PHONEME_SET_NAME, ws)
    phoneme_set.Name.set_String(ws, text)
    phoneme_set.Description.set_String(ws, text)
    return phoneme_set, True


class _BoundaryMarkerFactory:
    """Reach ``IPhBdryMarkerFactory.Create(Guid, IPhPhonemeSet)``."""

    @staticmethod
    def of(cache):
        # Create(Guid, IPhPhonemeSet) is an explicit interface implementation
        # on PhBdryMarkerFactory, so it is only reachable through the interface.
        return IPhBdryMarkerFactory(
            cache.ServiceLocator.GetService(IPhBdryMarkerFactory)
        )


def find_boundary_marker(phoneme_set, guid):
    """The marker in ``phoneme_set`` with this guid, or None."""
    for marker in phoneme_set.BoundaryMarkersOC:
        if marker.Guid == guid:
            return marker
    return None


def ensure_boundary_marker(cache, kind, representation=None):
    """
    Make sure the phoneme set holds the well-known boundary marker for
    ``kind`` ("morpheme" -> '+', "word" -> '#'), with FieldWorks' fixed guid.
    ``representation`` overrides the default character. Returns
    ``(marker, created)``.
    """
    guid, default_rep, description = BOUNDARY_KINDS[kind]
    rep = representation if representation else default_rep
    phoneme_set, _ = ensure_phoneme_set(cache)
    existing = find_boundary_marker(phoneme_set, guid)
    if existing is not None:
        return existing, False
    factory = _BoundaryMarkerFactory.of(cache)
    marker = factory.Create(guid, phoneme_set)
    ws = cache.DefaultVernWs
    text = TsStringUtils.MakeString(rep, ws)
    marker.Name.set_String(ws, text)
    code = cache.ServiceLocator.GetService(IPhCodeFactory).Create()
    marker.CodesOS.Add(code)
    code.Representation.set_String(ws, text)
    ws_anal = cache.DefaultAnalWs
    marker.Description.set_String(
        ws_anal, TsStringUtils.MakeString(description, ws_anal)
    )
    return marker, True


def ensure_parser_parameters(cache):
    """
    Make ``MorphologicalDataOA.ParserParameters`` non-null (HCLoader.cs line
    105). Returns True when it wrote the default string.
    """
    lp = cache.LangProject
    if lp.MorphologicalDataOA is None:
        lp.MorphologicalDataOA = cache.ServiceLocator.GetService(
            IMoMorphDataFactory
        ).Create()
    morph_data = lp.MorphologicalDataOA
    current = morph_data.ParserParameters
    if current is not None and str(current).strip():
        return False
    morph_data.ParserParameters = parser_parameters.default_xml()
    return True
