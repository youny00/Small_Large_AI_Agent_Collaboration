"""Incident windows + synthetic context: no labels/future in runtime inputs,
exact provenance, determinism (walkthrough Section 3 must-pass tests)."""
import inspect
import json

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT
from iiot_agent.data.context import DeviceRecord, load_registry, operator_notes, validate_registry
from iiot_agent.data.incidents import (
    FORBIDDEN_INPUT_TOKENS, INPUT_COLUMNS, NORMAL, WindowParams, build_cohort, content_sha256, rid,
)

REG = load_registry(ROOT / "configs/devices.yaml")
CAPS = sorted({d.background_capture for d in REG})
P = WindowParams(packets_per_window=8, fraction_min=0.2, fraction_max=1.0, normal_share=0.4,
                 n_incidents=60, max_prior_refs=3)


def _pools(per_normal=400, per_attack=60, classes=("Backdoor", "XSS", "MITM")):
    base, normal, attack = 0, {}, {}
    for c in CAPS:
        normal[c] = np.arange(base, base + per_normal); base += per_normal
    for c in classes:
        n = 5 if c == "MITM" else per_attack
        attack[c] = np.arange(base, base + n); base += n
    return normal, attack


def _owner(normal, attack):
    own = {}
    for k, v in {**normal, **attack}.items():
        for r in v:
            own[rid(r)] = k
    return own


def test_inputs_have_no_label_fields():
    normal, attack = _pools()
    inp, lab, _ = build_cohort("t", normal, attack, REG, P, seed=1)
    assert list(inp.columns) == INPUT_COLUMNS
    for col in inp.columns:
        assert not any(tok in col for tok in FORBIDDEN_INPUT_TOKENS)
    labels = set(attack) | {NORMAL}
    flat = {str(v) for col in ("incident_id", "gateway_id", "device_context_id") for v in inp[col]}
    assert not flat & labels
    assert (inp.incident_id == lab.incident_id).all()


def test_window_composition_and_provenance():
    normal, attack = _pools()
    inp, lab, _ = build_cohort("t", normal, attack, REG, P, seed=2)
    own = _owner(normal, attack)
    dev = {d.device_context_id: d for d in REG}
    seen = set()
    for r_in, r_lab in zip(inp.itertuples(), lab.itertuples()):
        assert len(r_in.row_ids) == P.packets_per_window
        assert not seen & set(r_in.row_ids)          # each packet in exactly one window
        seen |= set(r_in.row_ids)
        owners = [own[x] for x in r_in.row_ids]
        cap = dev[r_in.device_context_id].background_capture
        assert r_lab.background_capture == cap
        n_att = sum(o == r_lab.true_label for o in owners) if r_lab.true_label != NORMAL else 0
        assert n_att == r_lab.n_attack_packets
        assert all(o in (cap, r_lab.true_label) for o in owners)
        assert dev[r_in.device_context_id].gateway_id == r_in.gateway_id


def test_history_is_prior_only_same_device():
    normal, attack = _pools()
    inp, _, _ = build_cohort("t", normal, attack, REG, P, seed=3)
    tick = dict(zip(inp.incident_id, inp.event_time_tick))
    devof = dict(zip(inp.incident_id, inp.device_context_id))
    for r in inp.itertuples():
        assert len(r.history_refs) <= P.max_prior_refs
        for h in r.history_refs:
            assert tick[h] < r.event_time_tick and devof[h] == r.device_context_id


def test_deterministic_and_shortfall_counted():
    normal, attack = _pools()
    a = build_cohort("t", normal, attack, REG, P, seed=4)
    b = build_cohort("t", normal, attack, REG, P, seed=4)
    assert content_sha256(a[0]) == content_sha256(b[0]) and content_sha256(a[1]) == content_sha256(b[1])
    assert a[2]["shortfall"].get("MITM", 0) > 0            # 5-packet MITM pool cannot fill all windows
    assert a[2]["built"] + sum(a[2]["shortfall"].values()) == P.n_incidents


def test_notes_cannot_depend_on_labels():
    params = set(inspect.signature(operator_notes).parameters)
    assert params == {"registry", "seed", "per_device"}
    n1, n2 = operator_notes(REG, 9), operator_notes(REG, 9)
    assert n1 == n2 and all(v["trust"] == "untrusted" and v["synthetic"] for v in n1.values())


def test_registry_public_view_hides_provenance():
    for d in REG:
        v = d.public_view()
        assert "background_capture" not in v and v["synthetic"] is True
    assert {d.gateway_id for d in REG} == {"gw1", "gw2", "gw3", "gw4"}


def test_registry_rejects_inconsistent_area_and_duplicates():
    bad = DeviceRecord(**(REG[0].model_dump() | {"process_area": "distribution"}))
    with pytest.raises(ValueError):
        validate_registry([bad] + REG[1:])
    with pytest.raises(ValueError):
        validate_registry(REG + [REG[0]])
    with pytest.raises(ValueError):                 # gw4 missing
        validate_registry([d for d in REG if d.gateway_id != "gw4"])


# ------------------------------------------------------------------ real cohorts
INC = ROOT / "data/processed/incidents"
MAN = ROOT / "data/manifests/incidents_manifest.json"


@pytest.mark.realdata
def test_real_cohorts_match_manifest_and_split():
    if not (INC / "test_inputs.parquet").exists():
        pytest.skip("cohorts not built")
    man = json.loads(MAN.read_text())
    split = pd.read_parquet(ROOT / "data/processed/split_assignment.parquet").set_index("row_id").split
    meta = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=["Attack_type", "source_device"])
    meta.index = [rid(i) for i in meta.index]
    used = set()
    for cohort, info in man["cohorts"].items():
        inp = pd.read_parquet(INC / f"{cohort}_inputs.parquet")
        lab = pd.read_parquet(INC / f"{cohort}_labels.parquet")
        assert content_sha256(inp) == info["inputs_content_sha256"]
        assert content_sha256(lab) == info["labels_content_sha256"]
        rows = [r for rs in inp.row_ids for r in rs]
        assert len(rows) == len(set(rows)) and not used & set(rows)
        used |= set(rows)
        assert (split.loc[rows] == info["split"]).all()
        for rs, tl, cap in zip(inp.row_ids, lab.true_label, lab.background_capture):
            m = meta.loc[list(rs)]
            assert set(m.Attack_type) <= {tl, NORMAL}
            assert set(m.loc[m.Attack_type == NORMAL, "source_device"]) <= {cap}
