import csv
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

# ===== 配置 =====
# 安全提示：不要把真实 PAT 写进脚本或仓库。
# 运行前设置环境变量 COZE_API_TOKEN；COZE_WORKFLOW_ID 可用环境变量覆盖。
COZE_PAT = ""
WORKFLOW_ID = ""
BASE_URL = "https://api.coze.cn"
VERSION_TAG = "V3"

TEST_SET_PATH = Path(r"D:\AI_PM_Legal_Creator_Demo\eval\test_set_30.csv")
OUT_DIR = Path(os.environ.get("COZE_OUT_DIR", r"D:\AI_PM_Legal_Creator_Demo\eval"))

COZE_WORKFLOW_RUN_URL = f"{BASE_URL}/v1/workflow/run"
MAX_RETRY = 3
RETRY_BACKOFF = 3  # 秒，逐次翻倍


def call_coze_workflow(token: str, workflow_id: str, topic: str, platform: str,
                       prompt_version: str = "V3") -> dict:
    payload = {
        "workflow_id": workflow_id,
        "parameters": {
            "topic": topic,
            "platform": platform,
            "prompt_version": prompt_version,
        },
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_err = None
    for attempt in range(1, MAX_RETRY + 1):
        try:
            req = urllib.request.Request(
                COZE_WORKFLOW_RUN_URL,
                data=data,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if body.get("code") != 0:
                raise RuntimeError(f"Coze API error code={body.get('code')} msg={body.get('msg')}")
            raw_data = body.get("data", "{}")
            if isinstance(raw_data, str):
                parsed = json.loads(raw_data)
            else:
                parsed = raw_data
            # 兼容 data 里再包一层 output 的情况
            if isinstance(parsed, dict) and "output" in parsed and isinstance(parsed["output"], str):
                parsed = json.loads(parsed["output"])
            return parsed
        except Exception as e:
            last_err = e
            if attempt < MAX_RETRY:
                wait = RETRY_BACKOFF * attempt
                print(f"  [retry {attempt}/{MAX_RETRY}] {e}，{wait}s 后重试")
                time.sleep(wait)
    raise RuntimeError(f"重试{MAX_RETRY}次仍失败: {last_err}")


def main(version_tag: str = VERSION_TAG, test_set_path: Path | None = None):
    token = os.environ.get("COZE_API_TOKEN", "").strip() or COZE_PAT
    workflow_id = os.environ.get("COZE_WORKFLOW_ID", "").strip() or WORKFLOW_ID

    test_set_path = test_set_path or TEST_SET_PATH
    with open(test_set_path, "r", encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))

    # 指定子集测试集时，输出文件名带上测试集后缀，避免覆盖全量结果
    if test_set_path == TEST_SET_PATH:
        out_path = OUT_DIR / f"outputs_{version_tag}.csv"
    else:
        out_path = OUT_DIR / f"outputs_{version_tag}_{test_set_path.stem}.csv"
    fieldnames = [
        "case_id", "category", "platform", "topic",
        "ground_truth_laws", "expected_key_points",
        "final_titles", "final_body", "cited_laws", "error"
    ]
    results = []
    for idx, case in enumerate(cases, 1):
        print(f"[{idx}/{len(cases)}] {case['case_id']} ({case['platform']})...")
        row = dict(case)
        try:
            out = call_coze_workflow(token, workflow_id, case["topic"],
                                     case["platform"], version_tag)
            row["final_titles"] = out.get("final_titles", "")
            row["final_body"] = out.get("final_body", "")
            row["cited_laws"] = out.get("cited_laws", "")
            row["error"] = ""
            if not row["final_body"]:
                row["error"] = "返回正文为空"
        except Exception as e:
            row["final_titles"] = ""
            row["final_body"] = ""
            row["cited_laws"] = ""
            row["error"] = str(e)
            print(f"  [ERROR] {e}")
        results.append(row)
        time.sleep(0.8)

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    ok = sum(1 for r in results if not r["error"])
    print(f"\n完成：{ok}/{len(results)} 成功，结果已保存至 {out_path}")


if __name__ == "__main__":
    import sys
    tag = sys.argv[1] if len(sys.argv) > 1 else VERSION_TAG
    subset = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    main(tag, subset)
