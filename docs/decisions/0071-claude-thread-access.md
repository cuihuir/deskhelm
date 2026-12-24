# ADR 0071：Claude Code 受管流的权限切换

2026-12-24。扩展 ADR 0070。Web 和 Android 新建的 Claude 会话走受管 stream-json。使用厂商支持的 `--allow-dangerously-skip-permissions` 允许后续切换，默认启动仍明确 `--permission-mode default`，不直接跳过审批。仅在 CLI 声明该选项、宿主持有 UUID 且收到原生初始模式时提供选择。前台 mod、仅发现和其他未验证的路径不宣告此能力，不变更用户的 shell、配置或审批规则。

新建时同样允许显式二次确认 `access: full`，由宿主固定映射为 `--permission-mode bypassPermissions`，仅新会话，保留目录和回执检查。不支持预授权或无 UUID 时拒绝该启动请求。

`configure_session.access` 只对 Claude 接受 `default`（厂商默认，非只读沙箱）与 `full`（`bypassPermissions`）。沿用空闲、二次确认、完整目标和 operator 限制。切换独立于模型和新建目录授权；不改变已有审批。控制请求使用随机 ID 的 `set_permission_mode`。Claude Code 2.1.312 隔离实测：`initialize` 提供 `current_permission_mode`，切换成功返回 `response.mode`；没有预授权时拒绝完全访问。仅发布白名单模式，保留原有目录。未确认、超时不推断成功、不重发、不发送提示词。拒绝只给固定提示，不发布原始错误或账户信息。
