"""Evaluate a matched text ablation or CFD action pair in SI units on a common grid."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np


def check_hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def validate(meta):
    experiment = meta["experiment"]
    if experiment not in ("text", "action"):
        raise ValueError("experiment must be text or action")
    a, b = meta["branches"]
    common = ["history", "Re", "numeric_condition_sha256", "geometry_sha256", "seed",
              "structure_sha256", "split_sha256", "ancestor", "partition", "start_step",
              "target_step", "target_time_s", "text_slot"]
    for key in common:
        if a[key] != b[key]:
            raise ValueError(f"Branches differ at {key}")
    history = a["history"]
    if not isinstance(history, list) or len(history) != 4 or not all(
        isinstance(e, dict) and type(e.get("step")) is int and check_hash(e.get("source_sha256"))
        for e in history
    ) or not all(l["step"] < r["step"] for l, r in zip(history, history[1:])):
        raise ValueError("Four ordered source frames with their hashes are required")
    if a["start_step"] != history[-1]["step"] or type(a["target_step"]) is not int or a["target_step"] <= a["start_step"]:
        raise ValueError("Target must follow the shared four-frame origin")
    if not math.isfinite(a["target_time_s"]) or not math.isfinite(a["Re"]) or a["Re"] <= 0:
        raise ValueError("Invalid physical target or Reynolds number")
    if a["partition"] not in ("development", "heldout_test") or not all(
        isinstance(a[k], str) and a[k].strip() for k in ("ancestor", "text_slot")
    ) or type(a["seed"]) is not int:
        raise ValueError("Expected partition, ancestor, seed and text slot identity")
    for branch in (a,b):
        if not all(check_hash(branch[k]) for k in (
            "numeric_condition_sha256","geometry_sha256","structure_sha256","split_sha256",
            "truth_source_sha256","checkpoint_sha256","action_sha256")):
            raise ValueError("Missing input, weight or protocol digest")
        if not isinstance(branch["text"], str):
            raise ValueError("Expected text as a string")
    if experiment == "text":
        if a["text"] or not b["text"].strip() or a["truth_source_sha256"] != b["truth_source_sha256"] or a["action_sha256"] != b["action_sha256"]:
            raise ValueError("Expected empty text versus a Re template with the same truth and action")
        if not check_hash(a["training_budget_sha256"]) or a["training_budget_sha256"] != b["training_budget_sha256"]:
            raise ValueError("Text comparison needs a common training budget")
    elif (a["text"] != b["text"] or a["checkpoint_sha256"] != b["checkpoint_sha256"]
          or a["action_sha256"] == b["action_sha256"] or a["truth_source_sha256"] == b["truth_source_sha256"]):
        raise ValueError("Action comparison requires distinct actions and CFD branches under one model and text")
    return experiment, a, b


def score(path):
    with np.load(path, allow_pickle=False) as data:
        meta = json.loads(str(data["metadata"].item()))
        experiment,a,b = validate(meta)
        valid = data["fluid_mask"]
        if valid.ndim != 3 or valid.dtype != np.bool_ or not valid.any():
            raise ValueError("Expected a non-empty joint fluid mask [Z,Y,X]")
        if meta["channels"] != ["u","v","w","p"] or meta["units"] != ["m/s","m/s","m/s","Pa"]:
            raise ValueError("Expected SI velocity and pressure")
        for key, size in zip(("z_m","y_m","x_m"), valid.shape):
            axis = data[key]
            if axis.shape != (size,) or not np.isfinite(axis).all() or not (np.diff(axis) > 0).all():
                raise ValueError("Invalid shared physical coordinates")
        fields = []
        for key in ("truth_a","truth_b","prediction_a","prediction_b"):
            full = data[key]
            if full.shape != (4,*valid.shape) or full.dtype.kind != "f":
                raise ValueError(f"{key} must be a floating point [4,Z,Y,X] SI field")
            field = full[:, valid].astype(np.float64)
            if not np.isfinite(field).all():
                raise ValueError(f"{key} has missing fluid points")
            fields.append(field)
        truth_a,truth_b,pred_a,pred_b = fields
        if experiment == "text" and not np.array_equal(truth_a, truth_b):
            raise ValueError("Text branches must use identical ground truth")
        def rmse(error):
            return [float(np.sqrt(np.square(error[:3]).sum(axis=0).mean())),
                    float(np.sqrt(np.square(error[3]).mean()))]
        scores = {"a":rmse(pred_a-truth_a), "b":rmse(pred_b-truth_b)}
        if experiment == "action":
            scores["response_error"] = rmse((pred_b-pred_a)-(truth_b-truth_a))
            scores["cfd_response"] = rmse(truth_b-truth_a)
        else:
            scores["gain"] = [x-y for x,y in zip(scores["a"],scores["b"])]
        with path.open("rb") as source:
            digest = hashlib.file_digest(source,"sha256").hexdigest()
        return {"schema":"flowscope.condition-comparison.v1", "metadata":meta,
                "source_sha256":digest, "valid_cells":int(valid.sum()), "scores":scores}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("npz",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    result = score(args.npz)
    args.out.write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
