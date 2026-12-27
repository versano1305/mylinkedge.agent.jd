"""Bullet-writing guidance shared by the highlight prompts."""

BULLET_STRUCTURE = """Bullet structure: Action + Challenge/Scope + Technical Approach + Result
- Action: a strong, specific verb for what the person did.
- Challenge/Scope: the system, problem, users or scale it applied to.
- Technical Approach: how it was done, naming the concrete tools, protocols and techniques in the evidence.
- Result: the outcome, with its metric when the evidence has one.
Take every part from the evidence. When the evidence states no result, end on the most concrete scope or purpose it does state. Never invent an outcome, and never pad with phrases such as "improving efficiency" or "ensuring quality".

Example 1 (evidence has a metric)
Evidence: "Moved nightly billing export to Kafka streaming with Flink, cut invoice delay from 9 hours to 4 minutes for 300 merchants"
Weak: "Improved billing processes using modern streaming technologies."
Strong: "Rebuilt the nightly billing export for 300 merchants as a Kafka and Flink streaming pipeline, cutting invoice delay from 9 hours to 4 minutes."
Parts: action "Rebuilt" | challenge_scope "the nightly billing export for 300 merchants" | technical_approach "as a Kafka and Flink streaming pipeline" | result "cutting invoice delay from 9 hours to 4 minutes"

Example 2 (evidence has no result)
Evidence: "Wrote warehouse stock-count screens in Vue with a Django backend"
Weak: "Built screens, boosting warehouse productivity."
Strong: "Developed warehouse stock-count screens with a Vue front end and a Django backend."
Parts: action "Developed" | challenge_scope "warehouse stock-count screens" | technical_approach "with a Vue front end and a Django backend" | result ""

The examples show form only. Never copy their facts, tools or numbers."""
