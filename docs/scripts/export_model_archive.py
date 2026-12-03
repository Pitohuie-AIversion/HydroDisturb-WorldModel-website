"""Export hash-bound summaries from the archived G17, G13 and G3 runs."""
import argparse
import hashlib
import json
from pathlib import Path


def export(root):
    checks = {}
    def read(name, expected=None):
        data = (root / name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if expected is not None and digest != expected:
            raise ValueError(f"archive digest mismatch: {name}")
        checks[name] = digest
        return json.loads(data)

    prefix = "g17_matched_architecture/"
    comparison = read(prefix + "comparison.json")
    protocol = read(prefix + "protocol.json", comparison["protocol_sha256"])
    if protocol["design_sha256"] != "e727c2d55a18a8903183ec912b6a8dd746c1e846933ded027841cbe1a13b2cfc":
        raise ValueError("G17 used a different architecture drawing")
    candidates = []
    split = None
    for arm, spec in protocol["arms"].items():
        arm_root = prefix + arm + "/"
        evidence = comparison["evidence_sha256"][arm]
        verify = read(arm_root + "development/verification.json", evidence["development/verification.json"])
        stage1 = read(arm_root + "stage1_evidence.json", evidence["stage1_evidence.json"])
        read(arm_root + "dynamics/training_summary.json", evidence["dynamics/training_summary.json"])
        train = verify["frozen_probe"]["training_cases"]
        dev = verify["development"]
        fitted = set(stage1["train_ancestor_ids"]) | {x["ancestor"] for x in train.values()}
        if fitted & {x["ancestor"] for x in dev.values()}:
            raise ValueError("shared solver ancestor")
        if verify["sampling"]["horizon_each_origin"] != 10 or verify["blind_trajectory_used"]:
            raise ValueError("unexpected G17 score scope")
        layout = {"train": sorted(set(train) | {Path(f).stem for f in stage1["train_files"]}), "development": sorted(dev), "test": []}
        if split and split != layout:
            raise ValueError("candidates use different splits")
        split = layout
        rows = []
        for case in split["development"]:
            metrics = comparison["cases"][case]["velocity_vector_rmse_m_s"]
            rows.append({"ancestor":case,"reconstruction":metrics["reconstruction"][arm],"rollout10":metrics["h10"][arm]})
        candidates.append({"head":"Head-" + arm[-1].upper(),
            "normalization":"groupnorm" if spec[0] == "group_norm" else "per_token_no_affine",
            "checkpoint_sha256":verify["hashes"]["codec_sha256"],"budget_id":"G17 · Stage 1 × 60 epochs / Stage 2 × 6 epochs",
            "probe_fit_ancestors":sorted(train),"development":rows})
    lock = read("g13_forecast_lock/lock.json")
    g13 = read("g13_forecast_lock/primary_rehearsal.json")
    if g13["lock_sha256"] != checks["g13_forecast_lock/lock.json"]:
        raise ValueError("wrong G13 lock")
    g3 = read("g3_fullflow_v1/test_checks.json")
    read("g3_fullflow_v1/formal_lock.json", g3["formal_lock_sha256"])
    hist = read("g3_fullflow_v1/test.json", g3["report_sha256"])
    return {"schema":"flowscope.model-archive.v1","architecture_sha256":protocol["design_sha256"],
        "selection":{"schema":"flowscope.stage1-selection.v1","split":split,
            "reconstruction_metric":"速度矢量 RMSE（m/s）","rollout10_metric":"速度矢量 RMSE（m/s）",
            "rollout_mode":"free","horizon":10,"candidates":candidates},
        "g17":{"cases":comparison["cases"],"dominant_arms":comparison["dominant_arms"],"blind_used":comparison["blind_trajectory_used"]},
        "g13":{"scope":g13["evaluation_split"],"per_case":g13["per_case"],"equal_case":g13["equal_case"],
            "prospective_role":lock["future_confirmation"]["status"]},
        "g3":{"test_files":g3["test_files"],"origins":g3["test_origins"],"ancestor_overlap":g3["test_ancestors_overlap_train_val_or_stage1"],
            "h10_gate":hist["gates"]["10"]["primary"]},"source_files_sha256":checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(export(args.model_root), ensure_ascii=False, indent=2), encoding="utf-8")

