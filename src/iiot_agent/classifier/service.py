"""HTTP inference adapter for the frozen detection-tier classifier (Phase 2).

POST /classify  {incident_id, packets: [ {<49 raw protocol fields>: str}, ... ]}
GET  /health
The request schema forbids anything else: no device identity, no labels, no
provenance. Run: python scripts/serve_classifier.py --model models/classifier/v1
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..data.agriedge import AGRIEDGE_FEATURES
from .model import LABELS, load

SCHEMA_VERSION = "1.0"
MAX_PACKETS = 64
_FIELDS = frozenset(AGRIEDGE_FEATURES)


class ClassifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")
    packets: list[dict[str, str]] = Field(min_length=1, max_length=MAX_PACKETS)

    @field_validator("packets")
    @classmethod
    def exact_protocol_fields(cls, v):
        for i, p in enumerate(v):
            if set(p) != _FIELDS:
                extra, missing = sorted(set(p) - _FIELDS), sorted(_FIELDS - set(p))
                raise ValueError(f"packet {i}: fields must be exactly the 49 protocol fields "
                                 f"(unexpected={extra[:5]}, missing={missing[:5]})")
        return v


class ClassifierResult(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())
    schema_version: str = SCHEMA_VERSION
    incident_id: str
    predicted_label: str
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_kind: str
    class_probabilities: dict[str, float]
    n_packets: int
    model_hash: str


def create_app(model_dir: str | Path, expected_hash: str | None = None) -> FastAPI:
    clf = load(Path(model_dir), expected_hash)
    app = FastAPI(title="iiot detection classifier", version=clf.meta.get("version", "v1"))

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "model_hash": clf.meta["model_hash"], "labels": LABELS,
                "confidence_kind": clf.meta["confidence_kind"]}

    @app.post("/classify", response_model=ClassifierResult)
    def classify(req: ClassifyRequest) -> ClassifierResult:
        window = pd.DataFrame(req.packets, columns=AGRIEDGE_FEATURES)
        q = clf.proba_raw_windows([window])[0]
        k = int(q.argmax())
        return ClassifierResult(incident_id=req.incident_id, predicted_label=LABELS[k],
                                confidence=float(q[k]), confidence_kind=clf.meta["confidence_kind"],
                                class_probabilities={c: float(x) for c, x in zip(LABELS, q)},
                                n_packets=len(window), model_hash=clf.meta["model_hash"])

    return app
