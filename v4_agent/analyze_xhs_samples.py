r"""
小红书劳动法科普真实样本实证特征分析脚本
支持两种模式：
  1) 正负样本对照模式（同时存在 high 和 low 样本）
  2) 正向金标准对齐模式（Golden Reference：仅有 high 样本时，统计真实爆款分布并与 V1/V3 小红书生成样本做分布对比）

用法：
  python D:\AI_PM_Legal_Creator_Demo\v4_agent\analyze_xhs_samples.py
"""
import csv
import re
import statistics
from pathlib import Path

SAMPLE_CSV = Path(r"D:\AI_PM_Legal_Creator_Demo\data\xhs_empirical_samples.csv")
V1_CSV = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\full30_20261208\outputs_V1.csv")
V3_CSV = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\full30_20261208\outputs_V3.csv")
REPORT_MD = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\xhs_empirical_report.md")

BANNED_AI_WORDS = [
    "总而言之", "综上所述", "值得注意的是", "众所周知", "不言而喻",
    "首先", "其次", "最后", "赋能", "抓手", "维度", "切记以下几点"
]
REPORT_HEADING_RE = re.compile(r"【(?:案例分析|法律依据|举证责任|赔偿金额|总结|法律解读)】")
DIVERSION_RE = re.compile(r"扣\s*1|私信|加微|V信|威信|vx|微信|领清单|领资料|免费咨询|主页", re.I)
ABSOLUTISM_RE = re.compile(r"100%|绝对能赢|稳赢|稳拿|必赔|包赢|包胜诉")
DISCLAIMER_RE = re.compile(r"普法|仅供参考|咨询.*律师|个案差异|非正式法律意见")
LAW_ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百0-9]+条")
ACTION_LIST_RE = re.compile(r"(?:^|\n)\s*(?:[1-9][\.、]|[①②③④⑤]|1️⃣|2️⃣|3️⃣|✅|📌|⚠️|❶|❷|❸)")
FIRST_PERSON_RE = re.compile(r"我(?:自己|之前|去年|前几天|刚|接过|帮|办过)|真实案例|当事人|客户|朋友|闺蜜")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def extract_features(title: str, body: str, likes: int = 0, collects: int = 0, has_ai_tag: str = "否") -> dict:
    title = (title or "").strip()
    body = (body or "").strip()
    full = f"{title}\n{body}"
    paras = [p.strip() for p in re.split(r"\n+", body) if p.strip()]
    para_count = len(paras)
    avg_para_len = (sum(len(p) for p in paras) / para_count) if para_count else 0.0
    ai_word_hits = sum(1 for w in BANNED_AI_WORDS if w in full)

    return {
        "title_len": len(title),
        "title_has_question_or_num": int(bool(re.search(r"[？?0-9]", title))),
        "body_len": len(body),
        "para_count": para_count,
        "avg_para_len": avg_para_len,
        "emoji_count": len(EMOJI_RE.findall(full)),
        "ai_word_hits": ai_word_hits,
        "has_ai_word": int(ai_word_hits > 0),
        "has_report_heading": int(bool(REPORT_HEADING_RE.search(body))),
        "has_law_article": int(bool(LAW_ARTICLE_RE.search(body))),
        "has_action_list": int(bool(ACTION_LIST_RE.search(body))),
        "has_first_person_case": int(bool(FIRST_PERSON_RE.search(body))),
        "has_disclaimer": int(bool(DISCLAIMER_RE.search(body))),
        "has_diversion_word": int(bool(DIVERSION_RE.search(full))),
        "has_absolutism": int(bool(ABSOLUTISM_RE.search(full))),
        "has_ai_tag": int((has_ai_tag or "").strip() == "是"),
        "collect_to_like_ratio": collects / max(likes, 1),
    }


def agg(items: list[dict], key: str, is_rate: bool = False) -> str:
    vals = [x[key] for x in items]
    if not vals:
        return "-"
    mean_v = statistics.mean(vals)
    if is_rate:
        return f"{mean_v * 100:.1f}%"
    med_v = statistics.median(vals)
    return f"{mean_v:.1f}（中位 {med_v:.1f}）"


def load_model_xhs_features(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        return []
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("platform") == "小红书" and (r.get("final_body") or "").strip()]
    feats = []
    for r in rows:
        first_title = (r.get("final_titles") or "").splitlines()[0] if r.get("final_titles") else ""
        feats.append(extract_features(first_title, r.get("final_body", "")))
    return feats


def main():
    if not SAMPLE_CSV.exists():
        print(f"未找到样本文件: {SAMPLE_CSV}")
        return

    with open(SAMPLE_CSV, "r", encoding="utf-8-sig") as f:
        rows = [
            r for r in csv.DictReader(f)
            if (r.get("body") or "").strip() and "示例正文" not in (r.get("body") or "")
        ]

    high_raw = [r for r in rows if (r.get("label") or "").strip().lower() == "high"]
    low_raw = [r for r in rows if (r.get("label") or "").strip().lower() == "low"]

    high_rows = [
        extract_features(
            r.get("title", ""), r.get("body", ""),
            int(float(r.get("likes") or 0)), int(float(r.get("collects") or 0)), r.get("has_ai_tag", "否")
        )
        for r in high_raw
    ]
    low_rows = [
        extract_features(
            r.get("title", ""), r.get("body", ""),
            int(float(r.get("likes") or 0)), int(float(r.get("collects") or 0)), r.get("has_ai_tag", "否")
        )
        for r in low_raw
    ]

    if not high_rows:
        print("暂无有效 high 样本。")
        return

    v1_xhs = load_model_xhs_features(V1_CSV)
    v3_xhs = load_model_xhs_features(V3_CSV)

    metrics = [
        ("标题长度（字）", "title_len", False),
        ("标题含问号/数字占比", "title_has_question_or_num", True),
        ("正文总字数（字）", "body_len", False),
        ("正文段落数（段）", "para_count", False),
        ("单段平均字数（字）", "avg_para_len", False),
        ("Emoji 数量（个）", "emoji_count", False),
        ("AI 公文禁用词命中占比", "has_ai_word", True),
        ("AI 报告体小标题占比", "has_report_heading", True),
        ("引用具体法条号（第X条）占比", "has_law_article", True),
        ("含编号/Emoji实操清单占比", "has_action_list", True),
        ("含第一人称/真实案例引入占比", "has_first_person_case", True),
        ("含显式免责声明占比", "has_disclaimer", True),
        ("含导流/诱导词（扣1/私信等）占比", "has_diversion_word", True),
        ("含绝对化承诺词占比", "has_absolutism", True),
        ("页面含 AI 合成标识占比", "has_ai_tag", True),
    ]

    lines = [
        "# 小红书劳动法科普真实样本实证分析报告",
        "",
        f"- **数据源**：`data/xhs_empirical_samples.csv`（真实高赞爆款 **N={len(high_rows)} 篇**）",
        f"- **分析模式**：{'正负样本对照' if low_rows else '正向金标准对齐（Golden Reference Benchmark vs V1/V3 小红书输出）'}",
        "",
        "## 一、 真实爆款金标准分布 vs AI 生成分布",
        "",
    ]

    if low_rows:
        lines.append("| 特征维度 | 真实高赞 (N={}) | 真实低互动 (N={}) | V1 小红书 (N={}) | V3 小红书 (N={}) |".format(
            len(high_rows), len(low_rows), len(v1_xhs), len(v3_xhs)
        ))
        lines.append("| :--- | :---: | :---: | :---: | :---: |")
        for label_name, key, is_rate in metrics:
            lines.append(
                f"| {label_name} | {agg(high_rows, key, is_rate)} | {agg(low_rows, key, is_rate)} | "
                f"{agg(v1_xhs, key, is_rate)} | {agg(v3_xhs, key, is_rate)} |"
            )
    else:
        lines.append("| 特征维度 | 真实高赞金标准 (N={}) | V1 小红书基线 (N={}) | V3 小红书终版 (N={}) |".format(
            len(high_rows), len(v1_xhs), len(v3_xhs)
        ))
        lines.append("| :--- | :---: | :---: | :---: |")
        for label_name, key, is_rate in metrics:
            lines.append(
                f"| {label_name} | {agg(high_rows, key, is_rate)} | "
                f"{agg(v1_xhs, key, is_rate)} | {agg(v3_xhs, key, is_rate)} |"
            )

    likes_list = [int(float(r.get("likes") or 0)) for r in high_raw]
    collects_list = [int(float(r.get("collects") or 0)) for r in high_raw]
    lines.extend([
        "",
        "## 二、 实证关键发现（用真实数据校准 V4 标准）",
        "",
        f"1. **真实爆款互动特征**：14 篇样本平均点赞 **{statistics.mean(likes_list):.0f}**、平均收藏 **{statistics.mean(collects_list):.0f}**（收藏/点赞比高达 **{sum(collects_list)/max(sum(likes_list),1):.2f}**，说明劳动法是极强“收藏工具属性”垂类）。",
        f"2. **篇幅与排版实证**：真实高赞正文中位字数 **{statistics.median([x['body_len'] for x in high_rows]):.0f} 字**（均值 {statistics.mean([x['body_len'] for x in high_rows]):.0f} 字），中位段落数 **{statistics.median([x['para_count'] for x in high_rows]):.0f} 段**，单段均值 **{statistics.mean([x['avg_para_len'] for x in high_rows]):.1f} 字**。",
        f"3. **假设检验结果（证实 vs 推翻）**：",
        f"   - AI 公文禁用词命中占比：**{statistics.mean([x['has_ai_word'] for x in high_rows])*100:.1f}%**（V1 为 {statistics.mean([x['has_ai_word'] for x in v1_xhs])*100:.1f}%，V3 为 {statistics.mean([x['has_ai_word'] for x in v3_xhs])*100:.1f}%）",
        f"   - 报告体小标题占比：**{statistics.mean([x['has_report_heading'] for x in high_rows])*100:.1f}%**",
        f"   - 导流/诱导词占比：**{statistics.mean([x['has_diversion_word'] for x in high_rows])*100:.1f}%**",
        f"   - 显式免责声明占比：**{statistics.mean([x['has_disclaimer'] for x in high_rows])*100:.1f}%**",
        f"   - 具体法条号（第X条）引用占比：**{statistics.mean([x['has_law_article'] for x in high_rows])*100:.1f}%**",
        f"   - 编号/Emoji实操清单占比：**{statistics.mean([x['has_action_list'] for x in high_rows])*100:.1f}%**",
    ])

    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n报告已保存至: {REPORT_MD}")


if __name__ == "__main__":
    main()
