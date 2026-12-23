"""One thread for numpy, as the site runs it: many are slower for networks this small."""

import os

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

# going over every test game while it is played would only slow the tests down;
# test_analysis.py turns it on
os.environ.setdefault("LIVE_ANALYSIS", "0")
