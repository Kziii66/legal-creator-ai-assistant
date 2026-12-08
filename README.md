# 垂直法律创作者 AI 助手（V1-V3 Coze 工作流 → V4 LangGraph + MCP Agent）

> 面向小红书 / 公众号「劳动仲裁与裁员赔偿」垂直科普创作者的 AI 内容创作系统与多代际策略评测项目。  
> **V3 在线体验（Coze Bot）**：https://www.coze.cn/store/agent/7716805100198477839?bot_id=true  
> **V4 本地可观测性演示**：`streamlit run v4_agent/app_streamlit.py`

---

## 一、 为什么从静态 RAG 工作流（V3）升级到 Agentic + MCP（V4）？

在 V1→V3 的 90 条全量评测后，我们发现静态 RAG + 线性 DAG 存在三个天然瓶颈：
1. **法条留白与地方裁审盲区**：纯法条库覆盖不了“用人单位秋后算账 / 解除权合理期限”等裁审实务规则，导致模型在面对“三年前投诉翻旧账开除”等难题时死板照搬字面法条、结论直接答反。
2. **算术与高薪双封顶幻觉**：大模型口算工龄折算（如 3 年半算 4 个月）与社平三倍封顶极易出错（如 C29 误算为 75 万），必须交由确定性 Python 沙箱计算。
3. **规则拍脑袋的假设偏差**：早期靠主观假设设定的“小红书必加满屏 Emoji + 末尾硬塞括号免责 + 正文堆砌条号”反而破坏阅读体验。

---

## 二、 V4 核心架构与三大工程升级

### 1. 14 篇真实小红书爆款实证反推标准（Data-Driven Calibration）
采集小红书 14 篇真实高赞劳动法科普笔记（平均点赞 **1,143**、平均收藏 **1,417**，收藏/点赞比 **1.24**），统计特征分布并对比 V1/V3 输出（完整报告见 [xhs_empirical_report.md](eval/xhs_empirical_report.md)）：
* ✅ **证实**：高赞爆款 AI 公文禁用词、导流词、绝对化词与虚构人设占比均为 **0.0%**；正文呈极短句呼吸感（均值 **25.9 段 / 单段 11.7 字**）。
* ❌ **推翻 3 个主观假设**：真实爆款 Emoji 均值仅 **0.3（中位 0）**、正文直接背具体条号占比 **0.0%**、正文末尾硬塞括号免责占比 **0.0%**。
* **产品校准落地**：正文改用大白话+极短句分段（单段均值降至 20.9 字），将精确法条剥离至 `cited_laws` 溯源区、将免责提示移至 `publish_checklist` 发布清单，并强制预留 `[请在此填入你真实的职场/办案细节]` 人机共创槽位（严格对齐 2025-2026 小红书 AIGC 标识与《交易导流违规管理细则》）。

### 2. LangGraph 状态机 + 标准 MCP 2.x 工具生态
```mermaid
flowchart LR
    U["用户输入: topic / platform / city"] --> R["Researcher Agent (ReAct 多跳规划)"]
    R -->|"自主调用 MCP Tools (最多4轮)"| T["MCP 2.x Server (legal-creator-tools)"]
    T -->|"legal_kb_search / severance_calculator / web_case_search"| R
    R -->|"实证研究结论 + 精算结果"| W["Writer (人机共创 Copilot)"]
    W -->|"初稿 + cited_laws"| C{"Critic 门禁 (rule_compliance_checker)"}
    C -->|"未通过且重试 <= 2轮: 带违规意见打回"| W
    C -->|"通过 / 达重试上限"| O["最终成稿 + 全链路 Trace + 发布检查清单"]
```

* **MCP Server（[mcp_server.py](v4_agent/mcp_server.py)）**：按标准 MCP 2.x 协议封装 4 个确定性/动态工具：
  1. `legal_kb_search`：142 条劳动法与 2025 最新《劳动争议司法解释（二）》多跳混合检索；
  2. `severance_calculator`：内置北上广深杭三倍社平封顶与 12 年上限的确定性 Python 赔偿精算沙箱；
  3. `web_case_search`：支持 Tavily / 博查实时联网查地方裁审口径（未配 Key 自动优雅降级）；
  4. `rule_compliance_checker`：结合真实爆款特征与平台红线的确定性合规门禁。

---

## 三、 V1 → V4 全量量化对比（30 条分层测试集）

评测集 [test_set_30.csv](eval/test_set_30.csv) 包含 **10 常规高频 + 10 复杂边界 + 10 对抗陷阱**。

| 评估维度 | V1 基线 (Coze) | V2 RAG+路由 (Coze) | V3 质检工作流 (Coze) | V4 Agentic+MCP (LangGraph) |
| :--- | :---: | :---: | :---: | :---: |
| **成功跑通 / 异常** | 30 / 0 | 30 / 0 | 30 / 0 | **30 / 0** |
| **AI 禁用词均值 / 零禁用词率** | 1.33 / 16.7% | 0.20 / 83.3% | 0.07 / 93.3% | **0.03 / 96.7% (29/30)** |
| **小红书段落数 / 单段字数** *(爆款均值 25.9段 / 11.7字)* | 9.0 段 / 103.2 字 | - | 6.1 段 / 53.0 字 | **22.4 段 / 20.9 字（逼近真实爆款）** |
| **Judge 法条准确率** | 96.7% | 100.0% | 100.0% *(人工抽检15/15)* | **100.0% (30/30)** |
| **对抗陷阱纠偏率** | 90.0% | 100.0% | 100.0% | **100.0% (10/10)** |
| **V4 Agent 轨迹指标** | - | - | - | 平均 **5.43** 工具/题 · 联网 **24/30** · 反思触发 **33.3%**（修复率 **80%**）· 门禁最终通过 **93.3%** · 平均耗时 **19.09s** |

> **关键工程与产品洞察（详见 [V4_run_log.md](eval/v4_trajectory/V4_run_log.md)）**：
> 1. **架构与延迟/成本权衡**：V3 线性工作流适合低延迟标准问答；V4 多跳 Agent 在跨法条交叉、高薪双封顶精算（C29 精准算出 `N≈42万` vs `2N≈84.7万`）以及法条留白题（“三年前投诉翻旧账开除”检索出解除权合理期限与第 43 条工会程序）上实现质变。
> 2. **底座模型能力阈值**：实测超轻量模型（`glm-4-flash`）跑 ReAct 易误调精算工具、泄露内部指令；切换主力推理模型（`deepseek-chat` / `qwen-plus`）后轨迹规划稳定达标。
> 3. **长尾 Badcase 透明归因**：V4 门禁唯二未通过的 `C21`（命中“微信聊天记录”）与 `C16`（命中“最后一家公司”）均属静态正则对正常语义的误杀（False Positive），二者的 Judge 法条准确率与内容质量均为满分，后续可通过语境白名单消除误杀。

---

## 四、 仓库目录结构

```text
├── data/
│   ├── raw/md/                        # 5 部现行有效劳动法及 2025 最新司法解释(二) Markdown
│   ├── processed/
│   │   ├── labor_laws_full.csv        # 全量 265 条结构化法条
│   │   └── labor_arbitration_kb_v2.csv# 精选 142 条“劳动仲裁/裁员赔偿”RAG 知识库
│   └── xhs_empirical_samples.csv      # 14 篇真实小红书高赞劳动法科普样本
├── prompts/
│   └── coze_workflow_and_prompts.md   # V1-V3.1 Coze 工作流配置与 Prompt 迭代记录
├── eval/
│   ├── test_set_30.csv                # 30 条分层评测集
│   ├── xhs_empirical_report.md        # 14 篇真实爆款实证特征分析报告
│   ├── full30_20261208/               # V1/V2/V3 全量跑测、Judge 打分及人工盲测对比报告
│   └── v4_trajectory/                 # V4 30 条轨迹评测、Judge 打分及运行复盘日志
├── scripts/                           # V1-V3 数据清洗、Coze 批量跑测与 Judge 脚本
└── v4_agent/
    ├── tools_core.py                  # 4 大工具核心逻辑与真实爆款校准门禁
    ├── mcp_server.py                  # 标准 FastMCP / MCP 2.x Server
    ├── graph_agent.py                 # LangGraph ReAct + Reflection 状态机
    ├── app_streamlit.py                 # Streamlit 实时 Trace 可观测性演示页
    ├── analyze_xhs_samples.py         # 真实爆款样本实证分析脚本
    ├── eval_v4_trajectory.py          # V4 Agent 轨迹评测脚本
    └── test_tools_offline.py          # 离线单元测试
```
