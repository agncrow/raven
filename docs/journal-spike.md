# Durable runs, phase 0: a fenced journal on Magpie

2026-12-18. A spike, on the branch `journal`: can the journal that makes
honeyguide's runs durable (the Python framework, agncrow/honeyguide) be
written in Crow over Magpie, as a package of this repository? This phase
tests the journal alone: claims and their fence, a race between two
processes, a worker killed in the middle of a run, and what a write costs.
The agent loop does not use it yet.

The short answer: yes. The fence holds in both modes and across
processes. A killed worker's run is finished by another, and the calls the
journal holds completed are not run again. The cost is the disk's: every
write is a durable file, flushed twice. Two Magpie bugs stood in the way,
both fixed on Magpie's main (below): its HTTP door never answered a
refused write, and every fenced write read the whole log. The limits are
listed at the end.

## The design

One Magpie log holds every run of a journal, keyed by `run` and `seq`. A
run's header is its row at `seq` 0: its status (`queued`, `running`,
`done`, `failed`), the worker holding its lease (`owner`), the lease's
fencing token (`token`, one more at each claim) and when the lease runs
out (`until`). Its entries follow at 1, 2, …: `call.started`,
`call.completed`, `call.failed`, `run.completed`. Each records the call's
place in the run (`call`), what was called (`name`), its arguments or
result (`payload`) and the owner and token that wrote it.

Every write is one `magpie.commit` with one read declared: the run's
header, by its full key (`run`, `0`), with `seen` the position of the
header as this worker last wrote it (its `fence`). Magpie checks that key
against the sequencer's index in memory, so the check costs microseconds.
That one check is the whole protocol:

- **A claim** reads the header, decides (queued; or running with a lease
  that has run out; or held by the same owner), and commits a new header
  with the token one higher and `seen` the header's position. Of two
  workers that read the same header, the first claim written wins; the
  other is refused, since the header was written after what it read.
- **An entry** is committed with `seen` the worker's fence. It lands
  while no one else has claimed the run. Once another worker claims it,
  every later write of the old holder (entry, heartbeat or end) is
  refused: `lease lost: run r1 was taken over after position 12`.
- **A heartbeat** rewrites the header with a later `until` and moves the
  worker's fence to it.
- **The end** is one commit of two rows, the last entry and the header
  marked `done` or `failed`. It is atomic, as honeyguide writes a
  superstep's event and its checkpoint in one statement.
- **A takeover** reads the run's entries after its claim, never before.
  Every write of an earlier holder is behind the claim, and the fence
  refuses any after it, so the entries read are complete and the next
  sequence is known.
- **Replay** is `result_of[entries, k, name]`. It answers the `k`th call's
  result where it completed. Otherwise it answers an error: `started` (a
  worker died in it, so it runs again), `new`, `failed: …`, or
  `nondeterminism: call 2 was fetch and is now parse`.

Across processes, the log has one writing process: a Magpie door
(`magpie.door['store', port]`) serves it, and workers in other processes
use its URL (`http://127.0.0.1:9000/journal`). Every journal function
takes a directory or such a URL.

What maps to what in honeyguide (its runtime's store.py):

| honeyguide (Python; SQLite or Postgres) | journal (Crow, Magpie) |
|---|---|
| the run's `hg_runs` row: status, `lease_owner`, `lease_token`, `lease_expires_at` | the header at `seq` 0 |
| `hg_journal`, by run and sequence | the entries at `seq` 1, 2, … |
| a claim: `lease_token = lease_token + 1` on a runnable run (`FOR UPDATE SKIP LOCKED` on Postgres) | `take`: a commit checked against the header's position |
| each append fenced by `lease_owner = :owner AND lease_token = :token` | each write a commit with `seen` the worker's fence |
| a lease of 30 s, a heartbeat every 10 s | `beat[l, ms]`, between calls |
| `LeaseLostError` | `lease lost: …` (kind `journal`) |
| `NonDeterminismError` | `result_of`'s `nondeterminism: …` |
| a call started and never ended runs again | `result_of`'s `started` |
| a superstep's event and its checkpoint in one statement | `finish`'s two rows in one commit |

## What the tests show

`crow test packages/journal/main.co` runs the package's five tests, and
`packages/journal/example.co` runs the same story in one process, with
the same output in `crow run -i` and `crow run`. Both run as part of
`crow test --packages`.

`tests/journal.py` runs each of the following against a door and a
journal of its own, interpreted and compiled, with the door in the same
mode as its workers:

- **A race.** For each of ten runs, two worker processes read the run's
  header, wait for one signal, and claim the run from what they read.
  Each run has one winner, never two and never none, and the run's header
  names the winner.
- **A killed worker.** Worker A completes two of a run's five calls and
  is killed with SIGKILL inside its third, after the call's effect (a
  file) is made and before its end is written. Worker B, started while
  A's lease still runs, waits it out and claims the run; its claim is
  written after the lease's end. It answers calls 1 and 2 from the
  journal, so their effects are made once, by A. It runs call 3 again and
  calls 4 and 5, and ends the run. The effects made are A's 1, 2 and 3
  and B's 3, 4 and 5: the call that was in flight ran twice, as in
  honeyguide, where a call that cannot run twice escalates instead.
- **A stalled worker.** A stalls inside its second call, past its lease.
  B takes the run over and ends it. A, woken, writes its call's end, and
  the write is refused: `lease lost: run s1 was taken over after position
  2`. The journal holds nothing of A's after B's claim.

All three pass in both modes: about 35 s interpreted, and 65 s compiled
with the three builds.

## What it found

**Magpie's door never answered a refused verb.** `head` of a log that is
not there, a lookup of a column no file holds, and a commit's conflict
were each answered by nothing, and the connection stayed open: the client
waited until its own time ran out, which is ten minutes for Crow's
`request`. The door's reply helpers checked `.ok` of their parameter. In
Crow a failure never reaches a function: a call handed one is that
failure, and its body never runs. So the 400 was never written. Magpie's
own door test passed only because the lookup it expected to fail did
fail, by timing out. Through the door, a worker that lost a race would
have hung.

The fix is Magpie's commit 8a8f50b, on its main since 2026-12-19: each
verb's answer is checked where it is made, and a refusal is answered with
400 and why. Its tests are the package's door test (a refused lookup, a
missing log and a conflict, answered 400) and an over-the-wire check in
tests/doors.py (each refusal answered within 10 s). No Magpie release
carries it yet, so `tests/journal.py` (and so Raven's `./test.sh`) needs
a checkout of Magpie's main beside this one (`../magpie`, or `MAGPIE`
naming another). Against v0.1.2, the worker that loses a race waits
until its request times out. The journal's crowfile names v0.1.2, the
latest release, until a release carries both fixes.

**Every fenced write read the whole log.** The first measurement put a
fenced append at 10 a second against a plain Magpie batch's 51, and each
block of 100 appends took 3 s longer than the one before it. A profile
put 83% of an append in `commit`'s check, rebuilding the sequencer's
index of keys from every file of the log. Magpie's reference says that
check runs against the index in memory, in microseconds. It did so only
while rows were pending. A commit flushes before it answers, so the next
commit's put found nothing pending and read the log's head again from
disk. That reread let the index go, and the check after it rebuilt the
index by reading every file. The fix, Magpie's commit c4b3449, is on its
main too: the reread keeps the index where the log is as this process
left it (its head where the tail's last put left it, its keys unchanged),
and lets it go where another process wrote since. Its test drives the
reread both ways and fails without the fix. After it, a fenced append
costs what a batch costs.

**The same mistake elsewhere.** A scan for functions that test `.ok` of
their own parameter found it in Crow's ClickHouse driver as well.
`_kept_until[a]`, handed a failed exchange, is that failure, so after a
request fails the connection keeps the keep-alive deadline of the last one
that succeeded, where the code means to clear it. That is not fixed here.
The journal test's own worker made the mistake once too (`_held[l, run]`
handed the refused claim), and its first run caught it. The compiler
could refuse such a test, since `.ok` of a value that cannot fail (a
parameter that is not a parsed value, say) is always true. That would be
a language change, and so a question for Vijay.

## What it costs

`python3 tests/journal.py --measure` builds the bench (tests/journal/
bench.co) with `crow build`, which is how a program ships, and writes a
run's entries in each way below. Measured on this Mac (Apple silicon,
APFS, crow 0.9.0) on 2026-12-18, with Magpie carrying both fixes above.
Rates are writes per second: over the whole run, over its first and last
hundred, and over a hundred more written after a merge.

| writer | write | n | per second | first 100 | last 100 | after a merge |
|---|---|---:|---:|---:|---:|---:|
| compiled, its own directory | fenced append | 1,000 | 37 | 73 | 24 | 74 |
| compiled, its own directory | Magpie `batch`, unchecked | 1,000 | 38 | 73 | 24 | 71 |
| compiled, its own directory | Magpie `put`, one `sync` at the end | 5,000 | 6,545 | | | |
| interpreted, its own directory | fenced append | 200 | 46 | 58 | 38 | 53 |
| compiled, through a door | fenced append | 500 | 45 | 58 | 36 | 61 |
| compiled, through a door | Magpie `batch` | 500 | 39 | 51 | 32 | 56 |
| compiled, through a door | Magpie `put` | 500 | 315 | | | |
| compiled, two writers through one door (each) | fenced append | 300 | 22 | 31 | 18 | 31 |
| the disk alone: a small file and its directory flushed | | 200 | 94 | | | |

Reading a run back takes 0.38 s for 1,000 entries in 1,000 files, and 1 ms
once the log is merged.

Before the index fix, a fenced append ran at 10 a second over 500 writes,
directly or through a door, and two writers through one door at 4 a second
each.

What the numbers say:

- **A fenced append costs what an unchecked write costs.** With the index
  kept, the fence's check is free; the cost is one durable file per write.
  In a fresh or merged log that is 73 writes a second, 78% of the 94 the
  disk takes to flush a small file and its directory (`F_FULLFSYNC`, which
  is what Crow's `flushed` does).
- **Every live file costs something.** Each write after a flush reads
  every live file's footer, to learn the log's head in case another
  process wrote, so by 1,000 files a write runs at a third of the rate.
  Reads slow the same way. A merge folds the files into one segment and
  both come back. So a journal needs a merge every few hundred writes.
- **The interpreter is close to compiled** (58 against 73 for the first
  hundred): the disk is the cost, not the language.
- **A door adds about 3.5 ms a write**: one HTTP request each, on a new
  connection, since Crow's `request` closes it. Non-durable puts through a
  door run at 315 a second for the same reason.
- **Two writers through one door are no faster than one.** The door is one
  loop, and a commit holds it through its flushes.
- **Without a flush per write** (puts, then one `sync`), 6,500 rows a
  second. A crash then loses what came after the last flush, and the
  journal would run those calls again.

For agent runs on one machine this is plenty: a run writes two or three
entries a call, and a call to a model takes seconds. A journal that many
busy runs share would want group commit, several workers' entries in one
flush, which the door would have to gather. Magpie's put and sync do it
already within one process.

## The limits

- **One run per process at a time.** A loop that writes keeps its order,
  and `later` coalesces, so a process drives one run. Parallel runs are
  processes (`crow launch n`, each reading `CROW_RANK`).
- **No heartbeat during a long call.** Interpreted, `later` runs inline.
  Compiled, it runs on a thread but coalesces. Either way, a lease must
  outlast the longest call, or the call must beat itself; the worker here
  beats between calls.
- **The door is one loop.** It serves one connection at a time, and a
  commit holds it through its file and its two flushes: two writers write
  22 a second each, no more together than one alone.
- **One door per journal.** The fence is checked against the writing
  process's index in memory, so two processes writing one log would each
  miss the other's claims. Nothing stops a second door from starting; a
  lock file would.
- **Files grow until a merge.** Each write is a file of its own, and
  every write and every read pays for each live file: at 1,000 files a
  write runs at a third of its rate and reading a run takes 0.38 s. A
  merge restores both. It keeps only the newest version of each key, so
  the header's past versions go with it; the entries stay. Someone has to
  run merges: a maintenance worker, or the journal itself every few
  hundred writes.
- **No queue.** A worker names the run it claims. Picking the oldest
  queued run would be a scan of every header; it needs a second log of
  queued runs, or Magpie's `summary` over the headers.
- **Text in and out.** A run's input and a call's result are text (JSON).
  A parsed value cannot be read back into a record directly.
- **Run names.** They hold no comma: the door's lists are comma-separated.
- **The license.** Raven is MIT or Apache-2.0. The journal package brings
  Magpie, which is under the Business Source License 1.1: free in
  production on one machine, while replicas, shards or shared storage
  across machines need a commercial license.

## Next

Phase 1 would add:

- a call that writes `call.started`, runs and writes its end in one step;
- a heartbeat on its own thread where the program is compiled;
- checkpoints;
- a queue of runs and a worker that takes from it;
- approvals, a run waiting on a person;
- honeyguide's records (`honeyguide.trace/v1` and the four other RFCs),
  so the two implementations read each other's runs.

After that, the agent loop's `trail` (docs/agents-design.md, "Durable
runs"), with examples/agent as its first user.
