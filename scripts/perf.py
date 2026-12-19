import sys, time
sys.path.insert(0, "tests")
from helpers import random_play
for pb in (False, True):
    t=time.perf_counter(); N=1000
    for i in range(N): random_play(10_000+i, prefer_build=pb)
    dt=time.perf_counter()-t
    print("prefer_build" if pb else "uniform", f"{N/dt:.0f} games/s", f"{dt/N*1000:.2f} ms/game")
