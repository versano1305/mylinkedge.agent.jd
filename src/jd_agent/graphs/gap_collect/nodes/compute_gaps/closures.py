"""Backward-compatible re-exports; canonical code lives in ``jd_agent.shared``."""

from jd_agent.shared.skill_closures import (  # noqa: F401
    DOMAIN_SKILL_TYPE,
    SUPPLY_HOPS,
    Edge,
    IsDomain,
    MockSkillPropagation,
    SupplyInfluence,
    build_supply_influence,
    demand_closure,
    get_skill_propagation,
    make_is_domain,
    scc_warn,
    supply_closure_noisy_or,
)

__all__ = [
    "DOMAIN_SKILL_TYPE",
    "SUPPLY_HOPS",
    "Edge",
    "IsDomain",
    "MockSkillPropagation",
    "SupplyInfluence",
    "build_supply_influence",
    "demand_closure",
    "get_skill_propagation",
    "make_is_domain",
    "scc_warn",
    "supply_closure_noisy_or",
]
