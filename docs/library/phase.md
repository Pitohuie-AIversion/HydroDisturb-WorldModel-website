# 稳态窗口的涡脱落相位

在同一物理时间轴上，比较 CFD 真值和一次自由滚动预测的有符号标量。可以用圆柱升力系数，也可以用同一固定位置的跨流向速度。正相位差表示预测滞后，负值表示预测超前。

## C04 归档覆盖

现有固定探针位于 (x, y, z) = (0.890625, 0.159375, −1.509375) m，取物理量 v（沿 +Y 的速度，m/s）。它对应原网格 Z=31、Y=56、X=79。复算脚本在九个有完整 FP32 体场的归档时刻校验文件摘要，并逐一比对该网格点的 v 值，九次均与原探针记录相等。表面受力积分所得的升力系数需另行提供。

归档覆盖 0 至 60 s，共 81 个时刻，最大间隔 2.04 s。源包选出的 50.04 至 53.04 s 是单周期展示段，包含 26 个采样点，间隔为 0.12 s。该段可辨认出一个完整的同向穿越间隔。页面保留真实曲线，稳态模型相位差留空。其余稀疏帧也保留在原始文件中。将这些帧插密不会增加观测周期或采样带宽。[原始 C04 探针](../assets/probe.json) · [归档时标与数据来源](../data/manifest.json) · [该段的相位审计](../data/c04-phase.json)

从网站离线包根目录可重新生成相同结果。Python 需要 NumPy。

```powershell
python scripts/score_steady_phase.py archive --data data --out c04-phase.json
```

## 导入模型时序

准备 CFD 与预测各自的 CSV，均使用 `time_s,value` 两列，时间单位为秒并严格递增。两份 CSV 在选择的窗口内需要具有逐一对应的采样时刻。文件可以覆盖更长区间。评估器只抽取窗口内已有样本，保持原时间轴。每个报告最多含 50000 个样本。

在同一目录创建配置 JSON。下面给出字段示例，祖先、轨迹、几何、稳态依据、位置和检查点摘要均需填入本次实验的实际值。

```json
{
  "ancestor": "CFD-run-17",
  "partition": "heldout_test",
  "window": {
    "start_s": 20, "end_s": 60, "steady_declared": true,
    "basis": "独立 CFD 记录中的稳态区间标识与选窗依据",
    "band_hz": [0.2, 0.7]
  },
  "truth": {
    "ancestor": "CFD-run-17", "trajectory_id": "CFD-run-17-branch-A",
    "geometry_id": "cylinder-A", "time_origin": "simulation_t0",
    "quantity": "crossflow_velocity", "unit": "m/s", "xyz_m": [0.9, 0.16, -1.5],
    "file": "truth.csv"
  },
  "prediction": {
    "ancestor": "CFD-run-17", "trajectory_id": "CFD-run-17-branch-A",
    "geometry_id": "cylinder-A", "time_origin": "simulation_t0",
    "quantity": "crossflow_velocity", "unit": "m/s", "xyz_m": [0.9, 0.16, -1.5],
    "rollout_mode": "free", "origin_s": 18,
    "checkpoint_sha256": "<替换为训练检查点的64位十六进制SHA-256>",
    "file": "forecast.csv"
  }
}
```

```powershell
python scripts/score_steady_phase.py compare config.json --out phase-report.json
```

第七章的稳态相位面板可导入生成的 `phase-report.json`。报告记录两份 CSV 的 SHA-256 和预测检查点标识。划分可写 `same_trajectory`、`development` 或 `heldout_test`。编制实验者需依据真实的训练、选模和最终测试清单填写来源及划分。程序检查标识一致性，划分的独立性由原实验记录证明。[下载评分脚本](../scripts/score_steady_phase.py)

速度探针统一使用 +Y 跨流向及指定米制位置。使用升力系数时，两端改填 `quantity="lift_coefficient"`、`unit="1"`、`xyz_m=null`，并填写相同的 `signal_definition`，指明受力物体、正轴及系数的归一化方式。

## 计算与判定

1. 先根据独立 CFD 依据选择稳态窗口和关注频带。起报时刻须早于或等于窗口起点。以该频带上限检查最大采样间隔，要求每周期至少 8 个采样点。归档审计为固定示例采用 1/6 至 2/3 Hz 的检查频带。时间采样门槛不能代替数据采集端的抗混叠滤波。若原信号含有超过采样带宽的能量，应改用更密集的原始输出或先按采集协议滤波再抽样。
2. 对两组信号分别取窗口内第 5 和第 95 百分位的中点作为穿越水平。相邻样本从下方上穿该水平时，在线性区间内确定交点物理时刻。两个相邻上穿点之间计一个完整周期。两组均须至少有 4 个完整周期，所有逐周期频率都需落在预设频带。
3. 检查周期与各周期峰峰值的变异系数，阈值分别为 10% 与 20%。两组中位周期差超过真值周期的 5% 时，报告其频率差异，保留相位误差空值。这些数值是此展示评分器的固定判据，可连同原时序复算。
4. 把各预测完整周期的起点放入真值相邻上穿点之间，按该真值周期的实际时长换算相位。至少需要 4 个被真值完整周期包裹的预测起点。对相位差作圆平均，圆集中度至少为 0.90 才输出结果。最后把角度映射到 [−180°, 180°)，等效时间差为相位差除以 360° 再乘真值中位周期。这个结果描述模一个周期的相对相位，整周期迟滞需另用时标或起始事件核对。
5. 选窗、采样、周期或配对任一条件不足时，`status` 为 `insufficient`，报告保留曲线、周期计数和失败原因。此时 `score` 为空，页面不会把它绘成零相位误差。

