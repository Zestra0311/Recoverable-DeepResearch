# Phase 2 工具注册与执行：Harness 对照

2026-12-01；只读参考 ../deepseek-harness，HEAD 为 4b399c39a6d1479cd84ca591b4d7c88e24d38a96。已检查 packages/core/tools 工作区无修改。未运行 Harness 测试，不声明参考版本是上游最新。

## 本项目问题

将工具契约、权限、重试与调用顺序分离，同时避免重复请求产生重复副作用。当前使用一个 Registry、一个 Executor 和进程内执行记录。

## 已读取的证据

- packages/core/tools/src/index.ts：ToolLayer、ToolsService.register、restrict、view、get。register 校验输出契约及 timeoutMs，并通过 layers.effect 注册，返回注销 disposer；view 组合分层注册和限制。
- packages/core/tools/src/executor.ts：ToolBatchInput、ToolCallResult、ToolBatchResult、ToolExecutor、ToolBatchExecutionError。接口明确携带取消信号、可选并发覆盖和 Agent/日志归属，要求按输入顺序返回结果。这里是接口契约，不是所有实现遵守契约的验证。
- packages/core/tool-executor-native/src/index.ts：NativeToolExecutor.describe 用 projectToolSchema 生成模型输入；execute 委托 executeToolBatch 和 ToolExecutionPipeline。仅核对入口，未沿 pipeline 完成执行器审计。
- packages/core/tools/tests/schema.spec.ts：已读开头关于统一 Schema DSL、开放/关闭对象和非法 Schema 拒绝的用例；未执行测试。

## 核心结构与流程

源码事实：Harness 的注册视图按 scope 分层，工具执行由选定 executor 插件负责；NativeToolExecutor 将批处理交给统一 pipeline。本项目 Registry 仅管理实例级工具，ExecutionContext 承载宿主权限和业务作用域，Executor 直接执行单个调用。

设计判断：分离工具可见性和执行入口有利于扩展模型展示形式；对本项目有价值的是职责拆分、执行前再检查权限和统一参数契约。分层插件生命周期、Agent/Session 日志归属、程序化工具调用目前增加的复杂度超过收益，因此暂不引入。

本项目用 Pydantic 模型同时生成 Schema 和校验参数，Harness 已读部分使用自己的 Schema DSL 与投影。不能从本次阅读推断 Harness 的幂等、重试或硬超时保证；这些需要进一步阅读 pipeline 和测试。我们的内存执行记录是为本阶段问题自主设计，未移植参考实现。

后续学习：Phase 3 对照 scope 与 Session 的关系；Phase 5 对照取消、提交结果和恢复之间的边界。
