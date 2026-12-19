"""W3: model routing. N requests, each a different question (so no cache answers),
routed over a catalog of three scripted models: filters, score, call, ledger."""
import asyncio, sys, time
from honeyguide.core import Message, ModelRequest, Scope
from honeyguide.routing import MockProvider, ModelCatalog, ModelSpec, Pricing, Router

async def main(n: int) -> None:
    catalog = ModelCatalog([
        ModelSpec(id="small", provider="mock", price=Pricing(input=0.25, output=1.25), quality=0.6),
        ModelSpec(id="mid", provider="mock", price=Pricing(input=1.0, output=5.0), quality=0.75),
        ModelSpec(id="large", provider="mock", price=Pricing(input=3.0, output=15.0), quality=0.9),
    ])
    router = Router(catalog, [MockProvider("mock")])
    scope = Scope.system("acme")
    t0 = time.perf_counter()
    for i in range(n):
        r = await router.complete(ModelRequest(messages=[Message.user(f"question number {i}: what is {i} plus {i}?")], task_type="qa"), scope=scope)
    dt = time.perf_counter() - t0
    print(f"w3 python: {n} routed calls in {dt:.3f} s, {n/dt:.0f} calls/s, {dt/n*1e6:.0f} us per call (last on {r.model})")

asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000))
