# Alma 对照：可以借鉴什么

2026-12-28 只读查看 [yetone/alma](https://github.com/yetone/alma)（`e9c0cc8`）和
[yetone/alma-relay](https://github.com/yetone/alma-relay)（`67aebc3`），均为 MIT。
只读了文档、事故记录和部分源码，没有运行，下列效果均为对方自述。

## 定位差别

Alma 是完整的 Agent 工作台，也是 herdr 的图形客户端。Agent 运行在 herdr 窗格里，
Alma 读取厂商会话文件，并向终端输入文字或按键。DeskHelm 接入用户原有终端，经厂商接口
收发，不注入按键。Alma 的事故 [635](https://github.com/yetone/alma/blob/e9c0cc8/postmortem/635-a-codex-chat-open-in-chatgpt-took-nothing.md)
（消息中的字母被 Codex 当成快捷键）和 [653](https://github.com/yetone/alma/blob/e9c0cc8/postmortem/653-the-push-did-not-say-which-command.md)
（旧通知的「允许」可能答到下一条命令）来自按键和屏幕解析。DeskHelm 按审批 ID 作答，应保持这条边界。

## 建议

2026-12-28 用户确定：先完成只读子代理显示，再做通知（方案 A），然后做「需要你」置顶。

| 借鉴顺序 | 借鉴点 | DeskHelm 现状 | 做法 |
|---|---|---|---|
| 1 | 需要批准、有提问或一轮结束时通知手机，可直接允许或拒绝 | Android 和 Web 都没有会话通知；App 进入后台即断开 | 见下节 |
| 2 | 「需要你」置顶，再分工作中和已完成未读 | 列表按项目分组 | 用已有 Bridge 事实排序，不改协议 |
| 3 | 恢复时并行检查旧连接和拨新连接（[687](https://github.com/yetone/alma/blob/e9c0cc8/postmortem/687-relay-resume-link-race.md)） | 后台主动断开，回前台重连 | 先测量回前台耗时，再决定是否需要 |
| 4 | 局域网直连优先，失败后走中继，同一配对 | 两条路径分别配对，手动切换；电脑换 IP 后需重新扫码 | 新 ADR：以固定证书识别电脑，地址只作线索 |
| 5 | 工作时阻止电脑自动休眠 | 没有 | 可选的 systemd inhibitor，仅在有轮次运行时持有 |
| 6 | 各账号剩余额度 | 状态栏原样显示（ADR 0073） | 暂不解析，观察状态栏是否够用 |

官方中继（ADR 0067）可参考 alma-relay 的逐流流控、30 秒断线续接、租户令牌，以及被顶替后停止重连
（[269](https://github.com/yetone/alma/blob/e9c0cc8/postmortem/269-mobile-relay-send-reliability.md)）。
其外层依赖 HTTPS，与 443 不可用、内层 TLS 1.3 固定证书的约束不同，不直接采用。

不借鉴：自建 Agent、按键注入、远程桌面、自动休眠 Agent、由模型生成会话摘要。前几项超出定位，
摘要会产生额外模型调用，违反观察零轮次。

## 通知方案

| 方案 | 优点 | 代价 |
|---|---|---|
| A. 前台服务保持现有加密连接 | 不经第三方，局域网和自建网关都可用 | 常驻通知、耗电；厂商后台限制需真机验证 |
| B. FCM，Alma 的做法 | 省电，App 不在运行也可能送达 | 依赖 Google 服务和 Firebase 项目；自建网关需要推送密钥 |

建议先做 A，默认关闭、由用户开启。通知约束：

- 锁屏只显示状态，解锁后才显示命令，符合现有隐私约定。
- 「批准一次」「拒绝」携带主机、连接代次和 `approval_id`，由 Bridge 校验，不重试；结果未知时照实显示。
- 其他端已处理时撤下通知。当前正在查看的会话不提醒。
- 提问只跳转到会话，不在通知里作答。
