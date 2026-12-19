"""W4: memory. N short documents stored (each a write of its own), then Q hybrid
searches (keyword and vector merged), top 5, for one tenant; memory in a SQLite file."""
import asyncio, os, sys, time
from honeyguide.context import Memory
from honeyguide.core import ContextQuery, Scope
from honeyguide.core.db import connect

WORDS = "lead account refund discount invoice region enterprise team queue approval manager director travel hotel train contract renewal seat audit feature quote vendor rollout employee customer support ticket escalation billing plan price".split()

def doc(i: int) -> str:
    w = [WORDS[(i * 7 + k * 3) % len(WORDS)] for k in range(12)]
    return f"Document {i}: " + " ".join(w) + "."

def question(i: int) -> str:
    return " ".join(WORDS[(i * 5 + k) % len(WORDS)] for k in range(4))

async def main(n: int, q: int) -> None:
    for f in ("w4.db", "w4.db-wal", "w4.db-shm"):
        if os.path.exists(f): os.remove(f)
    db = connect("sqlite:///w4.db"); await db.open()
    m = Memory(db); await m.migrate()
    scope = Scope.system("acme")
    t0 = time.perf_counter()
    for i in range(n):
        await m.ingest(doc(i), scope=scope, trust="tenant_verified", title=f"doc {i}", source=f"kb:{i}")
    t1 = time.perf_counter()
    found = 0
    for i in range(q):
        b = await m.assemble(ContextQuery(text=question(i), top_k=5), scope=scope)
        found += len(b.items)
    t2 = time.perf_counter()
    print(f"w4 python: {n} writes in {t1-t0:.3f} s ({(t1-t0)/n*1000:.2f} ms each); {q} searches in {t2-t1:.3f} s ({(t2-t1)/q*1000:.2f} ms each, {found} hits)")
    await db.close()

asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 500, int(sys.argv[2]) if len(sys.argv) > 2 else 100))
