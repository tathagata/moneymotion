import os
import statistics
import tempfile
import time
from pathlib import Path

import ledger as l
from parser import parse

with tempfile.TemporaryDirectory() as tmp:
    os.environ.pop("DATABASE_URL", None)
    os.environ["MM_DB"] = str(Path(tmp) / "benchmark.db")
    l.initialize(False, "2026-06-18")
    raw = (
        "date,description,amount,category,currency,id\n"
        + "".join(f"2026-06-18,Item {i},-1.01,Spend,USD,{i}\n" for i in range(5000))
    ).encode()
    start = time.perf_counter()
    for i in range(20):
        with l.transaction() as run:
            rev, s = l.read(run)
            a = l.account(s, str(i), "USD", 600000, s["day"])
            l.confirm(run, s, a, parse(raw, {}), s["day"], s["day"], 95000)
            l.save(run, rev, s)
    print("Import seconds", round(time.perf_counter() - start, 3))
    times = []
    for _ in range(10):
        start = time.perf_counter()
        with l.transaction() as run:
            d = l.dashboard(run, l.read(run)[1])
            assert d["months"][0]["amounts"][1] == 10100000
        times.append((time.perf_counter() - start) * 1000)
    print("Median dashboard ms", round(statistics.median(times), 2))
