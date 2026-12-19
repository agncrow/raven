"""W1: durable steps. A graph of three function nodes, each making one journaled step;
N runs one after another on one runtime, the journal in a SQLite file."""
import asyncio, os, sys, time
from typing import Annotated, Any
from pydantic import BaseModel
from honeyguide.core import END, START, Context, Graph, append, step
from honeyguide.runtime import Runtime

class S(BaseModel):
    n: int = 0
    log: Annotated[list[str], append] = []

@step
async def work(x: int) -> int:
    return x + 1

async def a(ctx: Context, s: S) -> dict[str, Any]:
    return {"n": await work(ctx, s.n), "log": ["a"]}
async def b(ctx: Context, s: S) -> dict[str, Any]:
    return {"n": await work(ctx, s.n), "log": ["b"]}
async def c(ctx: Context, s: S) -> dict[str, Any]:
    return {"n": await work(ctx, s.n), "log": ["c"]}

def graph() -> Graph[S]:
    g = Graph("steps", S)
    g.add_node("a", a); g.add_node("b", b); g.add_node("c", c)
    g.add_edge(START, "a"); g.add_edge("a", "b"); g.add_edge("b", "c"); g.add_edge("c", END)
    return g

FULL = os.environ.get("HG_DURABLE") == "full"
if FULL:
    from honeyguide.core.db import sqlite as _sq
    _orig = _sq.SqliteDatabase.open
    async def _open(self):
        await _orig(self)
        # the same durability as Magpie's commit: every commit flushed to the disk
        self._conn.execute("PRAGMA synchronous = FULL")
        self._conn.execute("PRAGMA fullfsync = ON")
    _sq.SqliteDatabase.open = _open

async def main(n: int) -> None:
    db = "w1.db"
    for f in (db, db + "-wal", db + "-shm"):
        if os.path.exists(f): os.remove(f)
    rt = await Runtime.open(f"sqlite:///{db}")
    rt.register(graph())
    t0 = time.perf_counter()
    for i in range(n):
        r = await rt.run("steps", {"n": i})
        assert r.status.value == "completed", r.status
    dt = time.perf_counter() - t0
    print(f"w1 python ({'full' if FULL else 'normal'} sync): {n} runs in {dt:.3f} s, {n/dt:.1f} runs/s, {dt/n/3*1000:.2f} ms per superstep")
    await rt.close()

asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 200))
