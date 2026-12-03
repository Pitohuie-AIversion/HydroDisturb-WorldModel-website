"""Bind each V1.3.2 drawing edge to the G15 historical and G21 updated evidence ledgers."""
import argparse
import hashlib
import html
import json
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

MISSING = {"e_076", "e_078", "e_079", "ve_11"}
PARTIAL = set("""e_004 e_006 e_008 e_035 e_037 e_040 e_042 e_025 e_026 e_027 e_077
                 e_044 e_045 e_046 e_062 e_063 e_064 e_065 e_066""".split())
HISTORY = {
    "cfd_codec_and_losses": "G15 在实际 CFD 上检查了编解码与损失路径，候选工程更新的训练预算较小。",
    "cfd_conditions_with_missing_boundary_id": "几何和物性可用；真实边界条件 ID 缺失，接口测试使用有标记的样例。",
    "conditioned_flow_matching": "G15 的候选 FM 路径有运行记录，当时的候选只做了少量工程更新。",
    "known_action_interface_fixture": "有已知动作接口样例；该样例未提供真实分叉 CFD 响应。",
    "extended_curl_readout_and_partial_wall_diagnostics": "G15 候选还含梯度势和平均流；无散度恒等式只核对 Curl 分量。当时尚无圆柱面通量读数。",
    "candidate_frozen_development": "G15 已冻结候选并开展探针、重构与 H10 开发测量；当时尚缺同预算四候选成绩。",
    "candidate_cache_export_for_evaluation": "冻结候选是为开发评估保存快照，当时未确认胜出模型。",
    "frozen_cache_and_development_split": "冻结缓存及开发分组有记录，独立最终测试保留。",
    "causal_endpoint_regime_summary": "流态槽用因果前缀首末摘要；同一路径的 Clean Track 消费全部历史帧。",
    "fast_latent_and_full_si_outputs": "已记录潜变量快速输出与解码 SI 输出。",
    "development_readout_diagnostics": "G15 的 50 帧短轨迹含起报历史四帧；H50/H100 和稳态相位当时没有成绩。",
    "development_text_sensitivity_and_sampling_cost": "早期比较共用噪声测试文本和 NFE 的推理敏感性，真实动作标签缺失。",
    "requires_real_paired_interventions": "合格真实 CFD 干预对为零。",
    "reserved_final_test": "Re 100 000 封存给后续模型，未使用其独立最终成绩。",
    "g13_offline_paired_diagnostics": "G13 确定性模型的配对与刷新属于离线诊断。",
    "costs_measured_at_different_horizons": "早期速度对照的时距与解码工作量不一致。",
    "g13_paired_text_update_and_candidate_inference_ablation": "早期仅有 G13 单次更新文本对照及候选 FM 推理期切换。",
    "feedback_gradient_check_and_h2_h4_training": "早期 G13 训练监督 H2/H4 多个目标，当时缺一步与断梯度两步固定预算对照。",
}
EXTRA = {
    "e_025": "四组配对评分已完成，按事先登记的标准没有单一胜者。",
    "e_026": "四组配对评分已完成，按事先登记的标准没有单一胜者。",
    "e_027": "可核对各候选配套缓存；正式择优仍受开发证据限制。",
    "e_077": "同预算开发比较和最终独立确认须分别解读。",
    "e_044": "逐帧注入已在真实历史上运行；本条证据未给出对整个历史末端只附加一次条件的配对精度成绩。",
    "e_045": "每帧为 2309 个 token。历史末端只附加一次条件的配对精度成绩未列入本条证据。",
    "e_046": "已追踪逐帧条件进入 Clean；本条证据未给出两种注入布局的配对精度成绩。",
    "e_062": "快速读出与同帧真值已有开发诊断，完整的长时距、稳态相位和最终留出结论仍需各自的评分。",
}
def short(path):
    parts = PurePosixPath(path).parts
    for i, part in enumerate(parts):
        if re.fullmatch(r"g\d+_[a-z\d_]+", part) or parts[i:i + 2] == ("src", "flow3d"):
            relative = parts[i:]
            if ".." not in relative:
                return str(PurePosixPath(*relative))
    raise ValueError("Evidence outside the expected scientific artifact directories")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def clean(label):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", label)).split())


def export(drawing, early, revised):
    xml = drawing.read_bytes()
    first, later = early.read_bytes(), revised.read_bytes()
    hg, current = json.loads(first), json.loads(later)
    if digest(xml) != hg["diagram_sha256"] or current["diagram_sha256"] != digest(xml):
        raise ValueError("Ledger and supplied drawing are different revisions")
    historical = [r for r in hg["edges"] if r["diagram"] == hg["diagram"]]
    audit = current["original_edges"]
    expected = Counter((e["page"], e["id"], e["source"], e["target"]) for e in historical)
    recent = Counter((e["page"], k, e["source"], e["target"]) for k, e in audit.items())
    found, pages, evidence, edges, descriptions, index = [], [], {}, [], [], {}
    by_id = {(e["page"], e["id"]): e for e in historical}
    for page in ElementTree.fromstring(xml).iter("diagram"):
        cells = list(page.iter("mxCell"))
        labels = {c.get("id"): clean(c.get("value", "")) for c in cells if c.get("vertex") == "1"}
        page_id, name = page.get("id"), page.get("name")
        count = 0
        for cell in cells:
            if cell.get("edge") != "1":
                continue
            eid, source, target = [cell.attrib[k] for k in ("id", "source", "target")]
            found.append((name, eid, source, target))
            h, curr = by_id[(name, eid)], audit[eid]
            if source not in labels or target not in labels:
                raise ValueError("Missing endpoint for " + eid)
            for node in (source, target):
                index[node] = labels[node]
            refs = []
            for path in curr["evidence"]:
                ref = short(path)
                evidence[ref] = current["source_sha256"][path]
                refs.append(ref)
            old_refs = []
            for path in h["evidence"]:
                ref = "g15_architecture_strict/" + path
                evidence[ref] = hg["evidence_sha256"][path]
                old_refs.append(ref)
            assessment = curr["assessment"].replace(
                "G25 四种归一化与读出组合的 Stage 1 三种子复现正在运行，待完整三种子评分。",
                "G25 有三种子复现登记；本次索引没有纳入完整三种子评分。")
            if assessment not in descriptions:
                descriptions.append(assessment)
            status = "missing" if eid in MISSING else "partial" if eid in PARTIAL else "observed"
            edges.append({"id": eid, "page": page_id, "from": source, "to": target, "status": status,
                          "assessment": descriptions.index(assessment), "route": h["route"],
                          "evidence": refs, "historical_evidence": old_refs})
            if eid in EXTRA:
                edges[-1]["qualification"] = EXTRA[eid]
            count += 1
        if count != current["pages"][name]:
            raise ValueError("Page edge count mismatch")
        pages.append({"id": page_id, "name": name, "count": count})
    if Counter(found) != expected or Counter(found) != recent or len(found) != 93:
        raise ValueError("Mismatch in edge multiplicity, page, ID, or directed endpoints")
    if {e["route"] for e in edges} != HISTORY.keys():
        raise ValueError("Update historical route explanations")
    return {"schema": "flowscope.architecture-conformance.v1", "drawing": hg["diagram"],
            "drawing_sha256": digest(xml), "historical": "g15_architecture_strict/dataflow.json",
            "historical_sha256": digest(first), "updated": "g21_stage2_horizon_noise/architecture_evidence.json",
            "updated_sha256": digest(later), "other_revision_edges_excluded": current["added_engineering_edges"],
            "pages": pages, "nodes": index, "assessments": descriptions, "historical_routes": HISTORY,
            "evidence_sha256": evidence, "edges": edges}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drawing", type=Path)
    parser.add_argument("historical", type=Path)
    parser.add_argument("updated", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.write_text(json.dumps(export(args.drawing, args.historical, args.updated), ensure_ascii=False,
                                   separators=(",", ":")) + "\n", encoding="utf-8")

