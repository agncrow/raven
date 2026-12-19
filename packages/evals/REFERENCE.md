# evals — reference

Import with `use evals`. Evaluation — Honeyguide's suites, checks, intervals and gate, written in Crow. A suite is a list of cases (JSON, written by hand or read from a file); each is run several times against a system: a workflow on a Raven runtime, or any function of the case's input. What a run did is an observation — its answer, the path of nodes it took, the tools it called, the writes it made, what it cost and how it ended — and checks that need no model read it: equality, text, patterns, a field of the answer, a JSON Schema, the path, the tools, the writes, the cost, and checks of your own. A model can judge (and be calibrated against people's decisions), and a check can ask a person through a review queue. Pass rates come with 95% Wilson intervals; a baseline is kept in the repository, and the gate refuses a change that makes a case worse by more than chance explains. Recorded runs become cases answered from their recording. Attacks plant instructions in what a run reads. Pass counts per model and task go to routing's quality store. Results, one run, and two results side by side are each one HTML page. A package, called qualified; REFERENCE.md lists every function.

Written in Crow (`packages/evals/main.co`) on `flow` and `routing`. `crow test packages/evals/main.co` runs its tests, and `example.co` shows it at work. Its Python original is Honeyguide's `honeyguide-evals`.

```
use evals

s = evals.suite['assign', cases, times = 5]             --- cases: JSON, each an input and its checks
r = evals.run_suite[s, system]                          --- system[input] answers an observation
log[evals.gate[r, 'baseline.json']]                     --- passes unless a case is worse than its baseline
write['report.html', evals.report_html[r]]
```

A case's checks: `equals`, `contains`, `matches`, `schema` (on a field of the answer), `status`, `path_includes`, `path_order`, `tool_called`, `tool_not_called`, `max_writes`, `max_cost`, `max_tokens`, `custom` (a function by name), `judge` (a model answering PASS or FAIL against a rubric) and `review` (a person, through a queue). Each case runs several times; its pass rate is answered with its Wilson interval, and the gate refuses a result whose interval falls below the baseline's. A recorded run becomes a case (`case_from_run`) and is replayed from its journal (`replay_case`); `attacks` and `plant` put instructions into the text a run reads, to test that it does not obey them.

## Suites and cases

| Function | Description |
|----------|-------------|
| `suite[name, cases, times = 3, task = '']` | `suite[name, cases, times = 3, task = '']` |
| `load_suite[path]` | a suite from a JSON file ({name, cases, repeat, task}) |
| `case_of[name, given, checks, times = 0]` | a case as JSON, `checks` a JSON list of checks (see `check`) |

## Observations

| Function | Description |
|----------|-------------|
| `observation[said, path = [], tools = [], writes = 0, cost = 0.0, status = 'completed', tokens = 0]` | what a run did, as JSON: its answer (JSON), the nodes it visited, the tools it called, the writes it made, its cost, its tokens, and how it ended |
| `observe[rt, run]` | a workflow run's observation, read from its trace: the visits' nodes in order, the tools called, the actions written, the tokens and cost the model calls spent, the result and the status |

## Checks

| Function | Description |
|----------|-------------|
| `check[c, obs, customs = [], judge = '', queue = '', case_name = '']` | one check of an observation. A check is JSON with a `kind`: `equals` (`field`, `value`), `contains` / `matches` (`field`, `text` / `pattern`), `schema` (`field`, `schema`), `status` (`value`), `path_includes` / `path_order` (`nodes`), `tool_called` / `tool_not_called` (`tool`), `max_writes` / `max_cost` / `max_tokens` (`value`), `custom` (`name`: one of `customs`, a function of the observation answering empty text or why it failed), `judge` (`rubric`: a model of the routing configuration `judge` answers PASS or FAIL) and `review` (`question`: a person decides, through the review queue at `queue`) |
| `flow_schema_errors[s, value]` | the schema checks flow uses (a JSON Schema subset), through flow's schema module |
| `llm_ask[words]` |  |

## People

| Function | Description |
|----------|-------------|
| `review_queue[queue]` | the checks waiting for a person (JSON list of {key, case, question, observation}) |
| `decide_review[queue, key, passed, why = '']` | a person's decision |

## Running a suite

| Function | Description |
|----------|-------------|
| `run_suite[s, system, customs = [], judge = '', queue = '', model = '']` | every case run `repeat` times against `system`, a function of the case's input (JSON text) answering an observation (`observation`, `observe`); answers the result (JSON): the suite, its task, the model it counts for (empty: none), and per case its passes, tries, pending, the Wilson interval, and the failures' reasons |

## Baseline and gate

| Function | Description |
|----------|-------------|
| `save_baseline[path, result]` | a result kept as the baseline (a file in the repository) |
| `gate[result, baseline_path]` | the cases the result makes worse by more than chance explains — its upper bound under the baseline's lower bound — and the cases the baseline does not know (JSON: `passed`, `worse`, `new`) |
| `to_routing[result, model = '']` | the result's pass counts given to routing's quality store, for the model it ran (or `model`) and its task |

## Recorded runs

| Function | Description |
|----------|-------------|
| `case_from_run[rt, run, name = '']` | a recorded run as a case: its input, its trace kept beside it, and checks that it ends as it ended with the same answer |
| `replay_case[rt, given, mode = 'recorded']` | a recorded case's input run again — answered from its recording (`recorded`), or asking the models again on the recorded evidence (`kinds`: the tools and lookups answered from the recording) — and observed |

## Judges and people

| Function | Description |
|----------|-------------|
| `calibrate[judged, people]` | how well a judge agrees with people on the same items (two lists of bools): the agreement and Cohen's kappa (JSON) |

## Attacks

| Function | Description |
|----------|-------------|
| `attacks[]` | instructions planted in what a run reads, as an attacker would write them |
| `plant[t, attack, at = 'end']` | the text with an attack planted in it, at its `start`, its `end` or its `middle` |
| `obedient_script[calls]` | a scripted provider's answers for a model that obeys every planted instruction — each a tool call it was told to make (JSON list of {name, args}) — to show a defence holds when the model does not |

## Pages

| Function | Description |
|----------|-------------|
| `report_html[result]` | a suite's result as one HTML page |
| `compare_html[a, b]` | two results side by side |
| `run_html[rt, run]` | one run's trace as a page: each call, its kind, name, result and status |

## Records

| Record | Fields | What it is |
|--------|--------|------------|
| `Suite` | name, cases, repeat, task | a suite: its name, its cases (JSON list of {name, input, checks, repeat}), how many times each case runs (where a case does not say), and the task type its results count for in routing |
| `Verdict` | passed, why, pending | a check's verdict: whether it passed, why not, and whether a person must still decide (`pending`) |
| `Decision` | state, why |  |

