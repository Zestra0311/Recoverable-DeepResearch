# Recoverable-DeepResearch

自主实现单 Agent Runtime，以 DeepResearch 为后续应用场景。需求依据：[项目规范](docs/project_spec.md)。

当前完成 Phase 1 最小 Agent Loop 的实现与离线验证：Message、ToolCall、异步 LLM Client、Registry、Executor，以及 calculator/datetime。真实模型验收待配置凭据后执行；Session、Memory、Context 压缩、Checkpoint、Recovery 尚未实现。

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

Phase 0 基线保存在 phase-0-initialization；Phase 1 在 phase-1-agent-loop 独立分支。已按用户指令推送 Phase 1 分支到 origin；未合并或创建 Tag。
