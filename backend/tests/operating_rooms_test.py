"""Concurrency check for operating-room double-booking prevention.

Fires N simultaneous requests for the same room and time slot, then prints the
status codes. Correct behaviour: exactly one 201 (or 200 in "move" mode) and the rest 400.

Run from backend/ against a TEST database (it creates and uses blocks in room 3):
    PYTHONPATH=. uv run python tests/concurrency_check.py 10 create
    PYTHONPATH=. uv run python tests/concurrency_check.py 6 move
Clean up afterwards:  delete from OPERATIONBLOCK where room_id = 3;
Tip: set db_pool_size=20 in .env when N is larger than the pool size.
"""
import os, sys, threading, datetime as dt
from fastapi.testclient import TestClient
from src.main import app
N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
tom = dt.date.today() + dt.timedelta(days=5)
mode = sys.argv[2] if len(sys.argv) > 2 else "create"
barrier = threading.Barrier(N)
codes = []
def body(i, start="09:00:00"):
    return dict(room_id=3, doctor_id=1, patient_id=2, operation_type=f"race {i}", start_time=f"{tom}T{start}", duration_minutes=60)
def worker(i):
    c = TestClient(app)
    if mode == "create":
        barrier.wait()
        codes.append(c.post("/operation-blocks", json=body(i)).status_code)
    else:
        # reschedule: each worker moves its own block into the same slot
        barrier.wait()
        codes.append(c.patch(f"/operation-blocks/{ids[i]}", json=dict(start_time=f"{tom}T09:00:00", duration_minutes=60)).status_code)
ids = []
if mode == "move":
    c = TestClient(app)
    for i in range(N):
        r = c.post("/operation-blocks", json=body(i, start=f"{10+i:02d}:00:00")); ids.append(r.json()["block_id"])
ts = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
[t.start() for t in ts]; [t.join() for t in ts]
from collections import Counter
print(mode, dict(Counter(codes)))