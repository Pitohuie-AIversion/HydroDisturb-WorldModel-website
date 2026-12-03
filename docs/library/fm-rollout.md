# C04 的 G17 自由推演

第六章默认显示 G17 RMS-B 的第一段物理预测。四帧真实输入来自本网站归档的 835、837、839、841 步，时刻分别为 50.04、50.16、50.28、50.40 秒。模型从最后一帧起报。历史采样间隔为 0.12 秒，相当于两个归档求解步。首个目标是 843 步，物理时刻固定为 50.52 秒。在这一物理步内部，生成时间 τ 才从 0 走到 1。

| 记录 | RMS-B | RMS-A |
|---|---|---|
| Stage 1 场读出 | 矢量势经 Curl 得到速度 | 直接读出 |
| 第一段 FM 推演 | [四次真实调用](../data/fm-rollout/g17-rms-b/trace.json) | [四次真实调用](../data/fm-rollout/g17-rms-a/trace.json) |
| 输入、条件、模型、成员与每步结果 | [完整运行记录](../data/fm-rollout/g17-rms-b/report.json) | [完整运行记录](../data/fm-rollout/g17-rms-a/report.json) |
| 原训练程序独立复演 | [逐位核对](../data/fm-rollout/g17-rms-b/native-check.json) | [逐位核对](../data/fm-rollout/g17-rms-a/native-check.json) |
| 851 步的真值交叉读出 | [同轨迹误差](../data/fm-rollout/g17-rms-b/evaluation-0851.json) | [同轨迹误差](../data/fm-rollout/g17-rms-a/evaluation-0851.json) |

## 从归档到滚动预测

1. 按 SHA-256 校验四帧 64×96×192 的 u、v、w、p 原分辨率 SI 数据和掩膜。与第三、四章共用同一归档读取器、几何和归一化。每帧算出六维 b。冻结编码器把标准化后的四通道流场变成 256×8×12×24 的 z。
2. 每个成员、每个物理步从自己的四帧历史重新构造 Clean。每帧的条件前缀含文本、物理参数、时间、动作和流态五个槽。冻结的 OpenAI CLIP ViT-B/32 编码已知的圆柱和 Re 文本。C04 此次没有已知外部动作，动作槽按掩膜置空。流态使用本帧可见历史的六维背景统计和 z 的全局均值、RMS，提取末帧值与窗口内变化。每一步都以原始起报时刻判断外部条件是否已知。
3. 历史经因果注意力形成 Clean K/V，一次计算 b 头。抽取该成员的高斯噪声，初态取 zₜ + 0.05ε。原生模型保持训练登记的 4 次 Euler 调用。每次根据当前状态和 τ 重算 Query，读取同一组 K/V，预测速度并把状态向前推进 1/4。实录截取速度头的真实输入。Query 的隐藏宽度是 64，z 与速度各有 256 维，图中标明的是各向量的同编号分量。
4. 将新 z 与同一物理时刻的 b 同时写入该成员自己的四帧窗口。两个种子 9100、9101 各前进五个模型步。845 和 851 步由各分支配套的冻结解码器还原为 SI 场。第七章可以在相同位置、时刻、单位和色标上检查两个成员的平均物理场。
5. 驱动程序走完所有路径后才读取目标真值。OO 使用观测 z 和 b，FO 更换为预测 z，OF 更换为预测 b，FF 使用各成员配对预测的 z 和 b。每个组合都对同一个 CFD 真值评分。另由原训练仓库的原生 rollout_member 独立执行同一推演，逐步核对完整预测 z 的 FP32 字节和六项 b。

## 这个样本的数值

| 841→851，两个成员 | RMS-B | RMS-A |
|---|---:|---:|
| 两线程 CPU 全段推演实测（秒） | 23.85 | 23.87 |
| FF 速度向量 RMSE（m/s） | 0.16943 | 0.07473 |
| FF 压力 RMSE（Pa） | 6.72172 | 6.11325 |

时间包括四帧编码、条件/KV、两位成员各五步的全部 NFE、选定目标的 SI 解码及记录。目标对照和文件读取用时单独处理。该样本仅覆盖一个 C04 起报窗口，适合观察这次演化和分解误差。第六章另外保留八步教学算例，配音讲解可用它逐步介绍更新公式。

## 重现

在原 Flow3D 训练环境中设置 PYTHONPATH 到其 src 目录。将本网站附带的 run_fm_rollout.py、evaluate_readouts.py、export_reconstruction.py 和 check_fm_replay.py 放在同一个目录。使用匹配的 G17 候选目录、网站的 data 目录和本地官方 CLIP 权重。导出器核对 FM 训练协议、五个登记文件的源码摘要、训练缓存、冻结 Stage 1 和原训练权重摘要；原生 CLIP 编码器自行校验其权重。

```sh
python run_fm_rollout.py --arm /path/to/g17_matched_architecture/rms_b --data /path/to/data --clip /path/to/ViT-B-32.pt --out /path/to/new-rms-b --full
python check_fm_replay.py --arm /path/to/g17_matched_architecture/rms_b --data /path/to/data --clip /path/to/ViT-B-32.pt --folder /path/to/new-rms-b --out /path/to/new-rms-b/native-check.json
```

默认使用 CPU、两线程、两个登记种子。新目录接收运行报告、条件记录、首个成员首个物理步的 FM 记录以及两个目标的四通道中截面。传入 --full 还会保留两个目标的完整 SI 均值场，以及原始 CFD 真值、标准化解码场、配对统计和掩膜，便于离线复核。各展示记录保留历史/真值来源与模型检查点摘要。
