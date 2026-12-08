r"""
汇总 V1/V2/V3 评测结果（含规则指标 + LLM-as-a-Judge 四维得分 + 人机一致率）
用法：
  python summarize_eval.py D:\AI_PM_Legal_Creator_Demo\eval\full30_20261208
"""
import csv
import sys
from pathlib import Path


def summarize_one(scored_csv: Path) -> dict | None:
    if not scored_csv.exists():
        return None
    with open(scored_csv, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    if n == 0:
        return None

    avg_banned = sum(int(r.get("banned_count") or 0) for r in rows) / n
    zero_banned_rate = sum(1 for r in rows if int(r.get("banned_count") or 0) == 0) / n * 100

    acc = [float(r["accuracy_score"]) for r in rows if str(r.get("accuracy_score", "")).strip() != ""]
    deai = [float(r["deai_score"]) for r in rows if str(r.get("deai_score", "")).strip() != ""]
    fit = [float(r["platform_fit_score"]) for r in rows if str(r.get("platform_fit_score", "")).strip() != ""]
    comp = [float(r["compliance_score"]) for r in rows if str(r.get("compliance_score", "")).strip() != ""]

    # 分类别准确率
    trap_acc = [
        float(r["accuracy_score"])
        for r in rows
        if r.get("category") == "对抗陷阱" and str(r.get("accuracy_score", "")).strip() != ""
    ]

    # 人机一致率校准
    calib = [
        (int(float(r["accuracy_score"])), int(float(r["human_accuracy_score"])))
        for r in rows
        if str(r.get("human_accuracy_score", "")).strip() != ""
        and str(r.get("accuracy_score", "")).strip() != ""
    ]

    return {
        "n": n,
        "avg_banned": f"{avg_banned:.2f}",
        "zero_banned_rate": f"{zero_banned_rate:.1f}%",
        "acc": f"{sum(acc)/len(acc)*100:.1f}%" if acc else "待跑Judge",
        "trap_acc": f"{sum(trap_acc)/len(trap_acc)*100:.1f}%" if trap_acc else "待跑Judge",
        "deai": f"{sum(deai)/len(deai):.2f}" if deai else "待跑Judge",
        "fit": f"{sum(fit)/len(fit):.2f}" if fit else "待跑Judge",
        "comp": f"{sum(comp)/len(comp)*100:.1f}%" if comp else "待跑Judge",
        "calib": f"{sum(1 for a, b in calib if a == b)/len(calib)*100:.1f}% (n={len(calib)})" if calib else "未填人工抽检",
    }


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\AI_PM_Legal_Creator_Demo\eval\full30_20261208")
    print(f"=== 汇总目录: {folder} ===\n")
    print("| 版本 | 样本数 | 禁用词/篇 | 零禁用词率 | 法条准确率 | 对抗陷阱纠偏率 | 去AI味(1-5) | 平台网感(1-5) | 合规免责率 | 人机一致率 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for v in ["V1", "V2", "V3"]:
        res = summarize_one(folder / f"outputs_{v}_scored.csv")
        if not res:
            print(f"| {v} | - | - | - | 未找到 outputs_{v}_scored.csv | - | - | - | - | - |")
            continue
        print(
            f"| {v} | {res['n']} | {res['avg_banned']} | {res['zero_banned_rate']} | "
            f"{res['acc']} | {res['trap_acc']} | {res['deai']} | {res['fit']} | {res['comp']} | {res['calib']} |"
        )


if __name__ == "__main__":
    main()
