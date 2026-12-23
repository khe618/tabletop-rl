"""One thread for numpy, as the site runs it: many are slower for networks this small."""

import os

for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

# going over every test game while it is played would only slow the tests down;
# test_analysis.py turns it on
os.environ.setdefault("LIVE_ANALYSIS", "0")


def pytest_sessionfinish(session):
    """With NO_SKIPS=1 (CI) a skipped test fails the run. Many tests skip where an
    optional part is missing (the Rust module, torch, Postgres); CI has them all."""
    skipped = session.config.pluginmanager.get_plugin("terminalreporter").stats.get("skipped")
    if skipped and os.environ.get("NO_SKIPS") == "1" and session.exitstatus == 0:
        print(f"\nNO_SKIPS=1, but {len(skipped)} skipped; see the summary (-rs)")
        session.exitstatus = 1
