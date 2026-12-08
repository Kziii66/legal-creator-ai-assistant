r"""
V4 Agent 轨迹评测脚本（Trajectory + Quality Evaluation）
在 30 条分层测试集上批量运行 V4 Agent，统计：
  1) Tool Call 准确率（金额/工龄题是否精准触发 severance_calculator）
  2) 平均多跳工具调用轮次
  3) Reflection 反思触发率 & 修复成功率
  4) 合规门禁一次/最终通过率（反AI造假 + 反小红书导流 + 去AI味）
  5) 端到端延迟与 V3 静态工作流的对比

用法：
  $env:V4_API_KEY = "sk-xxxx"
  $env:V4_BASE_URL = "https://api.deepseek.com/v1"
  $env:V4_MODEL = "deepseek-chat"
  python D:\AI_PM_Legal_Creator_Demo\v4_agent\eval_v4_trajectory.py
  # 也可先跑 5 条冒烟测试：
  python D:\AI_PM_Legal_Creator_Demo\v4_agent\eval_v4_trajectory.py D:\AI_PM_Legal_Creator_Demo\eval\test_set_5_retry.csv
"""
import csv
import json
import sys
from pathlib import Path

from graph_agent import run_v4_agent

DEFAULT_TEST_SET = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\test_set_30.csv")
OUT_DIR = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\v4_trajectory")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 明确涉及具体金额/工龄/月数计算、理应触发 severance_calculator 的 Case ID
CALC_EXPECTED_CASES = {"C10", "C23", "C24", "C29"}


def main():
    test_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TEST_SET
    with open(test_path, "r", encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))

    out_csv = OUT_DIR / f"outputs_V4_{test_path.stem}.csv"
    fieldnames = [
        "case_id", "category", "platform", "topic",
        "ground_truth_laws", "expected_key_points",
        "final_titles", "final_body", "cited_laws",
        "tool_call_count", "tools_used", "calc_triggered",
        "reflection_retries", "critic_passed", "latency_ms", "error"
    ]

    rows = []
    for idx, c in enumerate(cases, 1):
        print(f"[{idx}/{len(cases)}] Running V4 Agent on {c['case_id']} ({c['platform']})...")
        row = dict(c)
        try:
            res = run_v4_agent(topic=c["topic"], platform=c["platform"], city="北京")
            tools_used = [t["tool"] for t in res["tool_calls_log"]]
            row["final_titles"] = res["final_titles"]
            row["final_body"] = res["final_body"]
            row["cited_laws"] = res["cited_laws"]
            row["tool_call_count"] = len(tools_used)
            row["tools_used"] = ";".join(tools_used)
            row["calc_triggered"] = 1 if "severance_calculator" in tools_used else 0
            row["reflection_retries"] = res["reflection_retries"]
            row["critic_passed"] = 1 if res["critic_passed"] else 0
            row["latency_ms"] = res["total_latency_ms"]
            row["error"] = ""
        except Exception as e:
            row["final_titles"] = ""
            row["final_body"] = ""
            row["cited_laws"] = ""
            row["tool_call_count"] = 0
            row["tools_used"] = ""
            row["calc_triggered"] = 0
            row["reflection_retries"] = 0
            row["critic_passed"] = 0
            row["latency_ms"] = 0
            row["error"] = str(e)
            print(f"  [ERROR] {e}")
        rows.append(row)

    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    # 打印轨迹评测核心指标汇总
    ok_rows = [r for r in rows if not r["error"]]
    n = len(ok_rows)
    if n == 0:
        print("全部失败，请检查 V4_API_KEY 配置。")
        return

    avg_tools = sum(int(r["tool_call_count"]) for r in ok_rows) / n
    avg_latency = sum(int(r["latency_ms"]) for r in ok_rows) / n / 1000
    pass_rate = sum(int(r["critic_passed"]) for r in ok_rows) / n * 100
    reflected = [r for r in ok_rows if int(r["reflection_retries"]) > 0]
    reflect_rate = len(reflected) / n * 100
    reflect_fix_rate = (
        sum(int(r["critic_passed"]) for r in reflected) / len(reflected) * 100 if reflected else 100.0
    )

    calc_cases = [r for r in ok_rows if r["case_id"] in CALC_EXPECTED_CASES]
    calc_hit = (
        sum(int(r["calc_triggered"]) for r in calc_cases) / len(calc_cases) * 100 if calc_cases else 0.0
    )

    print(f"\n=== V4 Agent Trajectory 评测汇总 ({test_path.name}, 成功={n}/{len(rows)}) ===")
    print(f"结果已保存至: {out_csv}")
    print(f"- 平均 MCP 工具调用次数: {avg_tools:.2f} 次/题")
    print(f"- 精算题 Tool Call 触发准确率: {calc_hit:.1f}% (样本={len(calc_cases)})")
    print(f"- Reflection 反思触发率: {reflect_rate:.1f}% ({len(reflected)}/{n})")
    print(f"- 反思打回后修复成功率: {reflect_fix_rate:.1f}%")
    print(f"- 2025-2026 小红书合规门禁最终通过率: {pass_rate:.1f}%")
    print(f"- 平均端到端耗时: {avg_latency:.2f}s")


if __name__ == "__main__":
    main()
