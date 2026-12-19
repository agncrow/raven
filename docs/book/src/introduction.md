# Introduction

Raven is what an application needs to put language models to work on
business records, written in [Crow](https://github.com/agncrow/crow): a model
as a connection, tools from other programs, durable workflows that survive
the worker that ran them, writes that are proposed, decided, approved and
verified before they reach a system of record, memory that knows who may
read what, a gateway that chooses a model for each call, and evaluation that
tells a better change from luck.

Its state lives in [Magpie](https://github.com/agncrow/magpie), an append-only
log with keyed reads, keyword postings and vectors, also written in Crow.

Raven started as a port of Honeyguide, a Python framework with the same five
areas. [Honeyguide in Raven](honeyguide-in-raven.md) maps one to the other;
[Performance](performance.md) measures both.

Every package runs the same interpreted (`crow run -i`, for a quick edit and
run) and compiled (`crow run` or `crow build`, a native binary): each
package's example prints the same lines in both modes, and the repository's
`./test.sh` checks it.

| Package | What it is |
|---|---|
| `llm` | a model as a connection: conversations, tools, streaming, embeddings, the agent loop |
| `mcp` | the Model Context Protocol, client and server, over HTTP and stdio |
| `journal` | a fenced journal of runs on a Magpie log |
| `flow` | durable workflows: graphs, agents, timers, signals, queues, versions, traces, replay |
| `actions` | governed writes: policy (Crow, OPA, Cedar), approvals, guards, a ledger, a simulated CRM, Salesforce |
| `context` | memory: search with access filters, live lookups, reranking, reviewed writes, erasure |
| `routing` | the model gateway: catalog, filters, fallback, timeouts, budgets, caches, measured quality |
| `evals` | suites, checks, intervals, a baseline and a gate, recorded runs, judges, attacks |
