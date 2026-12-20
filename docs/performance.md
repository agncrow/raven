# Performance

Raven interpreted (`crow run -i`) and compiled (`crow build`, a native binary
at optimisation level 3), on the same workloads. The programs are in
[`bench/`](../bench), and `bench/run.sh` runs them all.

Measured on 19 December 2026 on an Apple M4 Max (64 GB, macOS), with crow at
8990df18 and Magpie 0.1.4. Each figure is the median of three runs. The
machine was not idle (other builds were running), so treat differences
under about 30% as noise.

| Workload | Interpreted | Compiled |
|---|---:|---:|
| W1 durable steps, per superstep | 91.7 ms | 49.3 ms |
| W3 one routed model call | 115 µs | 26 µs |
| W4 memory write | 63.5 ms | 23.8 ms |
| W4 hybrid search, top 5 of 500 | 337 ms | 8.9 ms |
| Lead assignment, the whole demonstration | 17.3 s | 3.1 s |

## The workloads

* **W1, durable steps.** A graph of three function nodes, each making one
  journaled step; 100 or 200 runs one after another on one runtime, the
  journal a Magpie log on disk.
* **W3, routing.** 2,000 requests, each a different question so no cache
  answers, routed over a catalog of three scripted models: filters, score,
  the call and the spend ledger.
* **W4, memory.** 500 short documents stored, each a write of its own,
  then 100 hybrid searches (keyword and vector merged), top 5, for one
  tenant.
* **Lead assignment.** The reference application end to end, as a
  process: start-up, the scripted agents, governed writes to the simulated
  CRM, memory, and the printed demonstration.

## Reading the numbers

**Where the work is computation, the compiled binary is many times
faster.** A routed call takes 26 µs compiled against 115 µs interpreted,
and a hybrid search 8.9 ms against 337 ms. The interpreter is for working:
an edit runs at once, with no build. The binary is what you deploy.

**Where the work is durable writes, the disk sets the pace, because every
Raven write reaches the disk before it answers.** A Magpie commit flushes
the batch file and its directory (about 13 ms on this machine, measured by
Magpie's own book), and Raven commits each journal entry, ledger row and
memory version that way. A superstep of W1 is three commits (the step
begun, the step ended, the visit ended), so compiled Raven's 49 ms is
almost all flushes. A power cut loses nothing Raven has answered for.

The lead-assignment demonstration is write-bound in the same way: most of
the compiled binary's 3.1 s is a few hundred durable commits.

## What would make durable writes faster

* **Fewer commits per superstep.** The step's end and the visit's end can
  be one commit where the step is the visit's last call, which would take
  W1 from three flushes to two.
* **Grouped flushes.** Magpie's book lists sharing one flush among the
  commits that arrive together as its next durability work; a workflow with
  several workers would gain most.
* **A non-durable mode for tests and demos,** writing without a flush.

## Found by measuring

Two problems turned up while these numbers were taken, and both were fixed
before the figures above:

* Raven's journal read every batch file of its log on each read, so a run
  slowed as the journal grew (from 0.3 s to 5 s a run after a thousand
  writes). The journal now folds its log every 128 commits, and W1's time
  per run is flat.
* Magpie's `nearest` read the whole file group a hit lay in once per hit:
  a search of 500 vectors read one group sixty times, seven seconds a
  search interpreted. Magpie 0.1.4 reads each group once.
