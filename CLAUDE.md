# JD agent

LangGraph service for job descriptions, skill gaps and tailored resumes. See `README.md` for setup and running.

## Graphs (`src/jd_agent/graphs/`)

- `jd_extract`: fetch or decode a job description and extract its skills
- `gap_collect`: compare the job with the candidate's skills, and build the interview queue
- `resume_generate`: write a tailored resume with a trace back to evidence

Graphs are registered in `langgraph.json`. Scoring logic shared by the graphs is in `src/jd_agent/shared/`.

## Commands

- `make install`: install dependencies with uv
- `make dev`: LangGraph Studio

Use the repo's `.venv` (`uv run <command>`, or activate it first).

Check that `tests/` contains unit tests before relying on it. `make test` also runs live integration tests, because `.env` turns on their `RUN_*_INTEGRATION` flags. Do not run it unless asked for integration tests.

## Good to know

- `mylinkedge-agent-tools*` packages come from the sibling `../mylinkedge.agent.tools` checkout. Changes there take effect here at once.
- Closure math also exists in that repo's `graph-algorithms` package. Keep the two in step.
- Read `../mylinkedge.docs/architecture/fit-normalization.md` before changing fit, zones or closures.
