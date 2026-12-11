#
#   test_fx09_hermitcrab_allornothing_offline.py
#
#   Offline tests (no FieldWorks) for flexicon.importers.hermitcrab: the
#   all-or-nothing contract against a fake project (a refusal writes
#   nothing, a failed write or save removes the project, a cleanup error
#   never masks the original one), the command line exit codes, and the
#   small text helpers.
#
#   Platform: pure Python
#   Copyright 2026
#

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import hc_rich_grammar as rich  # noqa: E402

from flexicon.importers import hermitcrab  # noqa: E402
from flexicon.importers.hermitcrab_parse import (  # noqa: E402
    Env, EnvTerm, HermitCrabImportRefusal, affix_form)


class FakeProject:
    def __init__(self, folder, close_errors):
        self.folder = folder
        self.close_errors = list(close_errors)
        self.closed = 0

    def CloseProject(self):
        self.closed += 1
        if self.close_errors:
            err = self.close_errors.pop(0)
            if err is not None:
                raise err


class Runtime:
    """Stands in for (FLExProject, FLExInitialize); records what was touched."""

    def __init__(self, close_errors=()):
        self.initialized = 0
        self.created = []
        self.close_errors = list(close_errors)
        runtime = self

        class FakeFLExProject:
            @staticmethod
            def CreateProject(name, project_dir, vernacular_ws="en", analysis_ws="en"):
                folder = os.path.join(project_dir, name)
                os.makedirs(folder)                    # fails if it exists, like FieldWorks
                open(os.path.join(folder, name + ".fwdata"), "w").close()
                project = FakeProject(folder, runtime.close_errors)
                runtime.created.append(project)
                return project

        self.FLExProject = FakeFLExProject

    def __call__(self):
        def init():
            self.initialized += 1
        return self.FLExProject, init


class FakeImporter:
    error = None
    ran = 0

    def __init__(self, project, model):
        self.counts = {"PhPhoneme": 3}
        self.guids = {"a": "guid"}

    def run(self):
        type(self).ran += 1
        if type(self).error is not None:
            raise type(self).error


@pytest.fixture
def grammar(tmp_path):
    return rich.write(tmp_path, rich.tree())


@pytest.fixture
def projects(tmp_path):
    p = tmp_path / "Projects"
    p.mkdir()
    return str(p)


@pytest.fixture
def runtime(monkeypatch):
    rt = Runtime()
    monkeypatch.setattr(hermitcrab, "_runtime", rt)
    monkeypatch.setattr(hermitcrab, "_Importer", FakeImporter)
    FakeImporter.error = None
    FakeImporter.ran = 0
    return rt


class TestAllOrNothing:
    def test_refused_grammar_touches_nothing(self, tmp_path, projects, runtime):
        bad = rich.write(tmp_path, rich.mutated(rich.tree(), ".//AffixTemplate", "final", "false"),
                         "bad.xml")
        with pytest.raises(HermitCrabImportRefusal):
            hermitcrab.ImportHermitCrabGrammar(bad, projects, "G")
        assert runtime.initialized == 0 and runtime.created == []
        assert os.listdir(projects) == []

    def test_unreadable_grammar_touches_nothing(self, tmp_path, projects, runtime):
        with pytest.raises(HermitCrabImportRefusal):
            hermitcrab.ImportHermitCrabGrammar(str(tmp_path / "nope.xml"), projects, "G")
        assert runtime.created == [] and os.listdir(projects) == []

    def test_success_saves_once_and_keeps_the_project(self, grammar, projects, runtime):
        report = hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert runtime.created[0].closed == 1
        assert os.path.exists(report["project"])
        assert report["counts"] == {"PhPhoneme": 3} and report["guid_map"] == {"a": "guid"}
        assert report["unmapped"] == []

    def test_failed_write_closes_and_removes_the_project(self, grammar, projects, runtime):
        FakeImporter.error = RuntimeError("boom")
        with pytest.raises(RuntimeError, match="boom"):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert runtime.created[0].closed == 1
        assert not os.path.exists(os.path.join(projects, "G"))

    def test_keyboard_interrupt_also_removes_the_project(self, grammar, projects, runtime):
        FakeImporter.error = KeyboardInterrupt()
        with pytest.raises(KeyboardInterrupt):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert not os.path.exists(os.path.join(projects, "G"))

    def test_existing_project_is_refused_and_never_deleted(self, grammar, projects, runtime):
        folder = os.path.join(projects, "G")
        os.makedirs(folder)
        keep = os.path.join(folder, "keep.txt")
        open(keep, "w").close()
        with pytest.raises(FileExistsError):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert os.path.exists(keep) and runtime.created == []

    def test_preexisting_folder_survives_a_failed_write(self, grammar, projects, runtime, monkeypatch):
        # A bare folder FieldWorks accepted (existed=True) is left in place.
        folder = os.path.join(projects, "G")
        os.makedirs(folder)

        def create_in_existing(name, project_dir, vernacular_ws="en", analysis_ws="en"):
            project = FakeProject(folder, [])
            runtime.created.append(project)
            return project
        monkeypatch.setattr(runtime.FLExProject, "CreateProject", staticmethod(create_in_existing))
        FakeImporter.error = RuntimeError("boom")
        with pytest.raises(RuntimeError):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert os.path.isdir(folder)

    def test_close_error_during_cleanup_does_not_mask_the_cause(self, grammar, projects, runtime):
        runtime.close_errors = [OSError("close failed")]
        FakeImporter.error = RuntimeError("root cause")
        with pytest.raises(RuntimeError, match="root cause") as e:
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert not os.path.exists(os.path.join(projects, "G"))
        notes = getattr(e.value, "__notes__", [])
        assert any("close failed" in n for n in notes)

    def test_failing_save_removes_the_project(self, grammar, projects, runtime):
        # The save on the success path is inside the all-or-nothing contract; the second
        # close (cleanup) succeeds, the first (the save) raises.
        runtime.close_errors = [OSError("disk full"), None]
        with pytest.raises(OSError, match="disk full"):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert not os.path.exists(os.path.join(projects, "G"))
        assert runtime.created[0].closed == 2

    def test_failing_save_and_failing_cleanup_still_report_the_save_error(self, grammar, projects, runtime):
        runtime.close_errors = [OSError("disk full"), OSError("again")]
        with pytest.raises(OSError, match="disk full"):
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert not os.path.exists(os.path.join(projects, "G"))

    def test_removal_failure_is_reported_not_swallowed(self, grammar, projects, runtime, monkeypatch):
        def refuse(path, *a, **k):
            raise PermissionError("locked")
        monkeypatch.setattr(hermitcrab.shutil, "rmtree", refuse)
        FakeImporter.error = RuntimeError("root cause")
        with pytest.raises(RuntimeError, match="root cause") as e:
            hermitcrab.ImportHermitCrabGrammar(grammar, projects, "G")
        assert any("locked" in n for n in getattr(e.value, "__notes__", []))


class TestCommandLine:
    def run(self, monkeypatch, capsys, behaviour, tmp_path):
        monkeypatch.setattr(hermitcrab, "ImportHermitCrabGrammar", behaviour)
        code = hermitcrab.main([str(tmp_path / "g.xml"), str(tmp_path), "--name", "N"])
        return code, capsys.readouterr()

    def test_refusal_exits_7_and_names_the_path(self, monkeypatch, capsys, tmp_path):
        def refuse(*a, **k):
            raise HermitCrabImportRefusal("HermitCrabInput/Language/X", "nope (unsupported)")
        code, out = self.run(monkeypatch, capsys, refuse, tmp_path)
        assert code == 7 and "REFUSED HermitCrabInput/Language/X" in out.err

    def test_failure_exits_2(self, monkeypatch, capsys, tmp_path):
        def fail(*a, **k):
            raise RuntimeError("boom")
        code, out = self.run(monkeypatch, capsys, fail, tmp_path)
        assert code == 2 and "FAILED RuntimeError: boom" in out.err

    def test_success_prints_unmapped_notes_to_stderr(self, monkeypatch, capsys, tmp_path):
        (tmp_path / "N").mkdir()

        def ok(*a, **k):
            return {"project": "P", "name": "N", "counts": {}, "guid_map": {},
                    "unmapped": ["some/path: note text"]}
        code, out = self.run(monkeypatch, capsys, ok, tmp_path)
        assert code == 0 and "OK P" in out.out
        assert "NOTE unmapped: some/path: note text" in out.err
        assert "note text" in (tmp_path / "N" / "author-response.json").read_text()

    def test_bad_usage_exits_1(self, capsys):
        assert hermitcrab.main([]) == 1


class TestEnvText:
    seg = {"s1": "a", "s2": "b"}
    abbrev = {"nc1": "C"}

    def text(self, env):
        return hermitcrab._env_text(env, self.abbrev, self.seg)

    def test_both_sides(self):
        env = Env(left=[EnvTerm(nc="nc1")], right=[EnvTerm(seg="s1")])
        assert self.text(env) == "/ [C] _ a"

    def test_left_anchor_attaches_to_first_term(self):
        assert self.text(Env(left=[EnvTerm(seg="s1"), EnvTerm(seg="s2")],
                             left_anchored=True)) == "/ #a b _"

    def test_right_anchor_attaches_to_last_term(self):
        assert self.text(Env(right=[EnvTerm(seg="s1"), EnvTerm(seg="s2")],
                             right_anchored=True)) == "/ _ a b#"

    def test_anchor_with_no_terms_is_a_bare_boundary(self):
        assert self.text(Env(left_anchored=True, right_anchored=True)) == "/ # _ #"

    def test_optional_terms_are_parenthesised(self):
        env = Env(left=[EnvTerm(nc="nc1", optional=True)], right=[EnvTerm(seg="s2", optional=True)])
        assert self.text(env) == "/ ([C]) _ (b)"

    def test_empty_environment(self):
        assert self.text(Env()) == "/ _"


class TestAffixForm:
    @pytest.mark.parametrize("shape,prefix,expected", [
        ("ta+", True, "ta"), ("+ed", False, "ed"), ("ta", True, "ta"), ("ed", False, "ed"),
        ("", True, None), ("+", False, None), ("t+a+", True, None), ("+t+a", False, None),
        (None, True, None),
    ])
    def test_cases(self, shape, prefix, expected):
        assert affix_form(shape, prefix) == expected
