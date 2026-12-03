"""Record one trained FlowWorld Euler forecast from the caller's inference functions.

The caller owns checkpoint loading, preprocessing, device, eval/no_grad context and
prefix packing. This adapter does not train or replace the velocity or statistics heads.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np


def _sha(path):
    with Path(path).open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()


def _vector(values):
    if hasattr(values, "detach"):
        values = values.detach().float().cpu().numpy()
    result = np.asarray(values, dtype=np.float64)
    if not np.isfinite(result).all():
        raise ValueError("Non-finite tensor projection in FM trace")
    return result.tolist()


def _float_state(tensor):
    return tensor.float() if hasattr(tensor, "float") else np.asarray(tensor, dtype=np.float32)


def record_step(output, *, z_history, b_history, epsilon, sigma0, conditions,
                encode_clean, predict_b, query_velocity, nfe, stage1_file,
                stage2_file, condition_file, manifest_file, history_steps,
                target_step, target_time_s, token_zyx, components, member=0):
    """Run one FP32 Euler solve and return its full paired (z_hat, b_hat).

    encode_clean(z_history,b_history,conditions) builds the historical K/V cache.
    predict_b(z_history,b_history,conditions,kv) returns [1,6] paired statistics.
    query_velocity(z,tau,conditions,kv) performs ONE actual forward at the current
    state and returns (Query representations immediately before the head, velocity).
    Both outputs use the same [1,2304] spatial token order as z. Velocity has
    256 channels. The Query hidden width need only cover the selected components.
    """
    if tuple(z_history.shape) != (1, 4, 2304, 256) or tuple(b_history.shape) != (1, 4, 6):
        raise ValueError("Expected four C04 history frames in token order")
    if tuple(epsilon.shape) != (1, 2304, 256) or not math.isfinite(sigma0) or sigma0 < 0:
        raise ValueError("Invalid initial noise")
    if type(nfe) is not int or not 1 <= nfe <= 256 or type(member) is not int or member < 0:
        raise ValueError("Invalid member or number of Euler calls")
    if len(token_zyx) != 3 or any(type(v) is not int or not 0 <= v < bound
                                  for v, bound in zip(token_zyx, (8, 12, 24))):
        raise ValueError("Invalid ZYX position")
    if len(components) != 3 or len(set(components)) != 3 or any(
            type(v) is not int or not 0 <= v < 256 for v in components):
        raise ValueError("Select three distinct latent dimensions")
    manifest = json.loads(Path(manifest_file).read_text(encoding="utf-8-sig"))
    if manifest.get("dataset") != "C04" or manifest.get("schema") != "flowscope.c04.volumes.v2":
        raise ValueError("Expected a FlowScope C04 archive manifest")
    if len(history_steps) != 4 or any(type(v) is not int for v in history_steps) or list(history_steps) != sorted(set(history_steps)):
        raise ValueError("Pass the four strictly ordered historical C04 step IDs used for inference")
    frames = {f["step"]: f for f in manifest["frames"]}
    history = [{key: frames[step][key] for key in ("step", "time_s", "source_sha256")}
               for step in history_steps]
    if type(target_step) is not int or target_step <= history_steps[-1] or not math.isfinite(target_time_s) or target_time_s <= history[-1]["time_s"]:
        raise ValueError("Target must follow all history frames")
    if target_step in frames and abs(frames[target_step]["time_s"] - target_time_s) > 1e-6:
        raise ValueError("Target timestamp is inconsistent with archive")

    iz, iy, ix = token_zyx
    token = (iz * 12 + iy) * 24 + ix
    def sample(field, *, is_query=False):
        shape = tuple(field.shape)
        if len(shape) != 3 or shape[:2] != (1, 2304):
            raise ValueError("Expected one full spatial token grid")
        if (is_query and shape[2] <= max(components)) or (not is_query and shape[2] != 256):
            raise ValueError("Feature index exceeds Query width or latent/velocity width differs from 256")
        return _vector(field[0, token, list(components)])

    z_t = _float_state(z_history[:, -1])
    noise = _float_state(epsilon)
    z = z_t + sigma0 * noise
    trace = dict(schema="flowscope.fm-trace.v1", dataset="C04", solver="Euler",
                 stage1_sha256=_sha(stage1_file), checkpoint_sha256=_sha(stage2_file),
                 condition_sha256=_sha(condition_file), history=history,
                 target=dict(step=target_step, time_s=target_time_s), member=member,
                 token_zyx=list(token_zyx), components=list(components),
                 last_z=sample(z_t), epsilon=sample(noise), sigma0=sigma0, calls=[])
    kv = encode_clean(z_history, b_history, conditions)
    b_hat = predict_b(z_history, b_history, conditions, kv)
    if tuple(b_hat.shape) != (1, 6):
        raise ValueError("Expected paired [1,6] statistics")
    trace["predicted_b"] = _vector(b_hat[0])
    if min(trace["predicted_b"][4:]) <= 0:
        raise ValueError("Predicted speed and pressure scales must be positive")
    for i in range(nfe):
        tau, next_tau = i / nfe, (i + 1) / nfe
        query, velocity = query_velocity(z, tau, conditions, kv)
        current, q, v = sample(z), sample(query, is_query=True), sample(velocity)
        z = z + (next_tau - tau) * _float_state(velocity)
        trace["calls"].append(dict(tau=tau, next_tau=next_tau, z=current,
                                   query=q, velocity=v, next_z=sample(z)))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("w", dir=output.parent, suffix=".tmp", encoding="utf-8", delete=False) as stream:
            temp = Path(stream.name)
            json.dump(trace, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        os.replace(temp, output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return z, b_hat
