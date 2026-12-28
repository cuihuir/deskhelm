# 子代理事件实测

2026-12-28，隔离配置目录加本机脚本化模型接口，没有访问真实模型或用户会话。
Claude Code 2.1.312，Codex CLI 0.180.0（`gpt-6-luna`，`collaboration` 命名空间的多代理工具）。

| 问题 | 结果 |
|---|---|
| Claude 前台 mod 能否实时收到子代理的行 | 能。`session.append`、`turn.start`、`tool.call`、`turn.complete` 都带 `agentId`，内容含文字、工具和结果。`classic.SubagentStart/Stop` 给出 `agent_id` 和类型。 |
| Claude stream-json | 能。完整的 `assistant`、`user` 行带 `parent_tool_use_id`、`agent_id`、`subagent_type`、`task_description`；`system/task_started`、`task_updated`、`task_notification` 给出起止。嵌套时 `task_started` 另带 `parent_task_id`。必须加 `--forward-subagent-text`：不加时，前台子代理的文字和嵌套子代理的全部活动都缺失。 |
| Codex 主连接能否收到子线程事件 | 能，无需另外订阅。`turn/*`、`item/*`、`thread/status/changed` 以子线程的 `threadId` 到达。 |
| Codex 第二连接 | 对主线程 `thread/resume` 后同样收到，含孙级子线程。 |

实现时要注意：

- Claude 前台的 `agent.spawn` 给出名称、任务和 `parentAgentId`，其结果带 `agentId`，但可能晚于该子代理的 `turn.start`。
- 子代理完成后可能因嵌套任务的通知再次运行，状态会从完成回到运行。
- Claude 的子代理默认在后台运行。主轮次先结束，子代理随后继续产出，完成后引擎以 `task-notification` 自动开始新的主轮次。子代理事件不能以主轮次正在运行为前提。
- Codex 的名册来自父线程的 `subAgentActivity`（`started`、`completed` 等，带 `agentThreadId` 和 `agentPath`）。子线程只发 `thread/status/changed`，没有 `thread/started`。它的 `turn/started` 晚于父线程的 `started` 条目。
- `agentPath` 可以推出名称和父级，例如 `/root/a/b`。
- Codex 的 `spawn_agent` 任务说明标为加密，`subAgentActivity` 不含说明，界面只能显示任务名。

未覆盖：失败、中断、子代理的审批和提问、旧形态的 `collabAgentToolCall` 派发、Grok。

探测脚本在本机 `~/.cache/deskhelm-release/subagents`，不入库。
