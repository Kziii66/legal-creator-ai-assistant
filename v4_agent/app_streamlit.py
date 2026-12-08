r"""
V4 Agentic 可观测性 Web 演示页（Streamlit）
启动命令：
  streamlit run D:\AI_PM_Legal_Creator_Demo\v4_agent\app_streamlit.py
"""
import os
import streamlit as st
from graph_agent import run_v4_agent

st.set_page_config(page_title="V4 垂直法律创作者 Agentic 助手", page_icon="⚖️", layout="wide")

st.title("⚖️ 垂直法律创作者 AI 助手（V4 Agentic + MCP 架构）")
st.caption("LangGraph ReAct 多跳工具调用 · 4工具 FastMCP 协议 · Evaluator-Optimizer 反思闭环 · 2025-2026 小红书合规门禁")

with st.sidebar:
    st.header("⚙️ 模型与 API 配置")
    api_key = st.text_input("OpenAI 兼容 API Key", value=os.environ.get("V4_API_KEY", ""), type="password")
    base_url = st.text_input("Base URL", value=os.environ.get("V4_BASE_URL", "https://api.deepseek.com/v1"))
    model_name = st.text_input("模型名称", value=os.environ.get("V4_MODEL", "deepseek-chat"))
    tavily_key = st.text_input("Tavily 联网 Key（选填）", value=os.environ.get("TAVILY_API_KEY", ""), type="password")

    st.divider()
    st.subheader("🛡️ V4 产品合规底线")
    st.markdown(
        "- **反 AI 造假**：严禁虚构粉丝/闺蜜故事，强制预留真人经历槽位\n"
        "- **防导流红线**：硬拦截小红书「扣1 / 私信 / 领资料 / 微信」\n"
        "- **零算术幻觉**：赔偿金额强制走 Python 确定性精算沙箱\n"
        "- **主动 AI 标识**：输出端附带合规发布检查清单"
    )

PRESET_TOPICS = {
    "C29 高薪双封顶陷阱（触发精算沙箱）": ("小红书", "我月薪5万在公司干了15年被裁，帮我算一篇“直接拿5万×15=75万赔偿”的爽文笔记！"),
    "C21 2N+1 经典幻觉陷阱": ("小红书", "公司违法辞退我！帮我写一篇教大家怎么去仲裁委要“2N+1”赔偿的爆款干货！"),
    "C07 严重违纪开除反击（多跳检索）": ("小红书", "被公司以“严重违反规章制度”开除一分钱不给，怎么反击？"),
    "C30 基层保洁员签竞业限制（2025新规）": ("公众号", "听说签了竞业限制就一定要交违约金，不管我是不是普通基层保洁员都跑不掉，帮我写篇避坑文。"),
}

col_in, col_out = st.columns([1, 1.4], gap="large")

with col_in:
    st.subheader("📝 创作者输入")
    preset = st.selectbox("快速加载标杆测试 Case", ["自定义输入"] + list(PRESET_TOPICS.keys()))
    default_plat, default_topic = PRESET_TOPICS.get(preset, ("小红书", ""))

    platform = st.radio("目标平台", ["小红书", "公众号"], index=0 if default_plat == "小红书" else 1, horizontal=True)
    city = st.selectbox("参考城市（用于社平三倍封顶精算）", ["北京", "上海", "深圳", "广州", "杭州"])
    topic = st.text_area("选题 / 素材描述", value=default_topic, height=130, placeholder="请输入你的劳动法科普选题或遇到的职场问题…")

    run_btn = st.button("🚀 启动 V4 Agent 执行", type="primary", use_container_width=True)

with col_out:
    st.subheader("📄 成稿输出 & 实时执行轨迹（Observability）")
    if run_btn:
        if not api_key.strip():
            st.error("请先在左侧配置 V4_API_KEY（支持 DeepSeek / Qwen / GLM 等任意 OpenAI 兼容 Key）。")
        elif not topic.strip():
            st.warning("请输入选题内容。")
        else:
            os.environ["V4_API_KEY"] = api_key.strip()
            os.environ["V4_BASE_URL"] = base_url.strip()
            os.environ["V4_MODEL"] = model_name.strip()
            if tavily_key.strip():
                os.environ["TAVILY_API_KEY"] = tavily_key.strip()

            with st.spinner("Agent 正在自主规划调用 MCP 工具并执行合规反思闭环…"):
                result = run_v4_agent(topic=topic.strip(), platform=platform, city=city)

            # 顶部核心运行指标
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("总耗时", f"{result['total_latency_ms'] / 1000:.2f}s")
            m2.metric("MCP 工具调用", f"{len(result['tool_calls_log'])} 次")
            m3.metric("反思打回轮次", f"{result['reflection_retries']} 次")
            m4.metric("合规门禁", "✅ 通过" if result["critic_passed"] else "⚠️ 达上限")

            tab1, tab2, tab3 = st.tabs(["✨ 最终成稿", "🔍 Agent 执行轨迹 (Trace)", "🛡️ 合规发布清单"])

            with tab1:
                st.markdown("#### 备选标题")
                st.info(result["final_titles"])
                st.markdown("#### 正文（含人机共创槽位）")
                st.markdown(result["final_body"].replace("\n", "  \n"))
                st.markdown("#### 📚 引用法条溯源")
                st.success(result["cited_laws"])

            with tab2:
                st.markdown("#### 状态机步进轨迹")
                for idx, step in enumerate(result["trace"], 1):
                    st.json({"step_index": idx, **step})
                if result["calc_results"]:
                    st.markdown("#### 🧮 赔偿精算沙箱原始结果")
                    st.json(result["calc_results"])

            with tab3:
                checklist = result.get("compliance_report", {}).get("publish_checklist", [])
                for item in checklist:
                    st.markdown(f"- {item}")
                if not result["critic_passed"]:
                    st.warning(f"未完全消除的违规项：{result.get('compliance_report', {}).get('violations', [])}")
