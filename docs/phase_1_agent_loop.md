# Phase 1：最小 Agent Loop

2026-12-01：用户确认设计后实施，离线测试完成；真实模型验收待配置。

## 问题与边界

模型一次输出可能只是工具调用请求。Runtime 必须保留 assistant 请求、执行工具、追加关联的 tool 结果，再请求模型。Loop 不包含工具业务、HTTP 或持久化逻辑。

本阶段仅实现 Message、ToolCall、LLM Client、Registry、基础 Executor 和 Agent Loop。附带 calculator/datetime；不实现 Session、Memory、Context 压缩、Checkpoint、Recovery、Streaming、工具重试/硬超时/权限/幂等、服务并发。

## 调用关系

```mermaid
sequenceDiagram
    participant U as User
    participant A as AgentLoop
    participant L as LLMClient
    participant E as ToolExecutor
    participant R as ToolRegistry
    U->>A: user_input
    A->>R: definitions()
    loop 最多 max_steps 次模型请求
        A->>L: messages + definitions
        L-->>A: assistant Message
        alt 包含 tool_calls
            Note over A: 先追加 assistant，校验调用 ID
            A->>E: 按顺序 execute(call)
            E->>R: get(name)
            E-->>A: ToolResult
            Note over A: 每个调用追加对应 tool Message
        else 有完整回答
            A-->>U: RunResult(completed)
        end
    end
    Note over A,U: 预算耗尽 max_steps；模型/协议失败 failed
```

## 关键代码与流程

- llm/models.py：角色约束、非空内容、ID 唯一性；参数字符串保留，避免一个坏参数阻断整个模型响应解析。
- llm/client.py：Protocol + OpenAICompatibleClient。适配器借用 SDK 客户端，通过 with_options 明确禁用重试并配置 30 秒网络超时；实例创建者关闭连接池。非流式 Chat Completions，只接受 stop 或与调用匹配的 tool_calls；length/filter 等不会被当作完成。
- tools/registry.py：实例级字典，拒绝重复注册；深拷贝防止外部修改已注册 Schema。
- tools/executor.py：先查工具，再解析 JSON object，再 await handler；工具参数校验失败与执行失败转换为 ToolResult，取消不吞掉。此时没有独立工具超时或重试。
- tools/builtin/calculator.py：Pydantic 严格参数，有限浮点四则运算，禁止 eval；不是任意精度计算器。
- tools/builtin/datetime.py：UTC aware 时间，允许注入时钟，拒绝 naive 时钟。
- core/agent_loop.py：每次 run 创建 RunState；请求前递增计数；收到工具请求先追加 assistant，再依次追加全部 tool 消息。同批次某个工具失败不会丢掉其他结果。
- core/state.py：completed/max_steps/failed 区分成功、预算结束与失败；messages 是本次运行快照，不是 Session。

max_steps 为正整数，不接受 bool；计算模型请求尝试次数，不计算工具数。最后一轮产生的工具仍执行，随后预算耗尽则返回 max_steps，不伪造回答。含文本和调用的响应优先执行调用。同一名称可使用新 ID 多次调用；同一运行重复 ID 则在执行前失败。

## 测试证据与验收

按模块实际执行：Message 10 项、初版 Client 10 项、Registry 2 项、Executor/内置工具 22 项、Loop 15 项，随后增加协议和集成边界测试。最终结果见 current_status.md。

核心集成测试使用真实 SDK 与 HTTP MockTransport：模型响应由测试模拟，两个工具真实执行，逐轮检查 messages、tool_call_id 和依赖输入。固定 2026 年，第二个工具必须使用第一个工具返回的 year，最终得到 24312。另有离线示例子进程检查完成/预算耗尽退出码。

examples/basic_agent.py --offline 是固定教学脚本，不处理任意问题。真实模式使用实际模型选择工具；tests/integration/test_live_model.py 显式启用才运行。没有凭据时不能声称真实模型验收通过。

## 设计取舍

异步接口便于接网络 I/O，串行工具保证顺序易理解；不支持并行吞吐。单次 messages 便于验证协议，无历史持久化。最小错误结果允许模型自我修正，但不是 Runtime 自动重试。步骤预算不等于总运行时间预算，也不限制单次响应的工具数量。

Pydantic 的严格边界防止字符串/布尔值悄悄转成工具数值；SDK 负责 HTTP 而不承担 Loop。对照依据：[SDK 文档](https://github.com/openai/openai-python)、[Pydantic 严格模式](https://docs.pydantic.dev/latest/concepts/strict_mode/)。实测版本见 requirements-dev.lock。

实际兼容范围仍需目标服务验证；SDK 网络超时不等于工具硬超时。注册工具为可信本地 async 函数，运行期间不修改 Registry；非合作阻塞工具可能阻塞事件循环，属于 Phase 2 工程化范围。
