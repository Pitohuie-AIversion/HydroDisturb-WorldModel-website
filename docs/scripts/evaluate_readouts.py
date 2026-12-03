"""Score frozen-decoder readouts on a common SI grid for FlowScope chapter 7."""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def mask_digest(mask):
    return hashlib.sha256(np.packbits(mask, bitorder="little").tobytes()).hexdigest()


def wall_layer(fluid, solid):
    """Fluid cells sharing a face with a solid cell; array borders are not walls."""
    near = np.zeros_like(solid)
    for axis in range(3):
        left = [slice(None)] * 3
        right = left.copy()
        left[axis], right[axis] = slice(None, -1), slice(1, None)
        left, right = tuple(left), tuple(right)
        near[left] |= solid[right]
        near[right] |= solid[left]
    return near & fluid


def scores(fields):
    truth = fields["truth"]
    observed = fields["decoded_observed"]
    forecast = fields["decoded_forecast"]
    b_obs = fields["b_observed"]
    b_pred = fields["b_forecast"]
    fluid = fields["fluid_mask"]
    solid = fields["solid_mask"]
    if truth.ndim != 4 or truth.shape[0] != 4 or observed.shape != truth.shape:
        raise ValueError("Expected a shared [4,Z,Y,X] truth and observed decoder output")
    members = forecast.shape[0]
    if forecast.shape != (members, *truth.shape) or members < 1:
        raise ValueError("Expected predicted decoder outputs [M,4,Z,Y,X]")
    if any(a.shape != truth.shape[1:] or a.dtype != np.bool_ for a in (fluid, solid)):
        raise ValueError("Expected boolean [Z,Y,X] masks on the same grid")
    if np.any(fluid & solid) or not fluid.any():
        raise ValueError("Empty or overlapping fluid/solid masks")
    if b_obs.shape != (6,) or b_pred.shape != (members, 6):
        raise ValueError("Expected b_observed[6] and b_forecast[M,6]")
    if any(not np.isfinite(b).all() or (b[..., 4:] <= 0).any() for b in (b_obs, b_pred)):
        raise ValueError("Means must be finite and both scales positive")
    first_layer = wall_layer(fluid, solid)
    count, near_count = int(fluid.sum()), int(first_layer.sum())
    totals = {k: np.zeros(5) for k in ("OO", "FO", "OF", "FF")}
    ids = np.flatnonzero(fluid)
    # Chunk spatial samples so ensemble scoring never allocates an M×M×grid tensor.
    for origin in range(0, count, 8192):
        ix = ids[origin:origin+8192]
        ref = truth.reshape(4, -1)[:, ix].astype("float64")
        obs = observed.reshape(1, 4, -1)[:, :, ix].astype("float64")
        pred = forecast.reshape(members, 4, -1)[:, :, ix].astype("float64")
        near = first_layer.reshape(-1)[ix]
        if not all(np.isfinite(a).all() for a in (ref, obs, pred)):
            raise ValueError("Non-finite value in a declared fluid cell")
        for key, normalized, b in (("OO", obs, b_obs[None]), ("FO", pred, b_obs[None]),
                                   ("OF", obs, b_pred), ("FF", pred, b_pred)):
            scale = b[:, [4, 4, 4, 5], None]
            decoded = normalized * scale + b[:, :4, None]
            delta = decoded.mean(axis=0) - ref
            squared_speed = (delta[:3]**2).sum(axis=0)
            sums = totals[key]
            sums[0] += squared_speed.sum()
            sums[1] += (delta[3]**2).sum()
            sums[2] += squared_speed[near].sum()
            if key == "FF" and members > 1:
                residual = decoded - ref
                sums[3] += np.linalg.norm(residual[:, :3], axis=1).sum() / members
                sums[4] += np.abs(residual[:, 3]).sum() / members
                for i in range(members-1):
                    for j in range(i+1, members):
                        pair = decoded[i]-decoded[j]
                        sums[3] -= np.linalg.norm(pair[:3], axis=0).sum() / members**2
                        sums[4] -= np.abs(pair[3]).sum() / members**2
    rows = {}
    for key, s in totals.items():
        rows[key] = dict(velocity_rmse=math.sqrt(s[0]/count), pressure_rmse=math.sqrt(s[1]/count),
                         wall_velocity_rmse=math.sqrt(s[2]/near_count) if near_count else None)
        if key == "FF":
            rows[key].update(energy_score=max(0., s[3]/count) if members > 1 else None,
                             pressure_crps=max(0., s[4]/count) if members > 1 else None)
    return dict(shape_zyx=list(fluid.shape), fluid_cells=count, wall_cells=near_count,
                members=members, fluid_mask_sha256=mask_digest(fluid), solid_mask_sha256=mask_digest(solid),
                scores=rows)


def get_text(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value)>160:
        raise ValueError(f"Missing or invalid {key}")
    return value


def make_report(npz_path, split_path, decoder, checkpoint, protocol_path=None):
    split = json.loads(split_path.read_text(encoding="utf-8-sig"))
    sets = {}
    for key in ("train", "development", "test"):
        names = split[key]
        if not isinstance(names, list) or not all(isinstance(x,str) and x.strip() for x in names):
            raise ValueError(f"Invalid {key} ancestors")
        sets[key] = set(names)
        if len(sets[key]) != len(names):
            raise ValueError("Duplicate ancestor in split")
    if (sets["train"] & sets["development"] or sets["train"] & sets["test"] or sets["development"] & sets["test"]):
        raise ValueError("Ancestor leakage between splits")
    with np.load(npz_path, allow_pickle=False) as data:
        meta = json.loads(str(data["metadata"].item()))
        if meta.get("schema") != "flowscope.normalized-readouts.v1" or meta.get("units") != ["m/s"]*3+["Pa"]:
            raise ValueError("Expected normalized readouts and an SI truth tensor in u,v,w,p order")
        if meta.get("axes") != "CZYX" or meta.get("channels") != ["u","v","w","p"]:
            raise ValueError("Expected CZYX, channels u,v,w,p")
        for key, path in (("decoder_sha256", decoder), ("checkpoint_sha256", checkpoint), ("split_sha256", split_path)):
            if meta.get(key) != digest(path):
                raise ValueError(f"Identity mismatch: {key}")
        ancestor = get_text(meta, "ancestor")
        partition = meta.get("partition")
        if partition not in ("test","development","historical_g3"):
            raise ValueError("Unknown split role")
        if ancestor not in sets["test" if partition=="historical_g3" else partition]:
            raise ValueError("Ancestor is not in the designated split")
        locks = split.get("locked_checkpoints_sha256", [split.get("locked_checkpoint_sha256")])
        if partition == "test" and (not sets["train"] or not sets["development"] or
                                     not isinstance(locks,list) or meta["checkpoint_sha256"] not in locks):
            raise ValueError("Final test requires recorded training/development families and a locked checkpoint")
        start, target = meta["start_step"], meta["target_step"]
        history = meta["history_steps"]
        if (type(start) != int or type(target) != int or target<=start or not isinstance(history,list)
                or len(history)!=4 or any(type(step)!=int for step in history) or
                sorted(set(history))!=history or history[-1]!=start):
            raise ValueError("Expected four ordered real history steps ending at start_step")
        for key in ("time_s", "start_time_s"):
            if not math.isfinite(meta[key]):
                raise ValueError("Invalid physical time")
        if meta["time_s"]<=meta["start_time_s"] or meta.get("history_mode") not in ("reset","free"):
            raise ValueError("Invalid physical time or history mode")
        identity = get_text(meta, "truth_source_sha256")
        if len(identity)!=64 or any(c not in "0123456789abcdef" for c in identity):
            raise ValueError("Expected truth source SHA-256")
        for key in ("method","grid_id","geometry_id"):
            get_text(meta, key)
        cost = meta.get("cost")
        if cost is not None:
            if (type(cost.get("nfe"))!=int or cost["nfe"]<0 or type(cost.get("seed"))!=int
                    or not isinstance(cost.get("seconds"),(float,int)) or not math.isfinite(cost["seconds"])
                    or cost["seconds"]<=0 or cost.get("includes_cache_and_required_decode") is not True):
                raise ValueError("Cost requires per-member per-step NFE, seed and full measured elapsed seconds")
            for key in ("hardware","precision","integrator"):
                get_text(cost,key)
        extra = {}
        if meta.get("trajectory_id") is not None:
            extra["trajectory_id"] = get_text(meta, "trajectory_id")
        if protocol_path is not None or meta.get("evaluation_protocol_sha256") is not None:
            if protocol_path is None or digest(protocol_path) != meta.get("evaluation_protocol_sha256"):
                raise ValueError("Provide the matching --protocol JSON declared by evaluation_protocol_sha256")
            protocol = json.loads(protocol_path.read_text(encoding="utf-8-sig"))
            if (protocol.get("schema") != "flowscope.evaluation-protocol.v1" or
                    type(protocol.get("nfe")) != int or protocol["nfe"] < 0 or type(protocol.get("seed")) != int):
                raise ValueError("Invalid evaluation protocol schema, NFE or seed")
            controls = {k: get_text(protocol,k) for k in ("hardware","precision","integrator")}
            controls.update(nfe=protocol["nfe"], seed=protocol["seed"])
            if cost is not None and any(value != cost[k] for k,value in controls.items()):
                raise ValueError("Sampling controls conflict with the timing record")
            extra["protocol"] = dict(sha256=meta["evaluation_protocol_sha256"], **controls)
        training=meta.get("training")
        if training is not None:
            recipe=get_text(training,"recipe_sha256")
            if (training.get("method")!="Mode-Res" or len(recipe)!=64 or any(c not in "0123456789abcdef" for c in recipe)
                    or training.get("feedback_steps") not in (1,2) or
                    (training["feedback_steps"]==2 and training.get("detach_after_first") is not True) or
                    any(type(training.get(k))!=int or training[k]<=0 for k in ("updates","examples_per_update"))
                    or type(training.get("seed"))!=int):
                raise ValueError("Mode-Res training control lacks a matched recipe, budget, seed or detached refill")
        measurement = scores(data)
    return dict(schema="flowscope.paired-evaluation.v1", method=meta["method"], partition=partition,
                ancestor=ancestor, history_mode=meta["history_mode"], start_step=start, target_step=target,
                horizon=target-start, time_s=meta["time_s"], start_time_s=meta["start_time_s"],
                history_steps=history, checkpoint_sha256=meta["checkpoint_sha256"], decoder_sha256=meta["decoder_sha256"],
                grid_id=meta["grid_id"], geometry_id=meta["geometry_id"], split_sha256=meta["split_sha256"],
                truth_source_sha256=identity, input_sha256=digest(npz_path), cost=cost, training=training,
                **extra, **measurement)


def c04_example(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    simulated = json.loads((root / "simulated-rollout/manifest.json").read_text(encoding="utf-8"))
    volume = simulated["volume"]
    path = root / "simulated-rollout" / volume["path"]
    if digest(path) != volume["sha256"]:
        raise ValueError("Teaching transport volume failed SHA-256")
    ref = next(frame for frame in manifest["frames"] if frame["step"] == simulated["start_step"]+volume["k"])
    grid = tuple(manifest["grid_zyx"])

    def load(asset):
        packed = (root/asset["path"]).read_bytes()
        if hashlib.sha256(packed).hexdigest() != asset["sha256"]:
            raise ValueError("C04 source asset failed SHA-256")
        return gzip.decompress(packed)

    def mask(name):
        bits=np.frombuffer(load(ref["assets"]["masks"][name]),dtype=np.uint8)
        return np.unpackbits(bits,bitorder="little",count=int(np.prod(grid))).reshape(grid).astype(bool)

    truth = np.stack([np.frombuffer(load(ref["assets"]["volume"]["1"][c]),dtype="<f4").reshape(grid)
                      for c in ("u","v","w","p")])
    fluid,solid = mask("valid"),mask("solid")
    with np.load(path,allow_pickle=False) as example:
        pred = example["prediction"]
        if (pred.shape!=truth.shape or not np.array_equal(fluid,example["valid_mask"]) or
                int(example["step"])!=ref["step"] or np.float64(example["time_s"])!=ref["time_s"] or
                str(example["initial_source_sha256"])!=simulated["source_sha256"]):
            raise ValueError("Teaching forecast is not aligned to the C04 target")
    b=np.asarray(ref["stats6"],dtype="float64")
    inside=pred[:,fluid].astype("float64")
    std=inside.std(axis=1)
    b_pred=np.r_[inside.mean(axis=1),np.linalg.norm(std[:3]),std[3]]
    def normalized(field,stats):
        return (field-stats[:4,None,None,None])/stats[[4,4,4,5],None,None,None]
    measurement=scores(dict(truth=truth,decoded_observed=normalized(truth,b),
                            decoded_forecast=normalized(pred,b_pred)[None],b_observed=b,b_forecast=b_pred[None],
                            fluid_mask=fluid,solid_mask=solid))
    return dict(schema="flowscope.paired-evaluation.v1",partition="teaching",ancestor="C04",method="单帧固定输运",
                history_mode="single_frame",start_step=simulated["start_step"],target_step=ref["step"],
                horizon=volume["k"],start_time_s=simulated["start_time_s"],time_s=ref["time_s"],
                truth_source_sha256=ref["source_sha256"],input_sha256=volume["sha256"],cost=None,**measurement)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--demo-c04", type=Path, help="Generate the labelled C04 transport reference from the site's data directory")
    for option in ("input", "split", "decoder", "checkpoint", "out"):
        p.add_argument("--"+option, type=Path, required=option=="out")
    p.add_argument("--protocol", type=Path, help="Sampling and evaluation controls whose SHA-256 is recorded in the input NPZ metadata")
    a=p.parse_args()
    if a.demo_c04:
        output=c04_example(a.demo_c04)
    else:
        if not all((a.input,a.split,a.decoder,a.checkpoint)):
            p.error("Provide --input, --split, --decoder and --checkpoint for model exports")
        output=make_report(a.input, a.split, a.decoder, a.checkpoint, a.protocol)
    a.out.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False),encoding="utf-8")
