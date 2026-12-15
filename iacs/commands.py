"""Core command logic shared between the MCP server and CLI.

Components
----------
- how: How do the MCP server and CLI share one implementation?
- how_parent: iacs_interfaces
"""
from __future__ import annotations

import os
import tempfile
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
import emc2p

from emc2p.validate_write import CONSOLIDATION_GUIDANCE

if TYPE_CHECKING:
    from iacs.registrar import Registrar

MANIFEST_ENV_VAR = "IACS_MANIFEST"
DATABASE_URL_ENV_VAR = "IACS_DATABASE_URL"
EXAMPLE_MANIFEST = Path(__file__).parent.parent / "examples" / "example"
BUILTINS_DIR = Path(__file__).parent / "builtins"
IACS_MANIFEST_DIR = Path(__file__).parent / "iacs_manifest"
EMC2P_BUILTINS_DIR = Path(emc2p.__file__).parent / "builtins"


def parse_manifest_env() -> list[str]:
    """Return manifest paths from the environment variable, or the built-in example.

    Components
    ----------
    - how: How is the manifest to load chosen?
    - how_parent: iacs_command_registry_choice
    """
    raw = os.environ.get(MANIFEST_ENV_VAR)
    if not raw:
        return [str(EXAMPLE_MANIFEST)]
    return [p.strip() for p in raw.split(os.pathsep) if p.strip()]


def parse_database_url_env() -> str | None:
    """Return an existing registry's database URL from the environment
    variable, if set -- lets a caller point this server at someone else's
    already-populated registry (e.g. story-simulator's own per-save
    Postgres schema) instead of always building a fresh one from a
    manifest.

    Components
    ----------
    - how: How is the saved registry to open chosen?
    - how_parent: iacs_command_registry_choice
    """
    return (os.environ.get(DATABASE_URL_ENV_VAR) or "").strip() or None


def get_manifest_path_str(manifest_paths: list[str] | None = None) -> str:
    """Format manifest path info as a human-readable string.

    If ``manifest_paths`` is given, report those paths (e.g. from --manifest).
    Otherwise read from the environment variable or fall back to the built-in example.

    Components
    ----------
    - how: How is the loaded manifest reported?
    - how_parent: iacs_command_registry_choice
    """
    if manifest_paths is not None:
        paths_str = ", ".join(repr(p) for p in manifest_paths)
        return f"Manifest path(s): {paths_str} (from --manifest argument)"
    raw = os.environ.get(MANIFEST_ENV_VAR)
    if raw:
        paths = [p.strip() for p in raw.split(os.pathsep) if p.strip()]
        source = f"from {MANIFEST_ENV_VAR} environment variable"
    else:
        paths = [str(EXAMPLE_MANIFEST)]
        source = f"built-in default (set {MANIFEST_ENV_VAR} to override)"
    paths_str = ", ".join(repr(p) for p in paths)
    return f"Manifest path(s): {paths_str} ({source})"


def cmd_list_component_types(reg: "Registrar") -> str:
    """Return a summary of loaded and available-but-ungenerated component types.

    Components
    ----------
    - how: How does the AI see every kind of data already stored or possible to generate?
    - how_parent: iacs_command_inspection
    """
    loaded = reg.registry.component_types
    audit_map = available_audit_components()
    unloaded = {ct: df for ct, df in audit_map.items() if ct not in loaded}
    lines = [f"Loaded component types: {loaded}"]
    if unloaded:
        lines.append("\nAvailable audit components (not yet generated):")
        for comp_type, dataflow in unloaded.items():
            lines.append(f"  - {comp_type}: run run_dataflow('{dataflow}') to generate")
    return "\n".join(lines)


def cmd_view_component(reg: "Registrar", component_type: str, format: str = "csv") -> str:
    """Return all data for a component type as CSV or markdown.

    Components
    ----------
    - how: How is one component type shown?
    - how_parent: iacs_command_inspection
    """
    df = reg.view(component_type).to_pandas()
    if format == "markdown":
        return df.to_markdown(index=False)
    return df.to_csv(index=False)


def cmd_view_entity(reg: "Registrar", entity_id: str, format: str = "markdown") -> str:
    """Return all component data for a specific entity.

    Components
    ----------
    - how: How is one entity shown?
    - how_parent: iacs_command_inspection
    """
    return reg.view_entity(entity_id, format=format)


# Fixed source key for every cmd_merge_yaml call, so repeated ad hoc
# writes through this tool are attributed to the same source rather than
# each getting its own synthetic file identity -- same convention
# story-simulator's own WORLD_FILE_ID uses for its update_registry tool.
MERGE_YAML_SOURCE_ID = "merge_yaml"


def cmd_merge_yaml(reg: "Registrar", yaml_string: str) -> str:
    """Validate then merge entity-first YAML into the registry.

    Runs `Registrar.validate_write`'s mechanical safety checks first
    (component-named-as-nested-entity, unknown component type) -- if
    either fails, raises before anything is merged. The bare-mapping
    check (a component given as a dict instead of a list) runs
    automatically inside `update()` itself.

    Components
    ----------
    - how: How is new YAML checked and merged?
    - how_parent: iacs_command_writing
    """
    reg.validate_write(yaml_string)
    reg.update(yaml_strings={MERGE_YAML_SOURCE_ID: yaml_string})
    return "Merged into the registry."


def cmd_review_components(reg: "Registrar", limit: int = 20) -> str:
    """Return every data-bearing component type at once, plus consolidation
    guidance, for the caller to review.

    Components
    ----------
    - how: How are all component types reviewed for consolidation?
    - how_parent: iacs_command_inspection
    """
    return f"{reg.summarize_components(limit)}\n\n{CONSOLIDATION_GUIDANCE}"


def cmd_run_dataflow(reg: "Registrar", name: str) -> str:
    """Execute a dataflow, returning a status string listing any new component types.

    Components
    ----------
    - how: How is a dataflow run on request?
    - how_parent: iacs_command_dataflows
    """
    before = set(reg.registry.component_types)
    reg.execute(name)
    after = set(reg.registry.component_types)
    added = sorted(after - before)
    if added:
        return f"Dataflow {name!r} complete. New component types: {added}"
    return f"Dataflow {name!r} complete. No new component types added."


def cmd_generate_report(reg: "Registrar", output_path: str = "iacs_report.html") -> str:
    """DEPRECATED: render the HTML audit report (cost-impact plot + a bare
    requirement-name tree, no solutions shown) and save it. Use
    scripts/generate_requirement_tree_report.py for an actual
    requirement/solution report instead; this is kept only for callers that
    still depend on it.

    Components
    ----------
    - how: How was the deprecated all-in-one audit page produced?
    - how_parent: iacs_command_dataflows
    """
    path = reg.generate_report(output_path)
    return f"Report written to {path}"


def _render_architecture_diagram_html(mermaid: str, intro: str) -> str:
    """Standalone HTML page for a Mermaid diagram, openable directly (e.g.
    via ``file://``) with no other tooling -- mermaid.js loads from a CDN,
    same as the markdown renderer's own GitHub-hosted preview needs
    nothing else installed either.

    Components
    ----------
    - how_parent: iacs_command_dataflows
    """
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Architecture diagram</title>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; }}
  .mermaid {{ overflow-x: auto; }}
</style>
</head>
<body>
<h1>Architecture diagram</h1>
<p>{intro}</p>
<pre class="mermaid">
{mermaid}
</pre>
<script>mermaid.initialize({{ startOnLoad: true }});</script>
</body>
</html>
"""


def cmd_generate_architecture_diagram(
    reg: "Registrar", output_path: str = "iacs_architecture.md", root: str | None = None
) -> str:
    """Render a Mermaid architecture diagram and save it as Markdown or HTML.

    Built from whatever ``calls``/``imports``/entity data is already loaded
    in ``reg`` -- for application code this means loading the package's
    source directory itself (picked up automatically as ``.py`` files by
    ``load_manifest``), not just a project's requirement manifest.

    With no ``root``, renders the whole-project overview: one node per
    file (``build_architecture_graph``). With ``root`` (an entity hash,
    display_alias, or path substring -- e.g. a function name), renders instead the
    entity-level reachability trace outward from that one entry point
    (``build_call_reachability``), grouped into one subgraph per file.

    ``output_path``'s own extension picks the format: ``.html`` renders a
    standalone page (mermaid.js from a CDN, no separate viewer needed);
    anything else renders the Markdown/mermaid-fence form GitHub and
    Claude Artifacts already know how to preview natively.

    Components
    ----------
    - how: How is an architecture diagram generated?
    - how_parent: iacs_command_dataflows
    """
    from iacs.views.architecture_graph import (
        build_architecture_graph,
        build_call_reachability,
        render_mermaid,
        render_reachability_mermaid,
    )

    if root is not None:
        graph = build_call_reachability(reg, root)
        mermaid = render_reachability_mermaid(graph)
        intro = (
            f"Entities reachable from `{root}` by following `calls` edges outward "
            "(the root is highlighted); grouped into one subgraph per source file, "
            "except where noted next. An entity that itself makes two or more calls "
            "gets its call targets pulled into their own subgraph instead, chained "
            "top to bottom by dotted arrows in the order it actually calls them "
            "(skipping over any unresolved call in between). A solid `calls` arrow "
            "landing on a node inside such a subgraph is drawn to the subgraph's own "
            "boundary instead, but always starts from the specific node making the "
            "call, even if that node is itself inside a subgraph. One call with one "
            "destination stays a plain arrow -- there's no order to show."
        )
    else:
        graph = build_architecture_graph(reg)
        mermaid = render_mermaid(graph)
        intro = "Solid arrows are calls, dashed arrows are imports."

    path = Path(output_path)
    if path.suffix.lower() == ".html":
        content = _render_architecture_diagram_html(mermaid, intro)
    else:
        content = f"# Architecture diagram\n\n{intro}\n\n```mermaid\n{mermaid}\n```\n"
    if path.parent != Path("."):
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Architecture diagram written to {path}"


def cmd_refresh(reg: "Registrar") -> str:
    """Run the ETL export and write normalised YAML back to the original source paths.

    Executes the etl.export_manifest dataflow against the already-loaded
    registry (which has gone through load → validate → derive) and saves
    each file to its original location, effectively round-tripping the
    manifest through the pipeline.

    Components
    ----------
    - how: How are source files rewritten in normalized form?
    - how_parent: iacs_command_writing
    """
    saved = reg.export_manifest()
    if not saved:
        return "No EC files to refresh."
    lines = [f"Refreshed {len(saved)} file(s):"]
    lines.extend(f"  {p}" for p in saved)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Format guide helpers
# ---------------------------------------------------------------------------

def _get_description(component_list: list) -> str:
    for item in component_list:
        if isinstance(item, dict) and "description" in item:
            return str(item["description"]).strip()
    return ""


def _format_field_entry(field_name: str, meta: dict) -> str:
    line = f"- {field_name}"
    ftype = meta.get("type")
    if ftype:
        line += f": {ftype}"
    extras = []
    if meta.get("nullable") is False:
        extras.append("required")
    default = meta.get("default")
    if default is not None:
        extras.append(f"default: {default}")
    frange = meta.get("range")
    if frange is not None:
        extras.append(f"range: {frange}")
    if extras:
        line += f" ({', '.join(str(e) for e in extras)})"
    fdesc = meta.get("description")
    if fdesc:
        line += f" — {str(fdesc).strip()}"
    return line


def _extract_component_spec(comp_name: str, comp_list: list) -> str:
    desc = _get_description(comp_list)
    lines = [f"### {comp_name}", desc]
    field_lines = []
    for item in comp_list:
        if not isinstance(item, dict) or "field" not in item:
            continue
        field_val = item["field"]
        if not isinstance(field_val, dict):
            continue
        is_schema_case = (
            all(isinstance(v, (dict, type(None))) for v in field_val.values())
            and any(isinstance(v, dict) for v in field_val.values())
        )
        if is_schema_case:
            for fname, fmeta in field_val.items():
                if isinstance(fmeta, dict):
                    field_lines.append("  " + _format_field_entry(fname, fmeta))
        else:
            fname = field_val.get("value", "value")
            meta = {k: v for k, v in field_val.items() if k != "value"}
            field_lines.append("  " + _format_field_entry(fname, meta))
    if field_lines:
        lines.append("Fields:")
        lines.extend(field_lines)
    return "\n".join(lines)


def build_format_description() -> str:
    """Assemble the format guide string from builtins YAML files.

    Components
    ----------
    - how: How is the EC format described to an AI?
    - how_parent: iacs_command_writing
    """
    guide_data = yaml.safe_load(
        (IACS_MANIFEST_DIR / "format_guide.yaml").read_text(encoding="utf-8")
    )
    comp_data = yaml.safe_load(
        (BUILTINS_DIR / "components.yaml").read_text(encoding="utf-8")
    )

    fmt = guide_data["entity_first_yaml_format"]
    intro = _get_description(fmt.get("data", []))
    rules = _get_description(fmt.get("format_rules", []))
    example = _get_description(fmt.get("canonical_example", []))

    iacs_comp = comp_data.get("iacs_component", {})
    comp_sections: list[str] = []

    def _collect_specs(mapping: dict) -> None:
        for comp_name, comp_val in mapping.items():
            if comp_name == "data":
                continue
            if isinstance(comp_val, list):
                comp_sections.append(_extract_component_spec(comp_name, comp_val))
            elif isinstance(comp_val, dict):
                if "data" in comp_val and isinstance(comp_val["data"], list):
                    comp_sections.append(_extract_component_spec(comp_name, comp_val["data"]))
                _collect_specs({k: v for k, v in comp_val.items() if k != "data"})

    _collect_specs(iacs_comp)

    # requirement, solution, consideration, and consideration_rating live in
    # emc2p now, not iacs_component -- see emc2p/builtins/auditing.yaml.
    # Their top-level keys aren't nested under an iacs_component-style
    # wrapper, so collect them directly.
    emc2p_auditing_data = yaml.safe_load(
        (EMC2P_BUILTINS_DIR / "auditing.yaml").read_text(encoding="utf-8")
    )
    _collect_specs({k: v for k, v in emc2p_auditing_data.items() if k != "file_info"})

    ds = comp_data.get("data_structure", {})
    if isinstance(ds.get("field"), list):
        comp_sections.append(_extract_component_spec("field", ds["field"]))

    comp_ref = "\n\n".join(comp_sections)
    return "\n\n".join([
        f"# Entity-First YAML Format\n\n{intro}",
        f"## Format Rules\n\n{rules}",
        f"## Built-in Component Types\n\n{comp_ref}",
        f"## Canonical Example\n\n{example}",
    ])


def validate_yaml_string(yaml_string: str) -> str:
    """Parse and validate entity-first YAML, returning a result message.

    Components
    ----------
    - how: How is YAML validated without being written?
    - how_parent: iacs_command_writing
    """
    try:
        yaml.safe_load(yaml_string)
    except yaml.YAMLError as exc:
        return f"YAML syntax error:\n{exc}"

    with tempfile.TemporaryDirectory() as tmp_dir:
        yaml_file = Path(tmp_dir) / "input.yaml"
        yaml_file.write_text(yaml_string, encoding="utf-8")
        try:
            from iacs.registrar import Registrar
            reg = Registrar.from_manifest(tmp_dir)
        except Exception:
            return f"Validation error:\n{traceback.format_exc()}"

    types = reg.registry.component_types
    return f"Valid. Component types found: {types}"


def available_audit_components() -> dict[str, str]:
    """Return a mapping of audit component type name to its run_dataflow argument.

    Components
    ----------
    - how: How are the runnable audits listed?
    - how_parent: iacs_command_dataflows
    """
    comp_data = yaml.safe_load(
        (BUILTINS_DIR / "components.yaml").read_text(encoding="utf-8")
    )
    audit_section = comp_data.get("iacs_component", {}).get("audit", {})
    return {
        key: f"audit.{key}"
        for key in audit_section
        if key != "data"
    }
