# flow — reference

Import with `use flow`. Durable agent workflows on a fenced journal (Raven's `journal`, on Magpie) — Honeyguide's orchestration and durable execution, written in Crow. A graph of nodes, each a function of the run (`ctx`) and its state, joined by edges, routers and joins; agents as nodes; a runtime that runs a graph in supersteps and writes every call a node makes, and a checkpoint after every superstep, to the journal, so that a run survives the worker that ran it: another worker claims it, answers the calls the journal holds completed from the journal, and goes on. Timers and signals pause a run without holding a worker; a queue with priorities, delayed starts and per-tenant limits feeds workers; versions pin a run to the graph it started on; the journal is read back as a trace, replayed, forked and compared. A package, called qualified (`flow.graph`, `flow.run`, `flow.step`, …); REFERENCE.md lists every function, and docs/honeyguide-in-raven.md says how it maps to Honeyguide.

Written in Crow on Raven's `journal` and Magpie (`packages/flow/main.co`), with `schema.co` (JSON Schema) and `obj.co` (JSON objects) beside it. `crow test packages/flow/main.co` runs its tests, and `example.co` shows every part at work in both modes. Its Python original is Honeyguide's `honeyguide-core` and `honeyguide-runtime`; [docs/honeyguide-in-raven.md](../../docs/honeyguide-in-raven.md) maps one to the other.

```
use flow

fn price[ctx, state]
    total = flow.step[ctx, 'price', price_order, str[json[state].order]]
    return '{"total": `total`}'

g = flow.graph['order']
g = flow.node[g, 'price', price]
g = flow.edge[g, 'start', 'price']
g = flow.edge[g, 'price', 'end']
rt = flow.open['runs', graphs = [g]]
r = flow.run[rt, 'order', '{"order": "A-100"}']      --- status, result, run id
for e in flow.trace[rt, r.run]                        --- every call, from the journal
    log['`e.name` `e.status`']
```

A node is `f[ctx, state]`: it reads the state (JSON text) and answers an update (JSON text, merged by the graph's reducers) or a command (`goto`, `stop`, `escalate`, `fan_out`). Everything it does through `ctx` is journaled: `step` (a call whose result is written before the run moves on), `model` and agents, `sleep_for` and `wait_signal` (which park the run and free the worker), `uuid`, `clock`, `random`. A worker that dies mid-run leaves its lease to run out; the next worker to claim the run answers each completed call from the journal and runs the rest.

## The graph

| Function | Description |
|----------|-------------|
| `graph[name, version = 1, steps = 50]` | an empty graph |
| `node[g, name, f, once = false, routes = []]` | the graph with a function node — `f[ctx, state]` answers an update (`'{"field": value}'`) or a command (`goto`, `stop`, `escalate`); `routes` names the nodes it may send to by itself |
| `agent_node[g, a]` | the graph with an agent as a node, named as the agent; its handoffs are the nodes it may route to |
| `graph_node[g, name, child]` | the graph with a node that runs the registered graph named `child` as a child run, its arg the state, its final state's fields that the parent's state holds copied back |
| `edge[g, source, target]` | the graph with an edge (`start` and `end` name the graph's entry and end) |
| `route[g, source, f, mapping = map[]]` | the graph with a router after `source` |
| `joined[g, sources, target]` | the graph with a join: `target` runs once every node of `sources` has completed |
| `reducer[g, field, how]` | the graph with a reducer for a field of its state: `append`, `union`, `add`, `merge` or `replace` |
| `typed[g, shape]` | the graph with a JSON Schema its state must meet, checked on its arg and after every superstep |
| `bounded[g, turns = 0, tokens = 0, cost = 0.0, calls = 0, seconds = 0.0]` | the graph with a budget for every run of it |
| `on_event[g, event]` | the graph started by an application event (`publish`) |
| `check[g]` | the graph's mistakes as a list of text (none for a sound graph): an edge, a router or a join naming a node it lacks, two nodes of one name, no entry |
| `code_hash[g]` | a hash of the graph's shape — its nodes (their names, forms and functions), edges, routers, joins, reducers and schema — what tells a graph changed without a new version |

## What a node answers

| Function | Description |
|----------|-------------|
| `goto[update, targets, handoff = '']` | a node's answer that updates the state and chooses where to go next (`targets` node names; `handoff` a typed message for a single target) |
| `send[node_name, handoff]` | one visit of `node` with its own handoff, an item of `fan_out` or of a router's answer |
| `fan_out[update, sends]` | a node's answer that updates the state and runs each `send` as its own visit in the next superstep |
| `stop[reason, update = '']` | a node's answer that ends the run `stopped`, on purpose, before its goal |
| `escalate[reason, update = '', to = 'human']` | a node's answer that ends the run `escalated`: a person (or another system) takes over |

## The runtime

| Function | Description |
|----------|-------------|
| `open[dir, graphs = [], owner = 'worker', lease_ms = 30000, models = '{}', poll_ms = 50]` | a runtime over the journal at `dir`, made where it is not yet |
| `register[rt, g]` | the runtime with the graph registered beside the others (another version of a name registered already sits beside it) |
| `as_worker[rt, owner]` | the runtime as another worker |
| `with_models[rt, models]` | the runtime with another model gateway |
| `limit[rt, tenant, most]` | the runtime with a tenant's limit of runs running at once |

## The clock

| Function | Description |
|----------|-------------|
| `now_ms[]` | the runtime's clock in milliseconds: the real one, moved by `advance` (a fake clock for tests of timers) |
| `advance[seconds]` | the runtime's clock moved forward, as a fake clock is in a test of timers; answers the clock's new time in ms |

## A run as it stands

| Function | Description |
|----------|-------------|
| `get[rt, run]` | the run as it stands |
| `runs[rt, status = '', tenant = '']` | every run as it stands, as a list of `Run`, those of a status and a tenant where given |
| `events[rt, run]` | the run's journal: a frame of its entries in order |

## Starting runs

| Function | Description |
|----------|-------------|
| `start[rt, workflow, given, key = '', tenant = 'default', priority = 0, delay = 0.0, run = '', budget = '', parent = '']` | a run of the newest version of `workflow` queued, `given` its arg (a JSON object); answers its id. A run started with a `key` is started once: a second start with the key answers the first run's id. `delay` seconds holds its start back; `budget` (JSON: turns, tokens, cost, calls, seconds) bounds this run beyond its graph's budget |
| `run[rt, workflow, given, key = '', tenant = 'default']` | a run started and driven until it ends or waits; answers it as it stands |

## Signals

| Function | Description |
|----------|-------------|
| `signal[rt, run, name, payload, id = '']` | a signal sent to a run (a person's approval, an outside event), held until the run waits for it; a run waiting for it is queued to go on. A signal sent twice with one `id` is held once. Answers the signal's id |

## Steering runs

| Function | Description |
|----------|-------------|
| `cancel[rt, run]` | a run that has not ended cancelled: at once where no worker holds it, else at its next superstep. Answers whether it was |
| `retry[rt, run]` | a failed, stopped or escalated run queued again: it goes on from its last checkpoint, and calls that failed are made again. Answers whether it was |
| `migrate[rt, run, version]` | a run that is not running moved to another registered version of its graph: it goes on from its checkpoint on that version's code |

## The run as a worker holds it

| Function | Description |
|----------|-------------|
| `standalone[rt, name = 'standalone']` | a context of no run, for code outside a workflow (an agent run alone): its calls are made and not journaled |
| `step[ctx, name, f, arg, once = false, retries = 0, backoff = 0.1]` | a step of the node, `f[arg]` (text in, text out), made once: the journal answers it on every later visit, in this worker or another |
| `steps[ctx, name, f, inputs, once = false]` | several calls of `f` that a node starts together, one per input, each journaled and made once — a visit run again answers the completed ones from the journal and makes only the rest. Answers their results as a list, in the inputs' order. (Crow keeps a program's effects in the order written, so the calls are made one after another; what Honeyguide's side-by-side calls promise, each made once whatever dies, holds) |
| `lookup[ctx, name, f, arg, trusted = false]` | a read of an outside system, journaled as a step is, its result labelled untrusted where `trusted` is false |
| `clock[ctx]` | the run's clock in seconds since the epoch, made once per call: a replay answers what the run saw |
| `chance[ctx]` | a random number in [0, 1), journaled |
| `uuid[ctx]` | a random UUID, journaled |
| `emit[ctx, name, payload]` | an event of the application written to the journal (an entry `event.emitted`) |
| `pinned[ctx, key, value]` | a value the run keeps for the rest of its life: the first visit to pin the key keeps `value`, and every later one, in any visit, is answered the kept value |

## Waiting

| Function | Description |
|----------|-------------|
| `sleep_for[ctx, seconds]` | the run paused for the seconds without holding a worker; the deadline survives restarts. Answers true once the time has passed; until then an error of kind `park`, which the node hands back |
| `wait_signal[ctx, name, timeout = 0.0]` | the signal's payload (JSON text) once it has been sent; until then the run waits without holding a worker (an error of kind `park`, which the node hands back). With a `timeout` in seconds, an error of kind `timeout` once it has passed. The run's k-th wait on a name is answered the k-th signal of the name |

## Trust labels

| Function | Description |
|----------|-------------|
| `label[ctx, trust, source]` | the visit marked as having read data of a trust (`trusted`, `internal` or `untrusted`) from a source: what the visit writes carries the label into the state, and from there into a policy's decision about a write |
| `trust_of[ctx]` | the visit's label as it stands (JSON: `trust`, `sources`), the labels of the state it read included |
| `release[ctx, value, allowed = [], pattern = '']` | a value read from untrusted text let out of quarantine only where it is one of `allowed` or matches `pattern` in whole: the value, else an error of kind `quarantine`. What leaves is checked for its shape, not its truth |

## Budgets

| Function | Description |
|----------|-------------|
| `usage[ctx]` | what the run has spent so far (JSON: turns, tokens_in, tokens_out, cost, calls, seconds) |

## The engine

| Function | Description |
|----------|-------------|
| `drive[rt, run]` | the run claimed by this worker and run until it ends, waits or another worker holds it; answers the run as it stands |
| `contains_word[s, part]` |  |

## Models and agents

| Function | Description |
|----------|-------------|
| `model[ctx, req, name = 'model']` | a request (routing's `request_of`) answered by the runtime's gateway, journaled as a call of kind `model`: a run that resumes, in this worker or another, is answered what the model said the first time, so no model is asked twice for one turn and a replay asks none. Its tokens and cost count against the run's budget |
| `agent[name, instructions, tools = [], shape = '', output_key = '', model = '', handoffs = [], turns = 8, prompt_version = '1', task = '', tokens = 1024, handoff_shape = '']` | an agent — a bounded loop of model turns and tool calls. `tools` are functions (each told to the model as its description's schema, and called by name), `shape` a JSON Schema its final answer must meet (asked again, twice at most, where it does not), `output_key` the state's field its answer is written to (its name where empty), `model` a model it is pinned to (the routing chooses where empty), `handoffs` the nodes it may hand the work to, `turns` the most model turns of a visit, `task` the task type the routing scores models by, and `handoff_shape` a JSON Schema the handoff's fields must meet (a constrained handoff: a shape with no free text carries no planted instruction across); its fields are the next node's handoff |
| `quarantine[ctx, given, shape, instructions = '', pinned = '', task = 'quarantine']` | untrusted text `given` read by a model that has no tools and may only answer values of a closed `shape` — a JSON Schema whose fields are numbers, truths or texts from an `enum` — so whatever the text says, only a value of a declared kind gets out (Honeyguide's quarantine block). The answer is checked against the shape and asked again twice at most; it is journaled as a model call, and the run's trust is not lowered by it. A shape with a free text field is refused |

## Ready-made shapes

| Function | Description |
|----------|-------------|
| `sequential[name, agents]` | a graph of agents one after another, each reading what the ones before it wrote |
| `parallel[name, agents]` | a graph of agents that all start at once, each writing its own output field (`fan_in` adds one that reads them) |
| `fan_in[name, agents, last]` | agents that all start at once, and an agent `last` that runs once every one of them has answered, reading all their answers |
| `supervisor[name, boss, workers]` | a supervisor agent that hands the work to one worker at a time and gets it back: each worker's answer returns to the supervisor, which ends the run by answering without a handoff. The supervisor's handoffs are the workers (set here) |
| `run_agent_node[ctx, a, state]` | an agent as a graph's node: its loop over the state (and the visit's handoff), every model turn and tool call journaled |
| `run_agent[rt, a, prompt]` | an agent run alone, outside a workflow, on a prompt: its answer (the value of its output field, as JSON where it has a schema), or an error of kind `flow` where it escalated |

## The queue and workers

| Function | Description |
|----------|-------------|
| `next_run[rt]` | the run this worker should take next, empty text for none: of the runs it can claim, those of tenants under their limit of runs at once; the highest priority first, then the tenant with the fewest running (fair claiming across tenants), then the oldest |
| `work[rt, most = 0, idle = 1.0]` | a worker's loop: the next run claimed and driven, again and again, until `most` runs were driven (0 for no bound) or no run was due for `idle` seconds; looks at the queue every `poll_ms`. Answers how many runs it drove |
| `drain[rt, most = 10000]` | every run that is due driven by this worker, until none is left; answers how many runs it drove |

## Triggers and schedules

| Function | Description |
|----------|-------------|
| `publish[rt, event, payload, key = '']` | an application event: a run of each registered graph that listens for it started, its input the payload; an event published twice with one key starts its runs once. Answers the runs' ids |
| `schedule[rt, id, workflow, given, every = 0.0, cron = '']` | a schedule kept beside the journal: a run of `workflow` every `every` seconds, or at the times a five-field cron line names (minute hour day month weekday: `*`, `n`, `a-b`, `*/n` and lists), started by `tick` |
| `unschedule[rt, id]` | the schedule stopped |
| `cron_matches[line, t]` | whether a five-field cron line names the moment's minute (UTC) |
| `tick[rt]` | each schedule's due run started, once per slot (its key the schedule and the slot); answers the runs started |

## Versions

| Function | Description |
|----------|-------------|
| `verify_versions[rt]` | each registered graph's shape compared with the one first registered under its name and version; answers what changed without a new version number (a list of text, none where nothing did), and records the versions not seen before |

## Traces

| Function | Description |
|----------|-------------|
| `trace[rt, run]` | the run's calls as a frame, a row per call in the order they were made: `visit`, `call`, `call_kind`, `name`, `input`, `result`, `status` (completed, failed or started), `attempt`, `started` and `ended` (ms), and the visits and checkpoints are left out |
| `trace_of[f]` | the calls of a run's entries (as `events` answers them) |
| `trace_json[t]` | a trace as JSON, a list of calls (what `replay` answers calls from, and what a file of it holds) |
| `first_divergence[a, b]` | where two traces (JSON, as `trace_json` writes them) first differ — the place, and what each made there — or empty text where they make the same calls with the same results |
| `otlp[rt, run]` | the run as OpenTelemetry spans (OTLP's JSON): a span for the run and one per call, for Jaeger, Langfuse, Phoenix or any other OpenTelemetry backend |

## Replay

| Function | Description |
|----------|-------------|
| `replay[rt, tape, workflow, given, mode = 'recorded', upto = 0, at = '', result = '', kinds = []]` | the graph run again on today's code, in a journal of its own, its calls answered from a recorded trace (JSON, as `trace_json` writes it) instead of made: `tape` mode `recorded` answers every call (nothing reaches a model or another system), `partial` the first `upto` calls, `fork` every call but the one at `at` (a key, `visit#k`), answered `result` instead, and `kinds` the calls of the kinds listed. Answers the run as it ends, and `divergence[rt, run, recorded]` says where it went another way |
| `divergence[rt, run, tape]` | where a run's calls first differ from a recorded trace's (empty text for nowhere) |
| `schema_errors[s, value]` | how a value (JSON) misses a JSON Schema (the subset flow checks state and typed answers with): each a path and why, none where it meets it |

## Records

| Record | Fields | What it is |
|--------|--------|------------|
| `Node` | name, form, f, agent, sub, routes, once | a node: its name, its form (`function`, `agent` or `graph`), the function run for a `function` node (`f[ctx, state]`, answering an update as JSON text, or a command), the agent of an `agent` node, the registered graph a `graph` node runs as a child run, the nodes it may route to by itself, and whether a call in flight when its worker died may run again (`once` true: it may not, and the run is escalated) |
| `Agent` | name, instructions, tools, schema, output_key, model, handoffs, turns, prompt_version, task, tokens, handoff_shape | an agent: a bounded model loop with tools (see agents.co) |
| `Edge` | source, target | an edge from a node to another (`start` for the graph's entry, `end` for its end) |
| `Router` | source, f, mapping | a router after a node: `f[state]` answers the next node's name, a JSON list of names, or `{"send": node, "handoff": {…}}` items to fan out; `mapping` renames what it answers (empty: as answered) |
| `Join` | sources, target | a join: `target` runs once every node of `sources` has completed since it last ran |
| `Budget` | turns, tokens, cost, calls, seconds | what a run may spend: model turns, tokens, cost, calls and seconds (0 for no bound) |
| `Graph` | name, version, nodes, edges, routers, joins, reducers, schema, steps, budget, events | a graph: its name and version, its nodes, edges, routers and joins, the reducers of its state's fields, a JSON Schema its state must meet (empty for none), the most supersteps a run may take, its budget, and the application events that start it |
| `Answer` | cmd, update, targets, handoff, why | a node's answer read: its command (`update`, `goto`, `stop` or `escalate`), the update, the targets as JSON items, the handoff and a reason |
| `Runtime` | dir, graphs, owner, lease_ms, models, poll_ms, limits | a runtime: its journal (a directory or a Magpie door's URL), the graphs registered (every version), the worker's name, its lease (ms), the model gateway's configuration (routing), how often an idle worker looks at the queue (ms), and the per-tenant limits of runs at once |
| `Clock` | offset |  |
| `Run` | run, workflow, version, status, tenant, priority, given, result, owner, meta | a run: its id, workflow and version, status, tenant, priority, its arg, its result (the final state, or why it failed), the worker holding it, and its header's meta (JSON) |
| `Usage` | turns, tokens_in, tokens_out, cost, calls, began | what spent so far: model turns, tokens in and out, cost, calls, and when the run began (ms) |
| `Hold` | lease, pending, counts, memo, park, usage, taint, replay, attempt, budget, pins | a worker's hold on a run, kept in the process's memory while it runs: the lease, the entries waiting for the next commit, how many calls each visit has made, the journal's calls by visit and number (JSON), a park asked for (JSON, empty for none), what was spent, each visit's trust label, a recording calls are answered from (replay), the attempt, and the run's budget (JSON) |
| `Ctx` | dir, models, owner, run, visit, node, workflow, tenant, handoff, superstep | a context: what a node's function is handed — the journal, the model gateway's configuration and the worker's name, the run, the visit (`superstep.place:node`), the node, the workflow, the tenant, the visit's handoff (JSON, `null` for none) and the superstep |
| `Seen` | key, state, result, call_kind, name, ih, attempt | a call as the journal holds it: its key (`visit#k`), whether it was found, how it ended (`completed`, `failed`, `started` or `new`), its result or why, its kind, name and arg hash, and the attempt it was made in |
| `Task` | node, handoff, source | a node visit due: the node, its handoff (JSON) and where it came from |
| `Next` | tasks, joins | the visits due next and each join's arrivals (JSON) |
| `Checkpoint` | superstep, state, tasks, joins, taint | a run's checkpoint: the superstep it closed, the state, the visits due next, each join's arrivals (JSON: join key to the sources arrived), and the state's label |
| `Resume` | checkpoint, done, usage | the run's entries read into the worker's hold: the calls by key, the pins, and the last checkpoint (or the first one), with the visits of the superstep in flight that completed (visit id to outcome JSON) |
| `Resumed` | resume, memo, pins | what the entries give a worker taking a run on: where it resumes, the calls by key and the pins |
| `Outcome` | node, visit, answer, taint | what a visit came to: the node, the visit id, its answer, its label, and whether it parked |
| `Gate` | text | the gateway's configuration a model call reads, kept in the process's memory by its hash (a call's input names the hash, not the catalog) |
| `Told` | words, failed | a tool's call made, journaled as a call of kind `tool`: its arguments checked against its schema first, and its result labelled untrusted (what a tool reads comes from outside the program). Answers the result the model is told, and whether it failed |
| `Recording` | answers | a recording a replayed run answers its calls from |

