"""test_classifier_adapter: HTTP service == direct inference == training-time path;
strict input schema (no identity/labels); frozen artifact hashes verified."""
import json

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT
from iiot_agent.data.agriedge import ABSENT, AGRIEDGE_FEATURES, model_matrix_v2, repair

MODEL = ROOT / "models/classifier/v1"
pytestmark = pytest.mark.skipif(not (MODEL / "model_meta.json").exists(), reason="classifier not trained")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from iiot_agent.classifier.service import create_app
    man = json.loads((ROOT / "data/manifests/classifier_manifest.json").read_text())
    return TestClient(create_app(MODEL, expected_hash=man["model_hash"]))


@pytest.fixture(scope="module")
def dev_windows():
    if not (ROOT / "data/processed/incidents/dev_inputs.parquet").exists():
        pytest.skip("dev cohort not built")
    inp = pd.read_parquet(ROOT / "data/processed/incidents/dev_inputs.parquet").head(25)
    bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet")
    rows = [np.array([int(r[1:]) for r in rs]) for rs in inp.row_ids]
    return inp, bench, rows


def _blank_packet():
    return {c: ABSENT for c in AGRIEDGE_FEATURES}


def test_health_reports_frozen_hash(client):
    man = json.loads((ROOT / "data/manifests/classifier_manifest.json").read_text())
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["model_hash"] == man["model_hash"]
    assert man["test_split_used"] is False


@pytest.mark.parametrize("bad_key", ["Attack_type", "Attack_label", "source_device", "device_context_id"])
def test_rejects_identity_or_label_fields(client, bad_key):
    p = _blank_packet() | {bad_key: "x"}
    assert client.post("/classify", json={"incident_id": "t1", "packets": [p]}).status_code == 422


def test_rejects_missing_field_extra_top_level_and_empty(client):
    p = _blank_packet(); p.pop("tcp.flags")
    assert client.post("/classify", json={"incident_id": "t", "packets": [p]}).status_code == 422
    assert client.post("/classify", json={"incident_id": "t", "packets": [_blank_packet()],
                                          "true_label": "Normal"}).status_code == 422
    assert client.post("/classify", json={"incident_id": "t", "packets": []}).status_code == 422
    assert client.post("/classify", json={"incident_id": "../x", "packets": [_blank_packet()]}).status_code == 422


def test_service_parity_with_direct_and_training_path(client, dev_windows):
    from iiot_agent.classifier.model import LABELS, load, packet_proba
    inp, bench, rows = dev_windows
    clf = load(MODEL)
    rep, _ = repair(bench)                                   # training-time (verbatim) repair
    for iid, r in zip(inp.incident_id, rows):
        raw = bench.loc[r, AGRIEDGE_FEATURES]
        resp = client.post("/classify", json={"incident_id": iid, "packets": raw.to_dict(orient="records")})
        assert resp.status_code == 200
        got = np.array([resp.json()["class_probabilities"][c] for c in LABELS])
        direct = clf.proba_raw_windows([raw.reset_index(drop=True)])[0]
        train_path = clf.proba_from_packet_probs([packet_proba(clf.packet_model, model_matrix_v2(rep.loc[r]))])[0]
        assert np.allclose(got, direct, atol=1e-12) and np.allclose(direct, train_path, atol=1e-12)
        assert abs(got.sum() - 1) < 1e-9
        assert resp.json()["predicted_label"] == LABELS[int(direct.argmax())]


def test_deterministic_repeat_calls(client, dev_windows):
    inp, bench, rows = dev_windows
    body = {"incident_id": "rep", "packets": bench.loc[rows[0], AGRIEDGE_FEATURES].to_dict(orient="records")}
    assert client.post("/classify", json=body).json() == client.post("/classify", json=body).json()


def test_tampered_artifact_refused(tmp_path):
    import shutil
    from iiot_agent.classifier.model import load
    d = tmp_path / "m"
    shutil.copytree(MODEL, d)
    with open(d / "window_model.joblib", "ab") as f:
        f.write(b"\0")
    with pytest.raises(ValueError):
        load(d)
