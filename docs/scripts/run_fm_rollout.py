"""Replay a matched Flow3D candidate on four full-resolution FlowScope C04 SI fields.

Run with the original training repository's flow3d and stage1 packages on PYTHONPATH.
The model, native forecaster, normalizer and readout come from that repository.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import numpy as np
import torch

import flow3d
from flow3d.data.latent_cache import _model_from_payload
from flow3d.data.normalization import Flow3DNormalizer
from flow3d.training.flow_matching import load_flow_matching

from evaluate_readouts import scores
from export_reconstruction import archive_frame


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')), encoding='utf8')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def verify(actual, expected, identity):
    if actual != expected:
        raise ValueError(f'{identity} mismatch: {actual} != {expected}')


def models(arm, device):
    protocol_path = arm/'dynamics/protocol.json'
    stage2 = arm/'dynamics/forecaster.pt'
    fm, meta = load_flow_matching(stage2, device=device)
    protocol = read(protocol_path)['settings']
    verify(meta['protocol_sha256'], sha(protocol_path), 'FM checkpoint to original training protocol')
    for key in ('sources_sha256', 'cache_manifest_sha256', 'stage1_original_checkpoint_sha256', 'member_seeds'):
        verify(meta[key], protocol[key], key)
    source_root = Path(flow3d.__file__).parent
    for name, expected in meta['sources_sha256'].items():
        verify(sha(source_root/name), expected, name)
    manifest = arm/'cache/cache_manifest.json'
    verify(sha(manifest), meta['cache_manifest_sha256'], 'FM to training cache')
    cache = read(manifest)
    stage1 = manifest.parent/cache['checkpoint']
    verify(sha(stage1), cache['checkpoint_sha256'], 'training cache to frozen Stage 1')
    payload = torch.load(stage1, map_location='cpu', weights_only=True)
    verify(payload['contract']['original_checkpoint_sha256'], meta['stage1_original_checkpoint_sha256'], 'matched Stage 1')
    verify(payload['contract_sha256'], cache['contract_sha256'], 'frozen Stage 1 contract')
    verify(payload['contract']['normalizer_version'], 'normalizer.flow3d.si.v2', 'normalizer')
    verify(payload['contract']['latent_shape'], [256,8,12,24], 'canonical latent grid')
    verify((fm.history_length, fm.candidate_conditions, fm.structured_actions), (4,True,True), 'candidate prefix')
    stage1_model = _model_from_payload(payload, device)
    identities = dict(stage1_sha256=cache['checkpoint_sha256'], stage1_original_sha256=meta['stage1_original_checkpoint_sha256'],
                      checkpoint_sha256=sha(stage2), cache_manifest_sha256=sha(manifest), training_protocol_sha256=sha(protocol_path),
                      sources_sha256=meta['sources_sha256'], arm=arm.name, query_width=fm.width)
    return stage1_model, fm, identities, meta, Flow3DNormalizer(**payload['contract']['normalization'], version=payload['contract']['normalizer_version'])


def read_frame(root, step, normalizer):
    frame,field,masks,geometry,_,spacing,diameter = archive_frame(root,step)
    norm,stats = normalizer.normalize_frame(field,masks['valid'])
    b = stats.as_array()
    np.testing.assert_allclose(b,frame['stats6'],rtol=2e-6,atol=1e-7)
    return field,norm,b,masks['valid'],masks['solid'],geometry,tuple(spacing/diameter)


def c04_conditions(manifest, dt):
    ref = manifest['reference']
    speed, diam, re = ref['U0_m_s'], ref['diameter_m'], ref['Re']
    result = dict(reynolds_number=re, u0_m_s=speed, diameter_m=diam, dt_phys_s=dt,
                  dt_ctu=dt*speed/diam, geometry_id='cylinder_3d_D0p3m', text_prompt=f'3D cylinder wake Re={re}',
                  history_regime_hint='history_only', action_schedule=[])
    known = {k: True for k in ('reynolds_number','u0_m_s','diameter_m','dt_phys_s','dt_ctu','geometry_id','text_prompt')}
    known.update(boundary_condition_id=False, viscosity_m2_s=False, density_kg_m3=False, action_schedule=False)
    return dict(result, known_mask=known, valid_mask=known.copy())


def cpu_name():
    info = Path('/proc/cpuinfo')
    if info.is_file():
        for line in info.read_text().splitlines():
            if line.startswith('model name'):
                return line.split(':',1)[1].strip()
    import platform
    return platform.processor() or platform.machine()


def actual_step(fm, z, b, conditions, origin, lead, rng, token, components, trace):
    # The native context recomputes the per-frame causal prefixes, Clean K/V and b-head once.
    ctx = fm.context(z, b, [conditions], [origin], lead)
    eps = torch.randn(ctx.last.shape, device=z.device, dtype=ctx.last.dtype, generator=rng)
    state = ctx.last + fm.source_sigma * eps
    iz, iy, ix = token
    def latent(value):
        return value[0,components,iz,iy,ix].float().cpu().tolist()
    if trace is not None:
        trace.update(last_z=latent(ctx.last), epsilon=latent(eps), predicted_b=ctx.next_b[0].cpu().tolist(),
                     sigma0=fm.source_sigma, calls=[])
    flat = (iz*12+iy)*24+ix
    query = []
    def capture(_module, args):
        query.append(args[0][0, flat, components].float().cpu().tolist())
    hook = fm.dynamics.latent_rate.register_forward_pre_hook(capture) if trace is not None else None
    try:
        for k in range(fm.ode_steps):
            tau = state.new_full((1,),k/fm.ode_steps)
            v = fm.velocity(ctx, state, tau)
            nxt = state + v / fm.ode_steps
            if trace is not None:
                if len(query) != 1:
                    raise ValueError('Expected one call to the native velocity head')
                trace['calls'].append(dict(tau=k/fm.ode_steps, next_tau=(k+1)/fm.ode_steps, z=latent(state),
                                           query=query.pop(), velocity=latent(v), next_z=latent(nxt)))
            state = nxt
    finally:
        if hook is not None:
            hook.remove()
    if not (torch.isfinite(state).all() and torch.isfinite(ctx.next_b).all() and (ctx.next_b[:,4:] > 0).all()):
        raise ValueError('Invalid paired output from native model')
    return state,ctx.next_b


def slices(out, step, frame, start, pred, valid, identity):
    j = 32
    for i,(name, unit) in enumerate(zip('uvwp',['m/s','m/s','m/s','Pa'])):
        values = [float(v) if m else None for v,m in zip(pred[i,j].flat,valid[j].flat)]
        save(out/f'forecast-{step:04d}-{name}.json', dict(schema='flowscope.forecast-slice.v1', channel=name, unit=unit,
             axis_order='YX', step=step, start_step=start, time_s=frame['time_s'], z_index=j,
             shape_yx=list(valid.shape[1:]), values=values, truth_source_sha256=frame['source_sha256'],
             checkpoint_sha256=identity['checkpoint_sha256'], stage1_sha256=identity['stage1_sha256']))


@torch.inference_mode()
def run(a, out):
    device = torch.device(a.device)
    if a.clip is not None:
        os.environ['FLOW3D_CLIP_WEIGHTS'] = str(a.clip.resolve(strict=True))
    torch.set_num_threads(a.threads)
    torch.set_num_interop_threads(1)
    def tensor(value):
        return torch.as_tensor(value, device=device, dtype=torch.float32)
    def barrier():
        if device.type=='cuda':
            torch.cuda.synchronize(device)
    m = read(a.data/'manifest.json')
    verify((m['dataset'],m['schema'], m['grid_zyx']),('C04','flowscope.c04.volumes.v2',[64,96,192]),'C04 data')
    by_step = {f['step']: f for f in m['frames']}
    history = [by_step[step] for step in a.history]
    shifts = np.diff(a.history)
    intervals = np.diff([f['time_s'] for f in history])
    if min(shifts)<=0 or not (shifts==shifts[0]).all() or min(intervals)<=0 or not np.allclose(intervals,intervals[0]):
        raise ValueError('Expected four equally spaced and increasing C04 history frames')
    stride, dt, start = int(shifts[0]), round(float(intervals.mean()),12), a.history[-1]
    leads = sorted(set(a.leads))
    if min(leads)<1 or any(start+stride*i not in by_step for i in leads):
        raise ValueError('Requested physical leads must have archived C04 targets')
    grid = tuple(m['grid_zyx'])
    decoder, fm, identity, meta, normalizer = models(a.arm, device)
    if not 1 <= a.members <= len(meta['member_seeds']):
        raise ValueError('Member count must fit the registered seeds')
    seeds = meta['member_seeds'][:a.members]
    components, token = [0,1,2], [4,6,10]
    conditions = c04_conditions(m,dt)
    save(out/'conditions.json',conditions)
    origin = history[-1]['time_s']
    trace = dict(schema='flowscope.fm-trace.v1',dataset='C04',solver='Euler',
                 condition_sha256=sha(out/'conditions.json'), **identity,
                 history=[{k:f[k] for k in ('step','time_s','source_sha256')} for f in history],
                 target=dict(step=start+stride,time_s=origin+dt), member=0, seed=seeds[0],
                 token_zyx=token, components=components)
    known = [read_frame(a.data, f['step'], normalizer) for f in history]
    valid,solid = known[0][3:5]
    if any(not np.array_equal(f[3], valid) or not np.array_equal(f[4],solid) for f in known):
        raise ValueError('History mask changed')
    geometry,spacing = tensor(known[0][5])[None],known[0][6]
    barrier()
    begin = time.perf_counter()
    z0 = torch.stack([decoder.encode(tensor(f[1])[None],geometry)[0] for f in known])[None]
    b0 = tensor(np.stack([f[2] for f in known]))[None]
    barrier()
    encode_seconds = time.perf_counter()-begin
    del known
    def state_hash(t):
        return hashlib.sha256(t.float().cpu().contiguous().numpy().astype('<f4',copy=False).tobytes()).hexdigest()
    z_hashes = [state_hash(frame) for frame in z0[0]]
    fields = {lead:[] for lead in leads}
    records = []
    for m_id,seed in enumerate(seeds):
        z,b = z0,b0
        rng = torch.Generator(device=device).manual_seed(seed)
        for lead in range(1,max(leads)+1):
            barrier()
            clock = time.perf_counter()
            nz,nb = actual_step(fm,z,b,conditions,origin,lead,rng,token,components,trace if (m_id,lead)==(0,1) else None)
            z = torch.cat((z[:,1:],nz[:,None]),dim=1)
            b = torch.cat((b[:,1:],nb[:,None]),dim=1)
            if lead in leads:
                field = decoder.decode(nz,geometry,b=nb,spacing_zyx=spacing)
                phys,norm = [field[k][0].float().cpu().numpy() for k in ('phys_fields','norm_fields')]
                if not np.isfinite(phys[:,valid]).all():
                    raise ValueError('SI decoder overflow on valid fluid')
                fields[lead].append((phys,norm,nb[0].cpu().numpy()))
            barrier()
            records.append(dict(member=m_id, seed=seed, lead=lead, target_step=start+lead*stride,
                                time_s=origin+lead*dt, seconds=time.perf_counter()-clock,
                                z_sha256=state_hash(nz), b=nb[0].cpu().tolist()))
    barrier()
    elapsed = time.perf_counter()-begin
    save(out/'trace.json',trace)
    # Future truth becomes available only after all member trajectories and required decodes finish.
    for lead, predictions in fields.items():
        target = start+stride*lead
        frame = by_step[target]
        if not math.isclose(frame['time_s'],origin+lead*dt,abs_tol=1e-6):
            raise ValueError('Target timestamp mismatch')
        truth,norm,b_obs,target_valid,target_solid,_,_ = read_frame(a.data,target,normalizer)
        if not np.array_equal(target_valid,valid) or not np.array_equal(target_solid,solid):
            raise ValueError('Target geometry differs from history')
        z_obs = decoder.encode(tensor(norm)[None],geometry)
        dec_obs = decoder.decode(z_obs,geometry,b=tensor(b_obs)[None],spacing_zyx=spacing)['norm_fields'][0].cpu().numpy()
        phys,decoded_forecast,bs = [np.stack(col) for col in zip(*predictions)]
        evaluation = scores(dict(truth=truth,decoded_observed=dec_obs,decoded_forecast=decoded_forecast,
                                 b_observed=b_obs,b_forecast=bs,fluid_mask=valid,solid_mask=solid))
        save(out/f'evaluation-{target:04d}.json',dict(schema='flowscope.c04-qualitative-readouts.v1', start_step=start,
             target_step=target, start_time_s=origin, time_s=frame['time_s'], truth_source_sha256=frame['source_sha256'],
             interpretation='single C04 trajectory, descriptive only', **identity, **evaluation))
        slices(out,target,frame,start,phys.mean(axis=0,dtype=np.float64),valid,identity)
        if a.full:
            pred_meta = dict(prediction=phys.mean(axis=0),channels=list('uvwp'),units=['m/s','m/s','m/s','Pa'],
                             start_step=start,step=target,time_s=frame['time_s'],truth_source_sha256=frame['source_sha256'],
                             checkpoint_sha256=identity['checkpoint_sha256'], valid_mask=valid)
            np.savez(out/f'volume-{target:04d}.npz',**pred_meta,**{k.lower()+'_m':m['axes_m'][k] for k in 'XYZ'})
            np.savez(out/f'paired-{target:04d}.npz',truth=truth,decoded_observed=dec_obs,decoded_forecast=decoded_forecast,
                     b_observed=b_obs,b_forecast=bs,fluid_mask=valid,solid_mask=solid)
    clip = fm.conditions.clip_prompts
    clip_meta = clip.get_extra_state()
    embedding = clip_meta['features'][conditions['text_prompt']]
    report = dict(text_encoder='frozen OpenAI CLIP ViT-B/32', text_prompt=conditions['text_prompt'],
                  clip_checkpoint_sha256=clip_meta['model_sha256'], text_embedding_sha256=state_hash(embedding),
                  external_action_known=conditions['known_mask']['action_schedule'],
                  geometry_sha256=state_hash(geometry),
                  schema='flowscope.c04-rollout.v1',dataset='C04', **identity, history=trace['history'],
                  z_history_sha256=z_hashes, latent_hash_layout='float32 little-endian CZYX C-order', condition_sha256=trace['condition_sha256'],
                  issue_step=start, issue_time_s=origin, solver_step_stride=stride, model_dt_s=dt, nfe=fm.ode_steps,
                  source_sigma=fm.source_sigma, solver='Euler', history_mode='free', member_seeds=seeds, leads_decoded=leads,
                  precision='fp32 (native CUDA autocast if supported)' if device.type=='cuda' else 'fp32',
                  hardware=cpu_name() if device.type=='cpu' else torch.cuda.get_device_name(device),
                  device=str(device), threads=torch.get_num_threads(), torch_version=str(torch.__version__),
                  full_inference_seconds=elapsed, initial_history_encoding_seconds=encode_seconds,
                  timing_scope='all history encodes, per-member conditioning, Clean/KV, b-head, every NFE, required SI decodes and recording; excludes checkpoint/data load and future-truth scoring',
                  records=records, inference_script_sha256=sha(__file__), evaluation_script_sha256=sha(Path(__file__).with_name('evaluate_readouts.py')))
    save(out/'report.json',report)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--arm',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--history',type=int,nargs=4,default=[835,837,839,841])
    p.add_argument('--leads',type=int,nargs='+',default=[2,5])
    p.add_argument('--members',type=int,default=2)
    p.add_argument('--clip',type=Path,help='Local verified OpenAI ViT-B/32 checkpoint for previously unseen prompts')
    p.add_argument('--device',default='cpu')
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--full',action='store_true',help='Also write SI volumes and paired normalized fields for offline evaluation')
    args=p.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    if args.out.exists():
        p.error('Choose a new output directory')
    with TemporaryDirectory(dir=args.out.parent) as parent:
        output=Path(parent)/'run'
        output.mkdir()
        run(args,output)
        os.rename(output,args.out)

