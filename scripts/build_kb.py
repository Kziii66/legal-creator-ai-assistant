import csv
import re
from pathlib import Path

RAW_DIR = Path(r"D:\AI_PM_Legal_Creator_Demo\data\raw\md")
OUT_DIR = Path(r"D:\AI_PM_Legal_Creator_Demo\data\processed")
OUT_DIR.mkdir(parents=True, exist_ok=True)

FILES = [
    ("劳动合同法(2012-12-28).md", "中华人民共和国劳动合同法"),
    ("劳动合同法实施条例(2008-09-18).md", "劳动合同法实施条例"),
    ("劳动争议调解仲裁法(2007-12-29).md", "中华人民共和国劳动争议调解仲裁法"),
    ("最高人民法院关于审理劳动争议案件适用法律问题的解释（一）(2020-12-29).md", "最高法劳动争议司法解释（一）"),
    ("最高人民法院关于审理劳动争议案件适用法律问题的解释（二）(2025-07-31).md", "最高法劳动争议司法解释（二）"),
]

# 聚焦“劳动仲裁与裁员赔偿”垂类的高频核心关键词，用于筛选高信噪比 MVP 知识库
CORE_KEYWORDS = [
    "解除", "终止", "经济补偿", "赔偿金", "试用期", "书面劳动合同", "二倍工资",
    "无固定期限", "裁减人员", "裁员", "调岗", "降薪", "劳动报酬", "加班",
    "未依法缴纳社会保险", "规章制度", "竞业限制", "违约金", "仲裁时效",
    "举证", "一裁终局", "自动续延", "关联关系", "连续订立二次"
]

# 针对核心高频条文的口语化检索标签（桥接“口语痛点”与“书面法条”）
PRESET_SCENE_TAGS = {
    "中华人民共和国劳动合同法_第四条": "规章制度效力, 严重违反规章制度, 民主程序, 职工代表大会讨论, 公示告知, 员工手册无效, 开除反击",
    "中华人民共和国劳动合同法_第十条": "未签劳动合同, 入职不签合同, 补签合同, 一个月期限, 入职两周没签合同",
    "中华人民共和国劳动合同法_第十四条": "无固定期限劳动合同, 连续工作满十年, 连续签两次固定期限, 续签拒签",
    "中华人民共和国劳动合同法_第十九条": "试用期期限, 试用期最长几个月, 一年合同试用期, 三年合同试用期, 试用期次数, 试用期包含在合同期内",
    "中华人民共和国劳动合同法_第二十条": "试用期工资, 试用期打八折, 试用期最低工资",
    "中华人民共和国劳动合同法_第二十一条": "试用期辞退, 试用期被开除, 试用期随时辞退, 不符合录用条件, 试用期口头辞退",
    "中华人民共和国劳动合同法_第二十三条": "竞业限制, 保密协议, 竞业协议, 竞业违约金",
    "中华人民共和国劳动合同法_第二十四条": "竞业限制期限, 竞业限制人员范围, 基层员工签竞业, 两年竞业",
    "中华人民共和国劳动合同法_第三十五条": "调岗降薪, 变更劳动合同, 书面协商一致, 单方调岗",
    "中华人民共和国劳动合同法_第三十七条": "主动辞职, 个人原因辞职信, 提前30天离职, 试用期提前3天离职, 主动离职无赔偿",
    "中华人民共和国劳动合同法_第三十八条": "被迫离职, 被逼主动离职, 拖欠工资, 未交社保, 放弃社保, 未提供劳动条件, 被迫解除拿N",
    "中华人民共和国劳动合同法_第三十九条": "过失性辞退, 严重违反规章制度, 严重违纪开除, 旷工开除, 打架泄密, 孕期违纪开除, 试用期不符合录用条件, 零赔偿辞退",
    "中华人民共和国劳动合同法_第四十条": "无过失性辞退, N+1, 医疗期满, 不能胜任工作, 客观情况发生重大变化, 部门撤销, 提前30天通知, 代通知金",
    "中华人民共和国劳动合同法_第四十一条": "经济性裁员, 大规模裁员, 裁员20人以上, 优先留用",
    "中华人民共和国劳动合同法_第四十二条": "不得辞退情形, 三期女职工, 怀孕被裁, 孕期部门撤销, 孕期产期哺乳期, 工伤医疗期, 职业病",
    "中华人民共和国劳动合同法_第四十六条": "经济补偿金条件, 拿N的情形, 合同到期不续签赔偿, 维持原条件续签拒绝, 裁员补偿",
    "中华人民共和国劳动合同法_第四十七条": "N怎么算, 经济补偿金计算, 三年半算几个月, 6个月以上按1年算, 不满6个月算半个月, 月工资标准, 十二个月平均工资, 社平工资三倍封顶, 十二年封顶",
    "中华人民共和国劳动合同法_第四十八条": "违法解除后果, 继续履行劳动合同, 要求2N赔偿, 恢复劳动关系",
    "中华人民共和国劳动合同法_第八十二条": "未签合同双倍工资, 11个月双倍工资, 拒签无固定期限合同双倍工资",
    "中华人民共和国劳动合同法_第八十三条": "违法约定试用期, 试用期超期赔偿, 试用期转正工资补差额",
    "中华人民共和国劳动合同法_第八十五条": "拖欠工资赔偿金, 拒不支付加班费, 未付经济补偿加付50%到100%",
    "中华人民共和国劳动合同法_第八十七条": "违法辞退, 违法解除, 2N赔偿金, 两倍经济补偿金, 2N+1误区, 口头辞退赔偿",
    "劳动合同法实施条例_第十条": "关联公司工龄, 子公司轮流签合同, 非因本人原因调动, 工作年限合并计算",
    "劳动合同法实施条例_第十九条": "公司单方解除情形, 14种解除情形",
    "劳动合同法实施条例_第二十条": "代通知金+1计算标准, 上个月工资标准, 额外一个月工资",
    "劳动合同法实施条例_第二十五条": "2N和N不能兼得, 3N+1误区, 赔偿金与经济补偿不重复支付",
    "劳动合同法实施条例_第二十七条": "月工资计算基数, 应得工资, 加班费奖金计入基数",
    "中华人民共和国劳动争议调解仲裁法_第六条": "劳动仲裁举证责任, 谁主张谁举证, 考勤机在公司手里, 用人单位掌握证据拒不提供",
    "中华人民共和国劳动争议调解仲裁法_第二十七条": "劳动仲裁时效, 仲裁一年有效期, 拖欠劳动报酬不受一年限制, 离职后一年内",
    "中华人民共和国劳动争议调解仲裁法_第四十七条": "一裁终局, 追索劳动报酬不超过十二个月最低工资, 裁决书生效",
    "最高法劳动争议司法解释（一）_第三十五条": "离职协议签字反悔, 双方再无争议确认书, 重大误解, 显失公平, 欺诈胁迫",
    "最高法劳动争议司法解释（一）_第三十六条": "竞业限制没约定补偿金, 竞业补偿标准30%",
    "最高法劳动争议司法解释（一）_第三十八条": "三个月未付竞业补偿金, 解除竞业限制协议",
    "最高法劳动争议司法解释（一）_第四十二条": "劳动仲裁加班费举证, 考勤记录在公司手里",
    "最高法劳动争议司法解释（一）_第四十四条": "开除辞退举证责任, 用人单位负举证责任, 严重违纪举证, 违法解除举证",
    "最高法劳动争议司法解释（二）_第三条": "关联公司交替用工, 关联单位共同承担工资责任, 劳动关系确认",
    "最高法劳动争议司法解释（二）_第六条": "二倍工资按月计算, 不满一个月按实际工作日算",
    "最高法劳动争议司法解释（二）_第八条": "合同期满自动续延, 孕期医疗期合同顺延不算未签合同",
    "最高法劳动争议司法解释（二）_第十条": "连续订立两次固定期限认定, 变相延长一年以上算续签",
}


def parse_markdown_law(md_path: Path, law_name: str) -> list[dict]:
    text = md_path.read_text(encoding="utf-8")
    # 跳过文件头元数据（<!-- INFO END --> 之前的内容）
    if "<!-- INFO END -->" in text:
        text = text.split("<!-- INFO END -->", 1)[1]

    lines = text.splitlines()
    rows = []
    current_chapter = "正文"
    current_article = ""
    current_lines = []

    chapter_re = re.compile(r"^#{2,4}\s*(第[一二三四五六七八九十百]+章.*)$")
    article_re = re.compile(r"^(第[一二三四五六七八九十百千零]+条)\s*(.*)$")

    def flush():
        if current_article and current_lines:
            content = " ".join(current_lines).strip()
            law_id = f"{law_name}_{current_article}"
            rows.append({
                "law_id": law_id,
                "law_name": law_name,
                "chapter": current_chapter,
                "article_num": current_article,
                "content": content,
                "scene_tags": PRESET_SCENE_TAGS.get(law_id, ""),
            })

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        chap_m = chapter_re.match(line)
        if chap_m:
            flush()
            current_chapter = chap_m.group(1).strip()
            current_article = ""
            current_lines = []
            continue

        art_m = article_re.match(line)
        if art_m:
            flush()
            current_article = art_m.group(1).strip()
            rest = art_m.group(2).strip()
            current_lines = [rest] if rest else []
        elif current_article:
            current_lines.append(line)

    flush()
    return rows


def main():
    all_rows = []
    for fname, law_name in FILES:
        path = RAW_DIR / fname
        if not path.exists():
            print(f"[WARN] Missing file: {path}")
            continue
        rows = parse_markdown_law(path, law_name)
        print(f"Parsed {law_name}: {len(rows)} articles")
        all_rows.extend(rows)

    fieldnames = ["law_id", "law_name", "chapter", "article_num", "content", "scene_tags"]

    full_csv = OUT_DIR / "labor_laws_full.csv"
    try:
        with open(full_csv, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(all_rows)
        print(f"\nFull CSV updated: {len(all_rows)} rows -> {full_csv}")
    except PermissionError:
        print(f"\n[SKIP] {full_csv} 正被其他程序(如Excel/WPS)占用，已跳过覆盖。")

    # 筛选聚焦“劳动仲裁与裁员赔偿”的高信噪比子集
    focused_rows = []
    for r in all_rows:
        if r["scene_tags"] or any(kw in r["content"] for kw in CORE_KEYWORDS):
            focused_rows.append(r)

    kb_csv = OUT_DIR / "labor_arbitration_kb_v2.csv"
    with open(kb_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(focused_rows)

    print(f"Focused KB CSV (V2): {len(focused_rows)} rows -> {kb_csv}")


if __name__ == "__main__":
    main()
