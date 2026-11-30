# Recoverable DeepResearch / Coding Agent Runtime

## 1. 项目定位

### 1.1 项目目标

构建一个具备任务规划、工具调用、上下文管理、长期记忆、状态持久化和故障恢复能力的 Agent Runtime。

系统支持两类应用：

1. DeepResearch Agent：根据用户问题进行任务拆解、资料搜索、文档阅读、信息整理和报告生成。
2. Coding Agent：根据用户需求分析代码仓库、定位代码、执行测试，并在受控环境中修改代码。

第一阶段以 DeepResearch Agent 作为主要应用场景，Coding Agent 作为后续扩展。

### 1.2 核心技术目标

- 理解并实现 Agent Loop。
- 实现 Tool Registry 和 Tool Runtime。
- 实现 Session 生命周期与持久化。
- 实现 Context Assembly、Token Budget 和上下文压缩。
- 实现短期记忆和长期记忆。
- 实现 Planning、Task State 和任务执行。
- 实现 Checkpoint、Interrupt、Resume 和失败恢复。
- 实现 Trace、日志、评测和成本统计。
- 实现 API 服务、容器化部署和并发控制。

### 1.3 技术栈

| 模块 | 技术选择 |
|---|---|
| 语言 | Python 3.11+ |
| Agent 核心 | 第一阶段自主实现，后续参考 LangGraph |
| LLM | OpenAI 兼容接口，模型可替换 |
| API | FastAPI |
| 数据校验 | Pydantic |
| Session | SQLite + SQLAlchemy |
| Memory | SQLite / 向量检索组件，后续扩展 |
| RAG | BM25 + 向量检索 |
| 异步执行 | asyncio |
| 日志 | Python logging / structlog |
| 测试 | pytest |
| 部署 | Docker |
| 性能测试 | 自定义 Benchmark |

原则：第一版尽量减少依赖，不要同时引入多个 Agent 框架。

---

## 2. 系统总体架构

```text
                    User
                     |
                     v
                FastAPI API
                     |
                     v
               Agent Runtime
                     |
          +----------+----------+
          |          |          |
          v          v          v
       Planner    Context    Session
          |       Manager    Manager
          |          |          |
          +----------+----------+
                     |
                     v
                 Agent Loop
                     |
          +----------+----------+
          |          |          |
          v          v          v
      LLM Client  Tool Runtime  Memory
          |          |          |
          |          v          |
          |      Tool Registry  |
          |          |          |
          |     +----+-----+     |
          |     |    |     |     |
          |   Search Read  Code  |
          |   Tool   Tool  Tool  |
          |                      |
          +----------+-----------+
                     |
                     v
               State Manager
                     |
          +----------+----------+
          |          |          |
          v          v          v
       Checkpoint  Recovery  Event Log
          |          |          |
          +----------+----------+
                     |
                     v
              Observability
                     |
                     v
              Evaluation
```

### 核心设计原则

1. Agent Loop 负责控制执行流程，不直接实现具体工具。
2. Session 负责持久化会话事件。
3. Context Manager 负责组装模型输入。
4. Tool Runtime 负责工具的注册、执行、校验和异常处理。
5. Checkpoint 负责保存可以恢复的执行状态。
6. Observability 负责记录执行过程，而不是仅记录最终回答。
7. Agent 应用层与 Runtime 核心层分离。

---

## 3. 目录结构

```text
agent-runtime/
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── AGENTS.md
│
├── docs/
│   ├── architecture.md
│   ├── roadmap.md
│   ├── data_model.md
│   ├── design_decisions.md
│   └── deepseek_harness_comparison.md
│
├── src/
│   └── agent_runtime/
│       ├── core/
│       │   ├── agent.py
│       │   ├── agent_loop.py
│       │   ├── state.py
│       │   └── exceptions.py
│       │
│       ├── llm/
│       │   ├── client.py
│       │   ├── models.py
│       │   └── streaming.py
│       │
│       ├── tools/
│       │   ├── registry.py
│       │   ├── executor.py
│       │   ├── schemas.py
│       │   └── builtin/
│       │
│       ├── session/
│       │   ├── manager.py
│       │   ├── repository.py
│       │   ├── events.py
│       │   └── models.py
│       │
│       ├── context/
│       │   ├── manager.py
│       │   ├── assembler.py
│       │   ├── token_budget.py
│       │   └── compaction.py
│       │
│       ├── memory/
│       │   ├── extractor.py
│       │   ├── store.py
│       │   └── retriever.py
│       │
│       ├── planning/
│       │   ├── planner.py
│       │   ├── task.py
│       │   └── scheduler.py
│       │
│       ├── recovery/
│       │   ├── checkpoint.py
│       │   └── recovery_manager.py
│       │
│       ├── observability/
│       │   ├── tracer.py
│       │   ├── logger.py
│       │   └── metrics.py
│       │
│       └── applications/
│           ├── research_agent.py
│           └── coding_agent.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── evaluation/
│
├── benchmarks/
│
├── scripts/
│
└── examples/
```

实际开发中可以逐步创建目录，不需要第一天就实现所有模块。

---

## 4. 分阶段开发计划

### Phase 0：项目初始化与架构设计

目标：建立工程基础和开发规范。

任务：

1. 初始化 Python 项目。
2. 配置 pyproject.toml。
3. 配置 pytest、ruff、mypy。
4. 建立 README、架构文档。
5. 配置日志和环境变量。
6. 建立 Git 分支管理规范。
7. 定义模块边界和核心数据结构。

交付物：

- 可以运行的项目。
- 基础测试通过。
- 初始架构图。
- 项目开发规范。

验收标准：

- 可以通过统一命令安装和运行。
- pytest 可以执行。
- API Key 不进入 Git。
- 目录结构清晰。

### Phase 1：最小 Agent Loop

目标：理解 Agent 最基本的运行机制。

实现：

1. LLM Client。
2. Message 数据结构。
3. Tool Call 数据结构。
4. Tool Registry。
5. Tool Executor。
6. Agent Loop。

执行流程：

```text
User Input
    |
    v
LLM Request
    |
    v
LLM Response
    |
    +---- Final Answer
    |
    +---- Tool Call
             |
             v
        Execute Tool
             |
             v
        Tool Result
             |
             v
        LLM Request
```

实现两个基础工具：

- calculator
- datetime

重点学习：

- Function Calling。
- Tool Schema。
- Tool Call 参数解析。
- 多轮模型请求。
- Agent 最大执行步数。
- 执行终止条件。

验收标准：

1. 可以执行至少两个连续工具调用。
2. 工具执行结果可以正确返回模型。
3. 模型能够根据工具结果给出最终回答。
4. 可以限制最大执行次数。
5. 工具异常不会导致整个程序崩溃。

### Phase 2：Tool Runtime

目标：从简单函数调用升级到具备工程能力的工具执行系统。

实现：

1. 工具注册与注销。
2. 工具参数 Schema 校验。
3. 超时控制。
4. 重试机制。
5. 异常分类。
6. 执行结果标准化。
7. 工具权限控制。
8. 幂等键与重复执行保护。

工具分类：

- Search Tool
- Web Fetch Tool
- Document Read Tool
- File Search Tool
- Code Execution Tool

重点学习：

- asyncio。
- 异步任务管理。
- 超时与取消。
- 幂等性。
- 错误处理。
- 工具安全边界。

验收标准：

工具失败、超时、参数错误、重复调用等场景都有明确的处理方式。

### Phase 3：Session 与 Context Management

目标：实现完整的多轮对话和上下文管理。

Session 数据结构：

```text
Session
  ├── session_id
  ├── user_id
  ├── created_at
  ├── updated_at
  └── events
```

Event 类型：

- user_message
- assistant_message
- tool_call
- tool_result
- task_started
- task_completed
- checkpoint_created

Context Manager 负责：

1. 加载 Session 历史。
2. 获取相关 Memory。
3. 获取当前任务状态。
4. 获取工具 Schema。
5. 组装 System Prompt。
6. 控制 Token Budget。
7. 裁剪和压缩历史消息。

重点学习：

- Context Window。
- Token Budget。
- Context Engineering。
- 历史消息裁剪。
- 摘要压缩。
- Prefix Cache 的基本原理。

验收标准：

1. 多轮对话能够保持上下文。
2. 不同 Session 相互隔离。
3. 服务重启后可以读取历史。
4. 长对话不会无限增加模型输入。
5. 上下文压缩后保留关键任务信息。

### Phase 4：Memory System

目标：实现跨 Session 的长期记忆。

区分：

Short-term Memory：
当前会话中的消息、任务状态和临时信息。

Long-term Memory：
用户偏好、长期目标、重要事实、历史经验。

实现：

1. Memory Extraction。
2. Memory Storage。
3. Memory Retrieval。
4. Memory Update。
5. Memory Deletion。
6. Memory Conflict Resolution。

设计基本流程：

```text
Conversation
     |
     v
Memory Extraction
     |
     v
Importance Filtering
     |
     v
Memory Storage
     |
     v
Future Session
     |
     v
Memory Retrieval
     |
     v
Context Assembly
```

验收标准：

1. 一个 Session 中的重要信息能够在另一个 Session 中被检索。
2. 可以更新和删除记忆。
3. 能够区分临时信息和长期信息。
4. 记忆检索结果能够进入上下文。
5. 不相关记忆不会大量污染 Context。

### Phase 5：Planning 与可恢复任务执行

目标：让 Agent 从简单问答升级为复杂任务执行系统。

以 DeepResearch 为例：

```text
User Question
     |
     v
Task Planner
     |
     v
Task Decomposition
     |
     v
Task State
     |
     +---- Search
     |
     +---- Read
     |
     +---- Analyze
     |
     +---- Synthesize
     |
     v
Final Report
```

实现：

1. Task Planner。
2. Task Decomposition。
3. Task Dependency。
4. Task Status。
5. Task Scheduler。
6. Checkpoint。
7. Interrupt。
8. Resume。
9. Retry。
10. Failure Recovery。

任务状态：

- PENDING
- RUNNING
- COMPLETED
- FAILED
- INTERRUPTED
- CANCELLED

Checkpoint 应至少保存：

- Task ID。
- Session ID。
- 当前执行步骤。
- 已完成任务。
- 未完成任务。
- 工具执行记录。
- 必要的上下文状态。

特别注意：

不要只保存 Agent 的消息历史就认为已经实现 Recovery。

必须明确哪些操作可以安全重试，哪些操作需要人工确认，以及如何避免重复执行有副作用的工具。

验收标准：

1. 复杂任务可以拆分和执行。
2. 可以在指定节点主动中断。
3. 进程重启后可以恢复未完成任务。
4. 已完成任务不会无条件重复执行。
5. 恢复后能够继续执行并最终完成任务。

### Phase 6：Observability 与 Evaluation

目标：建立可观测、可评估的 Agent 系统。

记录：

- Trace ID。
- Session ID。
- Task ID。
- Step ID。
- LLM Request。
- LLM Response。
- Tool Call。
- Tool Result。
- Token Usage。
- Latency。
- Error。
- Retry Count。

指标：

| 指标 | 含义 |
|---|---|
| Task Success Rate | 任务完成率 |
| Tool Success Rate | 工具执行成功率 |
| Recovery Success Rate | 故障恢复成功率 |
| Average Steps | 平均执行步数 |
| Average Tool Calls | 平均工具调用次数 |
| TTFT | 首 Token 延迟 |
| Total Latency | 任务总耗时 |
| Token Cost | Token 消耗 |

建立 30–50 条初始测试任务。

分别覆盖：

- 简单任务。
- 多工具任务。
- 长上下文任务。
- 工具失败任务。
- 中断恢复任务。
- Memory 检索任务。

验收标准：

能够通过统一脚本运行测试集，输出结构化评测结果和失败案例。

### Phase 7：Research Agent 应用

目标：基于 Runtime 构建真正可用的 DeepResearch Agent。

实现：

1. Search。
2. Web Fetch。
3. Document Reader。
4. Source Management。
5. Research Planning。
6. Multi-step Research。
7. Report Generation。
8. Citation。
9. Research History。

测试问题示例：

- vLLM 的 KV Cache 管理机制是什么？
- 不同推理引擎在 Continuous Batching 上有什么差异？
- Agent Memory 有哪些主流设计？
- CUDA Graph 对 LLM 推理有什么影响？

验收标准：

输入一个复杂技术问题，系统可以完成搜索、阅读、分析、引用和报告生成，并保留执行过程。

### Phase 8：工程化与 AI Infra 扩展

目标：使项目具备生产环境工程基础，并为后续 AI Infra 学习做准备。

实现：

1. FastAPI 服务。
2. Docker 部署。
3. 并发任务管理。
4. 数据库连接池。
5. 结构化日志。
6. Metrics。
7. 模型接口抽象。
8. LLM Gateway。
9. 推理服务 Benchmark。

后续研究：

- vLLM。
- SGLang。
- KV Cache。
- Continuous Batching。
- PagedAttention。
- Prefix Caching。
- Quantization。
- GPU Memory。
- TTFT / TPOT。
- Throughput。

验收标准：

能够独立启动服务，运行并发测试，统计延迟、吞吐量和 Token 成本。

---

## 5. DeepSeek Harness 对照学习计划

原则：先理解自己的实现，再阅读 DeepSeek Harness 对应模块。

| 阶段 | Harness 学习内容 | 学习任务 |
|---|---|---|
| Phase 1 | core/agent-loop | 对照 Agent 执行流程 |
| Phase 2 | core/tools | 对照工具注册和执行 |
| Phase 3 | core/session | 对照事件日志和历史恢复 |
| Phase 3 | core/system-prompt | 对照上下文和工具 Schema 组装 |
| Phase 4 | Memory / Session Query 相关能力 | 对照记忆存储和检索 |
| Phase 5 | Agent、Subagent、Session | 对照任务执行和 Agent 生命周期 |
| Phase 6 | Telemetry / Trace | 对照可观测性设计 |
| Phase 8 | Sandbox、LLM Adapter | 对照执行隔离和模型适配 |

每个模块需要形成一份独立分析文档：

1. 官方实现解决了什么问题？
2. 核心数据结构是什么？
3. 核心执行流程是什么？
4. 设计上有什么优点？
5. 我的实现与它有什么差异？
6. 哪些设计值得借鉴？
7. 哪些设计对当前项目过于复杂？

注意：DeepSeek Harness 是参考对象，不要求复制其完整插件体系，也不要求一次读完整个仓库。

---

## 6. Codex 开发协作规范

### 6.1 Codex 的角色

Codex 是项目开发助手，不是项目架构决策的唯一负责人。

我需要自己掌握：

- 模块设计。
- 核心数据结构。
- 执行流程。
- 关键算法。
- 测试结果。
- 设计取舍。

Codex 可以负责：

- 阅读代码。
- 创建文件。
- 实现模块。
- 编写测试。
- 运行测试。
- 排查错误。
- 重构代码。
- 更新文档。
- 代码审查。

### 6.2 每个阶段的标准开发流程

1. 先让 Codex 阅读 README、AGENTS.md 和当前阶段文档。
2. 让 Codex 分析当前代码结构。
3. 要求它给出实现方案，不立即修改代码。
4. 自己确认设计和模块边界。
5. 让 Codex 分步骤实现。
6. 每个重要功能编写测试。
7. 执行测试并检查结果。
8. 让 Codex 进行代码审查。
9. 更新架构文档和开发日志。
10. 提交 Git，进入下一阶段。

### 6.3 每阶段通用 Codex Prompt

```text
你现在是这个项目的高级 Python Agent 工程师。

请先阅读：
1. README.md
2. AGENTS.md
3. docs/architecture.md
4. docs/roadmap.md
5. 当前阶段相关文档

当前开发阶段：Phase X

本阶段目标：
[填写阶段目标]

本阶段任务：
[填写具体任务]

开发要求：

1. 先分析现有项目结构和代码。
2. 先给出实现方案，不要立即修改文件。
3. 明确模块职责、核心数据结构和调用关系。
4. 明确需要新增和修改的文件。
5. 给出测试方案和验收标准。
6. 等待我确认后再开始实现。
7. 遵循现有代码风格和模块边界。
8. 不要为了简单实现引入不必要的依赖。
9. 不要擅自修改与当前阶段无关的模块。
10. 核心逻辑必须有单元测试。

完成后：
- 运行相关测试。
- 检查异常处理。
- 检查类型定义。
- 更新相关文档。
- 总结实现方案和设计取舍。
- 明确还有哪些未完成事项。

不要声称测试通过，除非实际执行并获得成功结果。
```

### 6.4 每阶段代码审查 Prompt

```text
请对当前阶段的实现进行一次严格的代码审查。

重点检查：

1. 是否符合架构设计。
2. 是否存在模块耦合。
3. 是否存在状态管理问题。
4. 是否存在并发和异步问题。
5. 是否存在异常处理遗漏。
6. 是否存在资源泄漏。
7. 是否存在重复执行和幂等性问题。
8. 测试是否覆盖主要边界条件。
9. 是否存在安全问题。
10. 是否存在不必要的复杂实现。

请按严重程度输出问题：
- Critical
- High
- Medium
- Low

先给出审查报告，不要直接修改代码。
```

### 6.5 Git 分阶段管理

每个 Phase 使用独立分支：

```bash
git checkout main
git pull
git checkout -b phase-1-agent-loop
```

开发、测试完成后：

```bash
git add .
git commit -m "feat: implement agent loop"
git push -u origin phase-1-agent-loop
```

验证通过后合并回 main，并创建阶段版本 Tag。

后续 Phase 从最新 main 创建新分支。

不要把未完成的功能混入已经验证通过的版本。

---

## 7. 项目最终交付标准

最终需要交付的不只是代码，而是以下内容：

### 代码

- 可运行的 Agent Runtime。
- Research Agent 应用。
- Session 和 Memory。
- Tool Runtime。
- Recovery。
- Observability。
- Evaluation。
- API 与 Docker 部署。

### 技术文档

- 系统架构图。
- 模块设计文档。
- Agent Loop 时序图。
- Session 数据模型。
- Context 管理方案。
- Recovery 机制。
- Benchmark 报告。
- DeepSeek Harness 对比分析。

### 项目展示

至少准备三个 Demo：

1. 多工具调用完成 DeepResearch。
2. 长对话上下文压缩与 Session 恢复。
3. Agent 执行过程中人为制造故障，随后成功恢复。

### 面试讲述

能够回答：

1. 为什么设计独立的 Agent Runtime？
2. Agent Loop 如何工作？
3. Session 和 Memory 有什么区别？
4. Context 如何组装和压缩？
5. Tool Runtime 如何管理执行？
6. Recovery 如何保证状态一致？
7. 如何评估 Agent 的稳定性？
8. 如何优化 Agent 的延迟和 Token 成本？
9. 与 DeepSeek Harness 相比，你的架构有什么差异？
10. 如果要支持高并发，系统应该如何演进？

---

## 8. 开发优先级

第一优先级：

Agent Loop、Tool Runtime、Session、Context、Recovery。

第二优先级：

Memory、Planning、Evaluation、Observability。

第三优先级：

Research Agent、Coding Agent、Multi-Agent、API、Docker。

第四优先级：

LLM Serving、推理优化、GPU 性能分析。

不要在第一版中追求复杂 Multi-Agent、完整前端、复杂向量数据库和分布式架构。

先把单 Agent 的可靠执行链路做好，再逐步扩展。