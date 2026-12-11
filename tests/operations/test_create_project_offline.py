#
#   test_create_project_offline.py
#
#   Offline (mocked / no-LCM-write) tests for the project-creation slice:
#   FLExProject.CreateProject argument handling, PhonemeOperations
#   EnsurePhonemeSet / CreateBoundaryMarker guards, and
#   ParserParametersOperations. Nothing here opens or creates a project, so
#   there is no `requires_live_project` marker; the live counterpart is
#   tests/test_create_project_live.py. These prove the guards, NOT the LCM
#   write path.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

from types import SimpleNamespace

import pytest

from flexicon.code.FLExProject import FLExProject
from flexicon.code.exceptions import (
    FP_ParameterError,
    FP_ProjectError,
    FP_ProjectExistsError,
    FP_ReadOnlyError,
)
from flexicon.code.Grammar.ParserParametersOperations import (
    ParserParametersOperations,
)
from flexicon.code.Grammar.PhonemeOperations import PhonemeOperations


class _Count(list):
    @property
    def Count(self):
        return len(self)


def _project(write_enabled, phoneme_sets=(), parser_parameters=None):
    phon = SimpleNamespace(PhonemeSetsOS=_Count(phoneme_sets))
    morph = SimpleNamespace(ParserParameters=parser_parameters)
    lp = SimpleNamespace(PhonologicalDataOA=phon, MorphologicalDataOA=morph)
    return SimpleNamespace(writeEnabled=write_enabled, lp=lp, project=None)


class TestCreateProjectArguments:
    @pytest.mark.parametrize(
        "name", ["", "   ", ".", "..", "a/b", "a\\b", "a:b", "a?b", " lead", "trail "]
    )
    def test_bad_name_raises_before_touching_disk(self, tmp_path, name):
        with pytest.raises(FP_ParameterError):
            FLExProject.CreateProject(name, str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_non_string_name_raises(self, tmp_path):
        with pytest.raises(FP_ParameterError):
            FLExProject.CreateProject(None, str(tmp_path))

    @pytest.mark.parametrize("which", ["vernacular_ws", "analysis_ws"])
    def test_empty_writing_system_raises(self, tmp_path, which):
        with pytest.raises(FP_ParameterError):
            FLExProject.CreateProject("P", str(tmp_path), **{which: ""})
        assert list(tmp_path.iterdir()) == []

    def test_existing_folder_is_never_overwritten(self, tmp_path):
        (tmp_path / "P").mkdir()
        (tmp_path / "P" / "keep.txt").write_text("x")
        with pytest.raises(FP_ProjectExistsError) as err:
            FLExProject.CreateProject("P", str(tmp_path))
        assert isinstance(err.value, FP_ProjectError)
        assert (tmp_path / "P" / "keep.txt").read_text() == "x"

    def test_failed_creation_removes_the_folder_it_made(self, tmp_path, monkeypatch):
        from flexicon.code import FLExLCM

        def boom(*a, **k):
            raise RuntimeError("lcm said no")

        monkeypatch.setattr(FLExLCM, "CreateBlankProject", boom)
        with pytest.raises(FP_ProjectError, match="lcm said no"):
            FLExProject.CreateProject("P", str(tmp_path))
        assert not (tmp_path / "P").exists()


class TestPhonemeGuards:
    def test_ensure_phoneme_set_returns_existing_set_even_read_only(self):
        existing = object()
        ops = PhonemeOperations(_project(False, [existing]))
        assert ops.EnsurePhonemeSet() is existing

    def test_ensure_phoneme_set_refuses_to_create_when_read_only(self):
        ops = PhonemeOperations(_project(False))
        with pytest.raises(FP_ReadOnlyError):
            ops.EnsurePhonemeSet()

    def test_create_boundary_marker_read_only_raises(self):
        ops = PhonemeOperations(_project(False))
        with pytest.raises(FP_ReadOnlyError):
            ops.CreateBoundaryMarker("morpheme")

    @pytest.mark.parametrize("kind", ["", "syllable", None])
    def test_create_boundary_marker_bad_kind_raises(self, kind):
        ops = PhonemeOperations(_project(True))
        with pytest.raises(FP_ParameterError):
            ops.CreateBoundaryMarker(kind)

    def test_create_boundary_marker_empty_representation_raises(self):
        ops = PhonemeOperations(_project(True))
        with pytest.raises(FP_ParameterError):
            ops.CreateBoundaryMarker("word", "  ")

    def test_get_boundary_markers_empty_without_a_set(self):
        assert PhonemeOperations(_project(False)).GetBoundaryMarkers() == []


class TestParserParametersOperations:
    def test_get_on_null_string_returns_defaults(self):
        ops = ParserParametersOperations(_project(False))
        params = ops.GetParameters()
        assert params["HC"]["MaxRoots"] == 2
        assert ops.GetXml() is None

    def test_get_reads_the_stored_string(self):
        xml = "<ParserParameters><HC><MaxRoots>5</MaxRoots></HC></ParserParameters>"
        ops = ParserParametersOperations(_project(False, parser_parameters=xml))
        assert ops.GetParameters()["HC"]["MaxRoots"] == 5

    def test_set_read_only_raises(self):
        ops = ParserParametersOperations(_project(False))
        with pytest.raises(FP_ReadOnlyError):
            ops.SetParameters(hc={"MaxRoots": 3})

    def test_set_validates_before_any_write(self):
        project = _project(True, parser_parameters="<ParserParameters><HC/></ParserParameters>")
        ops = ParserParametersOperations(project)
        with pytest.raises(FP_ParameterError):
            ops.SetParameters(hc={"MaxRoots": 99})
        assert project.lp.MorphologicalDataOA.ParserParameters == (
            "<ParserParameters><HC/></ParserParameters>"
        )
