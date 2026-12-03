# Recoverable-DeepResearch

自主实现单 Agent Runtime，以 DeepResearch 为后续应用场景。需求依据：[项目规范](docs/project_spec.md)。

当前完成 Phase 7 Research Agent 实现与离线验证：搜索、网页/文档阅读、来源和证据管理、多步研究、引用报告、历史与恢复；保留 Phase 1–6。真实联网模型质量待验收。

## 安装与运行

Python 3.11+，本机实测 Windows / Python 3.12.14。在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe examples/basic_agent.py --offline --trace
```

已有虚拟环境可跳过创建。全局 python 若为 Windows Store 占位命令，使用有效 Python 的完整路径。离线演示使用明确标注的脚本客户端，工具实际执行，模型选择由脚本模拟，不能代替真实模型验收。默认演示先查询 UTC 年份，再调用 calculator 乘以 12，经过三次请求得到答案。

真实模型运行（只读取进程环境，不自动加载 .env）：

```powershell
$env:OPENAI_API_KEY = "<your-key>"
$env:OPENAI_MODEL = "<model-with-tool-calling>"
# 可选：$env:OPENAI_BASE_URL = "https://your-provider.example/v1"
.\.venv\Scripts\python.exe examples/basic_agent.py --trace
.\.venv\Scripts\python.exe examples/basic_agent.py --prompt "What is 37 multiplied by 19?"
```

自定义提示仅供真实模型模式使用。需要兼容 Chat Completions 工具调用协议的模型；不承诺所有兼容服务完全一致。SDK 请求超时 30 秒，自动重试为 0。示例拥有并关闭 SDK 客户端。--trace 显示本次消息，可能包含用户输入，不会自动保存日志。

--max-steps 默认 8，表示最多模型请求次数。退出码：0 完成，1 请求预算耗尽或模型失败，2 配置错误。最后一轮工具仍执行并记录结果，但无下一次模型请求时不会生成伪造回答。

`python -m agent_runtime` / `agent-runtime` 保留为离线启动检查；可运行 Agent 示例位于 examples/basic_agent.py。

## 测试与检查

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m build
```

默认测试无需密钥、不请求模型。显式真实模型验收会产生 API 调用：

```powershell
$env:AGENT_RUN_LIVE = "1"
.\.venv\Scripts\python.exe -m pytest -m live -q
Remove-Item Env:AGENT_RUN_LIVE
```

必须同时设置 OPENAI_API_KEY 和 OPENAI_MODEL。验收检查 datetime 与 calculator 分属连续的工具轮次；模型不遵从时测试会失败。

运行依赖：Pydantic 校验消息与工具输入；OpenAI SDK 处理协议与 HTTP。开发依赖：pytest/pytest-asyncio、httpx 假传输、ruff、mypy、build。requirements-dev.lock 为本机版本快照；不含本地 editable 路径，不是跨平台带哈希锁文件。

## 文档与范围

阅读顺序：[AGENTS](AGENTS.md) → [规范](docs/project_spec.md) → [路线图](docs/roadmap.md) → [当前状态](docs/current_status.md)。

实现说明：[架构](docs/architecture.md)、[Phase 1](docs/phase_1_agent_loop.md)、[数据模型](docs/data_model.md)、[设计决策](docs/design_decisions.md)、[审查报告](docs/phase_1_review.md)、[学习记录](docs/learning_notes.md)、[已知问题](docs/known_issues.md)。

Phase 0 基线保存在 phase-0-initialization；Phase 1 分支已推送。Phase 2 从 Phase 1 的 f241c9f 创建 phase-2-tool-runtime，按用户授权保存本地 Git 提交；本阶段未推送、未合并或创建 Tag。

## Phase 2 工具执行演示

```powershell
.\.venv\Scripts\python.exe examples/tool_runtime.py
```

离线展示临时错误重试成功、同业务键复用结果、参数冲突及权限拒绝。handler 总共执行两次（一次临时失败、一次成功）。

[模块设计](docs/phase_2_tool_runtime.md)、[审查](docs/phase_2_review.md)、[Harness 对照](docs/phase_2_harness_comparison.md)。

工具通过 arguments_model 统一生成 Schema 和校验参数；默认仅执行一次，只有 retry_safe=true 的工具才会重试明确临时故障和超时。权限及业务幂等键由宿主提供。无幂等键时每次正常执行；同键重放包含最终失败结果。默认最多 1024 条记录，容量满后拒绝新键，保留旧记录。

超时依赖可信 async 工具配合取消，不能强制停止阻塞函数。内存记录仅对当前 Executor 有效，不能跨重启或跨进程恢复；权限准入不是沙箱。

## Phase 3 会话与上下文

```powershell
.\.venv\Scripts\python.exe examples/session_context.py
```

SQLAlchemy + SQLite 保存完整事件，SessionManager 接入多轮历史，ContextManager 每次请求控制消息和工具 Schema 预算。摘要为有损摘录，关键目标/约束通过 objective/constraints 固定。字节估算不是精确 tokenizer，输出预留不设置 API 输出上限。崩溃占用不自动解除或重执行工具。

[设计](docs/phase_3_session_context.md)、[自审](docs/phase_3_review.md)、[Harness 对照](docs/phase_3_harness_comparison.md)、[最新状态](docs/current_status.md)。用户已授权提交并推送 phase-3-session-context，不合并或创建 Tag。

## Phase 4 长期记忆

```powershell
.\.venv\Scripts\python.exe examples/memory_system.py
# 配置 OPENAI_API_KEY / OPENAI_MODEL 后可显式进行真实模型验证：
.\.venv\Scripts\python.exe examples/memory_system.py --live
```

宿主显式调用 MemoryManager.learn 从完成轮次提取；SessionManager 配置 memory 后自动按用户检索。旧值冲突由宿主按身份和版本解决，记忆可在输入超限时移除。删除不删除原始会话日志，重新提取旧日志可能再次写入。

[模块设计](docs/phase_4_memory_system.md)、[自审](docs/phase_4_review.md)、[Harness 对照](docs/phase_4_harness_comparison.md)、[当前状态](docs/current_status.md)。2026-12-03 用户已授权提交并推送 phase-4-memory-system；不合并或创建 Tag。


## Phase 5 规划与恢复

```powershell
.\.venv\Scripts\python.exe examples/planning_recovery.py
# 显式真实模型验证（需 OPENAI_API_KEY / OPENAI_MODEL，可选 OPENAI_BASE_URL）：
.\.venv\Scripts\python.exe examples/planning_recovery.py --live
```

离线演示生成计划、执行计算节点、中断、重新打开数据库并完成报告。`SessionManager.planning(store)` 提供调度入口；失败后显式 retry_failed，硬退出后确认旧进程停止并使用 abandoned_owner 恢复。已确认工具结果复用，不确定非安全工具等待宿主核对。计划结果保存在 Checkpoint，不自动追加到普通 Session 历史。

[模块设计](docs/phase_5_planning_recovery.md)、[自审](docs/phase_5_review.md)、[Harness 对照](docs/phase_5_harness_comparison.md)、[当前状态](docs/current_status.md)。用户已授权提交并推送 phase-5-planning-recovery；不合并或创建 Tag。


## Phase 6 观测与评测

```powershell
python -m agent_runtime.evaluation.runner --output data/evaluation-phase6
python examples/observability.py
# 配置环境变量后显式请求真实模型：
python examples/observability.py --live
```

评测目录必须不存在。统一入口运行 36 条确定性场景，输出 report.json 和每例 JSONL；失败返回非零退出码。模型响应为脚本，工具和数据库实际运行；场景通过率不能代替真实模型质量。正文默认不采集，Token 用量缺失、价格未配置及非流式 TTFT 都明确为 null。

[模块设计与学习导读](docs/phase_6_observability_evaluation.md)、[评测结果](docs/phase_6_evaluation_report.md)、[自审](docs/phase_6_review.md)、[Harness 对照](docs/phase_6_harness_comparison.md)。分支 phase-6-observability-evaluation 基于 Phase 5 的 02d3ca7，用户授权完成后提交、推送；不合并主分支或创建 Tag。


## Phase 7 Research Agent

```powershell
python -X utf8 -m agent_runtime.research.cli --data data/research-offline
python -X utf8 -m agent_runtime.research.cli --data data/research-offline --history
python -X utf8 -m agent_runtime.research.cli --data data/research-offline --resume <run_id>
python -X utf8 -m agent_runtime.research.cli --data data/research-offline --export <run_id>
# 配置 OPENAI_API_KEY / OPENAI_MODEL / BRAVE_SEARCH_API_KEY 后显式联网：
python -X utf8 -m agent_runtime.research.cli "vLLM 的 KV Cache 管理机制是什么？" --live --data data/research-live
```

离线模式是固定 recovery 夹具，不评估任意问题的语义。真实模式使用 Brave Search 和 OpenAI 兼容模型。新增 httpx 直接运行依赖及 pypdf 文本 PDF 解析。`--documents <root>` 开启本地 txt/md/pdf 阅读。

每条报告结论需引用本任务已保存且已读取的证据；不保证语义正确性。无效报告标记 INVALID_REPORT，offline/live 恢复模式必须一致。PDF 解析不是安全沙箱。

[设计与学习导读](docs/phase_7_research_agent.md)、[自审](docs/phase_7_review.md)、[Harness 对照](docs/phase_7_harness_comparison.md)、[当前状态](docs/current_status.md)。独立分支 phase-7-research-agent 基于 36c2f70，用户授权完成后提交推送，不合并或创建 Tag。
