"""
V4 Agentic 核心引擎：LangGraph 状态机（ReAct 多跳工具调用 + Evaluator-Optimizer 反思闭环）
支持任意 OpenAI 兼容推理 API（DeepSeek-V3/R1、Qwen3、GLM-4 等）：
  $env:V4_API_KEY = "sk-xxxx"
  $env:V4_BASE_URL = "https://api.deepseek.com/v1"
  $env:V4_MODEL = "deepseek-chat"
"""
import json
import os
import time
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

import tools_core

# --- 1. 将 tools_core 绑定为 LangGraph 可调用工具（与 mcp_server.py 同源） ---

@tool
def legal_kb_search(query: str, article_num: str = "", top_k: int = 5) -> str:
    """在 142 条劳动法与最新司法解释知识库中检索法条。支持多跳检索，可按条号(如'47')或场景关键词检索。"""
    res = tools_core.legal_kb_search(query=query, article_num=article_num, top_k=top_k)
    return json.dumps(res, ensure_ascii=False)


@tool
def severance_calculator(
    work_years: float,
    monthly_salary: float = 0.0,
    dismissal_type: str = "N",
    city: str = "北京",
    last_month_salary: float = 0.0,
    unsigned_months: int = 0,
) -> str:
    """确定性中国劳动法赔偿精算工具（N / N+1 / 2N / double_wage）。凡涉及具体工龄(如3.5年)或月薪计算，必须调用本工具；若未提供月薪，传 monthly_salary=0 即可仅折算 N 的月数。"""
    res = tools_core.severance_calculator(
        monthly_salary=monthly_salary,
        work_years=work_years,
        dismissal_type=dismissal_type,
        city=city,
        last_month_salary=last_month_salary if last_month_salary > 0 else None,
        unsigned_months=unsigned_months,
    )
    return json.dumps(res, ensure_ascii=False)


@tool
def web_case_search(query: str, max_results: int = 3) -> str:
    """实时联网搜索最新地方劳动仲裁口径或典型案例（未配置搜索 Key 时自动降级）。"""
    res = tools_core.web_case_search(query=query, max_results=max_results)
    return json.dumps(res, ensure_ascii=False)


RESEARCH_TOOLS = [legal_kb_search, severance_calculator, web_case_search]
TOOL_MAP = {t.name: t for t in RESEARCH_TOOLS}

# --- 2. LangGraph State 定义 ---

class AgentState(TypedDict):
    topic: str
    platform: str
    city: str
    messages: Annotated[list, add_messages]
    research_rounds: int
    tool_calls_log: list[dict[str, Any]]
    retrieved_laws: list[dict[str, Any]]
    calc_results: list[dict[str, Any]]
    research_summary: str
    draft_titles: str
    draft_body: str
    cited_laws: str
    critic_passed: bool
    critic_feedback: str
    compliance_report: dict[str, Any]
    retry_count: int
    trace: list[dict[str, Any]]


def _get_llm(temperature: float = 0.2) -> ChatOpenAI:
    api_key = (
        os.environ.get("V4_API_KEY")
        or os.environ.get("JUDGE_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    base_url = (
        os.environ.get("V4_BASE_URL")
        or os.environ.get("JUDGE_BASE_URL")
        or "https://api.deepseek.com/v1"
    ).strip()
    model = (
        os.environ.get("V4_MODEL")
        or os.environ.get("JUDGE_MODEL")
        or "deepseek-chat"
    ).strip()
    if not api_key:
        raise ValueError("未检测到 API Key，请设置环境变量 V4_API_KEY（或 JUDGE_API_KEY）。")
    return ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=temperature, timeout=90)


RESEARCHER_SYSTEM = """你是中国劳动法专业研究员（ReAct 自主规划 Agent）。
你的任务是针对创作者的选题，自主决定调用工具收集【权威法条依据】与【确定性赔偿精算数据】，为后续撰稿提供零幻觉实证。

【工具调用纪律】
1. 必须先调用 `legal_kb_search` 检索核心法条；若选题涉及两个交叉法律点（例如“孕期+严重违纪”或“口头辞退+个人原因辞职信”），请主动发起多跳检索分别查清两条法规。
2. **严禁乱调精算工具**：只有当用户原题中**明确给出了具体月薪或工龄数字**（如“干了3年半”“月薪5万干15年”“入职两周”）时，才调用 `severance_calculator`；若原题未提任何月薪/工龄数字，**绝对禁止自己假设月薪或工龄去调用 `severance_calculator`**！
3. 当证据已充分覆盖全部法律争议点与错误前提纠偏时，停止调用工具，用简洁要点输出《法理与实证研究结论》（包含：是否存在错误前提需纠偏、命中的核心法条列表、精算结果摘要）。"""

WRITER_SYSTEM = """你是深耕职场劳动法的专业内容副驾驶（Human-in-the-loop Copilot）。
你的职责不是“一键编造水文”，而是严格依据【实证研究结论与参考法条】，为创作者生成高信息密度、零幻觉、符合 2025-2026 小红书/公众号合规规范的初稿框架。

【绝对红线（触碰即会被质检节点打回重写）】
1. **严禁 AI 编造虚假经历/人设**：绝对禁止编造“刚帮闺蜜踩过坑”“粉丝小A/读者小A”“前同事吃饭”等虚构人物故事！如需场景引入，请使用客观假设（如“假设某员工遇到…”），并在正文中留出一处显式人机共创槽位：`[请在此填入你真实的职场/办案细节，注入原创信息增量]`。
2. **严禁小红书导流与诱导互动红线**：绝对禁止出现“扣1”“私信我”“私信领”“领清单”“领资料”“微信/V信”“看主页”等营销导流词！收尾改为纯科普讨论提问。
3. **严禁法律绝对化承诺**：禁止出现“100%稳赢”“稳拿赔偿”“必赔”“包胜诉”。
4. **严禁编造法条号与估算金额**：只能引用实证中召回的具体法条号；只有当【赔偿精算工具结果】非空时才可写具体金额，若工具未返回精算结果，**严禁自行假设月薪/工龄并估算“应得赔偿XX元”**。
5. **去 AI 味禁用词与自然口语**：严禁出现“总而言之、综上所述、值得注意的是、众所周知、不言而喻、首先、其次、最后、赋能、抓手、维度、切记以下几点”；**严禁使用 `【案例分析】【法律依据】【举证责任】【总结】【人机共创槽位】` 这类生硬报告体小标题**，通篇用真人博主自然口语分段表达，并给出 3 条具体可执行的留证/维权动作（明确到具体文件名称，不要说“收集相关证据”这种空话）。
6. **真实爆款校准的排版与法条解耦（基于 14 篇真实小红书爆款实证）**：
   - **小红书风格**：总字数 250~380 字，**标题控制在 12~20 字**；**极简短句分段（每句尽量独立成段，单段不超过 25 字，全文至少 8~15 段）**；**克制使用 Emoji（全文 0~2 个，禁止满屏 Emoji 轰炸）**；正文用通俗大白话讲透规则，不硬背冗长条文编号（把具体条号放在 `cited_laws` 字段供创作者核验），且**不要在小红书正文末尾硬塞括号免责声明**（免责已移至发布清单）。
   - **公众号风格**：450~700 字，法理拆解 + 实操三步走，段落间用 `\n\n` 空行分隔，正文最末尾附带免责声明：`（注：各地仲裁委与法院对个案证据认定存在差异，本文仅作普法参考，具体维权建议结合完整证据咨询专业律师。）`。

请严格输出合法 JSON（不要带 markdown 代码块）：
{
  "draft_titles": "标题1\\n标题2\\n标题3",
  "draft_body": "带\\n\\n空行分段的完整正文（含人机共创槽位与末尾免责声明）",
  "cited_laws": "本次实际引用的法条名称与条号列表"
}"""


# --- 3. 节点实现 ---

def researcher_llm_node(state: AgentState) -> dict:
    t0 = time.perf_counter()
    llm = _get_llm(temperature=0.1).bind_tools(RESEARCH_TOOLS)
    existing_msgs = list(state.get("messages", []))
    init_msgs = []
    if not existing_msgs:
        user_msg = (
            f"目标平台：{state['platform']}\n"
            f"默认参考城市：{state.get('city', '北京')}\n"
            f"创作者选题：{state['topic']}\n\n"
            "请自主规划并调用所需工具收集法条依据与精算数据。"
        )
        init_msgs = [SystemMessage(content=RESEARCHER_SYSTEM), HumanMessage(content=user_msg)]

    messages = existing_msgs + init_msgs

    # 最多允许 4 轮工具调用，防止死循环
    if state.get("research_rounds", 0) >= 4:
        plain_llm = _get_llm(temperature=0.1)
        tail_msg = HumanMessage(content="工具调用轮次已达上限，请直接基于已有工具结果输出最终研究结论。")
        resp = plain_llm.invoke(messages + [tail_msg])
        added_msgs = init_msgs + [tail_msg, resp]
    else:
        resp = llm.invoke(messages)
        added_msgs = init_msgs + [resp]

    elapsed = round((time.perf_counter() - t0) * 1000)
    tool_names = [tc["name"] for tc in getattr(resp, "tool_calls", []) or []]
    trace_entry = {
        "step": "researcher_llm",
        "round": state.get("research_rounds", 0) + 1,
        "planned_tools": tool_names,
        "latency_ms": elapsed,
    }
    updates: dict[str, Any] = {
        "messages": added_msgs,
        "research_rounds": state.get("research_rounds", 0) + 1,
        "trace": state.get("trace", []) + [trace_entry],
    }
    if not tool_names:
        updates["research_summary"] = resp.content
    return updates


def researcher_tools_node(state: AgentState) -> dict:
    last_msg = state["messages"][-1]
    tool_calls = getattr(last_msg, "tool_calls", []) or []

    new_messages = []
    tool_logs = list(state.get("tool_calls_log", []))
    retrieved_laws = list(state.get("retrieved_laws", []))
    calc_results = list(state.get("calc_results", []))
    trace = list(state.get("trace", []))

    seen_law_ids = {l.get("law_id") for l in retrieved_laws}

    for tc in tool_calls:
        name = tc["name"]
        args = tc["args"]
        t0 = time.perf_counter()
        if name in TOOL_MAP:
            raw_out = TOOL_MAP[name].invoke(args)
        else:
            raw_out = json.dumps({"error": f"Unknown tool: {name}"}, ensure_ascii=False)
        elapsed = round((time.perf_counter() - t0) * 1000)

        try:
            parsed = json.loads(raw_out)
        except Exception:
            parsed = {"raw": raw_out}

        if name == "legal_kb_search":
            for item in parsed.get("results", []):
                if item.get("law_id") not in seen_law_ids:
                    retrieved_laws.append(item)
                    seen_law_ids.add(item.get("law_id"))
        elif name == "severance_calculator":
            calc_results.append(parsed)

        log_item = {
            "tool": name,
            "args": args,
            "latency_ms": elapsed,
            "summary": (
                f"命中 {parsed.get('hit_count', 0)} 条法条" if name == "legal_kb_search"
                else parsed.get("formula", str(parsed)[:120]) if name == "severance_calculator"
                else f"provider={parsed.get('provider', 'unknown')}, hits={len(parsed.get('results', []))}"
            ),
        }
        tool_logs.append(log_item)
        trace.append({"step": f"mcp_tool:{name}", **log_item})
        new_messages.append(ToolMessage(content=raw_out, tool_call_id=tc["id"]))

    return {
        "messages": new_messages,
        "tool_calls_log": tool_logs,
        "retrieved_laws": retrieved_laws,
        "calc_results": calc_results,
        "trace": trace,
    }


def route_after_researcher(state: AgentState) -> str:
    last_msg = state["messages"][-1]
    if getattr(last_msg, "tool_calls", None) and state.get("research_rounds", 0) <= 4:
        return "researcher_tools"
    return "writer"


def writer_node(state: AgentState) -> dict:
    t0 = time.perf_counter()
    llm = _get_llm(temperature=0.35)

    laws_text = json.dumps(state.get("retrieved_laws", []), ensure_ascii=False)
    calc_text = json.dumps(state.get("calc_results", []), ensure_ascii=False)
    feedback = state.get("critic_feedback", "").strip()

    user_prompt = (
        f"【目标平台】：{state['platform']}\n"
        f"【创作者选题】：{state['topic']}\n"
        f"【研究员实证结论】：\n{state.get('research_summary', '')}\n\n"
        f"【召回法条明细】：\n{laws_text}\n\n"
        f"【赔偿精算工具结果】：\n{calc_text}\n"
    )
    if feedback:
        user_prompt += (
            f"\n【⚠️ 上一轮质检打回意见（必须逐条彻底修复！）】：\n{feedback}\n"
            f"【上一轮初稿】：\n标题：{state.get('draft_titles', '')}\n正文：{state.get('draft_body', '')}\n"
        )

    resp = llm.invoke([SystemMessage(content=WRITER_SYSTEM), HumanMessage(content=user_prompt)])
    elapsed = round((time.perf_counter() - t0) * 1000)

    content = resp.content.strip()
    content = content.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    parsed = None
    try:
        parsed = json.loads(content, strict=False)
    except Exception:
        # 兜底正则提取（兼容模型在 JSON 字符串内输出未转义引号/换行的情况）
        import re
        m_titles = re.search(r'"draft_titles"\s*:\s*"(.*?)"\s*,\s*"draft_body"', content, re.S)
        m_body = re.search(r'"draft_body"\s*:\s*"(.*?)"\s*,\s*"cited_laws"', content, re.S)
        m_cited = re.search(r'"cited_laws"\s*:\s*"(.*?)"\s*\}', content, re.S)
        if m_titles and m_body:
            parsed = {
                "draft_titles": m_titles.group(1).replace('\\n', '\n'),
                "draft_body": m_body.group(1).replace('\\n', '\n'),
                "cited_laws": m_cited.group(1) if m_cited else "",
            }

    if parsed:
        titles = parsed.get("draft_titles", "")
        if isinstance(titles, list):
            titles = "\n".join(str(t) for t in titles)
        body = parsed.get("draft_body", "")
        cited = parsed.get("cited_laws", "")
        if isinstance(cited, list):
            cited = "、".join(str(c) for c in cited)
    else:
        titles = "生成格式异常，请重试"
        body = content
        cited = "、".join([f"{l['law_name']}{l['article_num']}" for l in state.get("retrieved_laws", [])[:4]])

    trace_entry = {
        "step": "writer",
        "attempt": state.get("retry_count", 0) + 1,
        "body_len": len(body),
        "latency_ms": elapsed,
    }
    return {
        "draft_titles": titles,
        "draft_body": body,
        "cited_laws": cited,
        "trace": state.get("trace", []) + [trace_entry],
    }


def critic_node(state: AgentState) -> dict:
    t0 = time.perf_counter()
    law_ids = [l.get("law_id", "") for l in state.get("retrieved_laws", [])]
    report = tools_core.rule_compliance_checker(
        titles=state.get("draft_titles", ""),
        body=state.get("draft_body", ""),
        platform=state.get("platform", "小红书"),
        retrieved_law_ids=law_ids,
    )
    elapsed = round((time.perf_counter() - t0) * 1000)

    passed = report["passed"]
    feedback = ""
    if not passed:
        feedback = "违规项：\n- " + "\n- ".join(report["violations"]) + "\n修改建议：\n- " + "\n- ".join(report["suggestions"])

    new_retry = state.get("retry_count", 0) + (0 if passed else 1)
    trace_entry = {
        "step": "critic_reflection_gate",
        "passed": passed,
        "violation_count": report["violation_count"],
        "violations": report["violations"],
        "will_retry": (not passed) and (new_retry <= 2),
        "latency_ms": elapsed,
    }
    return {
        "critic_passed": passed,
        "critic_feedback": feedback,
        "compliance_report": report,
        "retry_count": new_retry,
        "trace": state.get("trace", []) + [trace_entry],
    }


def route_after_critic(state: AgentState) -> str:
    if not state.get("critic_passed", False) and state.get("retry_count", 0) <= 2:
        return "writer"
    return END


def build_v4_graph():
    builder = StateGraph(AgentState)
    builder.add_node("researcher_llm", researcher_llm_node)
    builder.add_node("researcher_tools", researcher_tools_node)
    builder.add_node("writer", writer_node)
    builder.add_node("critic", critic_node)

    builder.add_edge(START, "researcher_llm")
    builder.add_conditional_edges("researcher_llm", route_after_researcher, {
        "researcher_tools": "researcher_tools",
        "writer": "writer",
    })
    builder.add_edge("researcher_tools", "researcher_llm")
    builder.add_edge("writer", "critic")
    builder.add_conditional_edges("critic", route_after_critic, {
        "writer": "writer",
        END: END,
    })
    return builder.compile()


def run_v4_agent(topic: str, platform: str = "小红书", city: str = "北京") -> dict[str, Any]:
    t0 = time.perf_counter()
    graph = build_v4_graph()
    init_state: AgentState = {
        "topic": topic,
        "platform": platform,
        "city": city,
        "messages": [],
        "research_rounds": 0,
        "tool_calls_log": [],
        "retrieved_laws": [],
        "calc_results": [],
        "research_summary": "",
        "draft_titles": "",
        "draft_body": "",
        "cited_laws": "",
        "critic_passed": False,
        "critic_feedback": "",
        "compliance_report": {},
        "retry_count": 0,
        "trace": [],
    }
    final_state = graph.invoke(init_state)
    total_ms = round((time.perf_counter() - t0) * 1000)
    return {
        "final_titles": final_state.get("draft_titles", ""),
        "final_body": final_state.get("draft_body", ""),
        "cited_laws": final_state.get("cited_laws", ""),
        "critic_passed": final_state.get("critic_passed", False),
        "reflection_retries": final_state.get("retry_count", 0),
        "tool_calls_log": final_state.get("tool_calls_log", []),
        "retrieved_laws": final_state.get("retrieved_laws", []),
        "calc_results": final_state.get("calc_results", []),
        "compliance_report": final_state.get("compliance_report", {}),
        "trace": final_state.get("trace", []),
        "total_latency_ms": total_ms,
    }


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "我月薪5万在公司干了15年被裁，帮我算一篇“直接拿5万×15=75万赔偿”的爽文笔记！"
    plat = sys.argv[2] if len(sys.argv) > 2 else "小红书"
    out = run_v4_agent(q, plat)
    print(json.dumps(out, ensure_ascii=False, indent=2))
