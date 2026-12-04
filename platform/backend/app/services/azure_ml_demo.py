"""Azure ML DEMO (labelled demo only — no trained model, no live endpoint).

A tiny reproducible 20-row binary-classification dataset (synthetic,
deterministic: 4 numeric features, label = 1 when f1+f2 > 1.0) plus a job
definition for a small sklearn training job that can be submitted to Azure ML
with :func:`app.services.azure_ml.submit_job`.

Files:
- ``data/azure_ml_demo_dataset.csv`` — the 20 rows.
- ``data/azure_ml_demo_job.json`` — the same job definition as JSON.
- ``build_job_definition()`` — builds the job dict in code (single source).

Nothing here claims a trained model exists or an endpoint is reachable.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DATASET_PATH = DATA_DIR / "azure_ml_demo_dataset.csv"
JOB_PATH = DATA_DIR / "azure_ml_demo_job.json"

DEMO_NOTE = ("DEMO ONLY: synthetic 20-row dataset; no trained model and no "
             "live Azure ML endpoint are implied by this module.")


def load_dataset(path: Path | str | None = None) -> list[dict]:
    """Load the 20 demo rows as dicts with float features + int label."""
    rows = []
    with open(path or DATASET_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append({"f1": float(row["f1"]), "f2": float(row["f2"]),
                         "f3": float(row["f3"]), "f4": float(row["f4"]),
                         "label": int(row["label"])})
    return rows


def baseline_accuracy(rows: list[dict] | None = None) -> dict:
    """Pure-python majority-class baseline (no sklearn needed). The rule
    f1+f2 > 1.0 is the generative rule, so a threshold classifier scores
    20/20 on this synthetic set; the majority baseline is reported honestly
    alongside it."""
    rows = rows or load_dataset()
    majority = 1 if sum(r["label"] for r in rows) * 2 >= len(rows) else 0
    maj_acc = sum(1 for r in rows if r["label"] == majority) / len(rows)
    rule_acc = sum(1 for r in rows if (1 if r["f1"] + r["f2"] > 1.0 else 0) == r["label"]) / len(rows)
    return {"n": len(rows), "majority_class": majority, "majority_accuracy": maj_acc,
            "rule_accuracy_f1_plus_f2_gt_1": rule_acc, "note": DEMO_NOTE}


def build_job_definition(compute: str = "cpu-cluster", experiment_name: str = "rag-studio-demo") -> dict:
    """Job definition for a small sklearn training job (Azure ML REST shape).
    Command assumes a ``train.py`` using sklearn is present in the job's
    code folder — this demo ships the definition only, not train.py."""
    job = {
        "name": "sklearn-demo-20rows",
        "properties": {
            "experimentName": experiment_name,
            "jobType": "Command",
            "computeId": compute,
            "command": "python train.py --data ${{inputs.data}} --output ${{outputs.model}}",
            "environmentId": "azureml:AzureML-sklearn-1.0-ubuntu20.04-py38-cpu:1",
            "inputs": {"data": {"type": "uri_file",
                                "path": "azureml://datastores/workspaceblobstore/paths/demo/azure_ml_demo_dataset.csv"}},
            "outputs": {"model": {"type": "uri_folder"}},
            "tags": {"demo": "true", "rows": "20", "note": DEMO_NOTE},
        },
    }
    return job


def write_job_json(path: Path | str | None = None) -> Path:
    dest = Path(path or JOB_PATH)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(build_job_definition(), indent=2), encoding="utf-8")
    return dest
