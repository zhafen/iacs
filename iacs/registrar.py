"""iacs's own Registrar: emc2p's generic Registrar, extended with the
architecture-specific derive pipeline (impact/cost scoring, see
``iacs.dataflows.base_etl``) and the HTML audit report convenience method.

Components
----------
- how: How does iacs load and query an architecture?
- how_parent: iacs_registry
"""
from __future__ import annotations

from pathlib import Path
from types import ModuleType

from emc2p.registrar import Registrar as _BaseRegistrar


class Registrar(_BaseRegistrar):
    """User-facing interface to a registry, with iacs's own derive pipeline.

    Components
    ----------
    - how: How does iacs plug its own scoring into loading?
    """

    def _base_etl_module(self) -> ModuleType:
        from iacs.dataflows import base_etl
        return base_etl

    def generate_report(self, output_path: str | Path = "iacs_report.html") -> str:
        """DEPRECATED: render a self-contained HTML audit report and save it.

        Runs the ``audit.report`` dataflow against the current registry,
        producing a report with an aggregated cost-impact plot and a
        navigable requirements tree -- names only, no candidate solutions
        shown at all. For an actual requirement/solution report, use
        ``scripts/generate_requirement_tree_report.py`` instead; this
        method is kept only for callers that still depend on it.

        Args:
            output_path: File path to write the report to. Defaults to
                "iacs_report.html" in the current directory.

        Returns:
            The path the report was written to.

        Components
        ----------
        - how: How was the deprecated all-in-one audit page produced?
        """
        result = self.execute("audit.report", output_path=str(output_path))
        return result["report_path"]
