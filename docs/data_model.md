# 核心数据模型草案

状态：Phase 1 提议，未实现，待用户确认。不提前建立数据库模型。

| 结构 | 建议字段 | 不变量 |
|---|---|---|
| Message | role、content、tool_calls、tool_call_id | tool 消息必须关联一次 assistant 调用；有调用的 assistant 消息允许 content 为空 |
| ToolCall | call_id、name、arguments_json | 保留模型原始参数字符串，由 Executor 解析及校验；同一响应中 ID 唯一 |
| ToolDefinition | name、description、parameters、handler | schema 与实际校验逻辑对应；重复注册名字拒绝 |
| ToolResult | call_id、ok、content、error_code | 成功/失败均可转为 tool 消息，不回传内部堆栈 |
| RunState | messages、model_calls | 每次运行独立实例；不等同于 Session 或 Checkpoint |
| RunResult | status、final_answer、messages、model_calls、error_code | 明确 completed / max_steps / failed；失败不能伪装最终回答 |

建议用 Pydantic 校验模型/工具边界，内部接口用 typing.Protocol；是否使用这些依赖在 Phase 1 确认时决定。第一版不引入泛型仓储或复杂状态机框架。

后续 Session/Event、Memory、Task、Checkpoint 数据结构在所属 Phase 单独设计。尤其 Checkpoint 必须记录执行位置、任务状态与工具执行记录，不能把消息列表当作恢复协议。
