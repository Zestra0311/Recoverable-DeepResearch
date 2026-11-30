# Phase 1：最小 Agent Loop 设计建议

**待确认，尚未实现。** 本文仅建议下一阶段方案，不授权开始编码。

## 问题背景

模型会返回最终回答，也可能要求调用工具。必须有人保存消息、执行工具、把结果回传并再次请求模型。缺少 Loop 会导致只执行一次模型调用，或者无界循环；混用调用 ID 会让模型无法识别工具结果。

## 设计思路

Loop 只协调流程。LLM Client 适配 OpenAI 兼容接口；Registry 提供工具定义；Executor 解析参数、调用处理器并转换预期异常。先使用可编排响应的 FakeLLM 验证，再接真实模型适配器。生产 SDK 的超时与默认重试必须显式配置，避免隐藏重试语义。

Phase 1 提供 calculator（只支持明确的算术运算及有限数值，不用 eval）与 datetime（带时区的时间，测试注入时钟）。Phase 2 再实现通用超时、重试、权限和幂等框架。

## 架构图

```mermaid
sequenceDiagram
    participant U as User
    participant A as AgentLoop
    participant L as LLMClient
    participant E as ToolExecutor
    participant R as ToolRegistry
    U->>A: input / max_steps
    A->>R: 获取工具 schema
    loop 最多 max_steps 次模型请求
        A->>L: messages + schemas
        L-->>A: assistant response
        alt 有 tool_calls
            A->>E: 逐个 ToolCall
            E->>R: 查找定义与处理器
            E-->>A: ToolResult
            Note over A: 保存 assistant 和对应 tool 消息
        else 有最终回答
            A-->>U: completed
        end
    end
    Note over A,U: 用尽预算返回 max_steps；协议/模型错误返回 failed
```

## 数据结构与执行流程

具体字段见 data_model.md。`max_steps` 定义为最大模型请求次数，必须为正整数；不是工具次数。一次响应包含多个调用时串行处理并为每个 ID 追加结果，不擅自并行。

1. 建立本次独立 messages，加载系统提示与用户输入。
2. 检查请求预算，调用 LLM 并递增实际请求计数。
3. 校验响应，先保存 assistant 消息；有工具调用时不把同一响应的文字当成最终回答。
4. 按顺序执行工具；未知工具、参数错误、工具业务异常转换为关联 call_id 的失败结果，提供模型修正机会。
5. 保存全部 tool 消息；若预算尚足，继续请求模型。最后一轮的工具执行后可返回 max_steps，结果保留，但不伪造模型最终回答。
6. 无工具且有回答则 completed；空响应、重复调用 ID 等协议错误、模型接口失败则 failed。取消向上传播，不能被宽泛异常处理吞掉。

## 关键代码计划与文件变更

目前只有离线启动入口，不提供伪称已实现的代码讲解。确认后分模块提交：

| 顺序 | 新增/修改文件 | 用途 |
|---|---|---|
| 1 | llm/models.py、llm/client.py、tests/unit/test_llm_models.py、test_llm_client.py | 消息、调用、模型响应与适配；Fake 客户端放 tests |
| 2 | tools/schemas.py、registry.py、executor.py、builtin/calculator.py、builtin/datetime.py；对应单测 | 最小工具契约与执行 |
| 3 | core/state.py、exceptions.py、agent_loop.py、tests/unit/test_agent_loop.py | 循环、结果和终止 |
| 4 | examples/basic_agent.py、tests/integration/test_agent_loop.py | 离线完整轨迹与显式真实模型示例 |
| 配套 | pyproject.toml、.env.example、README、architecture、roadmap、data_model、current_status、learning_notes、known_issues | 依赖、配置、文档和验证证据 |

每次只实现一个上述明确模块，不一次铺开所有代码。拟新增 OpenAI SDK 处理网络协议、Pydantic 校验边界、pytest-asyncio 测试异步接口；具体版本在批准阶段核对官方文档后确定。

## 测试与验收

- 直接最终回答；两轮连续工具调用后回答；单次响应多个工具调用保持顺序与 ID 配对。
- calculator 正常运算、除零、非法操作、非有限数值；datetime 固定时钟与时区行为。
- 未知工具、无效 JSON、参数错误、工具抛异常；模型收到可理解的失败结果。
- max_steps=1、边界 N、非法预算；验证模型请求次数，避免无限循环。
- 空响应、重复 ID、模型异常、取消传播；不同运行消息隔离。
- FakeLLM 集成测试无需密钥；真实模型冒烟显式开启，不作为默认离线测试的前提。
- Phase 1 验收严格对应规范五项：连续两次调用、结果正确回传、最终回答、步数限制、工具错误不使程序崩溃。

工具硬超时、跨进程重复执行防护（Phase 2/5）、服务重启历史（Phase 3）、上下文超长（Phase 3）、崩溃恢复（Phase 5）、服务并发（Phase 8）分别在后续阶段验收，不以当前测试替代。

## 工程取舍

异步接口便于后续网络 I/O，串行工具简化顺序和副作用推理；代价是不能利用独立工具的并行吞吐。同步 Loop 更容易上手，但后续需改造接口；直接使用框架可以缩短业务开发，却不符合本项目自主理解机制的目标。

第一版不自动重试，因为超时不代表工具没产生副作用。生产恢复需要工具执行记录、幂等键、事务边界及执行结果不确定时的处理。单纯保存消息只能恢复对话，不能保证任务安全继续。
