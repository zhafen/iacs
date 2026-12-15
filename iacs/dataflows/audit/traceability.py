"""Hamilton DAG for the traceability audit.

Components
----------
- how: How is every entity checked for a path back to a need?
- how_parent: iacs_audits
"""

from hamilton.function_modifiers import extract_fields
import ibis
import ibis.expr.types as ir

from emc2p.registry import Registry


INPUT_COMPONENT_TYPES = ["requirement_priority", "solution", "requirement", "entity_id"]


@extract_fields({ct: ir.Table for ct in INPUT_COMPONENT_TYPES})
def components(registry: Registry) -> dict:
    """Give access to the components needed by this dataflow.

    Components
    ----------
    - how: How does the audit get input tables?
    """
    return {ct: registry.get(ct) for ct in INPUT_COMPONENT_TYPES}


def all_entities(entity_id: ir.Table) -> ibis.expr.types.Table:
    """Collect all unique entity IDs from the entity_id component.

    Components
    ----------
    - how: How is every recorded id collected?
    - how_parent: traceability.orphan_entities
    """
    return entity_id.select(entity_id["value"].name("entity_id")).distinct()


def req_entities(
    requirement_priority: ir.Table, solution: ir.Table, requirement: ir.Table
) -> ibis.expr.types.Table:
    """Entities that count as a requirement.

    Union of several independent ways an entity earns that status, matching
    the conventions documented on the ``requirement``/``solution`` component
    types in emc2p's builtins/auditing.yaml:

    - Tagged: it carries a ``requirement_priority`` component (scored).
    - Solved: it's the target (``value_eid``) of a ``solution`` relation --
      some other entity solves it -- with no tag of its own.
    - Related: it's either side of a ``requirement`` component (the
      directed_relation inverse of ``solution``) -- the thing required
      (``entity_id``) or the thing requiring it (``value_eid``). Without
      this, an entity identified only through ``requirement of`` (e.g.
      null_value_representation in iacs.yaml) is wrongly flagged as an
      untraced orphan below.

    Components
    ----------
    - how: How are requirements identified?
    - how_parent: traceability.orphan_entities
    """
    tagged = requirement_priority.select("entity_id").distinct()

    relation_ids = []
    if "value_eid" in solution.columns:
        relation_ids.append(
            solution.filter(ibis._.value_eid.notnull()).select(ibis._.value_eid.name("entity_id"))
        )
    if "value_eid" in requirement.columns:
        relation_ids.append(
            requirement.filter(ibis._.value_eid.notnull()).select(ibis._.value_eid.name("entity_id"))
        )
        relation_ids.append(
            requirement.filter(ibis._.entity_id.notnull()).select("entity_id")
        )

    related = tagged
    for rel in relation_ids:
        related = related.union(rel.distinct())
    return related.distinct()


def solution_entities(solution: ir.Table) -> ibis.expr.types.Table:
    """Get entities with solution components.

    Components
    ----------
    - how: How are solutions identified?
    - how_parent: traceability.orphan_entities
    """
    return solution.select("entity_id").distinct()


def orphan_entities(
    all_entities: ibis.expr.types.Table,
    req_entities: ibis.expr.types.Table,
    solution_entities: ibis.expr.types.Table,
) -> ibis.expr.types.Table:
    """Find entities that don't trace to any requirement.

    Components
    ----------
    - how: How are entities with no path back to a need found?
    """
    return all_entities.filter(
        ~all_entities.entity_id.isin(req_entities.entity_id)
        & ~all_entities.entity_id.isin(solution_entities.entity_id)
    )


def traceability(orphan_entities: ibis.expr.types.Table) -> ibis.expr.types.Table:
    """Return orphan entities. Empty table means full traceability.

    Components
    ----------
    - how: How are orphans reported?
    """
    return orphan_entities.mutate(
        message=("Entity '" + orphan_entities.entity_id + "' does not trace to any requirement.")
    )


def updated_registry(registry: Registry, traceability: ibis.expr.types.Table) -> Registry:
    """Store the traceability audit result as a component in the registry.

    Components
    ----------
    - how: How is the result stored?
    """
    registry.update({"traceability": traceability})
    return registry


FINAL_VAR = "traceability"
