r"""
合规辅助采集工具（剪贴板一键入库，不绕过任何登录/反爬/风控机制）：
你在浏览器正常登录小红书并浏览搜索结果时，只需全选或复制笔记的标题与正文，
在终端按回车即可自动追加到 data/xhs_empirical_samples.csv（自动处理多行换行与 UTF-8-SIG 编码）。

用法：
  python D:\AI_PM_Legal_Creator_Demo\v4_agent\clip_to_samples.py
"""
import csv
import subprocess
from pathlib import Path

CSV_PATH = Path(r"D:\AI_PM_Legal_Creator_Demo\data\xhs_empirical_samples.csv")
FIELDNAMES = [
    "sample_id", "label", "query_topic", "account_type",
    "likes", "collects", "comments", "has_ai_tag", "title", "body"
]


def get_clipboard_text() -> str:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
        capture_output=True, text=True, encoding="utf-8", errors="ignore"
    )
    return (res.stdout or "").strip()


def load_existing() -> list[dict]:
    if not CSV_PATH.exists():
        return []
    with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
        return [
            r for r in csv.DictReader(f)
            if "示例正文" not in (r.get("body") or "")
        ]


def save_rows(rows: list[dict]):
    while True:
        try:
            with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
                writer.writeheader()
                writer.writerows(rows)
            return
        except PermissionError:
            input(f"\n[文件被占用] 请先关闭正在打开 {CSV_PATH.name} 的 Excel/WPS 窗口，然后按 Enter 重试保存（当前数据不会丢失）...")


def main():
    rows = load_existing()
    high_cnt = sum(1 for r in rows if r.get("label") == "high")
    low_cnt = sum(1 for r in rows if r.get("label") == "low")
    print(f"当前已采集：high={high_cnt} 篇, low={low_cnt} 篇")
    print("操作方法：在浏览器打开小红书笔记 -> 复制正文 -> 回到这里按提示录入（输入 q 退出）\n")

    while True:
        label = input("组别 [h=高赞(high) / l=低互动(low) / q=退出]: ").strip().lower()
        if label == "q":
            break
        if label not in ("h", "l"):
            print("请输入 h、l 或 q")
            continue

        label_val = "high" if label == "h" else "low"
        idx = sum(1 for r in rows if r.get("label") == label_val) + 1
        sid = f"{'P' if label_val == 'high' else 'N'}{idx:02d}"

        query_topic = input("搜索关键词 [默认: 裁员N+1]: ").strip() or "裁员N+1"
        likes = input("点赞数: ").strip() or "0"
        collects = input("收藏数: ").strip() or "0"
        comments = input("评论数: ").strip() or "0"
        has_ai_tag = input("是否有AI合成标识 [y/N]: ").strip().lower() == "y"
        title = input("笔记标题: ").strip()

        input(">> 请先在浏览器复制【笔记正文】，然后直接按 Enter 读取剪贴板...")
        body = get_clipboard_text()
        if not body:
            print("[跳过] 剪贴板为空，请确认已复制正文。\n")
            continue

        rows.append({
            "sample_id": sid,
            "label": label_val,
            "query_topic": query_topic,
            "account_type": "小红书账号",
            "likes": likes,
            "collects": collects,
            "comments": comments,
            "has_ai_tag": "是" if has_ai_tag else "否",
            "title": title,
            "body": body,
        })
        save_rows(rows)
        print(f"[已保存] {sid} ({label_val}) | 正文 {len(body)} 字 | 累计 {len(rows)} 篇\n")

    print(f"采集结束！下一步可运行：python D:\\AI_PM_Legal_Creator_Demo\\v4_agent\\analyze_xhs_samples.py")


if __name__ == "__main__":
    main()
