# 配对条件实验

第七章可以读取文本消融或配对 CFD 干预实验的结果。每份报告对应一个起报窗口和一个目标时刻。浏览器在本机读取文件，显示两组的速度、压力误差和条件对照结果。

## 生成报告

用同一组物理坐标对齐两组模型预报与 CFD 场。在 NPZ 中存入下表各字段，字段名区分大小写。运行脚本需要 Python 3.11 或更新版本和 NumPy。

| NPZ 字段 | 内容 |
| --- | --- |
| `truth_a`、`truth_b`、`prediction_a`、`prediction_b` | 四个浮点张量，形状均为 `[4,Z,Y,X]`，通道依次为 u、v、w、p，分别以 m/s、m/s、m/s、Pa 表示。集合点预报应先对每个成员解码到 SI，再取物理场均值。 |
| `z_m`、`y_m`、`x_m` | 共用三条物理坐标轴，单位为米，严格递增。导出者应核实原分支坐标与目标时刻逐项一致。 |
| `fluid_mask` | 两组共同的有效流体区域，布尔数组 `[Z,Y,X]`。 |
| `metadata` | 含 JSON 字符串的 NumPy 标量，结构见下表。 |

`metadata` 包含 `experiment`（`text` 或 `action`）、`channels=["u","v","w","p"]`、`units=["m/s","m/s","m/s","Pa"]` 以及恰好两条 `branches` 记录。摘要均使用原实验文件或同一规范序列化记录的 SHA-256，小写十六进制。划分和祖先身份由原实验提供。

| 两组记录中的字段 | 含义 |
| --- | --- |
| `history` | 同一分叉前历史，按时间顺序存四条 `{"step": 整数, "source_sha256": 摘要}`。 |
| `start_step`、`target_step`、`target_time_s` | 起报步为历史末步，两组共用未来步与物理时刻。 |
| `ancestor`、`partition`、`split_sha256` | 同一轨迹祖先与划分，开发祖先记 `development`，最终新测试祖先记 `heldout_test`。另须在训练侧核实族间独立性。 |
| `Re`、`numeric_condition_sha256`、`geometry_sha256` | 雷诺数、共用数值工况记录和几何标识。数值工况摘要覆盖除受试动作以外的固定条件。 |
| `structure_sha256`、`seed`、`text_slot`、`text` | 模型结构、共用整数种子、文本槽标识及其实际输入。 |
| `action_sha256`、`checkpoint_sha256`、`truth_source_sha256` | 动作记录、模型权重和目标 CFD 原文件摘要。 |

文本实验的 A 组用空字符串，B 组用预先约定的 Re 模板。两组行动、真值、模型结构和预算保持相同，并提供同一个 `training_budget_sha256`。得分为 A、B 各自的 RMSE；两者之差为这一窗口内的文本增益，正值表示模板误差较小。

动作实验固定权重、文本、Re 与分叉前历史。两组的动作记录和 CFD 来源必须不同。速度响应误差为预测的三维速度差与真实速度差之差的向量 RMSE，压力响应误差按标量计算。页面另列出真实 CFD 响应的均方根，便于判断误差相对于干预信号的大小。

```powershell
python scripts/score_condition_pairs.py branches.npz --out condition-report.json
```

在第七章「条件对照」选择生成的 JSON。报告保存输入文件摘要与两组运行标识，可信度取决于提供的原始实验记录。[下载复算脚本](../scripts/score_condition_pairs.py)
