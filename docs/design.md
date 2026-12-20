# How Raven is built

Raven is a framework for agent workflows that change business records:
durable runs, governed writes, memory, model routing and evaluation, as
Crow packages whose state lives in Magpie logs. This page says which
package does what, where each one keeps its state, how the pieces work,
and what Raven does not do yet.

Every package here runs the same way interpreted (`crow run -i`) and compiled
(`crow run`, `crow build`): each package's `example.co` prints the same lines
in both modes, and `./test.sh` checks it.

## The packages

| Package | What it does |
|---|---|
| [`flow`](../packages/flow/REFERENCE.md) on [`journal`](../packages/journal/REFERENCE.md) | Graphs, typed state, durable runs, timers and signals, queues, versions, agents, traces and replay |
| [`actions`](../packages/actions/REFERENCE.md) | Actions, policy (rules, OPA, Cedar), approvals, guards, the ledger, the simulated CRM, a Salesforce connector |
| [`context`](../packages/context/REFERENCE.md) | Memory: keyword and vector search, access filters, live lookups, a reranker, governed writes, erasure, summaries, playbooks |
| [`routing`](../packages/routing/REFERENCE.md) | The model gateway: catalog, filters, score, fallback, budgets, caches, cascades, the quality store |
| [`evals`](../packages/evals/REFERENCE.md) | Suites, checks, intervals, baseline and gate, recorded runs, judges, reviews, attacks, HTML pages |
| [`llm`](../packages/llm/REFERENCE.md), [`mcp`](../packages/mcp/REFERENCE.md) | Model providers, the agent loop, and tools from Model Context Protocol servers |
| [`cli/main.co`](../cli/main.co), the `raven` command | Runs, traces, signals, approvals, kill switches, reviews, erasure, the gate, reports |
| [`examples/lead-assignment`](../examples/lead-assignment) | The reference application and its three evaluation suites |

## Where the state lives

Raven keeps its journal, memory, ledger and CRM each in a Magpie log: an append-only directory of
batch files with a sequencer, keyed reads, keyword postings and vectors.

* **The journal.** One Magpie log per runtime (`journal`): a run's header at
  sequence 0 (its status, the worker that holds its lease, the lease's
  fencing token, when the lease runs out) and its entries after it. Every
  write is a `magpie.commit` checked against the header the writer last
  saw, so a worker that lost its lease cannot write.
* **Several processes.** A Magpie log has one writing process. Workers in
  other processes reach it through a Magpie door (HTTP); `tests/flow.py`
  and `tests/journal.py` run workers that way.
* **Memory** is a log of item versions with `body` postings and a `vec`
  column; **the ledger**, **approvals** and **the simulated CRM** are logs
  keyed by their ids.

Vector search is exact: fine at the sizes the tests use, and linear in the
items. Access filters are part of every search, not a second layer in the
storage engine.

## Workflows and durable runs

`flow` has typed state with reducers,
function nodes, agent nodes, subgraphs, edges, joins, routers, routing from
inside a node (`goto`), fan-out (`fan_out`, `send`), typed handoffs, and the
ready-made shapes (`sequential`, `parallel`, `fan_in`, `supervisor`).

A node's calls are journaled: `step` (one call), `steps` (several, each made
once), `lookup`, the clock, randomness and ids. A completed call is answered
from the journal on every later visit, in this worker or another. A call
begun and never ended is made again, unless it was marked `once`, which
escalates the run instead.

`tests/flow.py` is a crash test across processes: worker A is
killed by SIGKILL inside the second of three steps; worker B waits out A's
lease, answers the first step from the journal, makes the second and third
again, and completes the run. It passes interpreted and compiled.

Timers (`sleep_for`) and signals (`wait_signal`) park a run without holding
a worker; deadlines survive restarts. Starts are idempotent by key; runs
can be cancelled, retried, prioritised, delayed and limited per tenant.
Budgets bound turns, tokens, cost, calls and time on agents, graphs and
runs. Events (`publish`) and schedules by interval or cron (`schedule`,
`tick`) start runs once per key or slot. Runs are pinned to the graph
version they started on, `migrate` moves a paused run, and
`verify_versions` catches a graph whose code changed without a new version.

The journal reads back as a trace (`trace`, `trace_json`, `otlp` for
OpenTelemetry), and a run can be replayed from its recording, partly
replayed, forked at one call, or compared with another (`replay`,
`divergence`). A replayed run is answered its calls, pinned values, signals
and timers from the recording, so it touches neither the models nor the CRM.

## Agents and text from outside

`flow.agent` is a bounded model loop: tools are Crow functions (the compiler
writes their schemas), answers can be held to a JSON Schema, handoffs carry a
typed message, prompts are versioned, and every tool result and lookup is
labelled with its trust. Labels follow data into the state and from there
into every proposal a node makes.

The quarantine block (`quarantine`) gives text from outside to a model with
no tools and takes back only a closed shape: every field an enum, a number,
a bool or a bounded pattern. A constrained handoff does the same between
agents. The lead-assignment example uses both.

## Safe actions

Actions are typed (fields they may change, a risk class, business rules),
proposed from a node, an agent or plain code, and previewed as an exact
field-level change. Policy is a Crow function, an OPA server, or Cedar:
`actions` evaluates a Cedar subset itself (`cedar.co`: scopes, `when` and
`unless` clauses, `==`, `!=`, comparisons, `in`, `has`, `contains`,
`containsAny`, `containsAll`, sets and entities), failing closed on a parse
or evaluation error. Approvals are for one exact change, with quorums,
delegation, batches (`vote_all`), timeouts that expire or escalate, and a run
parked while it waits; an approval never carries over to a record that
changed. Guards: kill switches by tenant, connector, workflow and action,
blast-radius caps, a rate limit, a circuit breaker per connector, shadow
mode.

Execution writes a ledger row before and after every write, uses an
idempotency key and a conditional write, reads the record back, and
reconciles a write whose answer was lost. Compensation is a new governed
proposal.

**Salesforce.** `actions.salesforce[instance, …]` is a connector to an org's
REST API, given to a desk in place of a CRM directory. Updates carry
`If-Unmodified-Since` with the previewed record's last modified date (412
is a conflict); every write stamps an external-ID field with the action's
idempotency key, so a write whose answer was lost is found by a SOQL query
instead of being made twice; the org's daily API use is kept from
`Sforce-Limit-Info`. `tests/salesforce.py` runs it against a stand-in org in
both modes. It has not been run against a live org yet.

## Memory and retrieval

A search starts from who asks (tenant, groups, account, trust), filters
inside the search, merges keyword and vector rankings by reciprocal rank,
reranks (`rerank = 'coverage'`, a reranker that rewards covering the query, or a function
of the candidates), removes repeated bodies, adds live lookups first (a CRM
record as it stands now, its stranger-written fields hidden from trusted
readers and scanned for planted instructions), adds matching playbooks, and
cuts to a token budget. In a workflow a search is one journaled call
(`retrieve`), and the visit is labelled with the lowest trust it read.

Writes from a node are proposals: validated, scanned for planted
instructions, decided by a write policy, stored as versions, attributed to
the run and step, made once when a worker dies; held writes wait in a review
queue. Summaries with a time to live, episodes, retention per layer and
erasure of everything about one person are there.

## Model routing

`routing` is the runtime's model gateway: hard filters (tenant rules,
regions, zero retention, capabilities, context size, quality floor, budget),
a score of quality, cost, latency and reliability, fallback with cool-downs
and a breaker per model, a timeout per model (`timeout` in the catalog: a
slower reply is a failure the next model answers), budgets per tenant and
workflow, cascades, rules that answer without a model, an exact cache and a
semantic cache, answers checked against a schema or a pattern, and measured
pass rates per model and task used with their Wilson interval. Every reply
says how it was routed. The gateway runs in-process or as an HTTP service
(`gateway`), configured from a JSON file (`load`). Providers: Claude and
OpenAI-compatible servers through `llm` (streaming is `llm.follow`), a
scripted provider, and another gateway.

## Evaluation

Suites run a workflow or any function several times per case; checks read
the answer, path, tools, writes and cost, plus checks of your own; pass
rates come with 95% Wilson intervals; a baseline in the repository and a
gate refuse a change that makes a case worse by more than chance explains.
Recorded runs become cases answered from their recording. A model can judge
and be calibrated against people; a check can ask a person through a review
queue; attacks plant instructions in what a run reads, with a model that
obeys them. Results feed routing's quality store and render as HTML pages.

The lead-assignment example has three suites (`suite.co`):
routing cases against `evals/baseline.json`, three recorded runs in
`evals/traces/`, and six attacks with gullible models. Their output is in
`expected/suite.txt`, and is the same in both modes.

## Not there yet

* **Hedged requests.** Sending a second request when the first is slow
  and taking whichever answers first needs a program to wait on two
  requests at once. Crow runs effects in order (a `for` runs in parallel
  only when its body is pure), so Raven has a timeout and a fallback per
  model instead.
* **Approximate vector search.** Search is exact; an approximate index
  would matter past tens of thousands of items.
* **An HTTP API for runs, comparison on live traffic, deletes and
  multi-record writes.**
* **YAML suites.** Suites are Crow values or JSON files.

## Performance

See [docs/performance.md](performance.md): Raven interpreted and compiled on
the same machine and workloads.
