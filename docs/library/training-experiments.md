# G22、G23、G24 开发实验

第七章“受控实验”展示两条公开 CFD 开发轨迹上的训练及推演对照。Re 40 000、Re 500 000 各来自一条祖先轨迹，每条用三个相关起点。独立最终测试的 Re 100 000 保持封存。

| 实验 | 变化项 | 保持一致的量 | 可查看的观测 |
| --- | --- | --- | --- |
| G22 | 单步末端监督，或将预测 z、b 断梯度回填再做第二步末端监督 | 初值、540 个窗口、每窗一个目标、270 次更新及同一组编解码权重 | 全场、首层近壁和法向速度误差，以及压力误差 |
| G23 | 空文本与固定 Re 模板 | 初始化、五个条件槽、数值输入、训练日程、90 个窗口和 270 次更新 | 同轨迹同起点的四项 RMSE；模板臂复用已绑定的 G20 检查点 |
| G24 | 末帧保持、两帧 SI 外推、Δz、Mode-Res 及 FM 的 NFE 1/2/4 | 同一起点、同一设备，FM 三种设置共享检查点和四个成员种子 | H1 至 H10 的点预测 RMSE、速度 ES、压力 CRPS，完整 H10 的计时样本 |

G22、G23 提供原生 H10 和统一对流时间步的 H5/H10。统一步长为 0.07926 CTU。时间插值只用于起报可见的历史，目标使用归档原帧。G24 的 M 为成员数，NFE 为每个成员每个物理步的速度场调用次数；H10、M=4、NFE=4 对应 160 次成员级调用。

## 可复核的数值

以 Re 40 000 的原生 H10 为例，G22 单步和两步回灌的速度 RMSE 分别为 0.028123 与 0.028358 m/s。G23 的 Re 模板和空文本分别为 0.28073 与 0.28590 m/s。G24 四成员 FM 采用 NFE 1、2、4 时，完整十步请求的实耗中位数分别为 2.617、2.647、2.674 s。计时包含从已在内存中的 SI 历史起报、编码、推演、各成员解码及 SI 场回传，排除文件读取、模型载入、冷启动和真值计分。

`public/data/training-experiments.json` 保留各起点的 SI 评分、起报和目标身份摘要、实测时间、权重及方案摘要。导出记录支持复算报告的汇总统计；单个物理场的原始误差需使用训练端 CFD 真值和该次预测的物理场重新评分。G22/G23 的指标顺序见 `matched_metrics`，G24 的顺序见 `budget_metrics`。跨起点的 RMSE 为三个起点 RMSE 平方均值再开方；G24 的 ES/CRPS 取逐起点算术平均，实耗中位数取该工况每种方法全部九次计时。集合评分和确定性基线使用同一流体掩码；M=1 时 ES 与 CRPS 退化为相应的绝对误差评分。

## 从训练归档重建

任取一个目录作为 `EXPERIMENT_ROOT`，在下面按原实验名放置三个子目录，各含 `development.json`；G22 和 G24 配套 `study_design.json`，G23 配套 `protocol.json`。以下命令只读取六个原始文件。

```sh
python scripts/export_training_experiments.py EXPERIMENT_ROOT --out public/data/training-experiments.json
```

脚本重新验证每个报告绑定的登记方案、训练摘要、各设置和跨实验检查点，在写入前逐项核对公开成绩的复算值。公开文件仅摘录对比所需的字段。JSON 中记录完整 SHA-256，可按下表定位原始报告。

| 报告 | SHA-256 |
| --- | --- |
| g22_mode_res_feedback/development.json | `37786cc4613227dd0428ca0c6f6c1513057ad7d08d0116c5fa19ba4764ccdb6a` |
| g23_matched_clip_text/development.json | `f0953aa4246c4701f0992e6226eccaf9223f28bfcb43855771b7f5f687fe83a1` |
| g24_inference_budget/development.json | `a71592d0039bc2624bb112e5f37caf6bcd612bff07a7fc60f36ac0e55c2154c2` |

## 两页连线的证据

第七章“原图逐边核查”按用户的 V1.3.2 原图 81 + 12 条连接检索。每条保留边 ID、原图节点、源到目标方向、G15 早期检查、G21 汇入的后续评测和证据文件指纹。每条的证据状态仅说明该环节在注明范围内达到的程度。四条目标待验证，分别为独立最终确认和三条涉及真实配对动作响应的连线。

```sh
python scripts/export_architecture_conformance.py DRAWING.drawio g15_architecture_strict/dataflow.json g21_stage2_horizon_noise/architecture_evidence.json --out public/data/architecture-conformance.json
```

导出器先将两个归档逐项绑定到用户原图 SHA-256，再比较两页每条连线的 ID、端点方向和出现次数。索引排除了另版工程图单列的 45 条记录。核对证据时使用导出内的模型相对文件名和完整 SHA-256。

