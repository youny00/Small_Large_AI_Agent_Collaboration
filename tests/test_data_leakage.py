"""test_data_leakage (feature side): labels, provenance, device identity and raw
identifiers never reach the classifier input."""
import numpy as np
import pytest

from iiot_agent.data.agriedge import (
    AGRIEDGE_FEATURES, ID_COLS, NON_FEATURE_COLS, model_feature_columns, model_matrix_v2,
)

ROW = {"Attack_label": 0, "Attack_type": "Normal", "source_device": "phValue", "source_layer": "perception"}


def test_schema_constant_matches_real_file(real_benchmark):
    df, _, _ = real_benchmark
    assert [c for c in df.columns if c not in NON_FEATURE_COLS] == AGRIEDGE_FEATURES


def test_model_features_exclude_labels_provenance_ids(make_rows):
    df = make_rows([ROW])
    feats = model_feature_columns(df)
    assert len(feats) == 38
    assert not set(feats) & set(NON_FEATURE_COLS)
    assert not set(feats) & set(ID_COLS)
    X = model_matrix_v2(df)
    assert X.shape[1] == 69
    for c in X.columns:
        assert c not in NON_FEATURE_COLS and c not in ID_COLS
        assert "source_device" not in c and "Attack" not in c


def test_matrix_invariant_to_labels_and_provenance(make_rows):
    a = make_rows([dict(ROW, **{"tcp.flags": "0x00000018"})])
    b = make_rows([dict(ROW, **{"tcp.flags": "0x00000018", "Attack_label": 1, "Attack_type": "Backdoor",
                                "source_device": "attack:Backdoor", "source_layer": "adversary"})])
    assert model_matrix_v2(a).equals(model_matrix_v2(b))


def test_device_name_in_mqtt_topic_not_encoded(make_rows):
    a = make_rows([dict(ROW, **{"mqtt.topic": "phValue"})])
    b = make_rows([dict(ROW, **{"mqtt.topic": "Water_Level"})])
    assert model_matrix_v2(a).equals(model_matrix_v2(b))


def test_raw_identifier_values_not_exposed(make_rows):
    a = make_rows([dict(ROW, **{"tcp.srcport": "50001.0", "tcp.seq": "123.0", "udp.stream": "7.0",
                                "tcp.ack_raw": "999.0", "mbtcp.trans_id": "17.0"})])
    b = make_rows([dict(ROW, **{"tcp.srcport": "60999.0", "tcp.seq": "98765.0", "udp.stream": "4242.0",
                                "tcp.ack_raw": "5.0", "mbtcp.trans_id": "30000.0"})])
    # Different identifier values in the same coarse categories -> identical input.
    assert model_matrix_v2(a).equals(model_matrix_v2(b))


def test_port_categories_are_coarse(make_rows):
    df = make_rows([dict(ROW, **{"tcp.dstport": v}) for v in ["502.0", "1883.0", "80.0", "22.0", "8080.0", "60000.0", "junk"]])
    cats = model_matrix_v2(df)["portcat__tcp.dstport"].tolist()
    assert cats == [4, 5, 2, 7, 8, 9, 0]


@pytest.mark.realdata
def test_real_matrix_finite(real_benchmark):
    _, rep, _ = real_benchmark
    X = model_matrix_v2(rep.sample(20_000, random_state=0))
    assert np.isfinite(X.to_numpy(dtype=float)).all()
