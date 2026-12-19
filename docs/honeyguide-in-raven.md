# Honeyguide in Raven

Honeyguide is a Python framework for agent workflows that change business
records: durable runs, governed writes, memory, model routing and evaluation.
Raven carries all five areas over to Crow, on Magpie instead of Postgres or
SQLite. This page says where each part of Honeyguide lives in Raven, what is
the same, what is different and why, what is not carried over, and what the
two cost to run.

Every package here runs the same way interpreted (`crow run -i`) and compiled
(`crow run`, `crow build`): each package's `example.co` prints the same lines
in both modes, and `./test.sh` checks it.

## The packages

| Honeyguide | Raven | What it does |
|---|---|---|
| `honeyguide-core`, `honeyguide-runtime` | [`flow`](../packages/flow/REFERENCE.md) on [`journal`](../packages/journal/REFERENCE.md) | Graphs, typed state, durable runs, timers and signals, queues, versions, agents, traces and replay |
| `honeyguide-actions` | [`actions`](../packages/actions/REFERENCE.md) | Actions, policy (rules, OPA, Cedar), approvals, guards, the ledger, the simulated CRM, a Salesforce connector |
| `honeyguide-context` | [`context`](../packages/context/REFERENCE.md) | Memory: keyword and vector search, access filters, live lookups, a reranker, governed writes, erasure, summaries, playbooks |
| `honeyguide-routing` | [`routing`](../packages/routing/REFERENCE.md) | The model gateway: catalog, filters, score, fallback, budgets, caches, cascades, the quality store |
| `honeyguide-evals` | [`evals`](../packages/evals/REFERENCE.md) | Suites, checks, intervals, baseline and gate, recorded runs, judges, reviews, attacks, HTML pages |
| the `honeyguide` command | [`cli/main.co`](../cli/main.co) | Runs, traces, signals, approvals, kill switches, reviews, erasure, the gate, reports |
| `examples/lead-assignment` | [`examples/lead-assignment`](../examples/lead-assignment) | The reference application and its three evaluation suites |

Raven's `llm` and `mcp` packages, which came before this port, are the
providers `routing` reaches and the tools an agent can be given.

## Where the state lives

Honeyguide keeps its journal, memory, ledger and CRM in one Postgres or SQLite
database. Raven keeps each in a Magpie log: an append-only directory of
batch files with a sequencer, keyed reads, keyword postings and vectors.

* **The journal.** One Magpie log per runtime (`journal`): a run's header at
  sequence 0 (its status, the worker that holds its lease, the lease's
  fencing token, when the lease runs out) and its entries after it. Every
  write is a `magpie.commit` checked against the header the writer last
  saw, so a worker that lost its lease cannot write. This is what
  Honeyguide's `SELECT … FOR UPDATE` and lease columns do.
* **Several processes.** A Magpie log has one writing process. Workers in
  other processes reach it through a Magpie door (HTTP); `tests/flow.py`
  and `tests/journal.py` run workers that way.
* **Memory** is a log of item versions with `body` postings and a `vec`
  column; **the ledger**, **approvals** and **the simulated CRM** are logs
  keyed by their ids.

What Postgres gave Honeyguide that Magpie does not: pgvector's approximate
index and row-level security. Raven's vector search is exact (fine at the
sizes the tests use, linear in the items), and its access filters are part
of every search, as Honeyguide's are, without a second layer in the database.

## Workflows and durable runs

Everything in Honeyguide's list is in `flow`: typed state with reducers,
function nodes, agent nodes, subgraphs, edges, joins, routers, routing from
inside a node (`goto`), fan-out (`fan_out`, `send`), typed handoffs, and the
ready-made shapes (`sequential`, `parallel`, `fan_in`, `supervisor`).

A node's calls are journaled: `step` (one call), `steps` (several, each made
once), `lookup`, the clock, randomness and ids. A completed call is answered
from the journal on every later visit, in this worker or another. A call
begun and never ended is made again, unless it was marked `once`, which
escalates the run instead.

`tests/flow.py` is Honeyguide's crash test across processes: worker A is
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
both modes. As with Honeyguide's, it has not been run against a live org.

## Memory and retrieval

A search starts from who asks (tenant, groups, account, trust), filters
inside the search, merges keyword and vector rankings by reciprocal rank,
reranks (`rerank = 'coverage'`, Honeyguide's coverage reranker, or a function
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

The lead-assignment example has Honeyguide's three suites (`suite.co`):
routing cases against `evals/baseline.json`, three recorded runs in
`evals/traces/`, and six attacks with gullible models. Their output is in
`expected/suite.txt`, and is the same in both modes.

## Not carried over, and why

* **Hedging slow calls.** Honeyguide sends a second request when the first
  is slow and takes whichever answers first. Crow runs effects in order (a
  `for` runs in parallel only when its body is pure), so a program cannot
  wait on two requests at once. Raven has the per-model timeout and
  fallback; hedging needs concurrent effects in the language.
* **pgvector and row-level security** are Postgres features; see above.
* **An HTTP API for runs, a Go gateway, comparison on live traffic, deletes
  and multi-record writes** are not in Honeyguide 0.1.2 either.
* **YAML suites.** Raven's suites are Crow values or JSON files.

What Raven has that Honeyguide does not: tools from MCP servers (`mcp`), and
one program that runs interpreted while you work and compiled when you
ship.

## Crow changes this port needed

Porting Honeyguide found bugs in the Crow compiler; the four that blocked
the port are fixed in Crow's main (8990df18), each with a test:

* a record field that holds a list of functions, made with one group of
  functions in one place and another group elsewhere, was refused;
* a loop over a record's list of functions handing each item on did not
  build compiled (E0308);
* a package's own tests leaked into its example when the example imported
  the package by name, so a test's helper was "undefined";
* an empty map whose values were only compared with a number was a map of
  text compiled, and did not build.

Measuring found one in Magpie, fixed in Magpie 0.1.4: its vector search
read a file group once per hit instead of once.

Others were worked around and are listed in the port's notes: a program
function named like an internal function of a package, inside that
package's own directory; a name used both for a function and a top-level
variable.

## Performance

See [docs/performance.md](performance.md): Honeyguide in Python against
Raven interpreted and compiled, on the same machine and workloads.
