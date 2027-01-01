# ADR 0072：Codex 本机图片帧独立限额

2026-12-24。Codex TUI 和 app-server 之间的 WebSocket JSON 可携带整张图片的 data URL，不能套用 Bridge 的 1 MiB NDJSON 限制。约 4.4 MiB 的 JPEG 编码后约 5.9 MiB，旧代理会中断连接。请求和厂商回显都需要通过，独立订阅也可能收到同样的回显。

本机 Codex WebSocket 单帧上限设为 16 MiB，含 JSON 和所有图片，覆盖单张 8 MiB 附件的 Base64 及两张上述大小的图片。上游普通事件等待队列同时限制为至多 64 MiB 等效线长（按最大帧保守计算，默认 4 帧），满时暂停读取；审批优先队列和待选择请求数独立。该限额不是解析后进程内存上限。超限帧仍拒绝，不自动重发、不改写或压缩用户图片。

Bridge 仍限 1 MiB，图片快照和上传仍各限单张 8 MiB。只向 operator 发布已验证的图片描述符，不向 Bridge 传输原始图片、data URL 或本机路径。用临时 Unix socket 和合成载荷验证双向转发及超限拒绝，不录制真实图片。

## 2027-01-01 补充：Claude 和 Grok 的标准输出

Claude stream-json 的图片结果在一行里把图片带两份。一次 2880×1620 图片的 `Read` 记录约 1.26 MB，旧的 1 MiB 单行上限因此终止了 Claude，会话从手机上消失。宿主读取厂商标准输出的单行上限改为 16 MiB，写入厂商标准输入仍限 1 MiB。

超过上限的行只跳过，不留在内存，不终止厂商进程，并向 operator 发一条固定提示。会话结束后 Bridge 会丢弃其内容，所以结束前的提示到不了手机，保持会话运行才有用。Bridge 帧和图片快照的限制不变。测试 `tests.test_drivers`。
