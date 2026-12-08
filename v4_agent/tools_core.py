"""
V4 核心工具实现层（被 mcp_server.py 和 graph_agent.py 共同调用）
严格遵循 2025-2026 小红书 AIGC 标识与《交易导流违规管理细则》合规底线。
"""
import csv
import json
import math
import os
import re
import urllib.request
from pathlib import Path
from typing import Any

KB_PATH = Path(r"D:\AI_PM_Legal_Creator_Demo\data\processed\labor_arbitration_kb_v2.csv")

# 一线城市社平工资 3 倍封顶参考值（单位：元/月；注：各地每年 7 月动态调整，计算结果中会显式标注口径提示）
CITY_3X_CAP_REF = {
    "北京": 35283.0,
    "上海": 36921.0,
    "深圳": 38979.0,
    "广州": 33030.0,
    "杭州": 29800.0,
}

BANNED_AI_WORDS = [
    "总而言之", "综上所述", "值得注意的是", "众所周知", "不言而喻",
    "首先", "其次", "最后", "赋能", "抓手", "维度", "切记以下几点"
]

# 小红书 2025《交易导流违规管理细则》与诱导互动高危词
XHS_DIVERSION_PATTERNS = [
    r"扣\s*1", r"私信我", r"私信领", r"私信咨询", r"免费咨询",
    r"加微", r"V信", r"威信", r"vx", r"微信", r"领清单", r"领资料",
    r"看主页", r"戳主页", r"后台回复"
]

# 法律垂类绝对化承诺红线词
LEGAL_ABSOLUTISM_PATTERNS = [
    r"100%\s*(?:稳赢|胜诉|能拿|必赔)", r"绝对能赢", r"稳拿赔偿",
    r"包胜诉", r"包赢", r"一定能拿到", r"肯定能赢"
]

# 反 AI 造假：严禁模型编造虚假人物/粉丝/闺蜜经历（小红书 AI 治理红线）
FABRICATED_STORY_PATTERNS = [
    r"刚帮闺蜜", r"粉丝小[A-Za-z\u4e00-\u9fa5]", r"读者小[A-Za-z\u4e00-\u9fa5]",
    r"前同事吃饭", r"昨天又有姐妹", r"我之前就踩过.*靠仲裁",
    r"上周后台收到.*留言", r"上周收到粉丝.*私信"
]

# AI 报告体八股小标题拦截（小红书强 AI 味特征）
AI_REPORT_HEADING_PATTERNS = [
    r"【案例分析】", r"【法律依据】", r"【举证责任】", r"【赔偿金额】",
    r"【总结】", r"【人机共创槽位】"
]

_KB_CACHE: list[dict[str, str]] | None = None


def _load_kb() -> list[dict[str, str]]:
    global _KB_CACHE
    if _KB_CACHE is not None:
        return _KB_CACHE
    if not KB_PATH.exists():
        _KB_CACHE = []
        return _KB_CACHE
    with open(KB_PATH, "r", encoding="utf-8-sig") as f:
        _KB_CACHE = list(csv.DictReader(f))
    return _KB_CACHE


def _num_to_cn_article(num_str: str) -> str:
    """将阿拉伯数字条号如 '47' 转换为 '第四十七条' 方便精确匹配。"""
    digits = "零一二三四五六七八九"
    n = int(num_str)
    if n <= 0 or n >= 1000:
        return num_str
    parts = []
    if n >= 100:
        parts.append(digits[n // 100] + "百")
        n %= 100
        if 0 < n < 10:
            parts.append("零")
    if n >= 10:
        tens = n // 10
        if not (tens == 1 and not parts):
            parts.append(digits[tens])
        parts.append("十")
        n %= 10
    if n > 0:
        parts.append(digits[n])
    return "第" + "".join(parts) + "条"


def _extract_terms(text: str) -> set[str]:
    """轻量中文 2-gram + 法律关键数字/字母分词（零外部依赖）。"""
    clean = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9+]", " ", text.lower())
    terms: set[str] = set()
    for token in clean.split():
        if re.fullmatch(r"[a-z0-9+]+", token):
            terms.add(token)
        else:
            if len(token) <= 2:
                terms.add(token)
            else:
                for i in range(len(token) - 1):
                    terms.add(token[i:i + 2])
                if len(token) <= 6:
                    terms.add(token)
    return terms


def legal_kb_search(query: str, article_num: str = "", top_k: int = 5) -> dict[str, Any]:
    """
    在 142 条结构化劳动法知识库中执行多跳/混合检索。
    支持：1) 按条号精确检索（如 '47' 或 '第四十七条'）；2) 按场景标签与法条内容加权检索。
    """
    kb = _load_kb()
    if not kb:
        return {"error": f"知识库文件不存在: {KB_PATH}", "results": []}

    target_art = article_num.strip()
    if target_art.isdigit():
        target_art = _num_to_cn_article(target_art)

    # 也从 query 中自动识别阿拉伯数字条号（如 "第47条" -> "第四十七条"）
    extra_arts = [_num_to_cn_article(m) for m in re.findall(r"第(\d+)条", query)]
    q_terms = _extract_terms(query)

    scored = []
    for row in kb:
        score = 0.0
        art = row.get("article_num", "")
        if target_art and target_art == art:
            score += 50.0
        if art in extra_arts:
            score += 30.0

        tag_terms = _extract_terms(row.get("scene_tags", ""))
        chap_terms = _extract_terms(row.get("chapter", ""))
        content_terms = _extract_terms(row.get("content", ""))

        tag_hit = len(q_terms & tag_terms)
        chap_hit = len(q_terms & chap_terms)
        content_hit = len(q_terms & content_terms)

        # 加权打分：口语场景标签权重最高，法条正文按长度归一化防长条文偏置
        norm = math.log(len(content_terms) + 10)
        score += tag_hit * 3.5 + chap_hit * 1.5 + (content_hit * 2.0 / norm)

        if score > 0.5:
            scored.append((score, row))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_rows = [
        {
            "law_id": r["law_id"],
            "law_name": r["law_name"],
            "article_num": r["article_num"],
            "chapter": r["chapter"],
            "content": r["content"],
            "relevance_score": round(s, 2),
        }
        for s, r in scored[: max(1, min(top_k, 8))]
    ]
    return {
        "query": query,
        "article_filter": target_art,
        "hit_count": len(top_rows),
        "results": top_rows,
    }


def severance_calculator(
    monthly_salary: float = 0.0,
    work_years: float = 0.0,
    dismissal_type: str = "N",
    city: str = "北京",
    last_month_salary: float | None = None,
    unsigned_months: int = 0,
) -> dict[str, Any]:
    """
    确定性中国劳动法赔偿精算沙箱（《劳动合同法》第40/47/82/87条及《实施条例》第20/25条）。
    dismissal_type 可选: 'N' | 'N+1' | '2N' | 'double_wage'
    若 monthly_salary <= 0，仅执行法定工龄折算月数（N_months），不计算具体金额。
    """
    if work_years < 0:
        return {"error": "work_years 不能为负数"}

    # 1. 计算法定 N 的月数（第47条：6个月以上不满1年按1年算；不满6个月按0.5个月算）
    full_years = int(math.floor(work_years))
    rem_years = round(work_years - full_years, 6)
    if rem_years == 0:
        raw_n_months = float(full_years)
    elif rem_years >= 0.5:
        raw_n_months = float(full_years + 1)
    else:
        raw_n_months = float(full_years) + 0.5

    if monthly_salary <= 0:
        return {
            "dismissal_type": dismissal_type.strip().upper(),
            "city": city,
            "n_months_raw": raw_n_months,
            "n_months_effective": raw_n_months,
            "total_amount_cny": None,
            "formula": f"未提供月薪，仅折算工龄法定月数：N = {raw_n_months} 个月",
            "cited_law_ids": ["中华人民共和国劳动合同法_第四十七条"],
            "notes": [f"工龄 {work_years} 年按第47条折算为 {raw_n_months} 个月（6个月以上不满1年按1年算，不满6个月按0.5个月算）。"],
        }

    # 2. 检查第47条第二款高薪双封顶（社平工资3倍封顶 + 最高不超过12年）
    city_cap = CITY_3X_CAP_REF.get(city)
    is_capped = bool(city_cap and monthly_salary > city_cap)
    effective_base = city_cap if is_capped else monthly_salary
    effective_n_months = min(raw_n_months, 12.0) if is_capped else raw_n_months

    base_n_amount = round(effective_base * effective_n_months, 2)
    extra_one = round(last_month_salary if last_month_salary else monthly_salary, 2)

    dtype = dismissal_type.strip().upper()
    notes = []
    if is_capped:
        notes.append(
            f"触发《劳动合同法》第47条双封顶：月薪 {monthly_salary:.0f} 元高于{city}参考社平3倍封顶线({city_cap:.0f}元)，"
            f"补偿基数按 {city_cap:.0f} 元计，且年限最高封顶 12 年（原始折算 {raw_n_months} 个月 → 封顶后 {effective_n_months} 个月）。"
        )
    else:
        notes.append(
            f"工龄 {work_years} 年按第47条折算为 N={raw_n_months} 个月（满半年按1年算，不满半年按0.5个月算）。"
        )

    if dtype == "N":
        total = base_n_amount
        formula = f"N = {effective_base:.0f} × {effective_n_months} = {total:.2f} 元"
        laws = ["中华人民共和国劳动合同法_第四十六条", "中华人民共和国劳动合同法_第四十七条"]
    elif dtype == "N+1":
        total = round(base_n_amount + extra_one, 2)
        formula = f"N({base_n_amount:.2f}) + 1个月代通知金({extra_one:.2f}) = {total:.2f} 元"
        laws = [
            "中华人民共和国劳动合同法_第四十条",
            "中华人民共和国劳动合同法_第四十七条",
            "劳动合同法实施条例_第二十条",
        ]
        notes.append("代通知金(+1)仅适用于第40条无过失性辞退且未提前30日书面通知的情形，按上月工资标准计。")
    elif dtype == "2N":
        total = round(base_n_amount * 2, 2)
        formula = f"2N = 2 × ({effective_base:.0f} × {effective_n_months}) = {total:.2f} 元"
        laws = [
            "中华人民共和国劳动合同法_第四十七条",
            "中华人民共和国劳动合同法_第八十七条",
            "劳动合同法实施条例_第二十五条",
        ]
        notes.append("法律不存在 2N+1，且依据《实施条例》第25条，支付2N赔偿金后不再重复支付N。")
    elif dtype == "DOUBLE_WAGE":
        # 第82条：用工超1个月不满1年未签书面合同，最多支付11个月二倍工资差额（即额外1倍工资）
        payable_months = max(0, min(unsigned_months - 1, 11))
        total = round(monthly_salary * payable_months, 2)
        formula = f"未签合同额外1倍工资 = {monthly_salary:.0f} × {payable_months}个月 = {total:.2f} 元"
        laws = ["中华人民共和国劳动合同法_第十条", "中华人民共和国劳动合同法_第八十二条", "最高法劳动争议司法解释（二）_第六条"]
        if unsigned_months <= 1:
            notes.append("入职未满1个月处于法定宽限期内，尚不触发二倍工资赔偿。")
        else:
            notes.append(f"扣除首月宽限期后，可主张 {payable_months} 个月二倍工资差额（上限11个月）。")
    else:
        return {"error": f"不支持的 dismissal_type: {dismissal_type}，请使用 N / N+1 / 2N / double_wage"}

    notes.append(f"注：{city}社平工资3倍封顶线({city_cap if city_cap else '未内置'})为参考值，各地人社局每年动态更新，实操请以最新官方公布基数为准。")

    return {
        "dismissal_type": dtype,
        "city": city,
        "city_3x_cap_ref": city_cap,
        "is_double_capped": is_capped,
        "n_months_raw": raw_n_months,
        "n_months_effective": effective_n_months,
        "total_amount_cny": total,
        "formula": formula,
        "cited_law_ids": laws,
        "notes": notes,
    }


def web_case_search(query: str, max_results: int = 3) -> dict[str, Any]:
    """
    实时联网搜索最新地方劳动仲裁口径与典型案例。
    支持 TAVILY_API_KEY 或 BOCHA_API_KEY；未配置时优雅降级不报错。
    """
    tavily_key = os.environ.get("TAVILY_API_KEY", "").strip()
    bocha_key = os.environ.get("BOCHA_API_KEY", "").strip()

    if tavily_key:
        try:
            payload = json.dumps({
                "api_key": tavily_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.tavily.com/search",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            results = [
                {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")[:260]}
                for r in data.get("results", [])[:max_results]
            ]
            return {"provider": "tavily", "query": query, "results": results}
        except Exception as e:
            return {"provider": "tavily", "query": query, "results": [], "warning": f"联网检索失败已降级: {e}"}

    if bocha_key:
        try:
            payload = json.dumps({"query": query, "count": max_results, "summary": True}).encode("utf-8")
            req = urllib.request.Request(
                "https://api.bochaai.com/v1/web-search",
                data=payload,
                headers={"Authorization": f"Bearer {bocha_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            pages = data.get("data", {}).get("webPages", {}).get("value", [])
            results = [
                {"title": p.get("name", ""), "url": p.get("url", ""), "snippet": p.get("snippet", "")[:260]}
                for p in pages[:max_results]
            ]
            return {"provider": "bocha", "query": query, "results": results}
        except Exception as e:
            return {"provider": "bocha", "query": query, "results": [], "warning": f"联网检索失败已降级: {e}"}

    return {
        "provider": "offline_fallback",
        "query": query,
        "results": [],
        "notice": "当前未配置 TAVILY_API_KEY 或 BOCHA_API_KEY，已自动降级为仅依据本地权威法条库作答；涉及地方裁判口径差异请在文中如实提示。",
    }


def rule_compliance_checker(
    titles: str,
    body: str,
    platform: str = "小红书",
    retrieved_law_ids: list[str] | None = None,
) -> dict[str, Any]:
    """
    确定性合规与内容质量门禁工具（严格对齐 2025-2026 小红书 AIGC 与导流细则）。
    返回 passed / violations / suggestions，驱动 LangGraph Reflection 反思闭环。
    """
    full_text = f"{titles}\n{body}"
    violations: list[str] = []
    suggestions: list[str] = []

    # 1. AI 味禁用词与报告体八股小标题检测
    ai_hits = [w for w in BANNED_AI_WORDS if w in full_text]
    if ai_hits:
        violations.append(f"命中 AI 味禁用词: {ai_hits}")
        suggestions.append("将上述公文腔词汇替换为自然口语表达。")

    heading_hits = [p for p in AI_REPORT_HEADING_PATTERNS if re.search(p, full_text)]
    if heading_hits:
        violations.append(f"命中生硬 AI 报告体小标题: {heading_hits}")
        suggestions.append("删除【案例分析】【法律依据】【总结】【人机共创槽位】等报告体小标题，用自然口语短句过渡。")

    # 2. 反 AI 造假：禁止编造虚假粉丝/闺蜜/个人经历
    fab_hits = [p for p in FABRICATED_STORY_PATTERNS if re.search(p, full_text)]
    if fab_hits:
        violations.append(f"疑似 AI 编造虚假个人/粉丝经历（触发小红书反 AI 造假红线）: {fab_hits}")
        suggestions.append("删除虚构的“闺蜜/粉丝小A”故事，改为客观假设（如“假设某员工…”）或留出显式槽位 `[请填入你的真实职场/办案经历]`。")

    # 3. 小红书 2025 交易导流与诱导互动红线拦截
    if "小红书" in platform:
        div_hits = [p for p in XHS_DIVERSION_PATTERNS if re.search(p, full_text, re.IGNORECASE)]
        if div_hits:
            violations.append(f"命中小红书导流/诱导互动高危词（《交易导流违规管理细则》红线）: {div_hits}")
            suggestions.append("删除“扣1 / 私信 / 领清单 / 微信”等导流诱导表达，改为纯科普讨论式收尾（如“你遇到过类似条款吗？欢迎分享看法”）。")

    # 4. 法律垂类绝对化承诺词检测
    abs_hits = [p for p in LEGAL_ABSOLUTISM_PATTERNS if re.search(p, full_text)]
    if abs_hits:
        violations.append(f"命中法律垂类绝对化承诺词: {abs_hits}")
        suggestions.append("将绝对化结论改为客观法定条件表述（如“若符合法定条件，可依法主张…”）。")

    # 5. 结构排版与篇幅底线（基于 14 篇小红书真实高赞爆款分布校准：均值319字、25.9段、单段11.7字、Emoji中位数0）
    body_stripped = body.strip()
    paragraphs = [p.strip() for p in re.split(r"\n+", body_stripped) if p.strip()]
    avg_para_len = (sum(len(p) for p in paragraphs) / len(paragraphs)) if paragraphs else 0.0
    emoji_cnt = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", full_text))

    if len(body_stripped) < 180:
        violations.append(f"正文过短（仅 {len(body_stripped)} 字，真实爆款均值 319 字），缺少实操留证细节")
        suggestions.append("补充核心结论拆解与可执行的证据清单。")
    if "小红书" in platform:
        if len(paragraphs) < 6 or avg_para_len > 38:
            violations.append(
                f"小红书排版呼吸感不足（当前 {len(paragraphs)} 段，单段均值 {avg_para_len:.1f} 字；真实爆款均值 25.9 段 / 单段 11.7 字）"
            )
            suggestions.append("将长段落拆分为短句成行（单段尽量控制在 15~30 字以内），提升移动端阅读呼吸感。")
        if emoji_cnt > 3:
            violations.append(f"Emoji 过多（当前 {emoji_cnt} 个，真实法律爆款均值仅 0.3 个），易显营销/AI味")
            suggestions.append("克制使用 Emoji，全文保留 0~2 个即可。")
    else:
        if len(paragraphs) < 3:
            violations.append("正文缺少分段换行（不足3段），阅读体验差")
            suggestions.append("按场景/法理拆解/实操步骤拆分为 4~6 个短段落。")

    # 6. 合规免责提示（实证发现 14 篇小红书爆款正文免责率为 0%，故仅在公众号正文强制要求，小红书改为发布清单提醒）
    if "公众号" in platform and ("普法参考" not in body_stripped and "咨询专业律师" not in body_stripped):
        violations.append("公众号长文缺少法律科普显式免责声明")
        suggestions.append("在正文末尾另起一段补充：（注：各地仲裁委与法院对个案证据认定存在差异，本文仅作普法参考，具体维权建议结合完整证据咨询专业律师。）")

    # 7. 人机共创槽位检查（引导创作者注入真实信息增量，保 CQS 质量分）
    has_hitl_slot = "[" in body_stripped and ("真实" in body_stripped or "补充" in body_stripped or "填入" in body_stripped)

    return {
        "passed": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "suggestions": suggestions,
        "has_human_in_the_loop_slot": has_hitl_slot,
        "publish_checklist": [
            "发布前请将文中的 `[请填入你的真实职场/办案细节]` 替换为个人真实见闻，注入原创信息增量（提升 CQS 质量分）。",
            "依据 2025-2026 小红书 AIGC 规范，若核心框架由 AI 辅助生成，建议在发布页勾选「笔记含 AI 合成内容」声明。",
            "严禁在评论区/私信留微信号或引流领资料，避免触发《交易导流违规管理细则》。",
            "风险提示（按实证不硬塞正文末尾，可按需放首图小字或置顶说明）：个案证据认定存在地域差异，本文仅作普法参考。",
        ],
    }
