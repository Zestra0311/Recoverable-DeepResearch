# Phase 2：Tool Runtime

2026-12-01：用户确认设计并授权开发及本地 Git 提交。

## 问题背景与模块边界

Phase 1 只能把模型参数解析成对象后调用函数。工程工具还会遇到慢请求、临时故障、越权请求和重复执行。将这些规则放在 Executor，可以让 Loop 保持流程协调职责，让具体工具专注业务。

本阶段实现注册/注销、参数校验、超时、有限重试、错误分类、标准结果、权限及进程内幂等。继续使用现有 Pydantic，不新增运行依赖。Search/Web Fetch/Document Read/File Search/Code Execution 作为 ToolCategory 枚举分类；未实现这些分类的生产工具，研究应用按 Phase 7 推进。

## 调用关系

```mermaid
flowchart TD
    L[Agent Loop] --> R[Registry 获取工具快照]
    R --> P[宿主权限检查]
    P --> V[严格 JSON 与 Pydantic 校验]
    V --> I{有宿主幂等键?}
    I -->|无| E[超时控制下执行工具]
    I -->|有| S[ExecutionStore 原子预留]
    S -->|首次| E
    S -->|重复| W[等待或复用原结果]
    S -->|冲突或容量满| F[标准失败结果]
    E --> T{临时错误且可安全重试?}
    T -->|有剩余次数| B[可取消退避]
    B --> E
    T -->|结束| O[完成执行记录并返回 ToolResult]
    W --> O
    F --> L
    O --> L
```

## 数据结构与文件

| 文件 | 结构或职责 |
|---|---|
| src/agent_runtime/tools/schemas.py | RegisteredTool、ToolCategory、ExecutionPolicy、ExecutionContext、ToolResult |
| tools/registry.py | register/unregister/get/definitions；生成参数 Schema；注册代次 |
| tools/permissions.py | 检查 required_permissions 是否为宿主 permissions 的子集 |
| tools/errors.py | TransientToolError：明确的临时故障标记 |
| tools/records.py | ExecutionRecord、ExecutionStore；Future 合并重复请求 |
| tools/executor.py | 参数解析、授权、幂等、超时、重试、结果分类 |
| core/agent_loop.py | 每轮获取有权限的工具列表；宿主按 call_id 提供业务键；回传结果 |
| examples/tool_runtime.py | 离线重试、缓存复用、冲突及拒绝演示 |
| tests/unit/test_tool_runtime.py | Runtime 边界和并发测试 |
| tests/integration/test_tool_runtime.py | Loop 权限、重试及重复执行集成 |

表中 tools/core 为 src/agent_runtime 下路径。

RegisteredTool 在旧 definition/handler 上增加 arguments_model、policy、required_permissions、category、generation。有约束的参数必须提供 Pydantic 模型；Registry 从模型生成 Schema，避免显示契约与校验逻辑分离。无模型只接受空 Schema 或纯 object Schema，表示任意 JSON 对象，用于兼容简单工具。注册后不修改模型类和 handler 的业务配置。

ExecutionPolicy：timeout_seconds 默认 30，max_attempts 默认 1、范围 1–10；backoff_seconds 默认 0.1，retry_safe 默认 false。数值必须有限；退避按指数增长并封顶 60 秒。

ExecutionContext：宿主传入 scope、permissions 和可选 idempotency_key。它不是模型参数。宿主负责 scope 的用户/业务隔离；权限只是执行准入控制，不是操作系统沙箱。

ToolResult 保留 call_id/ok/content/error_code，增加 attempts、elapsed_seconds、cached。拒绝执行时 attempts=0；执行结束后为尝试次数；取消等中断记录为 null，表示次数未确认。缓存结果携带原执行次数，elapsed_seconds 表示当前调用的等待耗时，cached 表示复用，包括合并中的等待者。

## 执行语义与关键代码

1. Registry 返回独立定义快照。注销只阻止后续调用，不撤销已开始的执行。重新注册生成新代次，相同业务键不能复用旧工具结果。
2. 先检查权限，再解析参数和访问缓存。没有权限不能读取已缓存的结果；Loop 同时隐藏不可用工具，但真正的边界仍在 Executor。
3. JSON 必须为对象；拒绝重复键、NaN、Infinity 和溢出浮点。Pydantic strict 校验发生在 handler 执行前；每次尝试深拷贝已校验参数。
4. 超时用 asyncio.timeout；外部取消继续向调用方传播。仅 timeout 或 TransientToolError 且 retry_safe=true 可自动重试。参数、权限、永久错误和非法输出均不重试。重试结束的最终失败也保存，不能用同键重新启动一轮重试预算。
5. 幂等身份是 (scope, idempotency_key)，指纹包含工具名、注册代次和规范化原始 JSON。对象键顺序不影响指纹，数组顺序影响；1 和 1.0 等表示不同的值不保证合并。参数默认值未显式传入与显式传入也不会自动等价。
6. reserve 内无 await，在同一事件循环中首次请求成为执行者。其他请求 shield 等待共享 Future，并将结果重新关联到自己的 call_id。等待者取消不取消共享执行；执行者取消则记录 execution_interrupted，再传播取消。中断记录不证明外部副作用没有发生。
7. Store 默认最多 1024 个记录，满后拒绝新业务键，已有键仍可重放。没有自动 TTL/LRU 驱逐，以免旧键意外再次执行。记录数量有界，但输入和输出字节大小尚无预算。

AgentLoop.run 接收 context 和 idempotency_keys 映射；默认每次 run 新建 scope。业务键由宿主指定，不能从相同参数推测：例如 datetime 的重复查询可能就是用户希望的新查询。Loop 仍拒绝同一 run 重复 call_id；不同 call_id 可由宿主映射到同一业务键。无键时每次正常执行。

## 测试与验收

测试覆盖注册注销和代次、严格参数与畸形 JSON、权限拒绝及缓存权限、成功和失败重放、不同 scope、同键不同参数/工具、并发重复、等待者取消、执行者取消、退避取消、可安全重试门槛、超时清理、吞掉超时后返回、非法输出、不可重试错误、容量满、无键重复执行，以及原有 SDK/Loop/两个基础工具回归。

新增测试均不需要密钥、不调用真实服务。最新实际检查结果见 current_status.md；真实模型验证仍需要单独配置凭据。

## 工程取舍和生产限制

- 仅支持可信、可协作取消的 async 工具。同步阻塞或永久吞掉取消的 handler 无法被 asyncio 强制停止。单次超时不是进程硬超时；后台任务、子进程等资源由工具自身管理。
- retry_safe 是工具作者对业务语义的承诺；Runtime 无法证明外部服务是否重复产生副作用。具有不确定副作用的工具应默认不重试。
- Store 只存在于当前 Executor；同进程多个 Executor、进程重启和多进程之间不共享。更换 Executor 会丢失保护，不应作为容量满后的自动处理方式。跨重启持久化及恢复协议属于 Phase 5。
- 并发合并只支持同一事件循环；没有线程安全、服务并发限流或跨进程锁。Loop 仍串行处理一批工具调用。
- 错误信息使用固定文本，避免把异常中的凭据返回模型。成功内容由工具作者负责清理。
- 不自动执行代码、不新增网络搜索提供商，也不实现 Session、Memory 或 Checkpoint。
