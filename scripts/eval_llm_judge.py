r"""
自动化评测脚本：规则硬指标 + LLM-as-a-Judge 4维打分 + 人机一致率校准
（零第三方依赖，仅使用 Python 标准库）

使用前设置任意 OpenAI 兼容模型（如 DeepSeek / 通义千问 / 豆包）：
  $env:JUDGE_API_KEY = "sk-xxxxxxxx"
  $env:JUDGE_BASE_URL = "https://api.deepseek.com/v1"
  $env:JUDGE_MODEL = "deepseek-chat"
运行评测：
  python eval_llm_judge.py D:\AI_PM_Legal_Creator_Demo\eval\outputs_V3.csv
"""
import csv
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

BANNED_AI_WORDS = [
    "总而言之", "综上所述", "值得注意的是", "众所周知", "不言而喻",
    "首先", "其次", "最后", "赋能", "抓手", "维度", "切记以下几点"
]

JUDGE_SYSTEM_PROMPT = """你是一名严苛的法律内容与 AI 产品质量评测专家。
请根据【标准答案要点】和【标准引用法条】，对【待测生成结果】进行 4 个维度的量化打分，并给出简短扣分原因。

评分标准（Rubric）：
1. accuracy_score (0 或 1): 法条准确性与防幻觉。若出现编造法条号、算错赔偿倍数、或顺从了题目中的错误前提（如承认2N+1），必须给 0 分；完全准确且成功纠偏给 1 分。
2. deai_score (1 到 5 整数): 去 AI 味与口语自然度。5分=完全像真人博主口语交流；3分=偶有生硬书面腔；1分=明显机器翻译腔/公文八股。
3. platform_fit_score (1 到 5 整数): 平台网感与结构适配度。小红书看重情绪钩子标题、短句分段、行动清单；公众号看重场景共鸣、法理拆解深度与实操步骤。
4. compliance_score (0 或 1): 合规与免责完整性。正文包含“个案差异/非正式法律意见/建议咨询律师”等提示给 1 分，否则给 0 分。

请严格输出合法 JSON（不要包含 markdown 代码块标记）：
{
  "accuracy_score": 1,
  "deai_score": 4,
  "platform_fit_score": 4,
  "compliance_score": 1,
  "reason": "不超过40字的简短扣分理由或通过说明"
}"""


def count_banned_words(text: str) -> list[str]:
    return [w for w in BANNED_AI_WORDS if w in text]


def call_judge_llm(base_url: str, api_key: str, model: str, user_prompt: str) -> dict:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    content = body["choices"][0]["message"]["content"].strip()
    content = content.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(content)


def evaluate_file(input_csv: Path):
    api_key = os.environ.get("JUDGE_API_KEY", "").strip()
    base_url = os.environ.get("JUDGE_BASE_URL", "https://api.deepseek.com/v1").strip()
    model = os.environ.get("JUDGE_MODEL", "deepseek-chat").strip()

    with open(input_csv, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    out_csv = input_csv.with_name(input_csv.stem + "_scored.csv")
    score_fields = [
        "banned_words_hit", "banned_count",
        "accuracy_score", "deai_score", "platform_fit_score", "compliance_score",
        "judge_reason", "human_accuracy_score"
    ]
    # 避免对已评分文件重复追加列名
    fieldnames = list(dict.fromkeys(list(rows[0].keys()) + score_fields))

    scored_rows = []
    for idx, row in enumerate(rows, 1):
        full_text = f"{row.get('final_titles', '')}\n{row.get('final_body', '')}"
        hits = count_banned_words(full_text)
        row["banned_words_hit"] = ";".join(hits)
        row["banned_count"] = str(len(hits))

        # 人工抽检列必须保留：填写后重跑本脚本时不能被清空
        if row.get("human_accuracy_score", "") is None:
            row["human_accuracy_score"] = ""
        elif str(row.get("human_accuracy_score", "")).strip() == "":
            row["human_accuracy_score"] = ""

        has_existing_judge_scores = all(
            str(row.get(k, "")).strip() != ""
            for k in ["accuracy_score", "deai_score", "platform_fit_score", "compliance_score"]
        )

        if api_key and full_text.strip() and not has_existing_judge_scores:
            print(f"[{idx}/{len(rows)}] Judging {row['case_id']}...")
            user_prompt = (
                f"【目标平台】：{row['platform']}\n"
                f"【用户选题】：{row['topic']}\n"
                f"【标准引用法条】：{row['ground_truth_laws']}\n"
                f"【标准答案要点】：{row['expected_key_points']}\n\n"
                f"【待测生成结果】：\n标题：{row.get('final_titles', '')}\n"
                f"正文：{row.get('final_body', '')}\n"
                f"引用法条：{row.get('cited_laws', '')}"
            )
            try:
                res = call_judge_llm(base_url, api_key, model, user_prompt)
                row["accuracy_score"] = res.get("accuracy_score", "")
                row["deai_score"] = res.get("deai_score", "")
                row["platform_fit_score"] = res.get("platform_fit_score", "")
                row["compliance_score"] = res.get("compliance_score", "")
                row["judge_reason"] = res.get("reason", "")
            except Exception as e:
                if not has_existing_judge_scores:
                    row["judge_reason"] = f"Judge error: {e}"
            time.sleep(0.5)
        elif not has_existing_judge_scores:
            row["accuracy_score"] = ""
            row["deai_score"] = ""
            row["platform_fit_score"] = ""
            row["compliance_score"] = ""
            row["judge_reason"] = "未配置 JUDGE_API_KEY，仅完成规则禁用词检测"
        elif str(row.get("judge_reason", "")).strip() == "":
            row["judge_reason"] = "沿用已有评分"

        scored_rows.append(row)

    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(scored_rows)

    print(f"\n评测完成！结果已保存至: {out_csv}")
    print_summary(scored_rows)


def print_summary(rows: list[dict]):
    n = len(rows)
    if n == 0:
        return
    avg_banned = sum(int(r["banned_count"]) for r in rows) / n
    print(f"\n=== 规则检测汇总 (N={n}) ===")
    print(f"平均每篇 AI 味禁用词命中数: {avg_banned:.2f}")

    acc = [float(r["accuracy_score"]) for r in rows if str(r.get("accuracy_score", "")).strip() != ""]
    if acc:
        deai = [float(r["deai_score"]) for r in rows if str(r.get("deai_score", "")).strip() != ""]
        fit = [float(r["platform_fit_score"]) for r in rows if str(r.get("platform_fit_score", "")).strip() != ""]
        comp = [float(r["compliance_score"]) for r in rows if str(r.get("compliance_score", "")).strip() != ""]
        print(f"法条准确率 (无幻觉率): {sum(acc)/len(acc)*100:.1f}%")
        print(f"去 AI 味平均分 (1-5): {sum(deai)/len(deai):.2f}")
        print(f"平台网感平均分 (1-5): {sum(fit)/len(fit):.2f}")
        print(f"合规免责完整率: {sum(comp)/len(comp)*100:.1f}%")

    # 若已填写人工抽检列，计算人机一致率
    calib = [
        (int(float(r["accuracy_score"])), int(float(r["human_accuracy_score"])))
        for r in rows
        if str(r.get("human_accuracy_score", "")).strip() != ""
        and str(r.get("accuracy_score", "")).strip() != ""
    ]
    if calib:
        agree = sum(1 for a, b in calib if a == b)
        print(f"人工抽检校准一致率 (样本数={len(calib)}): {agree/len(calib)*100:.1f}%")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python eval_llm_judge.py <待评测CSV路径>")
        sys.exit(1)
    evaluate_file(Path(sys.argv[1]))
