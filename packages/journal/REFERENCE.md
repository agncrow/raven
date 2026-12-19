# journal — reference

Import with `use journal`. A run's journal on a Magpie log, fenced: what a durable agent writes down as it works, so that another process can finish a run one died in. One log holds every run of a journal, keyed by run and sequence. A run's header is its row at sequence 0 (its status, the worker holding its lease, the lease's fencing token and when it runs out), and its entries follow at 1, 2, …. Every write is one `magpie.commit` that checks the run's header was not written since the writer last wrote it: a claim of a run another worker claimed first is refused, and so is every write of a worker whose run was taken over after its lease ran out. Written in Crow on Magpie (`packages/journal/main.co`), a package called qualified, each function typed by its use. `crow test packages/journal/main.co` runs its own tests; `tests/journal.py` drives worker processes through a Magpie door in both modes, and `tests/journal.py --measure` measures what it costs. Phase 0 of durable runs: docs/journal-spike.md says what it showed and what is left.

A journal is a directory, or a Magpie door's URL (`http://127.0.0.1:9000/journal`). A log has one writing process; workers in other processes share a journal through a door that process serves (`magpie.door['store', 9000]`).

```
use journal

d = 'runs'
opened = journal.prepare[d]
made = journal.create[d, 'r1', '{"task": "count"}']
l = journal.claim[d, 'r1', 'worker-1', 30000]          --- the lease, for 30 s
f = journal.entries[d, 'r1']                           --- what an earlier holder did
done = journal.result_of[f, 1, 'fetch']                --- call 1's result, or why not
s = journal.append[l, 'call.started', 1, 'fetch', 'x']
c = journal.append[s, 'call.completed', 1, 'fetch', '42']
ended = journal.finish[c, 'done', '42']
```

| Function | Description |
|----------|-------------|
| `prepare[dir]` | The journal's log made where it is not yet, its keys (`run`, `seq`) declared by a first row of its own (run `#journal`); answers the log's last position |
| `create[dir, run, given]` | A run queued, `given` its input (JSON, or any text); answers where its header was written. Refused (kind `'journal'`) where the journal holds the run already |
| `status_of[dir, run]` | The run's header as it stands: a frame of one row (`status` queued, running, done or failed; `owner`, `token`, `until`, the lease; `payload`, the run's input; `_pos`, where it was written), or of none where there is no such run |
| `take[dir, h, owner, ms]` | The run whose header is `h` (as `status_of` answered it) claimed by `owner` for `ms` milliseconds, where it is queued, its lease has run out, or `owner` holds it already. Answers the lease (below). Refused where the run has ended, another worker's lease still runs (`run r1 is held by A for 2400 ms more`), or another worker claimed the run after `h` was read (`run r1 was claimed by another worker first`) |
| `claim[dir, run, owner, ms]` | `take` of the run's header as it stands |
| `beat[l, ms]` | The lease renewed for `ms` milliseconds from now; its fence moves to the header it writes |
| `append[l, event, call, name, payload]` | An entry written under the lease's fence: `call` the call's place in the run, counted from 1 (0 for an entry of no call), `name` what was called. Answers the lease with its next sequence |
| `entries[dir, run]` | The run's entries, every row but its header, in the order they were written (`seq`, `event`, `call`, `name`, `payload`, `owner`, `token`, `at`, `_pos`) |
| `result_of[f, k, name]` | What entries `f` hold of the run's `k`th call: its result where it completed; else an error of kind `'journal'` — `new` (never begun), `started` (begun and never ended: a worker died in it), `failed: …`, or `nondeterminism: call 2 was fetch and is now parse` where the journal's `k`th call is another |
| `finish[l, status, payload]` | The run ended, `done` or `failed`, `payload` its result: its last entry (`run.completed` or `run.failed`) and its header as ONE commit of two rows |

A lease is a record: `dir`, `run`, `owner`, `token` (counts the run's claims), `fence` (the position of the header this worker last wrote: every write is checked against it), `seq` (the next sequence it writes), `until` (when it runs out, milliseconds since the epoch) and `given` (the run's input). `append`, `beat` and `finish` answer a new lease, or refuse with `lease lost: run r1 was taken over after position 12` where another worker claimed the run.

The entries of a run are read AFTER the claim (`take` does it): every write of an earlier holder is behind the claim, and the fence refuses any after it, so the next sequence is known.

What the journal does not do yet: the call itself (a program writes `call.started`, runs the call and writes `call.completed`, as tests/journal/worker.co does), a heartbeat while a long call runs (a worker beats between calls), checkpoints, approvals, and a queue of runs to pick from. docs/journal-spike.md lists them.
