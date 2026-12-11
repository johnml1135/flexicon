#
#   ParserParametersOperations.pyi
#
#   Type stubs for ParserParametersOperations
#

from typing import Any, Optional
from ..BaseOperations import BaseOperations

class ParserParametersOperations(BaseOperations[Any]):
    """Read and write MoMorphData.ParserParameters"""

    def GetParameters(self) -> dict[str, Any]: ...
    def GetXml(self) -> Optional[str]: ...
    def SetParameters(
        self,
        hc: Optional[dict[str, Any]] = None,
        xample: Optional[dict[str, Any]] = None,
        compound_rules: Optional[dict[str, int]] = None,
        active_parser: Optional[str] = None,
    ) -> dict[str, Any]: ...
