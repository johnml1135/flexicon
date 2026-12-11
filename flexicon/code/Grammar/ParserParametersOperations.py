#
#   ParserParametersOperations.py
#
#   Class: ParserParametersOperations
#          Read and write the parser parameters of a FieldWorks project
#          (MoMorphData.ParserParameters) -- the HermitCrab and XAmple
#          settings FieldWorks edits in Tools > Parser Parameters.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

from ..BaseOperations import BaseOperations, OperationsMethod
from ..Shared import parser_parameters, project_seed


class ParserParametersOperations(BaseOperations):
    """
    Parser parameters of a project: the ``<HC>`` (HermitCrab) and ``<XAmple>``
    settings, per-compound-rule ``maxApps``, and the active parser.

    HermitCrab's loader reads these (FieldWorks
    ``Src/LexText/ParserCore/HCLoader.cs`` lines 105-125): ``NoDefaultCompounding``,
    ``NotOnClitics``, ``AcceptUnspecifiedGraphemes``, ``Strata`` and the
    ``CompoundRules`` ``maxApps``; the parser itself uses ``MaxRoots``,
    ``DelReapps`` and the rest. Defaults and bounds are those of FieldWorks'
    Parser Parameters dialog (``ParserParametersDlg.cs``).

    Usage::

        from flexicon import FLExProject

        project = FLExProject()
        project.OpenProject("my project", writeEnabled=True)

        params = project.ParserParameters.GetParameters()
        print(params["HC"]["MaxRoots"])          # 2 unless set

        project.ParserParameters.SetParameters(
            hc={"MaxRoots": 3, "NoDefaultCompounding": True})

        project.CloseProject()
    """

    def _MorphData(self):
        return self.project.lp.MorphologicalDataOA

    @OperationsMethod
    def GetParameters(self):
        """
        Read the parser parameters.

        Returns:
            dict: ``{"HC": {...}, "XAmple": {...}, "CompoundRules":
                {guid: maxApps}, "ActiveParser": str or None}``. ``HC`` always
                holds every field (FieldWorks' default for any the project
                lacks); ``XAmple`` holds the fields present. Booleans and
                integers come back typed.

        Example:
            >>> hc = project.ParserParameters.GetParameters()["HC"]
            >>> hc["NotOnClitics"]
            True
        """
        morph_data = self._MorphData()
        xml_text = None if morph_data is None else morph_data.ParserParameters
        return parser_parameters.parse_parameters(
            None if xml_text is None else str(xml_text)
        )

    @OperationsMethod
    def GetXml(self):
        """The raw ``ParserParameters`` XML string, or ``None`` if unset."""
        morph_data = self._MorphData()
        value = None if morph_data is None else morph_data.ParserParameters
        return None if value is None else str(value)

    @OperationsMethod
    def SetParameters(self, hc=None, xample=None, compound_rules=None, active_parser=None):
        """
        Merge values into the parser parameters, creating them if the project
        has none (a blank project has a null string, which makes HermitCrab's
        loader throw).

        Only the values passed are changed; other values and any elements this
        class does not know are preserved. Every ``HC`` field missing from the
        XML is added with its default, as FieldWorks' dialog does.

        Args:
            hc (dict): HermitCrab fields: ``DelReapps`` (0..10), ``MaxRoots``
                (1..10), ``MaxAlternatives`` (0..1000000000), ``Strata`` (str,
                FieldWorks' stratum rule order string), and the bools
                ``NoDefaultCompounding``, ``NotOnClitics``,
                ``AcceptUnspecifiedGraphemes``, ``GuessRoots``,
                ``MergeAnalyses``, ``MergeMSAs``, ``MakePartialsFinal``.
            xample (dict): XAmple ints ``MaxNulls``, ``MaxPrefixes``,
                ``MaxInfixes``, ``MaxRoots``, ``MaxSuffixes``,
                ``MaxInterfixes``, ``MaxAnalysesToReturn``, each within the
                bounds the FieldWorks dialog enforces.
            compound_rules (dict): ``{compound rule guid: maxApps}``.
            active_parser (str): ``"HC"`` or ``"XAmple"``.

        Returns:
            dict: the parameters as ``GetParameters`` would now return them.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_ParameterError: Unknown field, wrong type, value outside the
                FieldWorks bounds, or existing XML that is not well-formed.

        Example:
            >>> project.ParserParameters.SetParameters(
            ...     hc={"MaxRoots": 3}, active_parser="HC")["HC"]["MaxRoots"]
            3
        """
        self._EnsureWriteEnabled()
        # Validate and build the new string before touching the project.
        new_xml = parser_parameters.apply_parameters(
            self.GetXml(),
            hc=hc,
            xample=xample,
            compound_rules=compound_rules,
            active_parser=active_parser,
        )
        with self._TransactionCM("Set parser parameters"):
            cache = self.project.project
            project_seed.ensure_parser_parameters(cache)
            self._MorphData().ParserParameters = new_xml
        return self.GetParameters()
