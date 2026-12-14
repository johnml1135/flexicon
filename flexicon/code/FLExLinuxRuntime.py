#
#   FLExLinuxRuntime.py
#
#   Module: Linux runtime support: starts pythonnet on CoreCLR, loads the
#           net8 SIL.LCModel assemblies from FLEXICON_LCM_DIR, and brings
#           up the SIL ICU 70 libraries and the SLDR.
#
#   Platform: Python.NET (CoreCLR)
#             SIL.LCModel 11 (net8)
#
#   Copyright 2026
#

"""
Linux runtime support for flexicon.

On Windows flexicon runs on .NET Framework inside an installed FieldWorks.
Linux has no FieldWorks install flexicon can use, so it runs the net8 build
of SIL.LCModel on CoreCLR instead. The assemblies, the SIL ICU 70 shared
libraries, ``libMono.Unix.so`` and a small precompiled helper assembly live in
one directory named by the ``FLEXICON_LCM_DIR`` environment variable. Build
that directory with ``scripts/linux/publish-lcm.sh``.

Nothing here runs on Windows; ``FLExGlobals`` calls :func:`load_coreclr`
only when ``sys.platform != "win32"``.

Every missing piece raises :class:`FLExLinuxRuntimeError` naming the piece and
the fix. There is no fallback to a degraded mode: a half-initialised ICU or
SLDR makes LCM rename the project's writing-system files (issue #249).
"""

import logging
import os
import sys

logger = logging.getLogger(__name__)

LCM_DIR_ENV_VAR = "FLEXICON_LCM_DIR"
PROJECTS_DIR_ENV_VAR = "FLEXICON_PROJECTS_DIR"

#: Managed assemblies that must be in FLEXICON_LCM_DIR, in load order.
LCM_ASSEMBLIES = [
    "SIL.Core",
    "SIL.LCModel.Core",
    "SIL.LCModel.Utils",
    "SIL.LCModel",
    "SIL.WritingSystems",
    "icu.net",
    "Flexicon.Headless",
]

ICU_MAJOR = "70"
#: SIL's ICU 70 build, in dependency order (data first).
ICU_LIBRARIES = [
    "libicudata.so.70",
    "libicuuc.so.70",
    "libicui18n.so.70",
    "libicuio.so.70",
    "libicutu.so.70",
]

FIX_HINT = (
    "Build the directory with scripts/linux/publish-lcm.sh (see "
    "docs/LINUX.md), then set %s to it." % LCM_DIR_ENV_VAR
)

_state = {"lcm_dir": None, "icu_done": False}


class FLExLinuxRuntimeError(Exception):
    """A piece of the Linux runtime is missing or failed to start."""


def _is_windows():
    return sys.platform == "win32"


def GetLcmDir():
    """
    Return the validated FLEXICON_LCM_DIR as an absolute path.

    Raises:
        FLExLinuxRuntimeError: variable unset, not a directory, or missing
            assemblies / ICU libraries / libMono.Unix.so.
    """
    value = os.environ.get(LCM_DIR_ENV_VAR, "").strip().strip('"')
    if not value:
        raise FLExLinuxRuntimeError(
            "%s is not set. On Linux flexicon needs the net8 SIL.LCModel "
            "assemblies and SIL ICU 70. %s" % (LCM_DIR_ENV_VAR, FIX_HINT)
        )
    if not os.path.isdir(value):
        raise FLExLinuxRuntimeError(
            "%s is set to '%s', which is not an existing directory. %s"
            % (LCM_DIR_ENV_VAR, value, FIX_HINT)
        )
    value = os.path.abspath(value)
    missing = [
        a + ".dll" for a in LCM_ASSEMBLIES if not os.path.isfile(os.path.join(value, a + ".dll"))
    ]
    if missing:
        raise FLExLinuxRuntimeError(
            "%s ('%s') is missing assemblies: %s. %s"
            % (LCM_DIR_ENV_VAR, value, ", ".join(missing), FIX_HINT)
        )
    missing = [
        l for l in ICU_LIBRARIES + ["libMono.Unix.so"] if not os.path.isfile(os.path.join(value, l))
    ]
    if missing:
        raise FLExLinuxRuntimeError(
            "%s ('%s') is missing native libraries: %s. ICU 70 is SIL's build "
            "(libicu70-fw); libMono.Unix.so comes from the Mono.Posix.NETStandard "
            "package. %s" % (LCM_DIR_ENV_VAR, value, ", ".join(missing), FIX_HINT)
        )
    icu_data = os.path.join(value, "IcuData", "icudt70l", "nfc_fw.nrm")
    if not os.path.isfile(icu_data):
        raise FLExLinuxRuntimeError(
            "%s ('%s') has no IcuData/icudt70l/nfc_fw.nrm (SIL normalization "
            "data from the SIL.LCModel.Core package). %s"
            % (LCM_DIR_ENV_VAR, value, FIX_HINT)
        )
    return value


def GetProjectsDir():
    """
    Directory holding FieldWorks projects (``<name>/<name>.fwdata``).

    ``FLEXICON_PROJECTS_DIR`` wins; otherwise the FieldWorks-on-Linux default
    ``~/.local/share/fieldworks/Projects``.
    """
    value = os.environ.get(PROJECTS_DIR_ENV_VAR, "").strip().strip('"')
    if value:
        return os.path.abspath(value)
    return os.path.join(os.path.expanduser("~"), ".local", "share", "fieldworks", "Projects")


def _runtimeconfig_path(lcm_dir):
    """
    Path of the runtimeconfig.json written by publish-lcm.sh.

    Required, not synthesised: a config written on the fly would hide a
    directory that was not built by the publish script (and so may lack other
    pieces the script adds).
    """
    shipped = os.path.join(lcm_dir, "flexicon.runtimeconfig.json")
    if not os.path.isfile(shipped):
        raise FLExLinuxRuntimeError(
            "%s ('%s') has no flexicon.runtimeconfig.json. %s"
            % (LCM_DIR_ENV_VAR, lcm_dir, FIX_HINT)
        )
    return shipped


def load_coreclr():
    """
    Start pythonnet on CoreCLR. Must run before the first ``import clr``.

    A runtime already loaded by the host process (for example one the caller
    chose with ``pythonnet.load``) is left alone.
    """
    if not sys.platform.startswith("linux"):
        raise FLExLinuxRuntimeError(
            "flexicon supports Windows and Linux; platform '%s' (for example "
            "macOS) is not supported." % sys.platform
        )
    lcm_dir = GetLcmDir()
    import pythonnet

    info = pythonnet.get_runtime_info()
    if info is not None and info.kind != "CoreCLR":
        raise FLExLinuxRuntimeError(
            "pythonnet is already running on the '%s' runtime, but the net8 "
            "SIL.LCModel needs CoreCLR. Load flexicon before anything else "
            "starts a .NET runtime, and unset PYTHONNET_RUNTIME (or set it to "
            "coreclr)." % info.kind
        )
    if info is None:
        logger.info("Loading CoreCLR (runtime config for %s)", lcm_dir)
        try:
            pythonnet.load("coreclr", runtime_config=_runtimeconfig_path(lcm_dir))
        except Exception as e:
            raise FLExLinuxRuntimeError(
                "pythonnet could not start CoreCLR: %s. Install a .NET 8 (or "
                "newer) runtime: https://dotnet.microsoft.com/download" % e
            ) from e
    _state["lcm_dir"] = lcm_dir
    return lcm_dir


def add_assemblies():
    """Load the net8 LCM assemblies from FLEXICON_LCM_DIR by full path."""
    import clr

    lcm_dir = _state["lcm_dir"] or GetLcmDir()
    if lcm_dir not in sys.path:
        sys.path.append(lcm_dir)
    for name in LCM_ASSEMBLIES:
        clr.AddReference(os.path.join(lcm_dir, name + ".dll"))
    return lcm_dir


def init_icu_and_sldr():
    """
    Load SIL ICU 70 and point icu.net and LibLCM at it. Idempotent.

    Mirrors what ``FwUtils.InitializeIcu`` does on Windows: preload the
    native libraries, set the icu.net data directory, and map LibLCM's
    ``icuuc70.dll`` import onto ``libicuuc.so.70``. The SLDR itself is
    initialised by ``FLExInitialize`` as on Windows.
    """
    if _state["icu_done"]:
        return
    import clr
    import System
    import Icu
    from System.Runtime.InteropServices import NativeLibrary, DllImportResolver
    from SIL.LCModel.Core.Text import CustomIcu

    lcm_dir = _state["lcm_dir"] or GetLcmDir()
    paths = {}
    for lib in ICU_LIBRARIES:
        full = os.path.join(lcm_dir, lib)
        try:
            NativeLibrary.Load(full)
        except Exception as e:
            raise FLExLinuxRuntimeError(
                "Could not load %s: %s. SIL ICU 70 needs glibc >= 2.34 and "
                "libstdc++ >= 12. %s" % (full, e, FIX_HINT)
            ) from e
        paths[lib] = full
    icuuc = paths["libicuuc.so.70"]

    data_dir = os.path.join(lcm_dir, "IcuData", "icudt70l")
    Icu.Wrapper.DataDirectory = data_dir
    os.environ["ICU_DATA"] = data_dir

    def _resolve(name, assembly, search_path):
        if name.lower() == "icuuc%s.dll" % ICU_MAJOR:
            return NativeLibrary.Load(icuuc)
        return System.IntPtr.Zero

    # Keep a reference: the delegate must outlive the process-wide registration.
    _state["resolver"] = DllImportResolver(_resolve)
    NativeLibrary.SetDllImportResolver(
        clr.GetClrType(CustomIcu).Assembly, _state["resolver"]
    )
    CustomIcu.InitIcuDataDir()
    if not CustomIcu.HaveCustomIcuLibrary:
        raise FLExLinuxRuntimeError(
            "SIL ICU 70 loaded but LibLCM did not accept it "
            "(CustomIcu.HaveCustomIcuLibrary is False). %s" % FIX_HINT
        )
    _state["icu_done"] = True
    logger.info("SIL ICU 70 initialised from %s", lcm_dir)


def assembly_version(type_):
    """System.Version of the assembly that defines the .NET class ``type_``."""
    import clr

    return clr.GetClrType(type_).Assembly.GetName().Version
