"""MCP server exposing iacs registry tools.

Components
----------
- how: How does an AI host design and audit an architecture?
- how_parent: iacs_ai_interface
"""
from __future__ import annotations

import weakref

from mcp.server.fastmcp import Context, FastMCP

from iacs.commands import (
    MANIFEST_ENV_VAR as _MANIFEST_ENV_VAR,
    DATABASE_URL_ENV_VAR as _DATABASE_URL_ENV_VAR,
    EXAMPLE_MANIFEST as _EXAMPLE_MANIFEST,
    BUILTINS_DIR as _BUILTINS_DIR,
    EMC2P_BUILTINS_DIR as _EMC2P_BUILTINS_DIR,
    IACS_MANIFEST_DIR as _IACS_MANIFEST_DIR,
    available_audit_components as _available_audit_components,
    build_format_description as _build_format_description,
    cmd_generate_report,
    cmd_list_component_types,
    cmd_merge_yaml,
    cmd_refresh,
    cmd_review_components,
    cmd_run_dataflow,
    cmd_view_component,
    cmd_view_entity,
    get_manifest_path_str,
    parse_database_url_env as _parse_database_url_env,
    parse_manifest_env as _parse_manifest_env,
    validate_yaml_string as _validate_yaml_string,
)
from iacs.registrar import Registrar

_registrars: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _get_registrar(ctx: Context) -> "Registrar":
    """Return this session's Registrar, creating it on first use.

    Prefers an existing database-backed registry (IACS_DATABASE_URL) over
    building a fresh one from a manifest, so this server can share a
    single live registry with another tool (e.g. story-simulator's own
    per-save Postgres schema) instead of each holding a separate,
    independently-loaded copy -- see story_simulator.config.registry_url,
    which computes the exact same kind of URL this env var expects.

    Components
    ----------
    - how_parent: iacs_mcp_registry_choice
    """
    session = ctx.request_context.session
    if session not in _registrars:
        database_url = _parse_database_url_env()
        if database_url:
            _registrars[session] = Registrar.load(database_url)
        else:
            _registrars[session] = Registrar.from_manifest(_parse_manifest_env())
    return _registrars[session]


server = FastMCP(
    "iacs",
    instructions=(
        f"Call `load_manifest` with one or more manifest directory paths to load a "
        "registry before using any other tools. "
        f"Optionally set {_MANIFEST_ENV_VAR} (colon-separated on Unix) so a default "
        "set of manifest paths is available on startup. "
        "Call `get_manifest_path` to confirm which paths are currently configured.\n\n"
        f"If {_DATABASE_URL_ENV_VAR} is set instead, this server connects to that "
        "existing database-backed registry directly (see `Registrar.load`) rather "
        "than building one from a manifest -- use this to share a single live "
        "registry with another tool that already has one open, instead of each "
        "holding its own separate copy. Takes precedence over "
        f"{_MANIFEST_ENV_VAR}/`load_manifest` when set.\n\n"
        "Call `load_database` instead, mid-session, if a URL like that only becomes "
        "known after startup -- e.g. another connected tool's own docs or return "
        "values may point you at its registry's URL once it's opened its own "
        "session; connect this server to that same URL rather than treating its "
        "registry as separate from what that other tool sees."
    ),
)


@server.tool()
def get_manifest_path() -> str:
    """Return the path(s) of the currently loaded manifest.

    Also shows the environment variable name used to configure a default
    manifest path at startup.
    """
    __iacs__ = {
        "how": "How does the AI see which manifest is loaded?",
        "how_parent": "iacs_mcp_registry_choice",
    }
    return get_manifest_path_str()


@server.tool()
def load_manifest(manifest_paths: list[str], ctx: Context) -> str:
    """Load an iacs manifest from a directory path, replacing the current registry.

    Args:
        manifest_paths: List of paths to manifest directories.
    """
    __iacs__ = {
        "how": "How does the AI open a design from files?",
        "how_parent": "iacs_mcp_registry_choice",
    }
    reg = Registrar.from_manifest(manifest_paths)
    _registrars[ctx.request_context.session] = reg
    paths_str = ", ".join(repr(p) for p in manifest_paths)
    return f"Loaded manifest from {paths_str}. Component types: {reg.registry.component_types}"


@server.tool()
def load_database(database_url: str, ctx: Context) -> str:
    """Connect to an existing database-backed registry, replacing the current one.

    Unlike `load_manifest`, this doesn't load or validate anything -- it's
    a straight connection to a registry another tool already populated
    (e.g. another MCP server's own per-session registry), so this
    session's tools (list_component_types, view_component, ...) start
    operating on that same live data instead of a separately-loaded copy.
    The same effect as setting IACS_DATABASE_URL before startup, but
    usable mid-session, for a URL that isn't known until runtime (e.g. one
    computed only after another tool opens its own save/world).

    Args:
        database_url: A URL or filesystem path resolvable by `ibis.connect`
            (the same kind of value IACS_DATABASE_URL accepts).
    """
    __iacs__ = {
        "how": "How is a saved registry opened?",
        "how_parent": "iacs_mcp_registry_choice",
    }
    reg = Registrar.load(database_url)
    _registrars[ctx.request_context.session] = reg
    return f"Connected to database registry at {database_url!r}. Component types: {reg.registry.component_types}"


@server.tool()
def list_component_types(ctx: Context) -> str:
    """List all component types in the registry, plus audit components that can be generated.

    Loaded component types are immediately queryable with view_component or
    view_entity. Audit components listed as "available" are not yet in the
    registry and must first be generated with run_dataflow.
    """
    __iacs__ = {
        "how": "How does the AI see every kind of data already stored or possible to generate?",
        "how_parent": "iacs_mcp_inspection",
    }
    return cmd_list_component_types(_get_registrar(ctx))


@server.tool()
def view_component(component_type: str, ctx: Context, format: str = "csv") -> str:
    """Return all data for a component type.

    Args:
        component_type: The name of the component type to view.
        format: Output format — "csv" (default) or "markdown" for a
            human-readable table.
    """
    __iacs__ = {
        "how": "How does the AI see one component type?",
        "how_parent": "iacs_mcp_inspection",
    }
    return cmd_view_component(_get_registrar(ctx), component_type, format)


@server.tool()
def view_entity(entity_id: str, ctx: Context, format: str = "markdown") -> str:
    """Return all component data for a specific entity across every component type.

    Args:
        entity_id: Entity hash or human-readable display_alias (e.g. "feed_cats" or
            "feeding_system.feed_cats").
        format: Output format — "markdown" (default) or "csv".
    """
    __iacs__ = {
        "how": "How does the AI see one entity?",
        "how_parent": "iacs_mcp_inspection",
    }
    return cmd_view_entity(_get_registrar(ctx), entity_id, format)


@server.tool()
def review_components(ctx: Context, limit: int = 20) -> str:
    """Show every component type currently holding data in one call, for the host to review and consolidate.

    Unlike view_component (one type at a time, no judgment attached),
    this covers everything recorded so far, so the host can notice
    something worth consolidating -- the same fact recorded twice under
    different (possibly invented) component names, or a wrong-but-real
    component holding data that belongs under the correct one instead --
    without already having to suspect which type to check.

    Args:
        limit: Max sample rows shown per component type (default 20).
    """
    __iacs__ = {
        "how": "How does the AI keep component types from sprawling?",
        "how_parent": "iacs_mcp_inspection",
    }
    return cmd_review_components(_get_registrar(ctx), limit)


@server.tool()
def merge_yaml(yaml_string: str, ctx: Context) -> str:
    """Merge entity-first YAML into the registry, iacs's own native write tool.

    Runs mechanical safety checks first -- a component given as a bare
    YAML mapping instead of a list, a known component type's name
    appearing as a nested dict key instead of a component-list item, or a
    referenced component type nothing has ever declared (unless this same
    write also declares it, e.g. a fresh component_type entity) -- and
    raises with a targeted message before merging anything if any of them
    fail.

    Args:
        yaml_string: Entity-first YAML content to merge.
    """
    __iacs__ = {
        "how": "How does the AI record design decisions?",
        "how_parent": "iacs_mcp_writing",
    }
    return cmd_merge_yaml(_get_registrar(ctx), yaml_string)


@server.tool()
def run_dataflow(name: str, ctx: Context) -> str:
    """Load and execute a dataflow, storing any new components in the registry.

    Use this to generate optional components such as audit results.
    Available dataflows: "audit.requirement_coverage", "audit.traceability",
    "audit.todo".

    Args:
        name: Dotted module path relative to iacs.dataflows
            (e.g. "audit.requirement_coverage").
    """
    __iacs__ = {
        "how": "How does the AI run an audit or derivation?",
        "how_parent": "iacs_mcp_dataflows",
    }
    return cmd_run_dataflow(_get_registrar(ctx), name)


@server.tool()
def refresh(ctx: Context) -> str:
    """Run the ETL export and write normalised EC files back to the original source paths.

    Executes the full export pipeline against the currently loaded registry
    (which has already passed through load → validate → derive) and saves
    each EC file back to its original location, normalising formatting and
    resolving any derived fields in-place.

    Returns a summary listing each file that was written.
    """
    __iacs__ = {
        "how": "How are source files rewritten in normalized form?",
        "how_parent": "iacs_mcp_writing",
    }
    return cmd_refresh(_get_registrar(ctx))


@server.tool()
def generate_report(ctx: Context, output_path: str = "iacs_report.html") -> str:
    """DEPRECATED -- do not call this for a "give me a report" request.

    Renders a self-contained HTML report with an aggregated cost-impact
    scatter plot and a navigable requirements tree -- but the tree shows
    bare requirement names only, with no candidate solutions at all. For
    an actual requirement/solution report (one full section per
    requirement, every candidate solution's pros/cons, a
    Selected/Unselected index), use
    scripts/generate_requirement_tree_report.py instead. This tool is kept
    only for callers that still depend on it.

    Args:
        output_path: File path to write the report to (default:
            "iacs_report.html").
    """
    __iacs__ = {
        "how": "How was the deprecated all-in-one audit page produced?",
        "how_parent": "iacs_mcp_dataflows",
    }
    return cmd_generate_report(_get_registrar(ctx), output_path)


@server.tool()
def describe_format() -> str:
    """Return the entity-first YAML format specification with a canonical example.

    Use this before transcribing text into an EC file to understand the
    required structure, built-in component types, and formatting rules.
    Sourced from the iacs builtins directory.
    """
    __iacs__ = {
        "how": "How does the AI learn the EC format?",
        "how_parent": "iacs_mcp_writing",
    }
    return _build_format_description()


@server.tool()
def validate_yaml(yaml_string: str) -> str:
    """Validate entity-first YAML and report any errors.

    Parses the YAML string, then runs it through the full iacs pipeline
    (load → validate → derive). Returns a success message listing the
    component types found, or a detailed error message.

    Args:
        yaml_string: Raw YAML text in entity-first format.
    """
    __iacs__ = {
        "how": "How does the AI check YAML before writing?",
        "how_parent": "iacs_mcp_writing",
    }
    return _validate_yaml_string(yaml_string)


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
