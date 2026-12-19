# Installing

Raven needs crow 0.9.0 or later. A program names the packages it uses in its
crowfile, each at a tag, and `crow install` fetches them into
`crow_modules/`:

```text
name = 'leads'
deps = map[flow = 'github.com/agncrow/raven/packages/flow@v0.2.0', actions = 'github.com/agncrow/raven/packages/actions@v0.2.0']
```

A package brings what it needs with it: `flow` brings `journal`, `llm`,
`routing` and Magpie; `actions` brings `flow`. Calls are qualified:

```text
use flow, actions

g = flow.graph['leads']
```

## Licenses

Raven's own code is under the MIT or the Apache 2.0 license. The packages
that keep state (`journal`, `flow`, `actions`, `context`, `evals`) bring
Magpie, which is under the Business Source License 1.1, not Raven's
licenses; `llm`, `mcp` and `routing` alone do not.

## Running the examples

```text
git clone https://github.com/agncrow/raven
git clone https://github.com/agncrow/magpie
cd raven/examples/lead-assignment
crow run -i main.co        # the demonstration, interpreted
crow run main.co           # the same, compiled
crow run -i suite.co       # its evaluation suites
```

The models in the examples are scripted, so nothing needs a key.
