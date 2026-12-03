# 把模型的一次 FM 预测带到第六章

第六章默认载入 G17 RMS-B 的四次实测调用，也可切换至 RMS-A。要查看自己的运行，点击「导入推理记录」。页面读取本机 JSON，按记录所用的 NFE 重放一次物理预测。横轴是生成进度 τ。三个分量按钮使用记录里的特征编号。每步可查看输入状态、该次前向得到的 Query 特征、速度以及 Euler 落点。统计头的四个均值和两个尺度属于同一个未来物理时刻。配套的八步讲解对应教学算例。

## 在已有推理工程中采集

将[记录模块](../scripts/export_fm_trace.py)放在推理脚本同目录。加载实际 Stage 1 与 Stage 2 检查点，以评估模式运行。传入这次推理所用的四帧历史、条件、噪声以及模型的三个函数。采集完成会返回这次推理的完整预测 z 与 b，可按原有流程送往冻结解码器或 FIFO。

```python
from export_fm_trace import record_step

with torch.inference_mode():
    z_hat, b_hat = record_step(
        "one-forecast.json", z_history=z_hist, b_history=b_hist,
        epsilon=member_noise, sigma0=sigma0, conditions=known_conditions,
        encode_clean=build_history_kv, predict_b=run_statistics_head,
        query_velocity=run_query_and_velocity, nfe=4, member=0,
        stage1_file=loaded_stage1_path, stage2_file=loaded_stage2_path,
        condition_file=known_condition_record_path,
        manifest_file=c04_manifest_path, history_steps=actual_history_steps,
        target_step=target_solver_step, target_time_s=target_physical_seconds,
        token_zyx=(4, 6, 8), components=(0, 1, 2),
    )
```

`build_history_kv(z_hist, b_hist, conditions)` 只调用一次。其返回值供统计头和后续各次 Query 共用。`run_statistics_head(z_hist, b_hist, conditions, kv)` 返回 `[1,6]`。`run_query_and_velocity(z, tau, conditions, kv)` 在该时刻做一次真实前向，取出速度头输入的空间 Token 表示和该头输出的向量场。速度为 `[1,2304,256]`，Query 为 `[1,2304,隐藏宽度]`。三个选定通道须在两者的宽度范围内。G17 模型的 Query 宽度为 64。如模型合并了条件前缀，适配函数先取出 2304 个空间 Token。输入布局是 `z_hist[1,4,2304,256]`、`b_hist[1,4,6]`，ZYX 扫描顺序，X 最快。物理时刻与归一化生成时间 τ 分开记录，积分用 FP32 累加。可在模型前向内部使用训练工程所用的精度。

模块对传入的两个权重文件及已知条件文件计算 SHA-256。四帧档案必须是本次推理的输入。为了重现，留存原权重、条件文件和噪声种子或原噪声。上面的函数名是适配位置，应绑定到自己的模型实现。

## JSON 对应关系

| 字段 | 内容 |
| --- | --- |
| `schema, dataset, solver` | `flowscope.fm-trace.v1`、`C04`、`Euler` |
| `stage1_sha256, checkpoint_sha256, condition_sha256` | 本次冻结表征权重、Stage 2 权重和起报条件的摘要 |
| `history, target` | 四个依时间排序的 `{step,time_s,source_sha256}`，及未来 `{step,time_s}`。时刻以秒计 |
| `token_zyx, components, member` | 空间 Token 下标、三个不同的特征下标和成员编号，均从 0 起 |
| `last_z, sigma0, epsilon` | 历史末状态、噪声尺度和固定噪声的三个选定分量，用于复核含噪起点 |
| `calls` | 每次向量场前向一项。记录 `tau,next_tau,z,query,velocity,next_z`。各向量的顺序与 `components` 相同 |
| `predicted_b` | `[μu,μv,μw,μp,σuvw,σp]`。速度三分量共用尺度，压力尺度单独预测 |

浏览器核验四帧时间与源文件哈希、起点、每步衔接、Euler 更新、τ 终点及正尺度。权重和条件的摘要用于追溯，需要持有原文件才能复核其身份。回放来自导入文件，浏览器中没有加载权重或重新计算 Transformer。
