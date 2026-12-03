const root = document.querySelector('#flowchart-bridge');

const chapters = {
  wake: {
    index: '01 / DATA',
    architecture: 'ARCHITECTURE BLOCK 01',
    title: '三维数据与多模态条件源',
    description: 'C04 提供真实的四场与几何。场景文本、边界条件、目标时距和动作计划分别记录来源、单位及其在起报时是否已知。',
    chain: ['CFD 网格 + 几何 + 统一条件记录', 'QC 与祖先划分', '逐帧 Masked Normalizer', '归一化四场 + b[6]'],
    nodes: [
      ['01', '三维 CFD 四场', 'u · v · w · p · SI 物理量', 'blue'],
      ['02', '规则网格', '[B,T,4,64,96,192] · dx / dy / dz', 'blue'],
      ['03', '几何 G', 'Mask · SDF/D · 圆柱边界 · geometry_id', 'green'],
      ['04', '文本与物理条件', '场景 · Re · U∞ · ν · ρ · BC', 'gold'],
      ['05', '时间与动作', 't · Δt_phys · Δt* · H · a(t)', 'gold'],
      ['06', '统一条件记录', '来源 · 单位 · 已知性 · 有效性', 'green'],
      ['07', 'QC 与轨迹族', '独立祖先留出 · 同源分叉同组 · G1 同轨留出时段另报', 'green']
    ],
    details: [
      ['Masked Normalizer', '逐帧按 Mask 归一化，速度共享 σuvw，压力独立 σp。'],
      ['六维统计旁路 b', 'μu · μv · μw · μp · σuvw · σp，随帧进入冻结缓存。'],
      ['真实数据锚点', 'C04 · 64×96×192 · 0→60 s · 81 个归档时刻。']
    ],
    metrics: [['数据集', 'C04'], ['物理场', '4 channels'], ['网格', '64 × 96 × 192'], ['条件记录', '统一 CondRecord']],
    note: '原图列出的实测对照为 A830/A842（GroupNorm + Head-A）与确定性 Mode-Res。Curl、无仿射 RMSNorm、CLIP 和条件 FM 属于待验证的候选路线。'
  },
  encoder: {
    index: '02 / STAGE 1 · ENCODE',
    architecture: 'ARCHITECTURE BLOCK 02 · ENCODER',
    title: 'Stage 1 · 3D DC-AE 与 Spatial Transformer',
    description: '按架构图展开归一化、旁路统计、卷积压缩、空间 Token、Transformer 和 z_clean。',
    chain: ['Normalizer + G + SDF', '3D DC-AE', '2304 × 256 Token', 'Spatial Transformer', 'z_clean'],
    nodes: [
      ['01', 'Masked Normalizer', '四场按 Mask 归一化 · b 旁路六维统计', 'green'],
      ['02', '输入拼接', '四场 + Mask + SDF · 6 channels', 'blue'],
      ['03', '3D DC-AE Encoder', '6 → 32 → 64 → 128 → 256 · f8', 'blue'],
      ['04', '空间 Token', '2304 × 256 · ZYX 位置编码', 'blue'],
      ['05', 'Spatial Transformer', '×1 · 8 Heads · Pre-LN · FFN 256→1024→256', 'gold'],
      ['06', 'z_clean', '[B,T,256,8,12,24] · 无仿射 RMSNorm', 'green'],
      ['07', 'Head-A / Head-B', 'GroupNorm 与候选表征并列对照', 'gold']
    ],
    details: [
      ['统计旁路 b', 'Normalizer 同步生成 μu、μv、μw、μp、σuvw、σp。'],
      ['候选表征', '无仿射 RMSNorm 和 GroupNorm 各自与 Head-A、Head-B 交叉对照。A830/A842 使用 GroupNorm + Head-A。'],
      ['空间对应', '2304 个 Token 保持 ZYX 空间位置，后续解码仍可回到物理网格。']
    ],
    metrics: [['潜空间', '256 × 8 × 12 × 24'], ['Token', '2304 × 256'], ['压缩比', 'f8'], ['阶段', 'Stage 1']],
    note: 'Stage 1 的 Encoder、z_clean、Decoder 和 Readout 共同构成架构图中的第一阶段，网页第 2 至第 4 章分别展开。'
  },
  latent: {
    index: '03 / BRIDGE',
    architecture: 'ARCHITECTURE BLOCK 03 · FREEZE + CACHE',
    title: 'Stage 1 · 验收、冻结与潜变量缓存',
    description: '把独立祖先选模、冻结版本、统计旁路和缓存准入做成一条可核验链。',
    chain: ['候选 z_clean + Stage 1 重构与物理监督', '开发祖先选模', '冻结 SHA-256', '按划分缓存 z / b / G / 条件 / t'],
    nodes: [
      ['01', '重构与物理监督', '四场重构 · 涡量 · 散度 · 近壁与壁面通量', 'blue'],
      ['02', '独立祖先选模', '冻结候选 Encoder · 训练祖先拟合 Probe · 同预算比较', 'gold'],
      ['03', '十步自由滚动', '重构指标与十步预测指标共同作为准入证据', 'gold'],
      ['04', '冻结版本', '模型、配置、归一化器与数据划分 SHA-256', 'green'],
      ['05', '配套缓存', 'z · b · 几何 · 工况 · 已知条件 · 物理时间', 'green'],
      ['06', '重建规则', '更换 Encoder 后同步重建全部缓存', 'blue']
    ],
    details: [
      ['选模与评分', 'Probe 只用训练祖先拟合。独立开发祖先用于选择表征，锁定方案后换一组新的测试祖先评分。'],
      ['缓存形状', 'z_clean 为 [B,T,2304,256]，b 为 [B,T,6]，与四帧历史和工况一起版本化。'],
      ['展示操作', '按钮仅模拟演示准入，真实训练时应接入独立轨迹指标和版本校验结果。']
    ],
    metrics: [['统计旁路', 'b = 6 dims'], ['历史窗口', 'L = 4'], ['缓存', 'z + b + G + Cond + t'], ['门禁', 'SHA-256']],
    note: '这一步是 Stage 1 到 Stage 2 的桥接边界。冻结之后，预测模型读取缓存，不重新改变编码器表征。',
    gate: true
  },
  decoder: {
    index: '04 / STAGE 1 · READOUT',
    architecture: 'ARCHITECTURE BLOCK 02 · DECODER + READOUT',
    title: 'Stage 1 · 物理解码与 Physical Readout',
    description: '按架构图的物理恢复路径展示 Decoder、矢量势 Curl、归一化压力和边界检查。',
    chain: ['z_clean + G', 'Decoder · A* 与归一化压力', 'Curl(A*) 与压力旁路', '同帧 b + Mask → SI 四场', 'Loss 1'],
    nodes: [
      ['01', '独立 3D DC-AE Decoder', 'C2S 残差上采样 ×3 · 恢复规则网格', 'blue'],
      ['02', '矢量势 A*', '速度路径先生成势场，避免直接破坏相容性', 'gold'],
      ['03', '归一化压力', '压力独立读出，再用同帧 b 恢复 SI 单位', 'gold'],
      ['04', '离散 Curl', '在 (Δz, Δy, Δx)/D 网格上对势场求导，再施加固体掩码', 'green'],
      ['05', 'Physical Readout', 'u · v · w · p · 几何 Mask / SDF', 'blue'],
      ['06', '物理检查', '内部散度 · 近壁速度 · 壁面法向通量', 'green'],
      ['07', 'Loss 1', '归一化重构 + 可选物理损失 · SI 诊断', 'gold']
    ],
    details: [
      ['有效差分模板', '归一化空间中对势场求 Curl。恢复 SI 场后，散度等诊断使用米制间距，并排除无效差分点。'],
      ['读出契约', '冻结 Decoder、Curl 和 Readout 组成 Stage 2 预测结果的物理恢复契约。'],
      ['输出字段', '恢复未来三维 u、v、w、p，并保留压力和速度的独立色标。']
    ],
    metrics: [['输入', 'z_clean'], ['输出', 'u · v · w · p'], ['约束', 'Mask + SDF'], ['诊断', 'div · wall flux']],
    note: '网页第 4 章是架构图 Stage 1 内 Decoder 与 Readout 的独立展示页，输出直接连接到后续双输出和自由滚动。'
  },
  temporal: {
    index: '05 / STAGE 2 · 网页章节',
    architecture: 'ARCHITECTURE BLOCK 04 · CONDITION + FM',
    title: 'Stage 2 · 多模态条件融合与潜空间演化',
    description: '网页第 5 章对应架构图第 4 块，补全四帧历史、已知条件、五类编码、Token 打包和双轨推演。',
    chain: ['起报时已知的计划 + 当前四帧流态', '5 个编码器', 'Prefix [B,5,256]', '与历史 Token 打包', 'Clean K/V → Query 与 b-head'],
    nodes: [
      ['01', '四帧真实历史', 'z [B,4,2304,256] + b [B,4,6] + 几何', 'blue'],
      ['02', 'Known conditions', '冻结指令 · 工况 · 动作计划 · 目标物理时间', 'gold'],
      ['03', '五类条件编码', 'e_text · e_phys · e_step · e_action · e_regime', 'gold'],
      ['04', '条件前缀', '[B,5,256] · 五类条件 Token 拼接', 'green'],
      ['05', 'Token 打包', '2309 tokens/帧 · 空间与物理时间编码', 'blue'],
      ['06', 'Clean Track', '逐层计算因果 K/V · 同一物理步内复用 · 滑窗后重算', 'green'],
      ['07', 'Query Track', '条件 Flow Matching 查询下一帧潜变量', 'gold'],
      ['08', 'b-head', '四个均值 + 两个严格为正尺度', 'green']
    ],
    conditions: [
      ['e_text', 'CLIP 文本编码与投影', 'CLIP Text Encoder 提取场景、扰动和任务描述，投影为 256 维'],
      ['e_phys', '物理与几何', '几何 G · Re · U∞ · ν · ρ · BC'],
      ['e_step', '时间与步长', 'Δt_phys · Δt* = Δt_phys·|U₀|/D · h'],
      ['e_action', '动作与扰动', '方向 · 幅值 · 频率 · 作用时刻'],
      ['e_regime', '历史流态', '当前四帧估计 · 滚动时含预测帧']
    ],
    details: [
      ['两种附加策略', '候选融合方式一是每帧附加五个条件，实测对照是整个历史后附加一次。'],
      ['Clean / Query 关系', '每个 τ 子步共用同一历史 K/V；每个物理步按目标时刻查询起报时已发布的那版条件计划。'],
      ['历史流态', '起报给四帧真实历史。窗口前移后，流态编码器根据包含预测帧的新窗口重新估计 e_regime。']
    ],
    metrics: [['条件前缀', '[B,5,256]'], ['每帧 Token', '2309'], ['历史', 'L = 4'], ['状态', 'z + b']],
    note: '架构图的 Stage 2 在这里完整展开。网页章节编号保留第 5 章，面板上明确标注其对应架构图第 4 块。',
    conditionsView: true
  },
  fm: {
    index: '06 / OUTPUT · 网页章节',
    architecture: 'ARCHITECTURE BLOCK 04 → 05 · FM + PAIR',
    title: '条件 Flow Matching 与未来状态双输出',
    description: '固定下一帧的物理时刻。Query 沿生成时间 τ 积分出未来潜变量，统计头同时从历史和已知条件预测同一帧的均值与尺度。',
    chain: ['推理起点 z₀ = zₜ + σ₀ε', '重复求 vθ 并推进 τ', '积分终点 ẑₜ₊₁', '配对并行预测的 b̂ₜ₊₁'],
    nodes: [
      ['01', 'FM 起点', 'z₀ = zₜ + σ₀ε · 从当前帧与所采样的噪声构造起点', 'gold'],
      ['02', '仅训练 · FM 插值态', 'zτ = (1−τ)z₀ + τzₜ₊₁ · v* = zₜ₊₁ − z₀', 'gold'],
      ['03', 'Query 积分', 'vθ(zτ, conditions) · τ 从 0 积分到 1 · NFE 可控', 'blue'],
      ['04', '未来 b-head', '历史 z、b 与已知条件 → 四均值 + 两正尺度', 'green'],
      ['05', '双输出配对', 'ẑₜ₊₁ ⊕ b̂ₜ₊₁ · 同一未来物理时刻', 'green'],
      ['06', 'Fast 指标', '预测 b̂ 与可选潜空间 Probe；用解码 SI 场重算六个统计量并与 b̂ 核对', 'blue'],
      ['07', 'Full Decode', '冻结 Decoder + Curl + Readout → û · v̂ · ŵ · p̂', 'blue'],
      ['08', 'Loss 2 · 仅训练', '真实 z 构造插值态和速度监督；同帧真实 b 监督未来统计头', 'gold']
    ],
    outputs: [
      ['clean', 'Clean → b̂', '历史 z、b + 已知条件 → b̂ₜ₊₁', '四个均值可正可负，两个尺度严格为正'],
      ['query', 'Query → ẑ', 'z₀ → vθ → ẑₜ₊₁', '潜状态进入冻结 Decoder / Curl / Readout'],
      ['pair', 'Pair → Full', 'ẑₜ₊₁ ⊕ b̂ₜ₊₁', '同一物理时间的成对状态'],
      ['fast', 'Fast → diagnostics', 'b̂ + 可选潜空间 Probe', '用同帧完整 SI 解码交叉核对六维统计']
    ],
    details: [
      ['训练与推理边界', 'FM bridge 只用于训练目标构造，推理阶段从已知起点按 τ 积分得到下一帧。'],
      ['输出契约', 'ẑ 和 b̂ 必须配对进入同一次 Full Decode，不能跨时刻混用。'],
      ['积分状态', 'Euler 每步先读当前 zτ 与 τ，重算 Query 和 vθ，再更新 z ← z + Δτ·vθ。图中的八步轨迹用于教学；实验按每个成员、每个物理步分别比较 NFE = 1、2、4。']
    ],
    metrics: [['积分', 'τ = 0 → 1'], ['输出', 'ẑ ⊕ b̂'], ['统计', '4 μ + 2 σ+'], ['监督', '训练真值']],
    note: '网页第 6 章对应架构图第 4、5 块的连接处，完整展示 FM 训练分支与未来双输出。',
    outputsView: true
  },
  rollout: {
    index: '07 / ROLL + EVAL · 网页章节',
    architecture: 'ARCHITECTURE BLOCK 06 + 07 · ROLL / EVAL',
    title: '多步自由滚动与独立评估',
    description: '把 FIFO 状态更新、H 多步自由滚动、独立 CFD 真值、配对解码和低成本实验矩阵完整呈现。',
    chain: ['预测 ẑₜ₊₁ + b̂ₜ₊₁', '直接回填 FIFO', '更新物理时间和四帧窗口', '重算 K/V', '下一物理步'],
    nodes: [
      ['01', '并行物理读出', '从同一对 ẑ、b̂ 与已知几何解码四场，供评分和可视化', 'blue'],
      ['02', 'FIFO 回填', '预测 z、b、物理时间进入 L=4 历史窗口', 'green'],
      ['03', '自由滚动', 'H = 10 / 20 / 45 · 长轨迹 H = 50 / 100', 'gold'],
      ['04', '独立 CFD 真值', '新祖先 · 流体 Mask · 同目标时刻与空间位置', 'green'],
      ['05', 'Score', '速度向量 RMSE（m/s）· 压力 RMSE（Pa）· 近壁首层同位置速度误差 · 稳态另评相位', 'blue'],
      ['06', 'Semantic / Action', '文本增益 · paired CFD 动作响应', 'gold'],
      ['07', 'Cost', 'NFE · 成员数 M · H · 整段耗时 · 显存', 'gold']
    ],
    experiments: [
      ['OO / FO / OF / FF', '四组 z/b 共用同一冻结解码器', 'OO 量重构误差；FO 固定真实 b 查结构；OF 固定真实 z 查均值与尺度；仅 FF 计入端到端成绩。三组诊断分差不可相加归因。'],
      ['Reset vs Free', '历史重置对照', '同一目标帧比较逐步刷新真实四帧与持续回填自由滚动'],
      ['Mode-Res', '两步回填训练', '明显退化时与一步训练对照。首步预测 z、b 后截断梯度并回填，第二步计算损失，固定预算比较自由滚动误差。'],
      ['NFE 1 / 2 / 4', '速度与成本', '末帧保持、两帧 SI 外推、Δz、Mode-Res、条件 FM 共用四帧起点。FM 固定权重、精度与 Euler 积分器，按成员、按物理步比较调用次数。'],
      ['Text gain', '空文本 vs Re 模板', '固定历史、数值工况、结构、文本槽位、训练预算及种子，在同一留出祖先上比较。'],
      ['Paired CFD', '动作响应 · 合格轨迹对 0', '原图记录当前合格轨迹对为零。采集后，两条分支置于同一划分，固定 Re 和分叉前历史，仅改变一个动作，对比预测与 CFD 的响应差。']
    ],
    details: [
      ['开发与测试', '用开发祖先选模，锁定方案后以新祖先评分。已有 G3 测试作为历史对照单列。'],
      ['点预报与集合评分', '每个成员分别解码至 SI 单位后，求物理场均值作为点预报。概率预报用速度能量评分与压力 CRPS。'],
      ['计时口径', '固定硬件、起点、成员数与种子，记录 H、NFE、M。整段耗时包括历史 K/V 缓存及所需解码。']
    ],
    metrics: [['预测窗口', '10 / 20 / 45 / 50 / 100'], ['评估', '物理 + 语义 + 效率'], ['真值', '独立 CFD 祖先'], ['状态', 'FIFO L = 4']],
    note: '默认预测视图使用 C04 教学模拟。正式评分需接入独立测试数据，按留出祖先和预测时距分别汇总。',
    evaluation: true
  }
};

const scoreFields = [
  ['速度向量 RMSE', 'm/s'],
  ['压力 RMSE', 'Pa'],
  ['近壁首层速度误差', 'm/s'],
  ['速度能量评分', '集合预报'],
  ['压力 CRPS', '集合预报']
];

function chainMarkup(chain) {
  return `<div class="bridge-chain" aria-label="架构跨步链路">${chain.map((item, index) => `<span class="bridge-chain__item">${item}</span>${index < chain.length - 1 ? '<i aria-hidden="true">→</i>' : ''}`).join('')}</div>`;
}

function nodeMarkup(nodes) {
  return `<div class="bridge-flow">${nodes.map(([step, title, detail, tone]) => `<div class="bridge-node" data-tone="${tone || 'blue'}"><span class="bridge-node__step">${step}</span><strong>${title}</strong><small>${detail}</small></div>`).join('')}</div>`;
}

function detailMarkup(details) {
  return `<div class="bridge-detail-grid">${details.map(([title, detail]) => `<article class="bridge-detail"><strong>${title}</strong><p>${detail}</p></article>`).join('')}</div>`;
}

function metricsMarkup(metrics) {
  return `<div class="bridge-metric-grid">${metrics.map(([label, value]) => `<div class="bridge-metric"><small>${label}</small><b>${value}</b></div>`).join('')}</div>`;
}

function gateMarkup() {
  return `<div class="bridge-gate"><button type="button" data-gate>执行演示准入</button><span class="bridge-gate__status" data-gate-status>待验收 · 10 步独立滚动尚未确认</span></div>`;
}

function conditionsMarkup(conditions) {
  return `<div class="bridge-condition-grid">${conditions.map(([code, title, detail], index) => `<button type="button" class="bridge-condition" data-condition="${index}" aria-pressed="${index === 0}"><span class="bridge-condition__code">${code}</span><strong>${title}</strong><small>${detail}</small></button>`).join('')}</div><div class="bridge-condition-readout" aria-live="polite" data-condition-readout></div>`;
}

function outputsMarkup(outputs) {
  return `<div class="bridge-output-grid">${outputs.map(([track, title, flow, detail]) => `<div class="bridge-output" data-track="${track}"><strong>${title}</strong><small>${detail}</small><span class="bridge-output__arrow">${flow}</span></div>`).join('')}</div>`;
}

function experimentsMarkup(experiments) {
  return `<section class="bridge-experiments"><div class="bridge-experiments__head"><span>LOW-COST EXPERIMENTS · DRAWIO PAGE 2</span><strong>低成本对照实验矩阵</strong></div><div class="bridge-experiment-grid">${experiments.map(([code, title, detail]) => `<article class="bridge-experiment"><span>${code}</span><strong>${title}</strong><p>${detail}</p></article>`).join('')}</div></section>`;
}

function modeMarkup() {
  const isVideo = !new URLSearchParams(location.search).has('render3d');
  return `<div class="bridge-mode"><strong>${isVideo ? '流畅播放模式' : '实时 3D 模式'}</strong><span>${isVideo ? '硬件视频解码 · 0–60 s 物理时间 · 默认低负载' : '实时 WebGL · 完整三维交互 · 设备性能较高时使用'}</span><a href="./index.html${isVideo ? '?render3d=1' : ''}#wake">${isVideo ? '切换实时 3D' : '切回流畅播放'}</a></div>`;
}

function evalMarkup() {
  return `<div class="bridge-horizon"><span>独立评估时距</span>${[10, 20, 45, 50, 100].map((value, index) => `<button type="button" data-eval-horizon="${value}" aria-pressed="${index === 0}">H = ${value}</button>`).join('')}</div><p class="bridge-note" data-horizon-note aria-live="polite"></p><div class="bridge-eval-grid" data-eval-grid></div>`;
}

function render(id) {
  const chapter = chapters[id] || chapters.wake;
  root.innerHTML = `<div class="flowchart-bridge__head"><div><span class="flowchart-bridge__eyebrow">FLOWCHART ALIGNMENT · V1.3.2</span><h2>${chapter.title}</h2><p>${chapter.description}</p></div><span class="flowchart-bridge__index">${chapter.index}</span></div><div class="bridge-architecture-tag">${chapter.architecture}</div>${chainMarkup(chapter.chain)}${chapter.nodes ? nodeMarkup(chapter.nodes) : ''}${chapter.conditionsView ? conditionsMarkup(chapter.conditions) : ''}${chapter.outputsView ? outputsMarkup(chapter.outputs) : ''}${chapter.evaluation ? evalMarkup() : ''}${chapter.experiments ? experimentsMarkup(chapter.experiments) : ''}${chapter.details ? detailMarkup(chapter.details) : ''}${chapter.metrics ? metricsMarkup(chapter.metrics) : ''}<p class="bridge-note">${chapter.note}</p><a class="flowchart-bridge__index" style="display:inline-block;margin-top:8px" href="./library/architecture.pdf" target="_blank" rel="noopener">查看 V1.3.2 原图 · 两页</a>${chapter.gate ? gateMarkup() : ''}${id === 'wake' ? modeMarkup() : ''}`;

  if (chapter.gate) {
    const button = root.querySelector('[data-gate]');
    const status = root.querySelector('[data-gate-status]');
    button.addEventListener('click', () => {
      button.textContent = '已完成演示准入';
      button.disabled = true;
      status.textContent = '教学示意 · 选模后锁定 SHA-256，按划分缓存 z_clean 与 b';
    });
  }

  if (chapter.conditionsView) {
    const readout = root.querySelector('[data-condition-readout]');
    const buttons = root.querySelectorAll('[data-condition]');
    const selectSlot = (index) => {
      const [code, , detail] = chapter.conditions[index];
      buttons.forEach((button, slot) => button.setAttribute('aria-pressed', String(slot === index)));
      readout.textContent = `前缀槽 ${index + 1}/5 · ${code} · 256 维 · ${detail}`;
    };
    buttons.forEach((button, index) => button.addEventListener('click', () => selectSlot(index)));
    selectSlot(0);
  }

  if (chapter.evaluation) {
    const grid = root.querySelector('[data-eval-grid]');
    const note = root.querySelector('[data-horizon-note]');
    const buttons = root.querySelectorAll('[data-eval-horizon]');
    grid.innerHTML = scoreFields.map(([label, unit]) => `<div class="bridge-eval-card"><small>${label}</small><b>待实测</b><em>${unit}</em></div>`).join('');
    const update = (horizon) => {
      const scope = horizon <= 45 ? '瞬态轨迹' : '具备足够时长的长轨迹';
      note.textContent = `H = ${horizon} · ${scope} · 从同一四帧起点自由滚动 ${horizon} 步，与对应物理时刻的独立 CFD 对齐。相位只在稳态窗口另报。`;
      buttons.forEach((button) => button.setAttribute('aria-pressed', String(Number(button.dataset.evalHorizon) === horizon)));
    };
    buttons.forEach((button) => button.addEventListener('click', () => update(Number(button.dataset.evalHorizon))));
    update(10);
  }
}

// All viewer navigation paths, including the narrated tour, commit the scene here.
function syncChapter() {
  const scene = document.body.dataset.chapter || location.hash.slice(1);
  const id = Object.hasOwn(chapters, scene) ? scene : 'wake';
  if (root.dataset.chapter === id) return;
  render(id);
  root.dataset.chapter = id;
}

new MutationObserver(syncChapter).observe(document.body, {attributes: true, attributeFilter: ['data-chapter']});
syncChapter();
