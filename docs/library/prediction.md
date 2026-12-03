# 第七章的模拟预测与模型输出

自由探索默认比较 C04 的真实尾流与教学模拟的中央 Z=32 切片。模拟根据 step 835（50.04 s）构造固定的三维输运速度。尾流的流向输运速度取来流的 0.68 倍，横流、展向分别取起始流场对应分量的 0.2 倍，圆柱近旁与外侧边界平滑过渡到静止。沿该速度场用中点法反向回溯，再三线性插值起始帧的 u、v、w、p；压力在这个教学近似中也随流输运。右侧可下载 H=10 的模拟三维场，四通道各有 64 × 96 × 192 个体素。

比较从第一个归档未来步 step 837 打开。瞬态 H 可取 10、20、45，长轨迹 H 可取 50、100。k 可调到区间内任意一步。只有目标时刻和真值归档一致时，才显示两条剖线、逐点绝对误差和切片有效网格的 RMSE。模拟对照使用当前显示采样网格。目标步缺档时，左侧显示前一归档时间，右侧仍显示目标时间。

模拟在 k=0 至 100 共生成 101 个时刻，间隔 0.06 s，其中 28 个有同一时刻的真值归档。[模拟数据清单](../data/simulated-rollout/manifest.json) 记录各切片的来源、单位、尺寸、时刻和校验值。每帧以 gzip 压缩，解压为小端 float32，轴序 [通道,Y,X]，无效体素为 NaN。[H=10 的三维 NPZ](../data/simulated-rollout/step-0845-volume.npz) 同时包含四通道、三轴坐标、有效掩码和起始归档标识。在展示工程目录运行 `python scripts/generate_simulated_rollout.py` 可重建数据，需要 NumPy 和 SciPy。

## 导入已训练模型的预测切片

在训练环境离线解码模型输出，使用同一次推理导出的潜状态和六维统计恢复物理单位。将一帧预测保存为 NPZ，再生成场景 07 可读取的 JSON。工具会读取 checkpoint 字节计算 SHA-256。

| NPZ 字段 | 约定 |
| --- | --- |
| `prediction` | 浮点数组 `[4,64,96,192]`，按通道、展向、横流、流向存储 |
| `channels`、`units` | 字符串数组 `["u","v","w","p"]` 和 `["m/s","m/s","m/s","Pa"]`，其中 v 为横流、w 为展向 |
| `x_m`、`y_m`、`z_m` | 分别为 192 个流向、96 个横流和 64 个展向体素中心坐标，对应 C04 源数组 `x`、`z_cross`、`y_span` |
| `start_step`、`step`、`time_s` | 两个整数标量和一个物理时间标量。本演示使用 step 835 为起点，H=10/20/45/50/100 的目标步依次为 845/855/880/885/935 |
| `valid_mask` | 可选布尔数组 `[64,96,192]`。提供时逐点与归档有效域对齐 |
| `checkpoint_sha256`、`truth_source_sha256` | 可选字符串标量。提供时分别与 checkpoint 文件和归档的原始帧标识核对 |

从展示项目目录运行以下命令，路径换成训练运行生成的文件。

```powershell
python scripts/export_prediction.py --prediction forecast_845.npz --checkpoint model.pt --channel u --out forecast_845_u.json
```

在「未来恢复与滚动」中选择「导入模型预测切片」。工具核对网格坐标、通道、单位、全分辨率有效域和物理时标后导出 z=32 的 YX 切片。视图采用同一相机与固定色标对照真值和预测，且只对该切片有效体素计算 RMSE。误差视图显示绝对误差，单位随通道切换。

## 复算三维配对读出

第七章的“四组配对读出”使用完整三维场。脚本将冻结解码器给出的归一化四场与两种 b 交叉配对，恢复 SI 单位。OO 配真实结构、真实统计，FO 配预测结构、真实统计，OF 配真实结构、预测统计，FF 同时使用两项预测。各组共享真值、几何、时刻和评价掩码。只有自由滚动 FF 计入端到端成绩，不能将其余三组的分差相加。

内置的 C04 示例使用 step 845 真值与从 step 835 输运得到的模拟场。两场各自逐帧归一化，其四通道归一化场代替模型解码器输出。OO 因此只含恒等读回的舍入误差。可从完整离线文件夹复算此例，所需环境为 Python 3.11+ 和 NumPy。

```powershell
python scripts/evaluate_readouts.py --demo-c04 data --out paired-c04-h10.json
```

### 接入实际模型

在同一目标时刻，用同一份冻结解码器、几何和离散 Curl 分别恢复观测 z 与预测 z 的三维归一化速度，连同各自的归一化压力保存。由观测/预测 b 完成的 SI 恢复留给评估脚本。每个成员保留完整四场。用 `numpy.savez` 生成以下数组，不使用 pickle。

| NPZ 字段 | 形状和含义 |
|---|---|
| truth | [4,Z,Y,X]，原始 CFD 的 u,v,w,p，单位为 m/s,m/s,m/s,Pa |
| decoded_observed | [4,Z,Y,X]，冻结解码器对观测 z 的归一化读出 |
| decoded_forecast | [M,4,Z,Y,X]，冻结解码器对每个预测 z 的归一化读出。单成员保留大小为 1 的成员轴 |
| b_observed、b_forecast | [6] 与 [M,6]，依次为四个均值、共享速度尺度与独立压力尺度 |
| fluid_mask、solid_mask | 两个 [Z,Y,X] 布尔数组，分别标记有真值的流体及固体。近壁首层取与固体共享一个网格面的有效流体格 |
| metadata | 标量 UTF-8 JSON 字符串，可用 `np.array(json.dumps(meta))` 写入 |

metadata 中写入 `schema="flowscope.normalized-readouts.v1"`、`channels=["u","v","w","p"]`、`units=["m/s","m/s","m/s","Pa"]`、`axes="CZYX"`。标明 ancestor、grid_id、geometry_id、method、history_mode（free 或 reset）、history_steps（起报四步的有序步号）、start_step、target_step、start_time_s、time_s。提供同一次导出的 checkpoint_sha256、decoder_sha256、split_sha256 和 truth_source_sha256。模型、解码器和划分文件的 SHA-256 在命令执行时核对；原始真值来源摘要随报告保留。

划分 JSON 包含三个互斥的祖先名数组 train、development、test。报告的 partition 可取 development、historical_g3 或 test。前两者显示为开发或历史对照；锁定最终模型后，在划分 JSON 的 locked_checkpoint_sha256 写入其摘要，随后才导出新留出祖先的 test 报告。若有多种基线，分别记录其实际划分和冻结身份。

如同一试验同时锁定多个检查点，使用 locked_checkpoints_sha256 数组记录所有已锁定摘要，然后在各对照运行中使用同一份划分文件。用于 Mode-Res 一步/两步训练对照时，可在 metadata.training 提供 method（Mode-Res）、feedback_steps（1 或 2）、recipe_sha256（除回填步数外的训练配置和数据身份）、updates、examples_per_update 以及 seed。两步训练另须声明 detach_after_first 为 true。页面检查两份报告的预算、配置和执行条件是否匹配，再标出可比的对照。

如测过整段耗时，在 metadata 的 cost 写入 hardware、precision、integrator、seed、nfe（每个成员每个物理步的调用数）、seconds，以及 `includes_cache_and_required_decode=true`。计时从起报历史缓存开始，直到整段所需的解码结束。缺少完整计时时把 cost 置为 null。评估脚本自身的读盘、打分耗时不会当作推理耗时。

```powershell
python scripts/evaluate_readouts.py --input model-fields.npz --split split.json --decoder frozen-decoder.pt --checkpoint dynamics.pt --out paired-report.json
```

可在页内一次导入多份报告。同一祖先、划分、几何、真值与起报历史的记录可并列查看。对照重置历史与自由滚动时须匹配目标时刻和模型。比较 NFE=1/2/4 时须固定权重、硬件、精度、Euler 积分器、成员数与种子。分数先逐成员还原 SI，再用成员均值计算速度向量 RMSE、压力 RMSE 及近壁速度向量 RMSE。M 大于 1 时另算等权经验集合的速度能量评分与压力 CRPS。

### 按祖先与预测时距合并多个起报

在第七章选定一个 H，导入同一留出祖先多个起报的报告，再从“配对读出结果”选一份。顶部五项指标对应所选起报。“留出祖先 · 多起报汇总”合并同一运行配置的自由滚动 FF 结果。展开明细可见实际纳入的起报步和各自的有效格点数。一个祖先的多个窗口可能重叠，仍计为一个祖先。

合并要求祖先、时距步数和物理时长、四帧历史的相对步距、网格、几何、固体掩码、训练划分、冻结解码器、预测模型、训练配置、成员数与运行配置相同。在每份 NPZ 的 metadata 写明 `trajectory_id`。独立采集的单条轨迹可填写该轨迹的标识，同源分叉时使用各自分支的标识。祖先级汇总列出分支名称与数量。各分支可有相同起报步号，按“分支名 + 起报步”区分。若在相同物理时刻复用了同一 CFD 真值来源，且掩码和 FF 读数一致，则只计一次。对于同轨同一起报或共享目标仍出现证据冲突的观测，页面列出并剔除。重复导入同一输入摘要但评分不同会拒绝该批次，保留上次已载入的报告。

速度和压力按各窗口流体格点数加权合并误差平方，再开根号。近壁速度只按有近壁数据的格点加权。集合能量评分和压力 CRPS 按流体格点数加权取均值。所有窗口均无近壁格点或只有一个集合成员时，对应的缺项显示为“—”。

多起报评估使用同一份协议 JSON。写入 `schema="flowscope.evaluation-protocol.v1"`、hardware、precision、integrator、seed、nfe，以及本次推理和评估共用的其他配置（例如噪声强度）。将文件的 SHA-256 写入各 NPZ 的 metadata.evaluation_protocol_sha256，导出报告时追加 `--protocol protocol.json`。脚本会核对摘要，若同时有 cost 也会核对这五个运行字段。未测耗时可以保留 `cost=null`。缺少分支标识或可核对协议的旧报告仍可查看单次起报结果与同一起点的对照。旧版计时字段无法唯一识别实验协议，故只用于原有单次报告。
