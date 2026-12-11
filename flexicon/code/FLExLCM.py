#
#   FLExLCM.py
#
#   Module:     Project access functions for FieldWorks Language Explorer
#               via SIL Language and Culture Model (LCM).
#               (Prior to FW 9 this was known as "FDO" -- "FieldWorks
#               Data Objects")
#
#   Platform: Python.NET
#             (ITsString doesn't work in IRONPython)
#             FieldWorks Version 9
#
#   Copyright Craig Farrow, 2008 - 2022
#

import os
import sys

import clr

clr.AddReference("System")
import System

_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    clr.AddReference("FwUtils")
    clr.AddReference("FieldWorks")
    clr.AddReference("FwCoreDlgs")
    clr.AddReference("FwControls")
    clr.AddReference("FdoUi")
clr.AddReference("SIL.Core")
clr.AddReference("SIL.Core.Desktop")
clr.AddReference("SIL.LCModel")
clr.AddReference("SIL.LCModel.Core")

# Classes needed for loading the Cache
from SIL.LCModel import LcmCache, LcmSettings, LcmFileHelper
from SIL.LCModel.Core.Cellar import CellarPropertyType as _LCMCellarPropertyType

if _IS_WINDOWS:
    from SIL.FieldWorks import ProjectId
    from SIL.FieldWorks.Common.Controls import ProgressDialogWithTask
    from SIL.FieldWorks.Common.FwUtils import ThreadHelper
    from SIL.FieldWorks.Common.FwUtils import FwDirectoryFinder
    from SIL.FieldWorks.Common.FwUtils import FwUtils
    from SIL.FieldWorks.FdoUi import FwLcmUI
    from SIL.FieldWorks.FwCoreDlgs import ChooseLangProjectDialog
else:
    # The FieldWorks UI assemblies do not exist on Linux. The host
    # interfaces LCM needs are Python subclasses (FLExLinuxLCM), and the
    # WinForms progress dialog does not exist, so nothing is an instance of it.
    from . import FLExLinuxLCM

    ProgressDialogWithTask = None

# Import Python mirror of CellarPropertyType constants
from .Shared.lcm_constants import CellarPropertyType
from .headless_ui import HeadlessLcmUI, HeadlessThreadedProgress

# --- Globals --------------------------------------------------------

CellarStringTypes = {
    _LCMCellarPropertyType.String,
}
CellarMultiStringTypes = {_LCMCellarPropertyType.MultiUnicode, _LCMCellarPropertyType.MultiString}
CellarAllStringTypes = CellarStringTypes | CellarMultiStringTypes
# -----------------------------------------------------------


def GetListOfProjects():
    # Enumerates local projects only; network drives are not yet supported.
    if _IS_WINDOWS:
        projectsPath = FwDirectoryFinder.ProjectsDirectory
    else:
        projectsPath = FLExLinuxLCM.GetLcmDirectories().ProjectsDirectory
    objs = os.listdir(str(projectsPath))
    projectList = []
    for dirname in objs:
        # FieldWorks can leave ghost directories, so we test
        # for the fwdata file, not just the directory. (Issue #48)
        suffix = LcmFileHelper.ksFwDataXmlFileExtension
        if os.path.isfile(os.path.join(projectsPath, dirname, dirname + suffix)):
            projectList.append(dirname)
    return sorted(projectList)


# -----------------------------------------------------------


def OpenProject(projectName, ui=None, progress=None):
    """
    Open a FieldWorks project.

    projectName:
        - Either the full path including ".fwdata" suffix, or
        - The name only, opened from the default project location.

    ui:
        - Optional ILcmUI implementation. When None (the default, since
          issue #285) a bare `HeadlessLcmUI()` is used: it never blocks and
          never silently discards a conflicting save, instead raising
          `FP_ConflictingSaveError` so the condition surfaces to the caller.
        - Interactive, FLEx-hosted callers that genuinely want the WinForms
          dialogs should pass `ui=FwLcmUI(None, ThreadHelper())` explicitly.
          `FwLcmUI` opens modal dialogs and marshals through
          `Control.Invoke`, which in a process with no message pump blocks
          the commit thread and, on a conflicting save, silently discards
          this session's unsaved writes. See issues #238 and #285.

    progress:
        - Optional ``IThreadedProgress`` implementation. When None (the
          default, since issue #289) a bare ``HeadlessThreadedProgress()``
          is used: it runs any progress task on the calling thread and
          allocates no WinForms handle.
        - Interactive callers that want the historical FieldWorks progress
          dialog may pass ``progress=ProgressDialogWithTask(ThreadHelper())``
          explicitly. That object is ``IDisposable`` and is disposed after
          the open completes so Win32 handles do not leak per call.
    """

    projectFileName = LcmFileHelper.GetXmlDataFileName(projectName)

    if _IS_WINDOWS:
        projId = ProjectId(projectFileName)
    else:
        projId = FLExLinuxLCM.MakeProjectId(projectFileName)

    if ui is None:
        ui = HeadlessLcmUI()
    if progress is None:
        progress = HeadlessThreadedProgress()
    if _IS_WINDOWS:
        dirs = FwDirectoryFinder.LcmDirectories
    else:
        dirs = FLExLinuxLCM.GetLcmDirectories()
    settings = LcmSettings()
    # Migration should be done within FieldWorks
    settings.DisableDataMigration = True

    # SIL.LCModel\LcmCache.cs
    # public static LcmCache CreateCacheFromExistingData(
    #    IProjectIdentifier projectId,
    #    string userWsIcuLocale,
    #    ILcmUI ui,
    #    ILcmDirectories dirs,
    #    LcmSettings settings,
    #    IThreadedProgress progressDlg)
    try:
        return LcmCache.CreateCacheFromExistingData(
            projId, "en", ui, dirs, settings, progress
        )
    finally:
        if ProgressDialogWithTask is not None and isinstance(progress, ProgressDialogWithTask):
            progress.Dispose()


# -----------------------------------------------------------


def DefaultProjectsDirectory():
    """The directory FieldWorks keeps projects in on this platform."""
    if _IS_WINDOWS:
        return str(FwDirectoryFinder.ProjectsDirectory)
    return str(FLExLinuxLCM.GetLcmDirectories().ProjectsDirectory)


def CreateBlankProject(projectFileName, analysisWs, vernacularWs, ui=None):
    """
    Create a new, blank, **seeded** project on disk and close it.

    ``projectFileName`` is the full path of the ``.fwdata`` file to create; its
    folder must already exist. The project is created with
    ``LcmCache.CreateCacheWithNewBlankLangProj`` (the call LCM's own test
    fixtures and headless tools use; it needs no FieldWorks install and no
    template folder). FieldWorks' New Project dialog instead calls the
    template-based ``LcmCache.CreateNewLangProj``
    (FieldWorks ``Src/FwCoreDlgs/FwNewLangProjectModel.cs`` line 269), which
    needs FieldWorks' ``Templates`` folder and an ``IThreadedProgress``. What
    that template adds over a blank project (phoneme set, boundary markers,
    parser parameters) is added here by ``Shared.project_seed``.

    A blank cache writes nothing until a unit of work commits: the file stays
    an 80-byte ``<languageproject version="7000072" />`` stub that cannot be
    reopened (``NullReferenceException`` in ``BackendProvider``). The seeding
    is that first commit, followed by ``IUndoStackManager.Save()`` (commits are
    asynchronous) and ``Dispose()``.
    """
    from SIL.LCModel import IUndoStackManager
    from SIL.LCModel.Infrastructure import NonUndoableUnitOfWorkHelper
    from .Shared import project_seed

    if _IS_WINDOWS:
        projId = ProjectId(projectFileName)
        dirs = FwDirectoryFinder.LcmDirectories
    else:
        projId = FLExLinuxLCM.MakeProjectId(projectFileName)
        dirs = FLExLinuxLCM.GetLcmDirectories()
    if ui is None:
        ui = HeadlessLcmUI()
    settings = LcmSettings()
    settings.DisableDataMigration = True

    cache = LcmCache.CreateCacheWithNewBlankLangProj(
        projId, analysisWs, vernacularWs, "en", ui, dirs, settings
    )
    try:

        def seed():
            project_seed.ensure_phoneme_set(cache)
            project_seed.ensure_boundary_marker(cache, "morpheme")
            project_seed.ensure_boundary_marker(cache, "word")
            project_seed.ensure_parser_parameters(cache)

        NonUndoableUnitOfWorkHelper.Do(cache.ActionHandlerAccessor, System.Action(seed))
        cache.ServiceLocator.GetService(IUndoStackManager).Save()
    finally:
        cache.Dispose()
