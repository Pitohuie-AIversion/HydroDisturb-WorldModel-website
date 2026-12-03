# 导入真实潜空间

在冻结 Encoder 的评估模式下，用与训练一致的四场归一化和几何输入运行 C04 一帧。在推理端保存同次运行得到的 `z_clean` 及其身份字段。以下片段假定 `z_clean` 已转成 CPU NumPy 数组，`frame` 来自对应的 C04 manifest，`encoder_sha256` 来自加载的 checkpoint。

```python
np.savez(
    "encoder_cache.npz",
    z_clean=z_clean,  # CPU NumPy 数组，形状 (256, 8, 12, 24)
    step=frame["step"],
    time_s=frame["time_s"],
    source_sha256=frame["source_sha256"],
    checkpoint_sha256=encoder_sha256,
    training_noise=False,
    normalization=normalization_from_run_config,
    head=head_from_run_config,
)
```

从本次训练配置读取 `normalization`（`groupnorm`、`per_token_no_affine` 或消融 `off_ablation`）和 `head`（`Head-A` 或 `Head-B`）。各候选应独立运行并导出激活。通道在第一轴，后三轴依次为展向、横流和流向。训练端存在批次或时间轴时，应显式选出目标样本和时刻再导出。

```powershell
python scripts/export_latent.py --cache encoder_cache.npz --checkpoint frozen.pt --out encoder_cache.fslat
```

在第三章选择「导入同帧 z_clean 缓存」，可同时选择同一 CFD 帧的多个文件。四个表格单元格分别读取对应缓存中同一 Token、同一通道的激活。切换单元格可查看该组合的特征图、来源步号与 checkpoint 摘要。各候选的特征基由各自训练得到，单通道数值不能直接用来排名。用「清空对照」更换物理帧或返回教学模式。网页按会话保留数据，刷新时清除。

导出器用 checkpoint 文件字节计算 SHA-256 并核对 NPZ 里的来源标识。页面核对 C04 帧身份、形状、时间、无训练噪声标记及 FP32 载荷 SHA-256。旧 NPZ 的 `rmsnorm="per_token_no_affine"` 和 `"off_ablation"` 仍可导出。旧版 FSLAT 没有 head 字段，会显示“表征头未知”，与四组有身份的结果分开。

单文件容器由八字节签名 `FSLAT2\r\n`、四字节 little-endian JSON 长度、用空格对齐到四字节的 UTF-8 JSON 头和 589,824 个 little-endian FP32 标量组成。每个元素的线性偏移为 `((c * 8 + z) * 12 + y) * 24 + x`。旁路 b 使用归档中同一 C04 帧的独立物理统计。

## 独立开发祖先选模报告

在带有训练记录的环境中，按同一预算在相同开发祖先上计算各候选的四场重构与十步自由滚动指标。第三章可导入 UTF-8 JSON（不超过 1 MiB）。每个文件包含同一次对照已取得的全部候选记录，可先查看部分组合。导入器核对记录间的一致性；报告中的实验设计、数据划分来源和数值仍须由训练端负责。

| 字段 | 内容 |
| --- | --- |
| `schema` | `flowscope.stage1-selection.v1` |
| `split` | 对象，`train`、`development`、`test` 各自为唯一祖先 ID 字符串数组，各划分互不相交。测试祖先待采集时 `test` 可为空。ID 对应祖先族，同一祖先的分叉共享 ID。 |
| `horizon`、`rollout_mode` | 整数 `10` 与字符串 `free` |
| `reconstruction_metric`、`rollout10_metric` | 两项共用的指标名称，注明量纲、通道与聚合口径 |
| `candidates` | 一至四个候选对象。每项写 `normalization`、`head`、`checkpoint_sha256`、各候选共用的 `budget_id` 及只含训练祖先的 `probe_fit_ancestors` 数组。 |
| `candidates[].development` | 每个开发祖先对应一条 `{ancestor, reconstruction, rollout10}` 记录，后两项为该祖先的有限数值。 |
| `selected_candidate` | 可选。例如 `{"normalization":"groupnorm","head":"Head-B"}` 指定最终选用的组合。每个组合在候选表中只登记一次，多个组合可以来自同一个 checkpoint。 |
| `selected_checkpoint_sha256` | 可选。与 `selected_candidate` 同时填写时，摘要须与该组合相符。旧报告仅有摘要时，唯一匹配即可确定选中项。若多个组合共用该摘要，页面显示候选尚未明确。 |

表格逐祖先显示原报告数值，并把报告的 checkpoint SHA-256 与本次会话已导入的同组合 FSLAT 元数据比对。需要核对实际权重时，使用导出器对原 checkpoint 文件进行核验。
