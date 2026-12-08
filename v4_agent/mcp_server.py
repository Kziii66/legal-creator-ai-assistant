r"""
标准 MCP (Model Context Protocol) Server（兼容 MCP SDK v2.x 与 v1.x）：
将 4 个法律创作者核心工具封装为标准 MCP 协议服务，可直接被 LangGraph MCP Client、Cursor 或 Claude Desktop 接入演示。

启动方式（stdio 模式）：
  python D:\AI_PM_Legal_Creator_Demo\v4_agent\mcp_server.py
"""
try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

import tools_core

mcp = _MCPServer("legal-creator-tools")


@mcp.tool()
def legal_kb_search(query: str, article_num: str = "", top_k: int = 5) -> dict:
    """在 142 条结构化劳动法与司法解释知识库中执行多跳检索，支持按条号精确查询或场景关键词检索。"""
    return tools_core.legal_kb_search(query=query, article_num=article_num, top_k=top_k)


@mcp.tool()
def severance_calculator(
    monthly_salary: float,
    work_years: float,
    dismissal_type: str = "N",
    city: str = "北京",
    last_month_salary: float | None = None,
    unsigned_months: int = 0,
) -> dict:
    """确定性中国劳动法赔偿精算沙箱（N / N+1 / 2N / double_wage），内置北上广深杭三倍社平封顶与12年上限，杜绝算术幻觉。"""
    return tools_core.severance_calculator(
        monthly_salary=monthly_salary,
        work_years=work_years,
        dismissal_type=dismissal_type,
        city=city,
        last_month_salary=last_month_salary,
        unsigned_months=unsigned_months,
    )


@mcp.tool()
def web_case_search(query: str, max_results: int = 3) -> dict:
    """实时联网检索最新地方劳动仲裁口径与司法判例（支持 Tavily / 博查 API，未配置 Key 时优雅降级）。"""
    return tools_core.web_case_search(query=query, max_results=max_results)


@mcp.tool()
def rule_compliance_checker(
    titles: str,
    body: str,
    platform: str = "小红书",
    retrieved_law_ids: list[str] | None = None,
) -> dict:
    """确定性合规质检门禁：检测 AI 味禁用词、AI 虚构经历红线、小红书导流词、法律绝对化用语及免责声明完整性。"""
    return tools_core.rule_compliance_checker(
        titles=titles,
        body=body,
        platform=platform,
        retrieved_law_ids=retrieved_law_ids,
    )


if __name__ == "__main__":
    mcp.run()
