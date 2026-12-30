# ADR 0070：在当前 Codex 线程切换权限

2026-12-24。独立于 ADR 0069 的新建入口。已认证 operator 可操作已验证的可控线程，包括没有新建目录授权的终端；不授予仅发现会话控制权。完全访问需二次确认，说明免审批、联网和目录外写入。只读和工作区均按需审批。不继承到其他选择，不写配置，不代答审批。

`configure_session` 单独携带 `access`（`read-only`、`workspace`、`full`），与模型设置互斥。只在空闲且无排队或待处理请求时派发。HTTP `actions.configure_session.fields` 声明支持，`access_enabled` 表示现在允许切换。operator catalog 的 `access` 只显示原生确认的内建策略；`pending` 表示等待确认，`unknown` 表示无法确认，均不可选择。无字段时隐藏。

Codex 0.180.0 隔离空线程实测：需 experimentalApi；`thread/settings/update` 返回空对象后另发 `thread/settings/updated`。回执只表示发送，须按当前订阅核验 profile、沙箱、审批策略及审核人。失败不重发，失去确认不推断已恢复安全模式。厂商终端可另行改变设置，以最后确认值为准。未验证的厂商不提供切换。

2026-12-30 修订：桌面应用在下一条消息里用旧格式再设一次权限，Codex 0.180.0 随后报告同样的沙箱和审批策略，但
`activePermissionProfile` 为 `null`。只读和完全访问的沙箱本身已说明全部内容，因此不再要求 profile；工作区可能来自自定义
策略，仍要求。完全访问不审批，不看审核人。切换时同时把审核人设为用户。

`unknown` 分两种：厂商报告了无法归类的策略时，照常发送，也可重新选择；我们发出的切换没有得到确认时，仍拦截发送，
可重新选择来恢复。
