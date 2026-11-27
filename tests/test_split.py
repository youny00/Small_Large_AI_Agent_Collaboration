"""test_split / test_group_holdout: deterministic, disjoint, dedup-before-split, no
cross-split raw duplicates; manifest reproduces the frozen assignment."""
import json

import pandas as pd
import pytest

from conftest import ROOT
from iiot_agent.data.agriedge import raw_feature_columns
from iiot_agent.data.split import EXCL_CONFLICT, EXCL_DUP, SPLITS, make_split, split_manifest

FR = {"train": 0.6, "validation": 0.2, "test": 0.2}


def _fixture(make_rows, n=200):
    specs = []
    for i in range(n):
        dev = ["Water_Level", "phValue"][i % 2]
        specs.append({"tcp.len": f"{i}.0", "Attack_label": 0, "Attack_type": "Normal",
                      "source_device": dev, "source_layer": "perception"})
    for i in range(n // 2):
        specs.append({"tcp.len": f"{1000 + i}.0", "Attack_label": 1, "Attack_type": "Backdoor",
                      "source_device": "attack:Backdoor", "source_layer": "adversary"})
    specs.append(dict(specs[0]))                                   # exact duplicate
    specs.append({"tcp.len": "5000.0", "Attack_label": 0, "Attack_type": "Normal",
                  "source_device": "Water_Level", "source_layer": "perception"})
    specs.append({"tcp.len": "5000.0", "Attack_label": 1, "Attack_type": "XSS",
                  "source_device": "attack:XSS", "source_layer": "adversary"})   # conflict pair
    return make_rows(specs)


def test_split_partition_and_exclusions(make_rows):
    df = _fixture(make_rows)
    a = make_split(df, FR, seed=1)
    assert set(a.unique()) <= set(SPLITS) | {EXCL_DUP, EXCL_CONFLICT}
    assert (a == EXCL_DUP).sum() == 1
    assert (a == EXCL_CONFLICT).sum() == 2
    for dev, g in a[a.isin(SPLITS)].groupby(df["source_device"]):
        frac = g.value_counts(normalize=True)
        assert abs(frac["train"] - 0.6) < 0.03 and abs(frac["test"] - 0.2) < 0.03


def test_split_deterministic_and_seed_sensitive(make_rows):
    df = _fixture(make_rows)
    assert make_split(df, FR, 7).equals(make_split(df, FR, 7))
    assert not make_split(df, FR, 7).equals(make_split(df, FR, 8))


def test_no_raw_duplicate_across_splits(make_rows):
    df = _fixture(make_rows)
    a = make_split(df, FR, 3)
    keep = a.isin(SPLITS)
    key = df.loc[keep, raw_feature_columns(df) + ["Attack_type"]].astype(str).agg("|".join, axis=1)
    assert key.groupby(key).apply(lambda s: a[s.index].nunique()).max() == 1


def test_bad_fractions_rejected(make_rows):
    with pytest.raises(ValueError):
        make_split(_fixture(make_rows), {"train": 0.5, "validation": 0.2, "test": 0.2}, 1)


@pytest.mark.realdata
def test_real_split_matches_frozen_manifest(real_benchmark):
    df, rep, _ = real_benchmark
    man_path = ROOT / "data/manifests/split_manifest.json"
    man = json.loads(man_path.read_text())
    a = make_split(rep, man["fractions"], man["seed"])
    got = split_manifest(rep, a, seed=man["seed"], fractions=man["fractions"],
                         benchmark_sha256=man["benchmark_sha256"])
    assert got["assignment_sha256"] == man["assignment_sha256"]
    keep = a.isin(SPLITS)
    raw = raw_feature_columns(rep)
    dup_across = rep.loc[keep].assign(_s=a[keep]).groupby(raw + ["Attack_type"], sort=False)["_s"].nunique()
    assert int((dup_across > 1).sum()) == 0
    assert man["unseen_device_claim"] is False
