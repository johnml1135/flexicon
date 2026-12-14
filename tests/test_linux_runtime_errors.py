#
#   test_linux_runtime_errors.py
#
#   Offline tests for the named refusals of FLExLinuxRuntime.load_coreclr().
#   No .NET runtime is started: the module is loaded straight from its file
#   (it does not import clr at import time) and pythonnet is faked.
#
#   Platform: any
#
#   Copyright 2026
#

import importlib.util
import os
import sys
import types

import pytest

_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "flexicon",
    "code",
    "FLExLinuxRuntime.py",
)


@pytest.fixture
def rt():
    spec = importlib.util.spec_from_file_location("_flexicon_linux_runtime_under_test", _PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake_pythonnet(monkeypatch, kind):
    fake = types.ModuleType("pythonnet")
    fake.get_runtime_info = lambda: None if kind is None else types.SimpleNamespace(kind=kind)
    fake.load = lambda *a, **k: pytest.fail("must not load a runtime here")
    monkeypatch.setitem(sys.modules, "pythonnet", fake)


def test_refuses_when_another_runtime_is_loaded(rt, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(rt, "GetLcmDir", lambda: "/lcm")
    _fake_pythonnet(monkeypatch, "Mono")
    with pytest.raises(rt.FLExLinuxRuntimeError, match="already running on the 'Mono' runtime"):
        rt.load_coreclr()


def test_refuses_unsupported_platform(rt, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(rt.FLExLinuxRuntimeError, match="not supported"):
        rt.load_coreclr()


def test_refuses_dir_without_shipped_runtimeconfig(rt, tmp_path):
    with pytest.raises(rt.FLExLinuxRuntimeError, match="flexicon.runtimeconfig.json"):
        rt._runtimeconfig_path(str(tmp_path))


def test_refuses_unset_lcm_dir(rt, monkeypatch):
    monkeypatch.delenv("FLEXICON_LCM_DIR", raising=False)
    with pytest.raises(rt.FLExLinuxRuntimeError, match="FLEXICON_LCM_DIR is not set"):
        rt.GetLcmDir()
