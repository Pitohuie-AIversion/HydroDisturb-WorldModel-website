"""Evaluate steady-window phase lag from matched, signed scalar signals on physical time."""
import argparse
import csv
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

import numpy as np


MIN_CYCLES = 4
SAMPLES_PER_CYCLE = 8
MAX_SAMPLES = 50000
MAX_PERIOD_CV = 0.10
MAX_AMPLITUDE_CV = 0.20
MIN_CONCENTRATION = 0.90
MAX_RELATIVE_PERIOD_DIFFERENCE = 0.05


def finite(value):
    return type(value) in (float, int) and np.isfinite(float(value))


def check_window(raw):
    if not isinstance(raw, dict):
        raise ValueError("Provide a predeclared window.")
    lo, hi = raw["start_s"], raw["end_s"]
    if not all(finite(n) for n in (lo, hi)) or not lo < hi:
        raise ValueError("Window needs increasing, finite times in seconds.")
    band = raw["band_hz"]
    if len(band) != 2 or not all(finite(n) for n in band) or not 0 < band[0] < band[1]:
        raise ValueError("Set a positive, predeclared frequency band in Hz.")
    if type(raw.get("steady_declared")) is not bool or not isinstance(raw.get("basis"), str) or not raw["basis"].strip():
        raise ValueError("Specify steady_declared and the independent basis for selecting the window.")
    return {k: raw[k] for k in ("start_s", "end_s", "steady_declared", "basis", "band_hz")}


def check_series(t, y):
    if len(t) != len(y) or len(t) < 2 or not np.isfinite(t).all() or not np.isfinite(y).all():
        raise ValueError("Each source needs at least two paired, finite time/value samples.")
    if np.any(np.diff(t) <= 0):
        raise ValueError("Source timestamps must be strictly increasing.")


def cycles(t, y):
    # Each signal uses its own central level to permit a constant bias between the probes.
    q05, q95 = np.quantile(y, [0.05, 0.95])
    level = q05 + (q95 - q05) * 0.5
    indices = np.flatnonzero((y[:-1] < level) & (y[1:] >= level))
    cross = t[indices] + (t[indices + 1] - t[indices]) * ((level - y[indices]) / (y[indices + 1] - y[indices]))
    periods = np.diff(cross)
    ranges = np.array([np.ptp(y[left + 1:right + 1]) for left, right in zip(indices, indices[1:])])
    return cross, periods, ranges


def evaluate(t, truth, forecast, window):
    check_series(t, truth)
    if len(t) > MAX_SAMPLES:
        raise ValueError(f"Select a window containing at most {MAX_SAMPLES} samples.")
    if forecast is not None:
        check_series(t, forecast)
    diagnostics = dict(samples=len(t), max_gap_s=float(np.max(np.diff(t))),
                       truth_cycles=0, prediction_cycles=None, truth_period_s=None, prediction_period_s=None,
                       required_cycles=MIN_CYCLES, required_samples_per_cycle=SAMPLES_PER_CYCLE)
    reasons = []
    if not window["steady_declared"]:
        reasons.append("此窗口缺少独立的稳态判定依据。")
    freq_lo, freq_hi = window["band_hz"]
    dt_limit = 1 / (SAMPLES_PER_CYCLE * freq_hi)
    if diagnostics["max_gap_s"] > dt_limit * (1 + 1e-9):
        reasons.append("最大采样间隔过长，频带上限每周期不足 8 个采样点。")
    if max(t[0] - window["start_s"], window["end_s"] - t[-1]) > dt_limit * (1 + 1e-9):
        reasons.append("数据在窗口边界缺样，无法覆盖预先声明的窗口。")

    crossings = []
    for name, label, y in (("truth", "真值", truth), ("prediction", "预测", forecast)):
        if y is None:
            reasons.append("缺少同时刻、同位置、同物理量的预测序列。")
            continue
        cross, periods, amplitudes = cycles(t, y)
        crossings.append(cross)
        diagnostics[name + "_cycles"] = int(periods.size)
        if periods.size < MIN_CYCLES:
            reasons.append(f"{label}可辨认的完整周期为 {periods.size} 个，至少需要 {MIN_CYCLES} 个。")
        if periods.size == 0:
            continue
        period = float(np.median(periods))
        diagnostics[name + "_period_s"] = period
        if np.any((1 / periods < freq_lo) | (1 / periods > freq_hi)):
            reasons.append(f"{label}的逐周期频率超出预设频带。")
        if periods.size >= MIN_CYCLES:
            if np.std(periods) / np.mean(periods) > MAX_PERIOD_CV:
                reasons.append(f"{label}的周期变异系数超过 10%。")
            if np.mean(amplitudes) <= 0 or np.std(amplitudes) / np.mean(amplitudes) > MAX_AMPLITUDE_CV:
                reasons.append(f"{label}的峰峰值不稳定，未通过 20% 变异系数判据。")
    score = None
    if not reasons:
        actual, predicted = crossings
        truth_period, pred_period = diagnostics["truth_period_s"], diagnostics["prediction_period_s"]
        if abs(pred_period / truth_period - 1) > MAX_RELATIVE_PERIOD_DIFFERENCE:
            reasons.append("两组中位周期相差超过 5%，单个固定相位差不足以描述。")
        # Match only predicted full-cycle starts that fall in a complete truth cycle.
        starts = predicted[:-1]
        idx = np.searchsorted(actual, starts, side="right") - 1
        valid = (idx >= 0) & (idx < len(actual) - 1)
        matched = idx[valid]
        if len(matched) < MIN_CYCLES:
            reasons.append("真值与预测共有的完整周期起点不足 4 个。")
        else:
            phase = 2 * np.pi * ((starts[valid] - actual[matched]) / (actual[matched + 1] - actual[matched]))
            vector = np.mean(np.exp(1j * phase))
            concentration = float(min(1, abs(vector)))
            if concentration < MIN_CONCENTRATION:
                reasons.append("逐周期相位差的圆集中度低于 0.90。")
            if not reasons:
                lag = (float(np.degrees(np.angle(vector))) + 180) % 360 - 180
                score = dict(phase_lag_deg=lag, lag_s=lag * truth_period / 360,
                             concentration=concentration, matched_cycles=len(matched))
    return diagnostics, reasons, score


def make_report(t, truth, forecast, window, context):
    diagnostics, reasons, score = evaluate(t, truth, forecast, window)
    return {"schema": "flowscope.phase.v1", **context, "window": window,
            "series": {"time_s": t.tolist(), "truth": truth.tolist(),
                       "prediction": None if forecast is None else forecast.tolist()},
            "diagnostics": diagnostics, "status": "scored" if score else "insufficient",
            "reasons": reasons, "score": score}


def read_csv(path):
    payload = path.read_bytes()
    reader = csv.DictReader(StringIO(payload.decode("utf-8-sig")))
    if not {"time_s", "value"}.issubset(reader.fieldnames or []):
        raise ValueError(f"{path.name} must contain time_s,value columns.")
    rows = [(float(row["time_s"]), float(row["value"])) for row in reader]
    if len(rows) < 2:
        raise ValueError("Insufficient source rows.")
    t, y = np.array(rows, dtype=float).T
    check_series(t, y)
    return t, y, sha256(payload).hexdigest()


def slice_window(t, window):
    return (t >= window["start_s"] - 1e-10) & (t <= window["end_s"] + 1e-10)


def compare(path):
    config = json.loads(path.read_bytes())
    window = check_window(config["window"])
    a, b = config["truth"], config["prediction"]
    for k in ("ancestor", "trajectory_id", "geometry_id", "time_origin"):
        if not isinstance(a.get(k), str) or not a[k].strip() or a[k] != b.get(k):
            raise ValueError(f"Sources must share a named {k}.")
    if a["ancestor"] != config["ancestor"] or config["partition"] not in ("heldout_test", "development", "same_trajectory"):
        raise ValueError("Trajectory ancestry and partition must agree with the paired sources.")
    quantities = {"lift_coefficient": "1", "crossflow_velocity": "m/s"}
    quantity = a["quantity"]
    if quantity not in quantities or any(a.get(k) != b.get(k) for k in ("quantity", "unit", "xyz_m")) or a.get("unit") != quantities[quantity]:
        raise ValueError("Expected identical signed physical quantities, units and probe coordinates.")
    xyz = a.get("xyz_m")
    if quantity == "crossflow_velocity":
        if not isinstance(xyz, list) or len(xyz) != 3 or not all(finite(n) for n in xyz):
            raise ValueError("Specify the identical XYZ velocity probe in metres.")
    elif xyz is not None:
        raise ValueError("Integrated lift coefficient has no local probe coordinates.")
    definition = a.get("signal_definition")
    if definition != b.get("signal_definition") or (quantity == "lift_coefficient" and not definition):
        raise ValueError("For lift, describe the common body, positive axis and normalization in signal_definition.")
    if definition is not None and (not isinstance(definition, str) or not definition.strip()):
        raise ValueError("signal_definition must be a nonempty string when supplied.")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", str(b.get("checkpoint_sha256", ""))):
        raise ValueError("Specify the forecast model checkpoint SHA-256.")
    if b.get("rollout_mode") != "free" or not finite(b.get("origin_s")) or b["origin_s"] > window["start_s"]:
        raise ValueError("A single free forecast must originate at or before this window.")
    ts, vs, truth_hash = read_csv(path.parent / a["file"])
    tp, vp, pred_hash = read_csv(path.parent / b["file"])
    ma, mb = slice_window(ts, window), slice_window(tp, window)
    if len(ts[ma]) != len(tp[mb]) or not np.allclose(ts[ma], tp[mb], rtol=0, atol=1e-9):
        raise ValueError("The two windowed sources must match at every physical timestamp.")
    context = dict(scope="model", ancestor=config["ancestor"], partition=config["partition"],
                   signal=dict(quantity=quantity, unit=a["unit"], xyz_m=xyz,
                               definition=definition or "Fixed probe velocity along the common +Y crossflow axis."),
                   source=dict(truth_sha256=truth_hash, prediction_sha256=pred_hash,
                               checkpoint_sha256=b["checkpoint_sha256"].lower(), geometry_id=a["geometry_id"],
                               trajectory_id=a["trajectory_id"],
                               time_origin=a["time_origin"], forecast_origin_s=b["origin_s"], rollout_mode="free"))
    return make_report(ts[ma], vs[ma], vp[mb], window, context)


def archive(data):
    manifest_bytes = (data / "manifest.json").read_bytes()
    probe_bytes = (data.parent / "assets/probe.json").read_bytes()
    manifest, probe = json.loads(manifest_bytes), json.loads(probe_bytes)
    rows, frames = probe["rows"], manifest["frames"]
    if manifest["dataset"] != "C04" or len(rows) != len(frames) or not all(
            r["step"] == f["step"] and abs(r["time_s"] - f["time_s"]) <= 1e-9 for r, f in zip(rows, frames)):
        raise ValueError("The C04 probe timestamps do not match the archived CFD frames.")
    idx = tuple(manifest["axes_m"][axis].index(coord)
                for axis, coord in zip("ZYX", reversed(probe["xyz_m"])))
    verified_steps = []
    for row, frame in zip(rows, frames):
        asset = frame["assets"]["volume"].get("1", {}).get("v")
        if asset is None:
            continue
        raw = (data / asset["path"]).read_bytes()
        if sha256(raw).hexdigest() != asset["sha256"]:
            raise ValueError("A full-resolution v field does not match its manifest digest.")
        point = np.frombuffer(gzip.decompress(raw), dtype="<f4").reshape(manifest["grid_zyx"])[idx]
        if float(point) != row["v"]:
            raise ValueError(f"Probe v differs from the archived full-resolution field at step {frame['step']}.")
        verified_steps.append(frame["step"])
    t, v = np.array([(r["time_s"], r["v"]) for r in rows], dtype=float).T
    check_series(t, v)
    window = check_window(dict(start_s=50.04, end_s=53.04, steady_declared=False, band_hz=[1/6, 2/3],
                               basis="C04 原归档选作单周期展示的晚期连续细采样段，尚无独立稳态判定。"))
    sel = slice_window(t, window)
    context = dict(scope="archive", ancestor="C04", partition="same_trajectory",
                   signal=dict(quantity="crossflow_velocity", unit="m/s", xyz_m=probe["xyz_m"]),
                   source=dict(truth_sha256=sha256(probe_bytes).hexdigest(), prediction_sha256=None,
                               checkpoint_sha256=None, manifest_sha256=sha256(manifest_bytes).hexdigest(),
                               geometry_id="C04", time_origin="simulation_t0"),
                   archive_coverage=dict(samples=len(t), start_s=float(t[0]), end_s=float(t[-1]),
                                         max_gap_s=float(np.max(np.diff(t))), probe_index_zyx=list(idx),
                                         verified_fp32_steps=verified_steps))
    return make_report(t[sel], v[sel], None, window, context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("archive", help="Audit the archived C04 fixed velocity probe")
    root = Path(__file__).resolve().parents[1]
    default = root / "public/data" if (root / "public/data").exists() else root / "data"
    build.add_argument("--data", type=Path, default=default)
    run = sub.add_parser("compare", help="Compare two signed signals from matched physical times")
    run.add_argument("config", type=Path)
    for cmd in (build, run):
        cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = compare(args.config) if args.command == "compare" else archive(args.data)
        output = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        args.out.write_text(output + "\n", encoding="utf-8")
        print(f"{report['status']}: {report['diagnostics']['samples']} samples")
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        parser.exit(1, f"Evaluation error: {exc}\n")


if __name__ == "__main__":
    main()

