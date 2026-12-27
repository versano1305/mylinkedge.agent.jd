# Resume skill and evidence selection

## Goal

Choose which user skills and which evidence texts the resume will use.

A skill is claimed only through evidence. The same user skill can appear on several dossier instances, with different evidence texts, and can match several listed JD skills with different weights.

The unit that later writing consumes is:

`(user skill, dossier instance, evidence text, matched JD skills)`

---

## Stage 1 — Selection

Build the candidate set. Do not yet decide which occurrence wins.

### Inputs

- All listed JD skills and their weights
- Dossier instances (experience, project, and similar)
- User skills on those instances
- Evidence text on each instance-skill edge

### Rules

1. Use every listed JD skill.
2. Sort those JD skills by weight, highest first.
3. For each listed JD skill, select the top 5 user skills most relevant to it.
4. Each dossier instance must contain at least 3 of those top relevant skills.

### Output

- Ranked listed JD skills
- Per JD skill: top 5 relevant user skills
- Per instance: at least 3 selected relevant skills, when the instance has them

This stage answers: **which skills are in play**.

---

## Stage 2 — Grouping

Collect every selected skill occurrence so duplicates are visible before choosing.

### Group by user skill

One user skill may appear on many instances. Group all of its occurrences:

- skill id
- instance id and instance type
- evidence text
- listed JD skills it can support
- weights of those JD skills

### Group by instance

For each dossier instance, group the selected skills and evidence texts that belong to it. This is the pool Stage 3 uses to keep at least 3 skills on that instance.

### Group by JD skill

For each listed JD skill, group the user-skill occurrences that support it, across instances.

### Output

- `by_user_skill`: skill → occurrences
- `by_instance`: instance → skill + evidence occurrences
- `by_jd_skill`: JD skill → supporting occurrences

This stage answers: **where each selected skill appears, and with what evidence**.

---

## Stage 3 — Decision

Choose which occurrence to use, and from which instance.

### Decision rules

1. Prefer occurrences that support higher-weight listed JD skills.
2. When the same user skill appears on several instances, compare those occurrences and keep the evidence that best supports the JD.
3. When one occurrence supports several JD skills, score it with those JD weights.
4. Keep the chosen evidence text with the chosen instance. Do not move evidence from one instance onto another.
5. After choosing, each kept instance still needs at least 3 selected skill+evidence pairs, when possible.
6. Downstream writing may use a chosen evidence text only for the JD skills that occurrence was selected to support.

### Output

Per kept instance:

- chosen user skills
- chosen evidence text for each skill
- listed JD skills that evidence may support
- JD weights that justified the choice

This stage answers: **which skill, which evidence, from which instance**.

---

## Downstream

Later resume steps write from the Stage 3 choices. They do not reopen the full dossier skill list.

## Open decisions

1. Are profile-only `HAS_SKILL` entries eligible, or only instance evidence with text?
2. Are Domain JD skills included?
3. Is relevance exact match only, or graph paths as well?
4. If one skill has strong evidence on several instances, keep one occurrence or several?
5. If an instance cannot reach 3 evidenced skills, skip it or keep a shorter set?
6. Do child instances each need their own 3 skills?