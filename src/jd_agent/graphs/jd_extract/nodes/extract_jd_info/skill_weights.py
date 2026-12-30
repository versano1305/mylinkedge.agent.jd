"""Weigh each skill by what the posting says about it, not by its whole sentence."""

from __future__ import annotations

import json
import os
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.types import Overwrite
from mylinkedge_agent_tools.langgraph_streaming.annotations import thinking
from pydantic import BaseModel, Field

from jd_agent.graphs.jd_extract.state import JdExtractState
from jd_agent.shared.structured_llm import build_structured_agent, invoke_structured_agent

# gpt-5.4-mini gave different labels for the same posting from run to run.
DEFAULT_MODEL = "gpt-5.4"

SkillLevel = Literal["required", "responsibility", "preferred", "supporting", "background"]

LEVEL_WEIGHTS: dict[SkillLevel, float] = {
    "required": 1.0,
    "responsibility": 0.7,
    "preferred": 0.5,
    "supporting": 0.3,
    "background": 0.1,
}
# For a mention the model leaves out.
DEFAULT_WEIGHT = LEVEL_WEIGHTS["preferred"]
# A must-have that another skill can satisfy ("React or Vue") is not itself a must-have.
REQUIRED_SUBSTITUTABLE_WEIGHT = 0.7

SYSTEM_PROMPT = """You label how strongly a job posting asks for each skill.

You get the full posting and a JSON list of skill mentions. Each mention has an index, the
canonical skill name, the surface_form that was matched, the section, and the sentence it came
from. Return exactly one label per index.

Judge the words that qualify that skill, not the sentence as a whole. Skills in one sentence
often get different levels. Use the full posting to see which heading a sentence sits under:
bullets under "Nice to have" or "Advantages" are preferred even when the bullet does not say so.

level:
- required: the candidate must already have this skill. It is named directly as a qualification.
- responsibility: the skill is the main thing a duty in this job consists of.
- preferred: a plus, advantage, bonus or nice-to-have, including one in parentheses inside a
  must-have. Also soft skills and personal traits, unless the posting says they are a must.
- supporting: not asked for in its own right. It is the purpose, object, quality or side detail of
  what is asked, or a loose reading of the wording. Also context about the role or team. When the
  purpose is itself a form of the required skill, it is required too.
- background: company pitch, industry description, culture, perks.

substitutable: true when the posting accepts something else in its place. This covers each option
in "X, Y or Z", examples after "such as", "e.g." or "like", "X or similar", and a specific product
named as an example of, or a plus within, a broader skill. A plain list ("X, Y and Z") is not
substitutable, and neither is the broader skill itself.

Examples:
- "Strong experience with a relational database (PostgreSQL is a plus), Docker and Terraform."
  Relational Databases: required, false. PostgreSQL: preferred, true. Docker, Terraform: required,
  false.
- "3+ years with React, Vue or Angular." React, Vue, Angular: each required, true.
- "Degree in Physics or a related field." Physics: required, true.
- "Extensive use of Python for reporting and forecasting." Python: required, false. Reporting,
  Forecasting: supporting, false.
- "Hands-on use of machine learning for ranking and deep learning models." Machine Learning, Deep
  Learning: required, false. Ranking: supporting, false.
- "Own the billing service, improving its reliability and cost." Billing Systems: responsibility,
  false. Reliability, Cost Optimization: supporting, false.
"""


class SkillLabel(BaseModel):
    index: int
    level: SkillLevel
    substitutable: bool


class SkillLabels(BaseModel):
    labels: list[SkillLabel] = Field(description="Exactly one label per input index.")


def label_weight(label: SkillLabel) -> float:
    if label.level == "required" and label.substitutable:
        return REQUIRED_SUBSTITUTABLE_WEIGHT
    return LEVEL_WEIGHTS[label.level]


def label_skills(
    jd_text: str,
    mentions: list[dict[str, Any]],
    config: RunnableConfig | None = None,
) -> SkillLabels:
    agent = build_structured_agent(
        system_prompt=SYSTEM_PROMPT,
        response_format=SkillLabels,
        name="jd-skill-weigher",
        model=os.getenv("JD_SKILL_WEIGHT_LLM_MODEL", DEFAULT_MODEL),
        temperature=0,
    )
    message = f"Posting:\n{jd_text}\n\nSkill mentions:\n{json.dumps(mentions, ensure_ascii=False)}"
    return invoke_structured_agent(agent, message, SkillLabels, config)


@thinking("Weighing extracted skills…")
def weigh_skills(state: JdExtractState, config: RunnableConfig) -> dict[str, Any]:
    """Set ``importance`` and ``substitutable`` on every skill mention."""
    defaults = {"importance": DEFAULT_WEIGHT, "substitutable": False}
    results = [
        {**result, "skills": [{**skill, **defaults} for skill in result["skills"]]}
        for result in state["section_skill_results"]
    ]
    skills = [(result["section_key"], skill) for result in results for skill in result["skills"]]
    if not skills:
        return {}

    mentions = [
        {
            "index": index,
            "skill": skill["name"],
            "surface_form": skill["surface_form"],
            "section": section_key,
            "sentence": skill["evidence_sentence"],
        }
        for index, (section_key, skill) in enumerate(skills)
    ]
    for label in label_skills(state["jd_text"], mentions, config).labels:
        if 0 <= label.index < len(skills):
            _, skill = skills[label.index]
            skill["importance"] = label_weight(label)
            skill["substitutable"] = label.substitutable
    return {"section_skill_results": Overwrite(results)}
