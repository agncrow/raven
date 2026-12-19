# routing — reference

Import with `use routing`. A model gateway over a catalog you own — Honeyguide's model routing, written in Crow. A request (JSON: the conversation in llm's shape, the system prompt, the tools as schemas, the task, the tenant and what the answer needs) is routed in two moves: hard filters first (the tenant's rules, data residency, privacy, capabilities, context size, a quality floor and the budget left), then a score of quality, cost, latency and reliability. The chosen model is asked; a failure falls back to the next one, a rate limit cools a model down, repeated failures open its circuit breaker, and an answer that fails the request's checks (a JSON Schema, a pattern) is asked of the next model. Rules answer without a model, a cascade asks a small model first, an exact cache and a semantic cache answer what was asked before, and every answer says how it was routed. Budgets per tenant and workflow in money or tokens are kept in a spend ledger (a Magpie log, or the process's memory). Providers: `scripted` (answers written in the configuration: what tests and examples use), `anthropic` and `openai` (any OpenAI-compatible server) through Raven's llm, and `remote` (another process's gateway over HTTP, `serve`). A package, called qualified; REFERENCE.md lists every function.

Written in Crow (`packages/routing/main.co`) on Raven's `llm`, with its spend ledger on Magpie. `crow test packages/routing/main.co` runs its tests, and `example.co` shows it at work in both modes. Its Python original is Honeyguide's `honeyguide-routing`.

```
use routing, llm

models = '[{"id": "small", "provider": "anthropic", "name": "claude-haiku-5-5", "cost_in": 1.0, "cost_out": 5.0, "quality": 0.7, "can": ["tools", "json"]}, {"id": "large", "provider": "anthropic", "name": "claude-opus-5-5", "cost_in": 5.0, "cost_out": 25.0, "quality": 0.95, "can": ["tools", "json", "vision"]}]'
c = routing.config[models, budgets = '{"acme": {"tokens": 200000}}', ledger = 'spend']
req = routing.request_of[llm.ask['Summarise the open questions.'], task = 'summary', tenant = 'acme']
r = json[routing.complete[c, req]]                   --- text, model, cost, route
log[routing.explain[c, req]]                         --- the order chosen, and why each other model was left out
```

A catalog is JSON: each model's id, provider (`anthropic`, `openai`, `remote` or `scripted`), price per million tokens in and out, latency, quality, context window, capabilities (`can`), regions, `zero_retention`, the tenants it serves. A request says what it needs; the router filters (tenant, region, privacy, capabilities, context, quality floor or measured quality, budget, cost cap, health) and scores the rest by quality, cost and latency (`weights`). A failed call falls back to the next model; a rate limit cools a model down and five failures open its breaker for 30 seconds. Rules answer without a model; an exact and a semantic cache answer repeated questions; `cascade` asks the cheapest model first and climbs only when its answer is refused.

## The catalog

| Function | Description |
|----------|-------------|
| `config[models, scripts = '{}', rules = '[]', budgets = '{}', weights = '', ledger = '', threshold = 0.0, attempts = 3]` | a gateway's configuration, `models` the catalog as a JSON list of objects with the fields of `Model` (`id` and `provider` required) |
| `load[path]` | a configuration read from a JSON file of the same fields |
| `to_config[t]` | a configuration from its JSON (as `as_json` writes it) |
| `as_json[c]` | a configuration as JSON |
| `catalog[c]` | the configuration's models, as a list of `Model` |

## Health

| Function | Description |
|----------|-------------|
| `health[id]` | a model's health (JSON: fails, cooling, open, calls, reliability) |
| `reset_health[]` | every model's health forgotten (a test's start) |

## The quality store

| Function | Description |
|----------|-------------|
| `record_quality[model, task, passes, tries]` | pass counts of a model on a task type (from eval results), what routing scores and floors by |
| `measured[model, task]` | the lower end of the 95% Wilson interval of the model's pass rate on the task, -1 where nothing was measured |
| `wilson_low[passes, tries]` | the lower end of the 95% Wilson score interval of a pass rate |
| `wilson_high[passes, tries]` | the upper end of the interval |

## Spend and budgets

| Function | Description |
|----------|-------------|
| `spent[c, who]` | what a tenant (or `tenant/workflow`) has spent: the ledger's rows added up where the configuration keeps one, else the process's memory |

## Choosing a model

| Function | Description |
|----------|-------------|
| `needs_of[req]` |  |
| `choose[c, req]` | the models a request may go to, best first, and why each other one was left out |
| `explain[c, req]` | how a request would be routed, without a call (JSON: the order, and why each other model was left out) |

## Answering

| Function | Description |
|----------|-------------|
| `obj_put_route[reply, more]` | a reply with a field more on its `route` object |
| `classify[why]` | a failure's class: `retry` (the next model may answer), `pause` (the run waits: every model is cooling down or its budget is spent) or `stop` (the request itself is wrong) |
| `complete[c, req, cascade = false]` | the request answered — by a rule, from a cache, or by the models the routing chooses, best first, each failure or refused answer falling back to the next; with `cascade`, the small models are tried before the large. Answers the reply in llm's shape (`text`, `calls`, `usage`, `stop`) with `model`, `cost` and `route` (the order, what was tried and why, and what was left out), or an error of kind `routing` whose reason begins with its class (`retry:`, `pause:` or `stop:`) |
| `request_of[talk, system = '', tools = [], task = 'default', tenant = 'default', workflow = '', tokens = 1024, extra = '']` | a request as JSON: the conversation (llm's shape), the system prompt, the tools as schemas (JSON texts), the task and who asks; `extra` (JSON object fields, without braces) adds `needs`, `region`, `floor`, `output_schema`, `pattern`, `pinned`, … |

## The gateway as a service

| Function | Description |
|----------|-------------|
| `gateway[c, port]` | the gateway served over HTTP (POST /complete a request, POST /explain one, GET /health): health, cool-downs and caches shared by every process that reaches it through a model of provider `remote` and `url` `http://127.0.0.1:<port>`; it runs until the program stops |

## Records

| Record | Fields | What it is |
|--------|--------|------------|
| `Model` | id, provider, name, url, cost_in, cost_out, latency_ms, quality, context, can, regions, zero_retention, tenants, size, timeout | a model of the catalog: its id, provider (`scripted`, `anthropic`, `openai`, `remote`), the provider's name for it, the URL llm reaches it at (empty: from the provider and name), its price per million tokens in and out, its usual latency (ms), its quality (0 to 1), its context (tokens), what it can do (`tools`, `json`, `vision`, …), the regions it runs in, whether it keeps no data (`zero_retention`), the tenants allowed (none: every tenant), its size (`small`, `large`) for cascades, and how long a reply may take (`timeout`, seconds, 600 unless told): a slower one is a failure the next model answers |
| `Config` | models, scripts, rules, budgets, weights, ledger, threshold, attempts | a configuration: the catalog (JSON list), scripts for the scripted provider (JSON: model id to a list of answers), rules that answer without a model (JSON list of {match, answer}), budgets (JSON: tenant or `tenant/workflow` to {cost, tokens}), the weights of the score (JSON), where the spend ledger and the exact cache are kept (a Magpie log's directory; empty for the process's memory), the semantic cache's threshold (0 for none), and the most attempts across models |
| `Health` | fails, cool_until, open, opened_at, calls, wins | a model's health in this process: failures in a row, when its cool-down ends (ms), whether its breaker is open and since when, and its calls and successes (its reliability) |
| `Tally` | passes, tries |  |
| `Spend` | cost, tokens |  |
| `Needs` | task, tenant, workflow, can, region, zero_retention, floor, context, pinned, max_cost | what a request asks of the model it routes to: the task, tenant and workflow, the capabilities needed, the region, whether it must keep no data, a quality floor, a size of context it needs, a model it is pinned to (empty: none), and the most it may cost |
| `Choice` | order, left_out | a choice: the models in the order they will be tried, and why each other was left out (JSON) |
| `Count` | n |  |
| `Cached` | reply |  |
| `Semantic` | keys, bags, replies |  |

