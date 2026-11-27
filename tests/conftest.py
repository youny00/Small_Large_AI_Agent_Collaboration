"""Shared fixtures. Synthetic fixtures are tiny, explicitly fake, and never used for results."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.data.agriedge import ABSENT, AGRIEDGE_FEATURES  # noqa: E402

BENCHMARK = ROOT / "data" / "agriedge_benchmark.parquet"


def synthetic_rows(specs: list[dict]) -> pd.DataFrame:
    """Build AgriEdge-shaped rows: every feature ABSENT unless given in spec."""
    rows = []
    for s in specs:
        r = {c: ABSENT for c in AGRIEDGE_FEATURES}
        r.update({k: v for k, v in s.items()})
        rows.append(r)
    df = pd.DataFrame(rows, columns=AGRIEDGE_FEATURES + ["Attack_label", "Attack_type", "source_device", "source_layer"])
    return df


@pytest.fixture
def make_rows():
    return synthetic_rows


@pytest.fixture(scope="session")
def real_benchmark():
    if not BENCHMARK.exists():
        pytest.skip("real benchmark not present")
    from iiot_agent.data.agriedge import load_benchmark, repair
    df = load_benchmark(BENCHMARK)
    rep, report = repair(df)
    return df, rep, report
