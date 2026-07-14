# CoursePlan — Academic Course-Planning Agent

CoursePlan is an [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/)
agent that helps a student build a Columbia Summer 2026 class schedule from a
local course-catalog CSV (`bonus_agent/2026-Summer.csv`). All course facts come
from the local catalog — the agent never invents titles, meeting times,
instructors, prerequisites, locations, or policies.

## Features

- **Catalog search** over the Summer 2026 CSV by keyword, course code,
  department, instructor, title, or description.
- **Department and topic alias normalization** — for example `cs` / `comp sci` /
  `computing` map to `COMS`, `stats` maps to `STAT`, and topic shorthands like
  `NLP` expand to `Natural Language Processing` before searching.
- **Prerequisite checking** against the prerequisites listed in the catalog,
  reported conservatively (explicit course-code matches only).
- **Schedule-conflict detection** for courses that share meeting days and
  overlapping times.
- **Time-constraint filtering** such as no-morning (earliest start time) and
  no-Friday meetings.
- **Greedy schedule building** from requested departments/topics and hard
  constraints, respecting completed courses.
- **Lightweight session memory** so follow-up references like "just do the NLP
  one" or "drop the ethics one" resolve against prior search results and
  proposed schedules.
- **Advisor-only escalation** for transfer credit, petitions, substitutions,
  special permissions, graduation audits, and unclear or missing catalog data.

The agent does not estimate workload, since the catalog does not contain
reliable workload data; it can instead discuss points, course type, and meeting
density.

## Repository layout

```
courseplan-agent/
├── bonus_agent/              # the agent and its deterministic tools
│   ├── agent.py              # OpenAI Agents SDK wrapper, system prompt, session memory
│   ├── tools.py              # pure-stdlib, deterministic catalog + planning tools
│   ├── run_agent.py          # interactive CLI runner
│   ├── smoke_test.py         # deterministic unit tests for tools.py
│   ├── 2026-Summer.csv       # Columbia Summer 2026 course catalog
│   ├── requirements.txt      # Python dependencies
│   ├── tasks/                # example user tasks / simulated-user prompts
│   └── evals/                # evaluation rubric and criteria
└── bonus_simulation/         # ArkSim simulation adapter and results
    ├── arksim_run/           # my_agent.py adapter, config.yaml, scenarios.json
    ├── logs/                 # transcripts and example evaluation outputs
    │   └── arksim_results/   # evaluation.json, final_report.html, per-error focus files
    └── screenshots/          # screenshots from the ArkSim UI
```

`tools.py` is pure standard library and fully deterministic — it does the
department/topic normalization, prerequisite matching, conflict detection, and
schedule construction before any results reach the language model, and it is
unit-tested directly by `smoke_test.py`.

## Installation

```bash
pip install -r bonus_agent/requirements.txt
```

Set your OpenAI API key (placeholder shown — use your own key):

```bash
export OPENAI_API_KEY="your_key_here"
export COURSEPLAN_MODEL="gpt-4o-mini"   # optional; defaults to gpt-4o-mini
```

## Running the agent

Interactive CLI chat:

```bash
python bonus_agent/run_agent.py
```

Without an API key set, `respond()` falls back to a limited canned message while
the deterministic tools remain fully usable. If your OpenAI project cannot
access `gpt-4o-mini`, set `COURSEPLAN_MODEL` to a model your key can use.

## Running the smoke tests

The tool layer has deterministic unit tests that need no API key:

```bash
python bonus_agent/smoke_test.py
```

## Running the ArkSim simulation

The `bonus_simulation/` folder contains an [ArkSim](https://github.com/) adapter
(`arksim_run/my_agent.py`), a `config.yaml`, and a set of scenarios. ArkSim is an
external simulation framework and is a prerequisite for running the simulation;
install it separately, then run from the `arksim_run/` directory:

```bash
cd bonus_simulation/arksim_run
arksim run --config config.yaml
```

Example outputs from a prior run are checked in under
`bonus_simulation/logs/arksim_results/` (`evaluation.json`, `final_report.html`,
and per-error focus files) so you can inspect the evaluation format without
running the simulation yourself.
