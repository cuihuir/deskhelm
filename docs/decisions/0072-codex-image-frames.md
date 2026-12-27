# ADR 0072：Codex 本机图片帧独立限额

2026-12-24。Codex TUI 和 app-server 之间的 WebSocket JSON 可携带整张图片的 data URL，不能套用 Bridge 的 1 MiB NDJSON 限制。约 4.4 MiB 的 JPEG 编码后约 5.9 MiB，旧代理会中断连接。请求和厂商回显都需要通过，独立订阅也可能收到同样的回显。

本机 Codex WebSocket 单帧上限设为 16 MiB，含 JSON 和所有图片，覆盖单张 8 MiB 附件的 Base64 及两张上述大小的图片。上游普通事件等待队列同时限制为至多 64 MiB 等效线长（按最大帧保守计算，默认 4 帧），满时暂停读取；审批优先队列和待选择请求数独立。该限额不是解析后进程内存上限。超限帧仍拒绝，不自动重发、不改写或压缩用户图片。

Bridge 仍限 1 MiB，图片快照和上传仍各限单张 8 MiB。只向 operator 发布已验证的图片描述符，不向 Bridge 传输原始图片、data URL 或本机路径。用临时 Unix socket 和合成载荷验证双向转发及超限拒绝，不录制真实图片。
