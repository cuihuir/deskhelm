# ADR 0055 · 由工作站投影会话当前可用的操作

日期：2026-12-04 提议，2026-12-22 修订并采纳。状态：已实施。

## 问题

Web 和 Android 已共享消息与票据，却各自用能力字段和 `activity` 推断能否发送、排队、中断。两端的推断并不一致，也都有错：Agent 提出一个不等待回答的问题后，`activity` 是 `waiting_input`，而当前没有轮次。两端据此显示「会排队」和「中断」，Bridge 实际会立即开始新一轮，也没有可中断的内容。会话启动时，Android 显示中断，Web 不显示；两端都没有说明消息会先排队。

## 决定

工作站在 HTTP 会话视图中加入 `actions`，由 `deskhelm_web/server.py` 根据 Bridge 控制台视图计算。它随快照和 `sessions` 事件发布，不改变协议 v2，不增加进程。

```json
{
  "actions": {
    "submit_prompt": {"state": "available", "queues": true, "steer": true},
    "steer_prompt": {"state": "available"},
    "interrupt": {"state": "available"},
    "configure_session": {"state": "available", "fields": ["effort", "model"]}
  }
}
```

| 字段 | 含义 |
|---|---|
| `state` | `available` 或 `unavailable`。不可用时附 `reason`：`presence_only`、`disconnected`、`unsupported`、`no_active_turn`。 |
| `submit_prompt.queues` | 现在发送会进入 Bridge 队列（ADR 0059）。依据与 Bridge 相同：有活动轮次、待批准、阻塞提问、等待提示、正在启动或队列非空。 |
| `submit_prompt.steer` | 现在发送可以加入正在进行的一轮。 |
| `steer_prompt` | 已排队的消息可以立即发送。 |
| `configure_session.fields` | 会话可更改的设置。断线时仍列出，界面据此保留停用的控件。 |

| 判断 | 所在位置 |
|---|---|
| 目标此刻能接受什么 | 工作站投影 |
| 用户这次能否按下按钮 | Web 和 Android 检查同步状态、目标、草稿和在途操作 |
| 操作是否真的执行 | HTTP 入口、Bridge 与宿主在提交时重新检查。`available` 不授予权限 |

附件沿用 `max_attachment_bytes`，它已合并驱动与监听器的支持情况。批准、拒绝和回答仍以具体票据为准。模型候选项仍来自宿主目录。Claude 前台会话只能在空闲时换模型，这一限制仍由目录的 `settings_scope` 说明。

## 影响

客户端缺少 `actions` 时不开放这些操作，不保留旧的推断路径（ADR 0045）。新版 Android 需要同版本的工作站服务。`capabilities` 仍在视图中，供详情、批准和提问使用，因此 0.9.3 的 Android 可继续连接新的工作站服务。

命令刚派发、宿主尚未报告轮次的短暂间隔内，投影可能仍显示不排队。最终以命令回执为准。

## 验证

`tests.test_web_surface` 覆盖空闲、非阻塞提问、活动轮次、不支持的能力和断线。`tools/check-web-page.py` 在 Chrome 中检查排队、立即发送、中断，以及非阻塞提问时的输入区。
