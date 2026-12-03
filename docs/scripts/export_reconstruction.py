"""Replay one archived C04 FP32 frame with the official frozen Stage 1 model.

Run in the HydroDisturb training environment with its src folder on PYTHONPATH.
Produces paired FSLAT2 and FSREC1 FP32 volumes and a SHA-256 inventory.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path

import numpy as np

CHANNELS = ("u", "v", "w", "p")
GRID = (64, 96, 192)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_asset(directory, asset):
    data = (directory / asset["path"]).read_bytes()
    if len(data) != asset["bytes"] or digest(data) != asset["sha256"]:
        raise ValueError(f"Archive integrity failure: {asset['path']}")
    return gzip.decompress(data)


def archive_frame(directory, step):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if (manifest.get("schema") != "flowscope.c04.volumes.v2" or manifest.get("dataset") != "C04"
            or manifest["grid_zyx"] != list(GRID)
            or manifest["source_fields"] != dict(u="u", v="w_cross", w="v_span", p="p")):
        raise ValueError("Expected a canonical C04 ZYX full-resolution SI archive")
    frame = next(f for f in manifest["frames"] if f["step"] == step)
    volumes = frame["assets"]["volume"].get("1", {})
    if not all(ch in volumes for ch in CHANNELS):
        raise ValueError("This step has no full-resolution SI volume in the archive")
    truth = np.stack([np.frombuffer(checked_asset(directory, volumes[ch]), "<f4").reshape(GRID) for ch in CHANNELS])
    masks = {key: np.unpackbits(np.frombuffer(checked_asset(directory, frame["assets"]["masks"][key]), "u1"),
                                bitorder="little", count=int(np.prod(GRID))).reshape(GRID).astype(bool)
             for key in ("valid", "solid", "derivative")}
    if not np.all(np.isfinite(truth) == masks["valid"][None]) or np.any(masks["valid"] & masks["solid"]):
        raise ValueError("Stored SI cells disagree with the source fluid mask")
    # Geometry is shared and positive in fluid. Missing fluid measurements cannot become solid geometry.
    if not np.array_equal(masks["valid"], ~masks["solid"]):
        raise ValueError("Archive has missing fluid cells; blindly filling them would change this input")
    axes = [np.asarray(manifest["axes_m"][axis], np.float64) for axis in ("Z", "Y", "X")]
    spacing = np.asarray([(a[-1] - a[0]) / (len(a) - 1) for a in axes])
    if any(not np.allclose(np.diff(a), h, rtol=0, atol=5e-7) for a, h in zip(axes, spacing)):
        raise ValueError("Expected uniform cell-centred geometry")
    diameter = float(manifest["reference"]["diameter_m"])
    sdf = np.hypot(axes[1][:, None], axes[2]) / diameter - .5
    geometry = np.stack([masks["valid"], np.broadcast_to(np.clip(sdf, -8, 8), GRID)]).astype("float32")
    if not np.array_equal(geometry[0] > .5, geometry[1] > 0):
        raise ValueError("Cylinder SDF sign differs from archived solid mask")
    return frame, truth, masks, geometry, axes, spacing, diameter


def geometry_check(path, geometry, axes):
    """Optional independent check using static geometry from a C04 model-ready HDF5 file."""
    import h5py
    from flow3d.data.schema import convert_h5_6channel_to_field_and_geometry

    with h5py.File(path) as ref:
        coords = [ref["coordinates"][k][:] for k in ("z_span_m", "y_cross_m", "x_stream_m")]
        for a, b in zip(axes, coords):
            np.testing.assert_allclose(a, b, rtol=0, atol=1e-6)
        _, reference = convert_h5_6channel_to_field_and_geometry(ref["flow_fields"][0], sdf_clip=8.)
    np.testing.assert_array_equal(reference[0], geometry[0])
    np.testing.assert_allclose(geometry[1], reference[1], rtol=0, atol=5e-6)
    return {"geometry_reference": path.name, "reference_geometry_sha256": digest(reference.astype("<f4").tobytes()),
            "max_sdf_over_d_difference": float(np.max(np.abs(reference[1] - geometry[1]))),
            "max_coordinate_difference_m": max(float(np.max(np.abs(a-b))) for a,b in zip(axes, coords))}


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def diagnostics(truth, output, masks, spacing):
    valid, solid, derivative = (masks[k] for k in ("valid", "solid", "derivative"))
    difference = np.asarray(output, dtype=np.float64) - truth
    rmse = [rms(x[valid]) for x in difference]
    def divergence(a):
        # Work in the archived coordinate order. Outer cells have no centered stencil.
        div = sum((np.roll(a[ch].astype("float64"), -1, axis) - np.roll(a[ch].astype("float64"), 1, axis))
                  / (2 * spacing[axis]) for ch, axis in enumerate((2, 1, 0)))
        return rms(div[derivative])
    shell = np.zeros_like(valid)
    flux = np.zeros(2)
    absflux, area = np.zeros(2), 0.
    for ch, axis in enumerate((2, 1, 0)):
        for direction in (-1, 1):
            adjacent = np.roll(solid, -direction, axis) & valid
            boundary = [slice(None)] * 3
            boundary[axis] = -1 if direction == 1 else 0
            adjacent[tuple(boundary)] = False
            shell |= adjacent
            face = float(np.prod(spacing) / spacing[axis])
            area += int(adjacent.sum()) * face
            for i, field in enumerate((truth, output)):
                # Normal points from solid into fluid, opposite the direction toward solid.
                velocity = field[ch, adjacent].astype("float64") * -direction
                flux[i] += velocity.sum() * face
                absflux[i] += np.abs(velocity).sum() * face
    return {"fluid_count": int(valid.sum()), "stencil_count": int(derivative.sum()), "shell_count": int(shell.sum()),
            "rmse_si": rmse, "vector_rmse_m_s": float(np.linalg.norm(rmse[:3])),
            "shell_vector_rmse_m_s": float(np.linalg.norm([rms(v[shell]) for v in difference[:3]])),
            "divergence_rms_s_inv": [divergence(a) for a in (truth, output)],
            "wall_net_flux_m3_s": flux.tolist(), "wall_mean_abs_normal_m_s": (absflux / area).tolist(),
            "solid_max_speed_m_s": float(np.max(np.linalg.norm(output[:3, solid], axis=0)))}


def binary(path, magic, header, values):
    body = np.ascontiguousarray(values, dtype="<f4").tobytes()
    header = {**header, "payload_sha256": digest(body)}
    text = json.dumps(header, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    raw = magic + struct.pack("<I", len(text)) + text + body
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(raw)
        temporary = Path(stream.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return {"path": path.name, "sha256": digest(raw), "bytes": len(raw)}, header["payload_sha256"]


def export(data, step, cache_manifest, output, geometry_reference=None, device="cpu", prefix="stage1", threads=2):
    import torch
    from flow3d.cli.predict_from_history import load_encoder
    from flow3d.cli.forecast import decode_frame
    from flow3d.data.normalization import Flow3DNormalizer
    from stage1.io.checkpoint import CheckpointManager

    if not prefix or Path(prefix).name != prefix or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in prefix):
        raise ValueError("Use a short lowercase output prefix")
    if not 1 <= threads <= 32:
        raise ValueError("threads must be 1..32")
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    frame, truth, masks, geometry, axes, spacing, diameter = archive_frame(data, step)
    reference = geometry_check(geometry_reference, geometry, axes) if geometry_reference else {}
    fingerprint = digest(cache_manifest.read_bytes())
    model, contract, checkpoint_sha, checkpoint = load_encoder(cache_manifest, fingerprint, device)
    payload = CheckpointManager(checkpoint.parent).verify_checkpoint(checkpoint, checkpoint_sha)
    cfg = payload["config"]
    head = {"head_a": "Head-A", "head_b": "Head-B"}[cfg["head"]["type"]]
    norm = {"group_norm": "groupnorm", "affine_free_rmsnorm": "per_token_no_affine"}[cfg["latent_norm"]["type"]]
    configured_spacing = np.asarray(cfg["grid"]["spacing_zyx_m"])
    np.testing.assert_allclose(spacing, configured_spacing, rtol=0, atol=1e-6)
    np.testing.assert_allclose(diameter, cfg["grid"]["cylinder_diameter_m"], rtol=0, atol=1e-6)
    if (list(GRID) != contract["spatial_shape_zyx"] or contract["latent_shape"] != [256, 8, 12, 24]
            or model.training or any(p.requires_grad for p in model.parameters())):
        raise ValueError("Expected matching frozen Stage 1 in eval mode")
    normalizer = Flow3DNormalizer(**contract["normalization"], version=contract["normalizer_version"])
    normalized, stats = normalizer.normalize_frame(truth, masks["valid"])
    b = stats.as_array()
    np.testing.assert_allclose(b, frame["stats6"], rtol=2e-6, atol=1e-7)
    with torch.inference_mode():
        g = torch.from_numpy(geometry[None]).to(device)
        z = model.encode(torch.from_numpy(normalized[None]).to(device), g)[0].float()
        reconstructed = decode_frame(model, z, torch.from_numpy(b), g, tuple(spacing/diameter), device)
        latent = z.cpu().numpy()
    if latent.shape != (256, 8, 12, 24) or not np.isfinite(latent).all() or reconstructed.shape != truth.shape:
        raise ValueError("Unexpected Stage 1 output")
    common = dict(dataset="C04", layout="CZYX", dtype="float32_le", step=step, time_s=frame["time_s"],
                  source_sha256=frame["source_sha256"], checkpoint_sha256=checkpoint_sha, normalization=norm, head=head)
    output.mkdir(parents=True, exist_ok=True)
    stem = f"{prefix}-{step:04d}"
    latent_asset, latent_hash = binary(output/(stem+".fslat"), b"FSLAT2\r\n",
        dict(common, schema="flowscope.clean-latent.v2", name="z_clean", shape=list(latent.shape), unit="1", training_noise=False), latent)
    metrics = diagnostics(truth, reconstructed, masks, spacing)
    reconstruction_asset, _ = binary(output/(stem+".fsrec"), b"FSREC1\r\n", dict(common,
        schema="flowscope.reconstruction.v1", shape=list(truth.shape), channels=CHANNELS, units=["m/s","m/s","m/s","Pa"],
        latent_payload_sha256=latent_hash, stats6=b.tolist(), contract_sha256=payload["contract_sha256"],
        cache_manifest_sha256=fingerprint, geometry_sha256=digest(geometry.astype("<f4").tobytes()),
        normalizer_version=contract["normalizer_version"], weight_source=contract["weight_source"],
        grid_spacing_zyx_m=spacing.tolist(), diagnostics=metrics, geometry_check=reference,
        source_assets={ch:frame["assets"]["volume"]["1"][ch]["sha256"] for ch in CHANNELS},
        mask_assets={key:frame["assets"]["masks"][key]["sha256"] for key in masks},
        torch_version=str(torch.__version__), device=str(device)), reconstructed)
    inventory = {"schema":"flowscope.stage1-pair.v1", **{k:common[k] for k in ("step","time_s","source_sha256","checkpoint_sha256","head","normalization")},
                 "latent":latent_asset, "reconstruction":reconstruction_asset}
    (output/(stem+".json")).write_text(json.dumps(inventory, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    return inventory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="C04 archive directory holding manifest.json")
    parser.add_argument("--step", type=int, required=True)
    parser.add_argument("--cache-manifest", type=Path, required=True, help="Official frozen Stage 1 cache_manifest.json")
    parser.add_argument("--geometry-reference", type=Path, help="Independent geometry check against a C04 HDF5")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--prefix", default="stage1")
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(export(**vars(parser.parse_args())), indent=2))

