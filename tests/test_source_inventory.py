"""test_source_inventory: authoritative sources present, unchanged, no fabricated artifacts."""
import json

import pytest

from conftest import ROOT
from iiot_agent.data.agriedge import sha256_file

INV = json.loads((ROOT / "data/manifests/source_inventory.json").read_text())["files"]

# Planning documents and preliminary notebooks are kept privately and are not part of the
# public repository; their hashes stay in the inventory so a full checkout can still verify them.
PRIVATE_SOURCES = ("docs/sources/", "Preliminary Experiments/")


@pytest.mark.parametrize("rel", sorted(INV))
def test_source_file_hash(rel):
    p = ROOT / rel
    if not p.exists():
        if rel.startswith("data/"):
            pytest.skip("gitignored data file absent in this checkout")
        if rel.startswith(PRIVATE_SOURCES):
            pytest.skip("private source document, not included in the public repository")
        pytest.fail(f"missing authoritative source {rel}")
    assert sha256_file(p) == INV[rel], f"{rel} changed since inventory"


def test_required_sources_listed():
    for name in ["experiment_pipeline.md", "fig2_system_threat.svg", "fig3_inside_agent.svg",
                 "Problem Validation Form - Newest.docx"]:
        assert f"docs/sources/{name}" in INV


def test_no_unregistered_model_artifacts():
    """No classifier/LLM weights may sit in the repo outside models/ (none fabricated)."""
    bad = [p for ext in ("*.pkl", "*.joblib", "*.onnx", "*.gguf", "*.pt")
           for p in ROOT.rglob(ext)
           if ".venv" not in p.parts and "models" not in p.parts]
    assert bad == []
