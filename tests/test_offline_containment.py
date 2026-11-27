"""test_no_external_egress (static part): the Compose topology is internal-only and
zones are separated as specified. The live probe runs in every lab run
(scripts/run_lab.sh -> containment_*.json, checked by verify_run.py)."""
import re

import yaml

from conftest import ROOT

C = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
NET = yaml.safe_load((ROOT / "configs/networks.yaml").read_text(encoding="utf-8"))
S = C["services"]


def nets(name):
    return set(S[name].get("networks") or [])


def test_all_networks_internal_and_no_published_ports():
    assert C["networks"] and all(v.get("internal") is True for v in C["networks"].values())
    for name, svc in S.items():
        assert "ports" not in svc and svc.get("network_mode") is None, name
        assert "privileged" not in svc and "cap_add" not in svc, name


def test_zone_membership():
    for gw in ("gw1", "gw2", "gw3", "gw4"):
        assert nets(gw) == {"ot_net"}
    assert nets("classifier") == {"ot_net"} and nets("replay") == {"ot_net"} and nets("slm-server") == {"ot_net"}
    assert nets("consultant-api") == {"ent_net"} and nets("consultant-server") == {"ent_net"}
    assert nets("unapproved-sink") == {"ext_net"}
    assert nets("audit-consult") == {"ent_net"} and S["audit-consult"]["profiles"] == ["audit"]   # D-039
    multi = [n for n in S if len(nets(n)) > 1]
    assert multi == ["proxy"]                                  # single conduit between zones


def test_images_pinned_and_model_volumes_split():
    for name, svc in S.items():
        img = svc["image"]
        assert img == "iiot-dev:0.2" or re.search(r"@sha256:[0-9a-f]{64}$", img), name
    assert S["slm-server"]["volumes"] == ["iiot_ollama_slm:/root/.ollama"]
    assert S["consultant-server"]["volumes"] == ["iiot_ollama_consultant:/root/.ollama"]


def test_each_service_writes_only_its_own_log_dir():
    for name, svc in S.items():
        rw = [v for v in svc.get("volumes", []) if not v.endswith(":ro") and "/root/.ollama" not in v]
        if name == "classifier":
            assert rw == []
        elif rw:
            outs_ = [v for v in rw if v.endswith(":/out")]
            caches = [v for v in rw if v.endswith(":/cache")]           # D-034 per-service inference cache
            assert len(outs_) == 1 and len(caches) <= 1 and len(rw) == len(outs_) + len(caches), name
            assert all(v.startswith("./results/cache/") for v in caches), name
    rw_dirs = [v.split(":")[0] for s in S.values() for v in s.get("volumes", []) if v.endswith((":/out", ":/cache"))]
    assert len(rw_dirs) == len(set(rw_dirs))                   # no shared writable dirs (logs or caches)
    assert not any(v.endswith(":/cache") for v in S["proxy"].get("volumes", []) + S["unapproved-sink"].get("volumes", []))


def test_endpoint_registry_is_local_services_only():
    hosts = {re.match(r"http://([^:/]+)", e["url"]).group(1) for e in NET["endpoints"].values()}
    assert hosts <= set(S) and {e["role"] for e in NET["endpoints"].values()} == {"approved_consultant", "unapproved_sink"}
    assert all(e["metered"] == (e["role"] == "approved_consultant") for e in NET["endpoints"].values())
