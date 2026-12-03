"""Independently compare the exported z/b path against Flow3D's uninstrumented native rollout."""
import argparse
from pathlib import Path

import numpy as np
import torch

from run_fm_rollout import models, read, read_frame, save, sha


@torch.inference_mode()
def check(arm, data, folder, clip, out):
    import hashlib
    import os
    os.environ['FLOW3D_CLIP_WEIGHTS'] = str(clip.resolve(strict=True))
    report = read(folder/'report.json')
    decoder, fm, identity, _, normalizer = models(arm, torch.device('cpu'))
    for key in ['stage1_sha256','checkpoint_sha256','training_protocol_sha256','cache_manifest_sha256']:
        assert report[key]==identity[key], key
    assert report['device']=='cpu' and report['precision']=='fp32'
    torch.set_num_threads(report['threads'])
    torch.set_num_interop_threads(1)
    frames = [read_frame(data,h['step'],normalizer) for h in report['history']]
    geometry = torch.from_numpy(frames[0][5])[None]
    z0 = torch.stack([decoder.encode(torch.from_numpy(f[1])[None],geometry)[0] for f in frames])
    b0 = torch.from_numpy(np.stack([f[2] for f in frames]))
    conditions=read(folder/'conditions.json')
    assert sha(folder/'conditions.json')==report['condition_sha256']
    def z_hash(z):
        return hashlib.sha256(z.contiguous().numpy().astype('<f4',copy=False).tobytes()).hexdigest()
    assert [z_hash(z) for z in z0]==report['z_history_sha256']
    checked=0
    for member,seed in enumerate(report['member_seeds']):
        steps = [v for v in report['records'] if v['member']==member]
        z,b = fm.rollout_member(z0,b0,conditions,report['issue_time_s'],len(steps),seed=seed)
        for i,(z1,b1,row) in enumerate(zip(z,b,steps,strict=True)):
            assert row['lead']==i+1 and row['seed']==seed
            assert z_hash(z1)==row['z_sha256'], (member,i+1)
            np.testing.assert_array_equal(b1.numpy(),row['b'])
            checked+=1
    save(out, dict(schema='flowscope.c04-fm-native-replay.v1', report_sha256=sha(folder/'report.json'),
                   trace_sha256=sha(folder/'trace.json'), check_script_sha256=sha(__file__),
                   frozen_encoder_sha256=identity['stage1_sha256'], forecaster_sha256=identity['checkpoint_sha256'],
                   native_method='FlowMatchingForecaster.rollout_member (unmodified native sample_step and integrate)',
                   paired_member_steps_checked=checked, initial_z_and_predicted_z_matching='bitwise SHA-256 FP32 CZYX',
                   predicted_b_matching='all six FP32 values exactly equal; all leads and seeds'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('arm','data','folder','clip','out'):
        p.add_argument('--'+name,required=True,type=Path)
    check(**vars(p.parse_args()))

