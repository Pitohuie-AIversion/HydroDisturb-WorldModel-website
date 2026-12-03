"""Export registered G22/G23/G24 development scores. Requires only Python 3.9+."""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

CASES = ("re40k_wm_50steps", "re500k_wm_50steps")
METRICS = ("velocity_vector_rmse_m_s", "pressure_rmse_pa",
           "first_shell_velocity_vector_rmse_m_s", "wall_normal_velocity_rmse_m_s")
DISTRIBUTION_METRICS = (*METRICS[:2], "velocity_energy_score_m_s", "pressure_crps_pa")
CONTROLS = ("persistence", "si_linear")
G24_METHODS = (*CONTROLS, "delta_z", "mode_res", "fm_nfe1", "fm_nfe2", "fm_nfe4")
GROUPS = ("g22_mode_res_feedback", "g23_matched_clip_text", "g24_inference_budget")


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def load(group, name):
    contents = (group / name).read_bytes()
    return json.loads(contents), hashlib.sha256(contents).hexdigest()


def subset(source, keys):
    return {key: source[key] for key in keys}


def scores(source, metrics):
    values = [source[key] for key in metrics]
    verify(all(isinstance(x, (int, float)) and math.isfinite(x) and x >= 0 for x in values),
           "Invalid SI score")
    return values


def check_equal(x, y):
    verify(math.isclose(x, y, rel_tol=2e-11, abs_tol=1e-15), f"Score mismatch: {x} / {y}")


def rms(values):
    return math.sqrt(statistics.mean(v * v for v in values))


def matched(exp, methods):
    origins = []
    for r in exp["rows"]:
        row = subset(r, ("case", "clock", "lead", "issue_step", "target_step", "actual_lead_s",
                         "actual_lead_ctu", "history_sha256", "target_sha256", "source_sha256"))
        row["scores"] = {m: scores(r["scores"][m], METRICS) for m in methods}
        origins.append(row)
    verify(len(origins) == 18, "Expected 18 matched origin/lead evaluations")
    for case in CASES:
        for clock, lead in (("native", 10), ("common", 5), ("common", 10)):
            samples = [r for r in origins if (r["case"], r["clock"], r["lead"]) == (case, clock, lead)]
            verify(len({r["issue_step"] for r in samples}) == 3, "Expected three origins")
            for method in methods:
                published = exp["cases"][case][f"{clock}_h{lead}"][method]
                for i, key in enumerate(METRICS):
                    check_equal(rms([r["scores"][method][i] for r in samples]), published[key])
    return origins


def budget(exp):
    origins = []
    study = exp["study"]
    for origin in exp["origins"]:
        row = subset(origin, ("case", "issue_step", "history_sha256", "target_steps",
                              "target_sha256", "source_sha256"))
        row["methods"] = {}
        for method in G24_METHODS:
            sample = origin["methods"][method]
            verify(sample["nfe_per_member_per_step"] == study["method_nfe_per_member_per_step"][method],
                   "NFE mismatch")
            verify(sample["members"] == (len(study["fm_seeds"]) if method.startswith("fm_") else 1),
                   "Ensemble membership mismatch")
            times = sample["timed_seconds"]
            verify(len(times) == study["timed_repetitions_per_origin_method"] and
                   all(math.isfinite(t) and t > 0 for t in times), "Invalid timings")
            row["methods"][method] = {
                **subset(sample, ("members", "nfe_per_member_per_step", "timed_seconds")),
                "scores": [scores(sample["scores"][str(h)], DISTRIBUTION_METRICS) for h in range(1, 11)]
            }
        origins.append(row)
    verify(len(origins) == 6, "Expected six native origins")
    for case in CASES:
        samples = [r for r in origins if r["case"] == case]
        verify(len({r["issue_step"] for r in samples}) == 3, "Expected three origins")
        for method in G24_METHODS:
            reference = exp["cases"][case][method]
            pool = [r["methods"][method] for r in samples]
            times = [x for sample in pool for x in sample["timed_seconds"]]
            verify(len(times) == reference["measured_requests"], "Timing sample count mismatch")
            check_equal(statistics.median(times), reference["median_seconds_per_H10_request"])
            for h in range(1, 11):
                for i, key in enumerate(DISTRIBUTION_METRICS):
                    values = [s["scores"][h - 1][i] for s in pool]
                    check_equal((rms if i < 2 else statistics.mean)(values),
                                reference["by_native_lead"][str(h)][key])
    return origins


def export(root):
    groups = {}
    for directory in GROUPS:
        group = root / directory
        ident = directory[:3]
        plan_name = "protocol.json" if ident == "g23" else "study_design.json"
        plan, plan_hash = load(group, plan_name)
        exp, report_hash = load(group, "development.json")
        source = {"report": f"{directory}/development.json", "sha256": report_hash,
                  "plan": f"{directory}/{plan_name}", "plan_sha256": plan_hash}
        if ident == "g22":
            verify(exp["study_sha256"] == plan_hash, "G22 study binding mismatch")
            arms = ("one_step", "detached_two_step")
            origins = matched(exp, (*CONTROLS, *arms))
            training = {a: subset(exp["training"][a], ("checkpoint_sha256", "initial_state_sha256",
                        "actual_schedule_sha256", "updates", "target_frames", "model_forward_steps_per_window"))
                        for a in arms}
            verify(all(t["actual_schedule_sha256"] == plan["schedule_sha256"] and
                       t["updates"] == plan["updates_per_arm"] and
                       t["target_frames"] == plan["target_frames_per_arm"] for t in training.values()),
                   "G22 training budgets differ from the plan")
            verify(len({a["initial_state_sha256"] for a in training.values()}) == 1, "G22 init mismatch")
            source.update(subset(exp, ("evaluator_sha256", "shared_scoring_sha256")))
            setup = {**subset(plan, ("history", "epochs", "seed", "windows_per_arm", "codec_sha256")),
                     "training": training}
        elif ident == "g23":
            verify(exp["protocol_sha256"] == plan_hash and exp["blind_used"] is False, "G23 protocol mismatch")
            study = plan["study"]
            weights = exp["weights"]
            verify(weights["template"] == study["template_checkpoint_sha256"] and
                   exp["training_budget_per_arm"] == study["schedule"] and
                   exp["initial_state_sha256"] == study["initial_state_sha256"] and
                   exp["score_keys"] == {"template": "g20", "empty": "empty"}, "G23 bindings mismatch")
            origins = matched(exp["development"], (*CONTROLS, "g20", "empty"))
            source.update(subset(exp["development"], ("evaluator_sha256", "shared_scoring_sha256")))
            setup = {**subset(exp, ("weights", "score_keys", "training_budget_per_arm", "initial_state_sha256",
                                    "blind_used")), **subset(study, ("clip_weights_sha256", "codec_sha256")),
                     "registered_utc": plan["registered_utc"]}
        else:
            runtime = exp["runtime"]
            verify(runtime["study_sha256"] == plan_hash and exp["study"] == plan, "G24 study mismatch")
            origins = budget(exp)
            setup = {**subset(plan, ("history", "horizon", "fm_seeds", "method_nfe_per_member_per_step",
                                     "warmup_rounds_per_origin_method", "timed_repetitions_per_origin_method",
                                     "codec_sha256", "g20_forecaster_sha256", "g22_study_sha256")),
                     **subset(runtime, ("device", "cuda", "torch", "g22_checkpoint_sha256"))}
        groups[ident] = {"source": source, "setup": setup, "origins": origins}
    g22, g23, g24 = [groups[k] for k in ("g22", "g23", "g24")]
    verify(g22["setup"]["training"]["one_step"]["checkpoint_sha256"] == g24["setup"]["g22_checkpoint_sha256"]
           and g22["source"]["plan_sha256"] == g24["setup"]["g22_study_sha256"]
           and g23["setup"]["weights"]["template"] == g24["setup"]["g20_forecaster_sha256"],
           "Cross-study model bindings differ")
    return {"schema": "flowscope.training-experiments.v1", "split": "public_development",
            "cases": list(CASES), "matched_metrics": list(METRICS),
            "budget_metrics": list(DISTRIBUTION_METRICS), "groups": groups}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Parent directory containing the three registered experiment folders")
    parser.add_argument("--out", type=Path, required=True, help="Destination JSON")
    args = parser.parse_args()
    result = export(args.root)
    args.out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                        encoding="utf-8")

