"""AgriEdge benchmark loading, repair and feature selection.

The repair logic is ported verbatim (same masks, same assignments) from
`Preliminary Experiments/agriedge_preprocessing.ipynb` cell 13, and the numeric
conversion from cells 14/16. Behaviour must stay identical; regression counts are
asserted in tests/test_agriedge_repair.py.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ABSENT = "__absent__"
LABEL_COLS = ["Attack_label", "Attack_type"]
# Provenance columns: label-derived for attack rows. NEVER features.
PROVENANCE_COLS = ["source_device", "source_layer"]
NON_FEATURE_COLS = LABEL_COLS + PROVENANCE_COLS

# Column order of the original 63-column Edge-IIoTset files (notebook cell 13).
ORIG = ["frame.time", "ip.src_host", "ip.dst_host", "arp.dst.proto_ipv4", "arp.opcode",
        "arp.hw.size", "arp.src.proto_ipv4", "icmp.checksum", "icmp.seq_le",
        "icmp.transmit_timestamp", "icmp.unused", "http.file_data", "http.content_length",
        "http.request.uri.query", "http.request.method", "http.referer",
        "http.request.full_uri", "http.request.version", "http.response", "http.tls_port",
        "tcp.ack", "tcp.ack_raw", "tcp.checksum", "tcp.connection.fin", "tcp.connection.rst",
        "tcp.connection.syn", "tcp.connection.synack", "tcp.dstport", "tcp.flags",
        "tcp.flags.ack", "tcp.len", "tcp.options", "tcp.payload", "tcp.seq", "tcp.srcport",
        "udp.port", "udp.stream", "udp.time_delta", "dns.qry.name", "dns.qry.name.len",
        "dns.qry.qu", "dns.qry.type", "dns.retransmission", "dns.retransmit_request",
        "dns.retransmit_request_in", "mqtt.conack.flags", "mqtt.conflag.cleansess",
        "mqtt.conflags", "mqtt.hdrflags", "mqtt.len", "mqtt.msg_decoded_as", "mqtt.msg",
        "mqtt.msgtype", "mqtt.proto_len", "mqtt.protoname", "mqtt.topic", "mqtt.topic_len",
        "mqtt.ver", "mbtcp.len", "mbtcp.trans_id", "mbtcp.unit_id"]

# Exact 49 protocol feature columns of the AgriEdge parquet, in file order (audited Phase 1).
AGRIEDGE_FEATURES = [
    "arp.opcode", "arp.hw.size", "icmp.checksum", "icmp.seq_le", "icmp.unused",
    "http.content_length", "http.request.method", "http.referer", "http.request.version",
    "http.response", "http.tls_port", "tcp.ack", "tcp.ack_raw", "tcp.checksum",
    "tcp.connection.fin", "tcp.connection.rst", "tcp.connection.syn", "tcp.connection.synack",
    "tcp.dstport", "tcp.flags", "tcp.flags.ack", "tcp.len", "tcp.seq", "tcp.srcport",
    "udp.port", "udp.stream", "udp.time_delta", "dns.qry.name", "dns.qry.name.len",
    "dns.qry.qu", "dns.qry.type", "dns.retransmission", "dns.retransmit_request",
    "dns.retransmit_request_in", "mqtt.conack.flags", "mqtt.conflag.cleansess", "mqtt.conflags",
    "mqtt.hdrflags", "mqtt.len", "mqtt.msg_decoded_as", "mqtt.msgtype", "mqtt.proto_len",
    "mqtt.protoname", "mqtt.topic", "mqtt.topic_len", "mqtt.ver", "mbtcp.len",
    "mbtcp.trans_id", "mbtcp.unit_id"]

# Identifier-like columns removed for the classifier (notebook cell 16 ID_COLS).
ID_COLS = ["tcp.srcport", "tcp.dstport", "udp.port",                 # ports
           "tcp.seq", "tcp.ack", "tcp.ack_raw", "tcp.checksum",       # per-connection counters
           "udp.stream", "icmp.seq_le", "icmp.checksum",              # stream index, ICMP counters
           "mbtcp.trans_id"]                                          # Modbus transaction counter

_HEX = r"^0x[0-9a-fA-F]+$"


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def load_benchmark(path: str | Path, expected_sha256: str | None = None) -> pd.DataFrame:
    """Load the AgriEdge parquet; optionally refuse a file whose hash differs."""
    if expected_sha256 is not None:
        got = sha256_file(path)
        if got != expected_sha256:
            raise ValueError(f"sha256 mismatch for {path}: {got} != {expected_sha256}")
    return pd.read_parquet(path)


def raw_feature_columns(df: pd.DataFrame) -> list[str]:
    """All protocol feature columns (49 in AgriEdge), in file order."""
    return [c for c in df.columns if c not in NON_FEATURE_COLS]


@dataclass
class RepairReport:
    modbus_rows_repaired: int = 0
    ddos_udp_rows_repaired: int = 0
    unrecoverable_columns: list[str] = field(default_factory=list)


def repair(ag: pd.DataFrame) -> tuple[pd.DataFrame, RepairReport]:
    """Undo the two column-misplacement defects found in the preliminary audit.

    1. Modbus TCP rows whose tcp.dstport holds a hex flag value: every value is one
       column to the right; move each back one column. Columns whose left
       neighbour was already dropped by AgriEdge are unrecoverable -> ABSENT.
    2. DDoS_UDP rows with the UDP port written into tcp.srcport: move it to udp.port.
    """
    feat_cols = raw_feature_columns(ag)
    assert all(c in ORIG for c in feat_cols), "unexpected feature column"
    report = RepairReport()
    rep = ag.copy()

    # 1. Modbus TCP rows: move every value back one column
    mod = (rep["source_device"] == "Modbus") & rep["tcp.dstport"].str.match(_HEX)
    stored = ag.loc[mod, feat_cols]
    for c in feat_cols:
        prev = ORIG[ORIG.index(c) - 1]
        if prev in feat_cols:
            rep.loc[mod, c] = stored[prev].values
        else:
            rep.loc[mod, c] = ABSENT
            report.unrecoverable_columns.append(c)
    report.modbus_rows_repaired = int(mod.sum())

    # 2. DDoS_UDP rows: move the port from tcp.srcport to udp.port
    udp = ((rep["source_device"] == "attack:DDoS_UDP") & (rep["udp.port"] == ABSENT)
           & (rep["tcp.flags"] == ABSENT) & (rep["tcp.srcport"] != ABSENT))
    rep.loc[udp, "udp.port"] = rep.loc[udp, "tcp.srcport"]
    rep.loc[udp, "tcp.srcport"] = ABSENT
    report.ddos_udp_rows_repaired = int(udp.sum())
    return rep, report


def repair_features(ag: pd.DataFrame) -> pd.DataFrame:
    """Label- and provenance-free version of `repair` for runtime use (D-024).

    Same two corrections, triggered by feature values only. On the AgriEdge file the
    hex-in-tcp.dstport pattern occurs only in Modbus rows and the port-in-tcp.srcport
    pattern only in DDoS_UDP rows (Phase 2 check), so the output equals `repair`'s;
    tests/test_agriedge_repair.py asserts this on the real data.
    """
    feat_cols = [c for c in AGRIEDGE_FEATURES if c in ag.columns]
    if len(feat_cols) != len(AGRIEDGE_FEATURES):
        raise ValueError("repair_features needs all 49 protocol fields")
    rep = ag.copy()
    mod = rep["tcp.dstport"].str.match(_HEX)
    stored = ag.loc[mod, feat_cols]
    for c in feat_cols:
        prev = ORIG[ORIG.index(c) - 1]
        rep.loc[mod, c] = stored[prev].values if prev in feat_cols else ABSENT
    udp = (rep["udp.port"] == ABSENT) & (rep["tcp.flags"] == ABSENT) & (rep["tcp.srcport"] != ABSENT)
    rep.loc[udp, "udp.port"] = rep.loc[udp, "tcp.srcport"]
    rep.loc[udp, "tcp.srcport"] = ABSENT
    return rep


def model_feature_columns(df: pd.DataFrame) -> list[str]:
    """Classifier features: protocol columns minus identifier-like columns (38)."""
    return [c for c in raw_feature_columns(df) if c not in ID_COLS]


def to_number(v: str) -> float:
    if v.startswith("0x"):
        try:
            return float(int(v, 16))
        except ValueError:
            return np.nan
    try:
        return float(v)
    except ValueError:
        return np.nan            # __absent__ and stray text


# ---------------------------------------------------------------- feature set v2 (D-020)
# Stateless, non-identifying derivations of the ID columns: which protocol layer
# is present, and the coarse service category of ports. Raw port numbers,
# sequence/ack numbers, checksums and stream indices are never exposed.
PORT_COLS = ["tcp.srcport", "tcp.dstport", "udp.port"]
SERVICE_PORTS = {53: 1, 80: 2, 443: 3, 502: 4, 1883: 5, 8883: 6}   # dns, http, https, modbus, mqtt, mqtts
# category codes: 0 absent/unparseable, 1-6 named services, 7 other well-known,
# 8 registered (1024-49151), 9 dynamic/ephemeral (>=49152)


def port_category(v: str) -> int:
    x = to_number(v)
    if np.isnan(x) or x < 0:
        return 0
    p = int(x)
    if p in SERVICE_PORTS:
        return SERVICE_PORTS[p]
    if p < 1024:
        return 7
    if p < 49152:
        return 8
    return 9


# Structural (not identity) encoding of HTTP text fields, after ref [2] Protocol B
# step 3: length, entropy, character-class ratio, injection-syntax flags.
# Deliberately NOT applied to mqtt.topic / dns names: mqtt.topic holds device
# names (device identity) and must never be encoded (tests enforce this).
STRUCTURAL_TEXT_COLS = ["http.request.version", "http.referer"]
HTTP_METHODS = {"GET": 1, "POST": 2, "PUT": 3}
_INJECTION_PATTERNS = {
    "script": re.compile(r"<\s*/?\s*script|alert\s*\(|onerror\s*=|javascript:", re.I),
    "sql": re.compile(r"\bunion\b|\bselect\b|\bor\s+1\s*=\s*1|'\s*--|%27|\bsleep\s*\(", re.I),
    "traversal": re.compile(r"\.\./|/etc/passwd|\\\\|%2e%2e", re.I),
    "cmd": re.compile(r"[;|`]|\$\(|\(\)\s*\{", re.I),
    "remote_include": re.compile(r"https?://", re.I),
}


def _is_text(v: str) -> bool:
    return v != ABSENT and np.isnan(to_number(v))


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    _, counts = np.unique(np.frombuffer(s.encode("utf-8", "replace"), dtype=np.uint8), return_counts=True)
    p = counts / counts.sum()
    return float(-(p * np.log2(p)).sum())


def _structural(v: str) -> tuple:
    if not _is_text(v):
        return (0, 0.0, 0.0) + (0,) * len(_INJECTION_PATTERNS)
    special = sum(not ch.isalnum() and not ch.isspace() for ch in v) / len(v)
    return (len(v), round(_entropy(v), 4), round(special, 4)) + tuple(
        int(bool(p.search(v))) for p in _INJECTION_PATTERNS.values())


def http_method_category(v: str) -> int:
    if v == ABSENT:
        return 0
    if v in HTTP_METHODS:
        return HTTP_METHODS[v]
    return 4 if _is_text(v) else 5          # other verb / numeric remnant


def engineered_features(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for c in ID_COLS:
        X[f"present__{c}"] = (df[c] != ABSENT).astype(np.int8)
    for c in PORT_COLS:
        u = pd.Series(df[c].unique())
        X[f"portcat__{c}"] = df[c].map(dict(zip(u, u.map(port_category)))).astype(np.int8)
    u = pd.Series(df["http.request.method"].unique())
    X["httpmethod__cat"] = df["http.request.method"].map(dict(zip(u, u.map(http_method_category)))).astype(np.int8)
    names = ["len", "entropy", "special_ratio"] + [f"has_{k}" for k in _INJECTION_PATTERNS]
    for c in STRUCTURAL_TEXT_COLS:
        u = pd.Series(df[c].unique())
        lut = dict(zip(u, u.map(_structural)))
        mat = np.array([lut[v] for v in df[c].to_numpy()], dtype=float)
        for j, n in enumerate(names):
            X[f"struct__{c}__{n}"] = mat[:, j]
    return X


def model_matrix_v2(df: pd.DataFrame) -> pd.DataFrame:
    """Classifier input v2: 38 non-ID numeric + 11 presence flags + 3 port categories + HTTP method + 16 structural HTTP text features."""
    return pd.concat([numeric_cols(df, model_feature_columns(df)), engineered_features(df)], axis=1)


def numeric_cols(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Value-wise numeric conversion; absent/unparseable -> -1 (notebook cell 16)."""
    X = pd.DataFrame(index=df.index)
    for c in cols:
        u = pd.Series(df[c].unique())
        X[c] = df[c].map(dict(zip(u, u.map(to_number))))
    return X.fillna(-1)
