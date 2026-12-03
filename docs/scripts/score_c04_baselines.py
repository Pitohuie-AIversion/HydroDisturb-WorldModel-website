"""Score two deterministic SI baselines at exact C04 archive endpoints (no fitted weights)."""
import argparse
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


def solid_neighbours(solid):
    """Mark face neighbours of solid voxels before subsampling the original mesh."""
    near = np.zeros_like(solid)
    for axis in range(3):
        left = [slice(None)] * 3
        right = left.copy()
        left[axis], right[axis] = slice(None, -1), slice(1, None)
        near[tuple(left)] |= solid[tuple(right)]
        near[tuple(right)] |= solid[tuple(left)]
    return near & ~solid


def errors(prediction, truth, valid, wall):
    delta = prediction - truth
    speed_sq = sum(component * component for component in delta[:3])
    return [float(speed_sq[valid].sum()), float(np.square(delta[3, valid]).sum()),
            float(speed_sq[wall].sum())]


def score(data_dir):
    manifest_bytes = (data_dir / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    shape = tuple(manifest["grid_zyx"])
    frames = manifest["frames"]
    by_step = {f["step"]: f for f in frames}
    stride = (slice(None, None, 2),) * 3
    reduced_shape = tuple((size + 1) // 2 for size in shape)

    def unpack(asset):
        blob = (data_dir / asset["path"]).read_bytes()
        if hashlib.sha256(blob).hexdigest() != asset["sha256"]:
            raise ValueError(f"Asset checksum mismatch: {asset['path']}")
        return gzip.decompress(blob)

    def mask(frame, key):
        bits = np.frombuffer(unpack(frame["assets"]["masks"][key]), dtype=np.uint8)
        return np.unpackbits(bits, bitorder="little", count=np.prod(shape)).reshape(shape).astype(bool)

    @lru_cache(maxsize=12)
    def read(step):
        f = by_step[step]
        fields = [np.frombuffer(unpack(f["assets"]["volume"]["2"][key]), dtype="<f2").reshape(reduced_shape)
                  for key in ("u", "v", "w", "p")]
        values = np.stack(fields).astype(np.float64)
        valid = mask(f, "valid")[stride] & np.isfinite(values).all(axis=0)
        return values, valid, solid_neighbours(mask(f, "solid"))[stride].copy()

    rows = []
    for i in range(3, len(frames)):
        history = frames[i-3:i+1]
        last = history[-1]
        for h in (10, 20, 45, 50, 100):
            target = by_step.get(last["step"] + h)
            if target is None:
                continue
            earlier, valid_a, _ = read(history[-2]["step"])
            current, valid_b, _ = read(last["step"])
            ratio = (target["time_s"] - last["time_s"]) / (last["time_s"] - history[-2]["time_s"])
            extrapolated = current + ratio * (current - earlier)
            truth, valid_t, wall_t = read(target["step"])
            valid = valid_a & valid_b & valid_t
            wall = valid & wall_t
            counts = [int(valid.sum()), int(wall.sum())]
            if not all(counts):
                raise ValueError(f"No comparable samples for {last['step']} + {h}")
            rows.append(dict(h=h, history=[f["step"] for f in history], target=target["step"],
                             counts=counts, hold=errors(current, truth, valid, wall),
                             linear=errors(extrapolated, truth, valid, wall)))
    return {"schema":"flowscope.c04-baseline-sums.v1", "dataset":manifest["dataset"], "lod":2,
            "manifest_sha256":hashlib.sha256(manifest_bytes).hexdigest(), "shape_zyx":reduced_shape,
            "times":{str(f["step"]):f["time_s"] for f in frames}, "rows":rows}


if __name__ == "__main__":
    default = Path(__file__).resolve().parents[1] / "public/data"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=default if default.is_dir() else default.parent.parent/"data")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = score(args.data)
    args.out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                        encoding="utf-8")
    print(f"Scored {len(result['rows'])} archive pairs.")
