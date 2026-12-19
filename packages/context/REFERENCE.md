# context — reference

Import with `use context`. Memory and retrieval for agents — Honeyguide's context layer, written in Crow on Magpie. Items (facts, episodes, summaries) live in a Magpie log beside the journal, each written as a version of its id, with the tenant, the access list, the account, the person it is about, its trust label and where it came from (the run and the step). A query is keyword search (Magpie's BM25 over the item's text) and vector search (Magpie's nearest over its embedding) merged into one ranking, filtered by tenant, access list, account and trust, newest versions only, de-duplicated, cut to a token budget, with playbook files searched in the same query. Writes from a run are proposals: validated, scanned for planted instructions, decided by a write policy, stored as versions attributed to the run and step, or held for a person's review. Revert, erasure of everything about one person (the log rewritten without it), summaries with a time to live, finished runs as episodes, and retention per kind. Inside a workflow, `retrieve` is one journaled call and labels the visit with the lowest trust it read. A package, called qualified; REFERENCE.md lists every function.

Written in Crow on Magpie (`packages/context/main.co`): items on one log, searched by Magpie's BM25 index and its nearest-neighbour search. The package is named `context` because `memory` is a Crow builtin. `crow test packages/context/main.co` runs its tests, and `example.co` shows it at work. Its Python original is Honeyguide's `honeyguide-context`.

```
use context

m = context.open['memory', playbooks = 'playbooks']
w = context.put[m, 'acme-size', 'Acme Corp has 4000 employees', tenant = 'acme', acl = ['sales'], trust = 'trusted']
who = context.asker['acme', groups = ['sales']]
hits = context.search[m, who, 'how big is Acme', k = 5]    --- JSON: id, kind, title, body, trust, source, score, found
```

Every item carries a tenant, the groups that may read it (`acl`), an account, a subject (whom it is about, for erasure), a kind (fact, episode, summary, preference), a trust label and its source. A search merges keyword and vector matches by reciprocal rank, drops what the asker may not read or trust, keeps to a token budget and adds the playbooks (markdown files) that match. Writes are versioned; a write proposed from untrusted text or carrying instruction-like text is held for a person to review. Inside a workflow `retrieve` journals the read, so a replay sees the same passages, and labels the run by the least trusted text it read.

| Function | Description |
|----------|-------------|
| `open[dir, playbooks = '', width = 64]` | a memory at `dir`, made where it is not yet |

## Embeddings

| Function | Description |
|----------|-------------|
| `embed[m, t]` | an embedding of the text: its words hashed into the memory's width, each word and each pair of words beside it (a local embedder that needs no model; an item may bring its own vector) |

## Planted instructions

| Function | Description |
|----------|-------------|
| `injected[t]` | why the text reads as instructions planted for a model, empty text where it does not |

## Writes

| Function | Description |
|----------|-------------|
| `item[m, id]` | an item's newest version |
| `versions[m, id]` | every version of an item (frame) |
| `put[m, id, body, tenant = 'default', acl = [], account = '', subject = '', kind = 'fact', title = '', trust = 'trusted', source = '', ttl = 0.0, vec = []]` | an item stored as its next version: refused where the item changed while it was written. Answers the item |
| `forget_item[m, id]` | an item withdrawn (its newest version a tombstone; its versions stay, for revert, until erased) |
| `revert[m, id, version]` | an item stored again as it was at a version |
| `erase[m, subject]` | everything about one person removed: the items log rewritten without a row that names them (every version), and the reviews' too; answers how many rows went |
| `default_write_policy[w]` | a write of untrusted text, or of text that reads as planted instructions, is held for a person; a write that names no tenant is refused; the rest is stored |
| `propose_write[m, id, body, tenant = 'default', acl = [], account = '', subject = '', kind = 'fact', title = '', trust = 'trusted', source = '', policies = []]` | a write validated (an id, a body, a kind of `fact`, `episode`, `summary` or `note`), scanned for planted instructions, decided by the policies (functions of the write, JSON, answering `store`, `hold` or `refuse`; the strictest wins; the default where none answers), and stored, held for review, or refused |
| `reviews[m]` | the writes held for a person (frame: id, proposal, why) |
| `review[m, rid, keep, who]` | a held write decided by a person: stored (as trusted: the person vouches for it) or dropped |

## Search

| Function | Description |
|----------|-------------|
| `asker[tenant, groups = [], account = '', trust = 'untrusted']` | `asker[tenant, groups = [], account = '', trust = 'untrusted']` |
| `search[m, who, query, k = 5, tokens = 2000, kinds = [], rerank = '', rerankers = [], lookups = []]` | the items who asks may read that best answer the query: keyword and vector search merged by reciprocal rank, filtered, newest versions only, reranked (`rerank = 'coverage'`, the share of the query's words a candidate covers, or `rerankers`: functions of {query, candidates} answering one score per candidate), the same body once, cut to a token budget (about four characters a token), playbook files that match, and first of all the live lookups asked for (`lookup[…]`: a record read as it stands now, the facts a decision must not get wrong). Answers JSON: a list of {id, kind, title, body, trust, source, score, found} |

## Live lookups

| Function | Description |
|----------|-------------|
| `lookup[source, object, record, fields = [], external = []]` | a live lookup a search adds first: a record of a CRM directory (as the actions package keeps one), read as it stands. `fields` limits what is shown (none: every field); `external` names the fields a stranger may have written (a web form's text): an asker who reads only trusted items does not see them, and one who does sees them scanned for planted instructions and the item labelled untrusted |
| `compact[m]` | the items' log merged into segments, so a search reads a few sorted files with their postings instead of a file per write (run it after a bulk load, or from time to time) |

## Summaries, episodes, retention

| Function | Description |
|----------|-------------|
| `summarize[m, key, body, tenant = 'default', ttl = 3600.0]` | a precomputed summary kept for a time |
| `summary[m, key]` | a summary while it is fresh, empty text once it expired or was invalidated |
| `invalidate[m, key]` | a summary dropped before its time |
| `episode[m, rt, run, tenant = 'default']` | a finished run kept as an episode: its workflow, how it ended and its result |
| `retain[m, kind, days]` | items of a kind older than the days forgotten; answers how many |

## Inside a workflow

| Function | Description |
|----------|-------------|
| `retrieve[ctx, m, who, query, k = 5]` | a search made as one journaled call of the visit (kind `lookup`), the visit labelled with the lowest trust of what it read, so a write it proposes carries the label |
| `remember_from[ctx, m, id, body, tenant = '', kind = 'fact', title = '', subject = '', acl = []]` | a write proposed from a visit: attributed to the run and step, and labelled with the visit's trust, so text from outside is held for review. Journaled: a run that resumes proposes it once |

## Records

| Record | Fields | What it is |
|--------|--------|------------|
| `Memory` | dir, playbooks, width | a memory: the directory of its Magpie logs, the playbooks' directory (empty for none), and how wide its embeddings are |
| `Item` | id, version, state, tenant, acl, account, subject, layer, title, body, trust, source, expires, pos | an item as it stands: its id, version, state (`stored`, `erased`, `forgotten`), the fields, and where it was written (-1: none) |
| `Review` | id, proposal, status, why | a write proposed from a run: answers how it was decided (JSON: `decision` `stored`, `held` or `refused`, `why`, and the item or the review's id) |
| `Asker` | tenant, groups, account, trust | who asks: their tenant, the groups they are in, the account they work on (empty: any), and the lowest trust they will read (`untrusted` reads everything; `trusted` only what is trusted) |
| `Hit` | item, score, found | a hit: the item, its score in the merged ranking, and how it was found |
| `Query` | m, who, query, k |  |
| `Write` | m, id, body, tenant, layer, title, subject, acl, trust, source |  |

