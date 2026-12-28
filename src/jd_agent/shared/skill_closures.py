"""Demand and supply closures over the Skill ontology.

Ported from ``notebooks/jd_gap_collector_v2`` (skills.ai.agents). Two closures:

* **Demand closure** — forward max-product on demand edges (those whose
  ``EdgePropagation.demand`` is not ``None``): a job that needs skill A also
  needs A's learning/runtime prerequisites.
* **Supply closure** — multi-source noisy-OR with per-edge-type α values read
  from the taxonomy: owning a skill lifts the mastery of its related skills
  (asymmetric per direction).

``Domain`` skills are context, not competence, and are masked from both closures
(see the skill-graph core model).  Propagation coefficients are read once from
the taxonomy via :func:`get_skill_propagation`; callers that need offline
testing should mock that function.

Supply is damped against ontology density so that adding edges does not
inflate mastery on its own (see ``mylinkedge.docs/architecture/fit-normalization.md``):

* **Fan-out scaling** — an arc's α is scaled by
  ``min(1, (SUPPLY_FANOUT_REF / fanout) ** SUPPLY_FANOUT_BETA)``, where
  ``fanout`` counts the arcs of the same edge type and direction leaving the
  source.  Fan-out is a property of the *whole* graph: callers that run the
  closure over a pruned edge list must pass the full-graph ``fanout``.
* **Top-k noisy-OR** — only the ``SUPPLY_TOP_K`` strongest contributions into
  a skill are combined, so parallel paths added by an expansion stop
  compounding.
"""

from __future__ import annotations

import functools
import warnings
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from collections.abc import Iterator
from unittest.mock import patch

import networkx as nx

from mylinkedge_agent_tools.taxonomy.models import EdgePropagation

Edge = tuple[str, str, str]  # (source_id, target_id, rel_type); source -[:rel]-> target

SUPPLY_HOPS = 3
DOMAIN_SKILL_TYPE = "Domain"

# Density damping, tuned on the pre/post skill-expansion graphs.
SUPPLY_FANOUT_REF = 3
SUPPLY_FANOUT_BETA = 0.5
SUPPLY_TOP_K = 2

IsDomain = Callable[[str], bool]

SupplyInfluence = tuple[str, str, float]  # (source_id, target_id, α)

# Arc count per ``fanout_key(source, rel_type, direction)``.
SupplyFanout = dict[str, int]


# ---------------------------------------------------------------------------
# Propagation coefficients — loaded from taxonomy, cached per process.
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def get_skill_propagation() -> dict[str, EdgePropagation]:
    """Load Skill→Skill propagation coefficients from the taxonomy (once per process).

    Returns the same dict produced by ``TaxonomyGraph.skill_propagation()``,
    keyed by relationship type (``REQUIRES``, ``USES``, ``ENABLES``,
    ``PART_OF``).  Callers that need deterministic offline behaviour should
    mock this function; see :class:`MockSkillPropagation`.
    """
    from mylinkedge_agent_tools.taxonomy import get_taxonomy_graph

    return get_taxonomy_graph().skill_propagation()


@contextmanager
def MockSkillPropagation(propagation: dict[str, EdgePropagation]) -> Iterator[None]:
    """Context manager: patch :func:`get_skill_propagation` for offline tests.

    Clears the LRU cache before and after, so the mock is used even if the
    real function was called earlier in the process.

    Example::

        with MockSkillPropagation(DEFAULT_PROPAGATION):
            d_star = demand_closure(seeds, edges, is_domain)
    """
    get_skill_propagation.cache_clear()
    with patch(
        "jd_agent.shared.skill_closures.get_skill_propagation",
        return_value=propagation,
    ):
        yield
    get_skill_propagation.cache_clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_is_domain(skill_meta: dict[str, dict[str, str]]) -> IsDomain:
    """Build an ``is_domain`` predicate from skill metadata."""

    def _is_domain(skill_id: str) -> bool:
        return skill_meta.get(skill_id, {}).get("skillType", "") == DOMAIN_SKILL_TYPE

    return _is_domain


def scc_warn(
    edges: list[Edge],
    propagation: dict[str, EdgePropagation] | None = None,
) -> list[str]:
    """Warn when demand-edge types have a cycle (breaks max-product propagation).

    Returns a small sample of a cyclic component for diagnostics (empty when
    acyclic).
    """
    if propagation is None:
        propagation = get_skill_propagation()
    demand_types = {rel for rel, ep in propagation.items() if ep.demand is not None}
    g = nx.DiGraph()
    for u, v, r in edges:
        if r in demand_types:
            g.add_edge(u, v)
    if g.number_of_nodes() == 0:
        return []
    cyclic = [c for c in nx.strongly_connected_components(g) if len(c) > 1]
    if not cyclic:
        return []
    sample = sorted(next(iter(cyclic)))[:5]
    warnings.warn(
        f"Demand-edge graph has {len(cyclic)} non-trivial SCC(s); sample={sample}. "
        "Closures may saturate — fix ontology cycles.",
        stacklevel=2,
    )
    return sample


def fanout_key(source: str, rel_type: str, direction: str) -> str:
    return f"{source}|{rel_type}|{direction}"


def _supply_arcs(
    edges: list[Edge],
    is_domain: IsDomain,
    propagation: dict[str, EdgePropagation],
) -> list[tuple[str, str, float, str]]:
    """``(source, target, α, fanout_key)`` for every propagating arc."""

    arcs: list[tuple[str, str, float, str]] = []
    for u, v, r in edges:
        if is_domain(u) or is_domain(v):
            continue
        ep = propagation.get(r)
        if ep is None:
            continue
        a_fwd = ep.supply_forward
        a_bwd = ep.supply_backward
        if a_fwd > 0:
            arcs.append((u, v, a_fwd, fanout_key(u, r, "fwd")))
        if a_bwd > 0:
            arcs.append((v, u, a_bwd, fanout_key(v, r, "bwd")))
    return arcs


def supply_fanout(
    edges: list[Edge],
    is_domain: IsDomain,
    propagation: dict[str, EdgePropagation] | None = None,
) -> SupplyFanout:
    """Count propagating arcs per source, edge type, and direction."""

    if propagation is None:
        propagation = get_skill_propagation()
    counts: dict[str, int] = defaultdict(int)
    for _src, _tgt, _alpha, key in _supply_arcs(edges, is_domain, propagation):
        counts[key] += 1
    return dict(counts)


def fanout_scale(
    fanout: int,
    ref: float = SUPPLY_FANOUT_REF,
    beta: float = SUPPLY_FANOUT_BETA,
) -> float:
    """α multiplier for an arc whose source fans out to ``fanout`` targets."""

    if fanout <= ref:
        return 1.0
    return (ref / fanout) ** beta


def build_supply_influence(
    edges: list[Edge],
    is_domain: IsDomain,
    fanout: SupplyFanout | None = None,
    propagation: dict[str, EdgePropagation] | None = None,
) -> list[SupplyInfluence]:
    """Directed supply-propagation arcs with fan-out-scaled α.

    ``fanout`` defaults to counts over ``edges``; pass the full-graph counts
    when ``edges`` is a pruned subset so α matches the unpruned closure.
    """
    if propagation is None:
        propagation = get_skill_propagation()
    arcs = _supply_arcs(edges, is_domain, propagation)
    if fanout is None:
        fanout = supply_fanout(edges, is_domain, propagation)
    return [
        (src, tgt, alpha * fanout_scale(fanout.get(key, 1)))
        for src, tgt, alpha, key in arcs
    ]


def demand_closure_with_origins(
    seed_weights: dict[str, float],
    edges: list[Edge],
    is_domain: IsDomain,
    propagation: dict[str, EdgePropagation] | None = None,
) -> tuple[dict[str, float], dict[str, str]]:
    """Demand closure plus the winning JD seed id per skill.

    ``origin[v]`` is the listed seed whose max-product path set ``d*[v]``. On
    equal demand, the origin with the larger seed weight wins so results do
    not depend on traversal order.
    """
    if propagation is None:
        propagation = get_skill_propagation()

    demand_factors: dict[str, float] = {
        rel: ep.demand  # type: ignore[misc]
        for rel, ep in propagation.items()
        if ep.demand is not None
    }

    d: dict[str, float] = defaultdict(float, seed_weights)
    origin: dict[str, str] = {sid: sid for sid in seed_weights}
    children: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for u, v, r in edges:
        factor = demand_factors.get(r)
        if factor is not None and not is_domain(v) and not is_domain(u):
            children[u].append((v, factor))

    def _seed_weight(sid: str) -> float:
        return float(seed_weights.get(sid, 0.0))

    for _ in range(max(len(d) + 20, 50)):
        changed = False
        nxt = dict(d)
        origin_nxt = dict(origin)
        for u, du in list(d.items()):
            if du <= 0:
                continue
            for v, factor in children.get(u, []):
                cand = factor * du
                if cand <= 0:
                    continue
                prev = nxt.get(v, 0.0)
                if cand > prev:
                    nxt[v] = cand
                    origin_nxt[v] = origin[u]
                    changed = True
                elif cand == prev:
                    cur_origin = origin_nxt.get(v, v)
                    new_origin = origin[u]
                    if _seed_weight(new_origin) > _seed_weight(cur_origin):
                        origin_nxt[v] = new_origin
        d = nxt
        origin = origin_nxt
        if not changed:
            break
    return dict(d), origin


def demand_closure(
    seed_weights: dict[str, float],
    edges: list[Edge],
    is_domain: IsDomain,
    propagation: dict[str, EdgePropagation] | None = None,
) -> dict[str, float]:
    """Demand closure ``d*``: how strongly the role requires each skill.

    Seeds are the skills the job already names (typically the JD list, each
    with its demand weight).  Walking forward on demand edges (those whose
    ``EdgePropagation.demand`` is not ``None``) pulls in skills the listing
    does not mention: a role that needs skill A also needs what A requires
    and what A uses.  Each hop multiplies demand by that edge type's demand
    factor, so an implied skill is weighted more weakly the further it sits
    from a seed.  When several paths reach the same skill, the strongest
    demand is kept (max-product).  ``Domain`` skills are industry context
    and are left out.

    The returned map is the expanded demand set: skill id → demand weight
    in ``(0, seed]``.  Seeds keep the weight they were given; every other
    entry is a prerequisite or tool the graph says the role still needs.
    Callers use it as the demand side of the gap against the supply
    closure ``s*``.
    """
    d_star, _ = demand_closure_with_origins(
        seed_weights, edges, is_domain, propagation=propagation
    )
    return d_star


def supply_closure_noisy_or(
    seeds: dict[str, float],
    edges: list[Edge],
    is_domain: IsDomain,
    hops: int = SUPPLY_HOPS,
    *,
    fanout: SupplyFanout | None = None,
    top_k: int | None = SUPPLY_TOP_K,
    propagation: dict[str, EdgePropagation] | None = None,
) -> dict[str, float]:
    """Top-k noisy-OR supply propagation with fan-out-scaled α, both directions.

    ``fanout`` is forwarded to ``build_supply_influence``. ``top_k=None``
    combines every contribution (plain noisy-OR).
    """
    if propagation is None:
        propagation = get_skill_propagation()
    influence = build_supply_influence(edges, is_domain, fanout, propagation)

    s: dict[str, float] = defaultdict(
        float, {k: float(v) for k, v in seeds.items() if v > 0}
    )
    for _ in range(hops):
        contrib: dict[str, list[float]] = defaultdict(list)
        for src, tgt, alpha in influence:
            if s.get(src, 0.0) > 0:
                contrib[tgt].append(alpha * s[src])
        nxt = dict(s)
        for tgt, probs in contrib.items():
            if top_k is not None and len(probs) > top_k:
                probs = sorted(probs, reverse=True)[:top_k]
            base = seeds.get(tgt, 0.0)
            remain = 1.0 - base
            for p in probs:
                remain *= 1.0 - min(p, 1.0)
            nxt[tgt] = max(nxt.get(tgt, 0.0), 1.0 - remain)
        for k, v in seeds.items():
            nxt[k] = max(nxt.get(k, 0.0), v)
        delta = max(
            (abs(nxt.get(k, 0) - s.get(k, 0)) for k in set(nxt) | set(s)),
            default=0.0,
        )
        s = nxt
        if delta < 1e-4:
            break
    return dict(s)
