# Raven

Agent workflows that change business records, written in Crow: a model as
a connection and tools from other programs, durable runs that survive the
worker that ran them, writes that are proposed, decided, approved and
verified before they reach a system of record, memory that knows who may
read what, a gateway that chooses a model for each call, and evaluation
that tells a better change from luck. Its state lives in
[Magpie](https://github.com/agncrow/magpie) logs. Every answer is the same
in `crow run -i` and `crow run`, and no test needs a model: stand-in
servers speak the wire formats, and the examples answer from scripted or
recorded models.

Raven carries over every part of [Honeyguide](https://github.com/agncrow/honeyguide),
a Python framework with the same five areas; [docs/honeyguide-in-raven.md](docs/honeyguide-in-raven.md)
maps one to the other, and [docs/performance.md](docs/performance.md)
measures both. The article and the book are at
[agncrow.github.io/raven](https://agncrow.github.io/raven/).

| Package | What it is |
|---|---|
| [`packages/llm`](packages/llm/REFERENCE.md) | a model as a connection: conversations, replies, tools as the functions themselves, a reply followed piece by piece, embeddings, and the agent loop `act` — gates, limits, compaction, skills, subagents, MCP servers' tools |
| [`packages/mcp`](packages/mcp/REFERENCE.md) | the Model Context Protocol, revision 2026-07-28: a client of other programs' tools over Streamable HTTP and stdio, and a Crow program's functions served as tools, in a route or over its own standard streams |
| [`packages/journal`](packages/journal/REFERENCE.md) | a run's journal on a [Magpie](https://github.com/agncrow/magpie) log, fenced: runs claimed under a lease, entries written under its fencing token, a worker's run finished by another after it died — phase 0 of durable runs ([docs/journal-spike.md](docs/journal-spike.md)). It brings Magpie, which is under the Business Source License 1.1, not this repository's licenses, and it requires Magpie v0.1.4 (v0.1.3 brought the two fixes the journal needs, v0.1.4 a vector search that reads each file group once), and its process tests drive a Magpie checkout at v0.1.4 or later beside this one (`../magpie`) |
| [`packages/flow`](packages/flow/REFERENCE.md) | durable workflows on the journal: graphs, typed state, function nodes and agents, journaled calls, timers and signals, queues with priorities and tenant limits, events and schedules, versions, traces, replay and forks |
| [`packages/actions`](packages/actions/REFERENCE.md) | governed writes: typed actions, policy in Crow, OPA or Cedar, approvals bound to one change, guards, a ledger with idempotency keys, verification and reconciliation, a simulated CRM, and a Salesforce connector |
| [`packages/context`](packages/context/REFERENCE.md) | memory: keyword and vector search with access filters, live lookups, reranking, reviewed writes, summaries, playbooks and erasure |
| [`packages/routing`](packages/routing/REFERENCE.md) | the model gateway: a catalog, hard filters, a score, fallback with timeouts, cool-downs and breakers, budgets, cascades, rules, caches and measured quality, in-process or over HTTP |
| [`packages/evals`](packages/evals/REFERENCE.md) | evaluation: suites run several times per case, checks, Wilson intervals, a baseline and a gate, recorded runs, judges, reviews, attacks and HTML pages |
| [`cli`](cli/main.co) | the `raven` command: runs, traces, signals, approvals, kill switches, reviews, erasure, the gate and reports |

A program installs a package as any dependency (llm brings mcp with it, at
the same tag) and calls it qualified. Raven needs crow 0.9.0 or later: on an
earlier crow, `llm` and `mcp` are standard modules, and a package of either
name is refused beside them as ambiguous.

```
deps = map[llm = 'github.com/agncrow/raven/packages/llm@v0.2.0']
```

```
use llm

--- the current weather in a city, in °C
fn weather[city]
    r = request['https://wttr.in/`trim[city]`?format=j1']
    return str[json[r.body].current_condition[0].temp_C]

m = llm.reach['anthropic://claude-sonnet-5-5']
done = llm.act[m, llm.ask['Is it warmer in Lisbon or Porto?'], tools = [weather], rounds = 6]
log[done.text]
log[done.steps]
```

| Example | What it is |
|---|---|
| [`examples/lead-assignment`](examples/lead-assignment) | Honeyguide's reference application: two agents qualify an inbound lead and give it an owner in a simulated CRM, with governed writes, memory, routing and three evaluation suites, its output checked in both modes |
| [`examples/agent`](examples/agent/README.md) | a support agent over a shop's orders: three tools, a gate on refunds, the runs traced to a database, evals with a model as the judge, and pages that ask the agent and show its traces |
| [`examples/rag`](examples/rag/README.md) | a page that answers from a folder of notes: chunks embedded and ranked with BM25 beside them, the model asked with what was found — over Pie's `vectors` and `retrieval` packages, so it needs a [Pie](https://github.com/agncrow/pie) checkout beside this one (`../pie`) |

`./test.sh [crow]` runs every suite against a crow binary: the packages'
tests and examples, the book's programs, the parity programs and the
refusals in both modes, the packages driven against stand-in servers
(`tests/model.py`, `tests/mcp.py`, Python's standard library alone), the
journal's and flow's workers in separate processes through a Magpie door,
one killed inside a step (`tests/journal.py`, `tests/flow.py`), the
Salesforce connector against a stand-in org (`tests/salesforce.py`), the
examples' tests from their fixtures, and the lead-assignment example and
its suites, diffed against `expected/`.

The book's chapters are [docs/book/src/llm.md](docs/book/src/llm.md) and
[docs/book/src/mcp.md](docs/book/src/mcp.md), every block run in both
modes; the design is [docs/llm-design.md](docs/llm-design.md) and, for the
loop, [docs/agents-design.md](docs/agents-design.md). `llm` and `mcp` were
Crow's standard modules until 2026-11-07, when they moved here: Crow keeps
the language and the `sys` layer they stand on (`describe` and `apply`,
`request`, sockets and processes), and names neither.

Raven is licensed under either of the MIT license
([LICENSE-MIT](LICENSE-MIT)) or the Apache License 2.0
([LICENSE-APACHE](LICENSE-APACHE)), at your option, as Crow is.
