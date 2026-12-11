#
#   FLExLinuxLCM.py
#
#   Module: Python implementations of the LCM host interfaces that
#           FieldWorks supplies on Windows (ILcmDirectories,
#           IProjectIdentifier), for the Linux CoreCLR runtime.
#
#   Platform: Python.NET (CoreCLR)
#             SIL.LCModel 11 (net8)
#
#   Copyright 2025
#

"""
LCM needs an ``ILcmDirectories`` and an ``IProjectIdentifier`` to open or
create a project. On Windows they come from FieldWorks' ``FwDirectoryFinder``
and ``ProjectId`` (FieldWorks UI assemblies). Neither interface has a public
implementation in SIL.LCModel, and the FieldWorks classes are not available
on Linux, so these small Python subclasses stand in for them (the same shape
as Motif's ``FwDataProjectLoader``).

Only importable once the CoreCLR runtime and LCM assemblies are loaded, that
is, after ``FLExGlobals.InitialiseFWGlobals()`` has run on Linux.
"""

import os

from SIL.LCModel import ILcmDirectories, IProjectIdentifier, BackendProviderType

from . import FLExLinuxRuntime


class LinuxLcmDirectories(ILcmDirectories):
    """``ILcmDirectories`` over plain directories."""

    # Required by pythonnet to emit a real .NET type implementing the interface.
    __namespace__ = "Flexicon.Linux"

    def __init__(self, projects_dir, template_dir):
        self._projects = projects_dir
        self._templates = template_dir

    @property
    def ProjectsDirectory(self):
        return self._projects

    def get_ProjectsDirectory(self):
        return self._projects

    @property
    def TemplateDirectory(self):
        return self._templates

    def get_TemplateDirectory(self):
        return self._templates


class LinuxProjectId(IProjectIdentifier):
    """``IProjectIdentifier`` for an XML (.fwdata) project."""

    __namespace__ = "Flexicon.Linux"

    def __init__(self, path):
        self._path = path
        self._name = os.path.splitext(os.path.basename(path))[0]

    Name = property(lambda self: self._name)
    UiName = property(lambda self: self._name)
    Handle = property(lambda self: self._path)
    PipeHandle = property(lambda self: self._path)
    ProjectFolder = property(lambda self: os.path.dirname(self._path))
    Type = property(lambda self: BackendProviderType.kXML)

    @property
    def Path(self):
        return self._path

    @Path.setter
    def Path(self, value):
        self._path = value

    # pythonnet dispatches interface members to these accessor names.
    def get_Name(self):
        return self._name

    def get_UiName(self):
        return self._name

    def get_Path(self):
        return self._path

    def set_Path(self, value):
        self._path = value

    def get_Handle(self):
        return self._path

    def get_PipeHandle(self):
        return self._path

    def get_ProjectFolder(self):
        return os.path.dirname(self._path)

    def get_Type(self):
        return BackendProviderType.kXML


def GetTemplateDir():
    """Templates directory: ``FLEXICON_TEMPLATES_DIR`` or ``<projects>/../Templates``."""
    value = os.environ.get("FLEXICON_TEMPLATES_DIR", "").strip().strip('"')
    if value:
        return os.path.abspath(value)
    return os.path.join(os.path.dirname(FLExLinuxRuntime.GetProjectsDir()), "Templates")


def GetLcmDirectories():
    """The ``ILcmDirectories`` for this machine."""
    return LinuxLcmDirectories(FLExLinuxRuntime.GetProjectsDir(), GetTemplateDir())


def MakeProjectId(project_file_name):
    """
    ``IProjectIdentifier`` for ``project_file_name``: a full path to a
    ``.fwdata`` file, or ``<name>.fwdata`` which is resolved to
    ``<projects dir>/<name>/<name>.fwdata`` as FieldWorks does.
    """
    if not os.path.isabs(project_file_name):
        name = os.path.splitext(os.path.basename(project_file_name))[0]
        project_file_name = os.path.join(
            FLExLinuxRuntime.GetProjectsDir(), name, os.path.basename(project_file_name)
        )
    return LinuxProjectId(project_file_name)
