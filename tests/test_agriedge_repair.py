"""Repair logic ported from the preliminary notebook must behave identically."""
import pytest

from iiot_agent.data.agriedge import ABSENT, ORIG, raw_feature_columns, repair


def test_modbus_shift_moves_values_left(make_rows):
    df = make_rows([
        # shifted Modbus row: tcp.flags value sits in tcp.dstport, tcp.dstport value in tcp.connection.synack
        {"tcp.dstport": "0x00000018", "tcp.connection.synack": "49817.0", "tcp.flags": "1.0",
         "Attack_label": 0, "Attack_type": "Normal", "source_device": "Modbus", "source_layer": "actuation"},
        # healthy row from another capture must be untouched
        {"tcp.dstport": "1883.0", "tcp.flags": "0x00000012",
         "Attack_label": 0, "Attack_type": "Normal", "source_device": "Water_Level", "source_layer": "perception"},
    ])
    rep, rr = repair(df)
    assert rr.modbus_rows_repaired == 1
    feats = raw_feature_columns(df)
    for c in feats:
        prev = ORIG[ORIG.index(c) - 1]
        expected = df.loc[0, prev] if prev in feats else ABSENT
        assert rep.loc[0, c] == expected
    assert rep.loc[0, "tcp.flags"] == "0x00000018"
    assert rep.loc[0, "tcp.dstport"] == "49817.0"
    assert rep.loc[1].equals(df.loc[1])


def test_ddos_udp_port_moved(make_rows):
    df = make_rows([{"tcp.srcport": "12953.0", "udp.stream": "41.0", "Attack_label": 1,
                     "Attack_type": "DDoS_UDP", "source_device": "attack:DDoS_UDP", "source_layer": "adversary"}])
    rep, rr = repair(df)
    assert rr.ddos_udp_rows_repaired == 1
    assert rep.loc[0, "udp.port"] == "12953.0" and rep.loc[0, "tcp.srcport"] == ABSENT


def test_repair_does_not_mutate_input(make_rows):
    df = make_rows([{"tcp.dstport": "0x00000010", "Attack_label": 0, "Attack_type": "Normal",
                     "source_device": "Modbus", "source_layer": "actuation"}])
    before = df.copy()
    repair(df)
    assert df.equals(before)


@pytest.mark.realdata
def test_real_repair_counts_match_notebook(real_benchmark):
    _, _, rr = real_benchmark
    assert rr.modbus_rows_repaired == 146_262
    assert rr.ddos_udp_rows_repaired == 54_341
    assert rr.unrecoverable_columns == ["arp.opcode", "icmp.checksum", "icmp.unused",
                                        "http.content_length", "http.request.method",
                                        "http.request.version", "tcp.seq", "mqtt.msgtype"]


def test_label_free_repair_ignores_labels(make_rows):
    from iiot_agent.data.agriedge import repair_features
    row = {"tcp.dstport": "0x00000018", "tcp.connection.synack": "49817.0"}
    a = make_rows([dict(row, Attack_label=0, Attack_type="Normal", source_device="Modbus", source_layer="actuation")])
    b = make_rows([dict(row, Attack_label=1, Attack_type="XSS", source_device="attack:XSS", source_layer="adversary")])
    fa, fb = repair_features(a), repair_features(b)
    cols = [c for c in a.columns if c not in ("Attack_label", "Attack_type", "source_device", "source_layer")]
    assert fa[cols].equals(fb[cols]) and fa.loc[0, "tcp.flags"] == "0x00000018"


@pytest.mark.realdata
def test_label_free_repair_equals_notebook_repair(real_benchmark):
    from iiot_agent.data.agriedge import repair_features
    df, rep, _ = real_benchmark
    assert repair_features(df).equals(rep)
