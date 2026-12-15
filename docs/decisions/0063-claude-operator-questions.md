# ADR 0063 · 在 Android 和 Web 回答 Claude 的提问

2026-12-15，已采纳。扩展 [ADR 0046](0046-answering-agent-questions.md) 和
[ADR 0060](0060-claude-open-approvals-and-visible-thinking.md)。

## 背景与候选方案

前台 Claude Code 的 `AskUserQuestion` 会等待用户在电脑上选择。原来的
stream-json 驱动直接拒绝该工具。远程发送普通消息会进入下一轮的队列，
无法回答当前工具。单次批准也没有地方携带答案。现有协议的 `input` 请求
可以表达整组问题、用户选择和处理结果，因此复用现有提问卡片。

## 决定

- 主会话中的一组问题对应一个阻塞的 `input` 请求。题号按原顺序从
  `"0"` 开始。标题、选项、说明和答案只发给操作端。多选题带
  `multi: true`，初始不选中任何选项。用户可以添加一个自填答案。
- 前台 mod 将 `PermissionRequest` 的整组题目与唯一的主循环
  `tool.call` 匹配。已有原生 hook 的决定优先。等待期间沿用权限对话框的
  短连接续期、前台检查和取消机制。终端抢先处理时关闭卡片，未知答案留空。
  旧 mod 没有声明 `questions` 能力，继续由终端处理。
- stream-json 通过原 `can_use_tool` 的请求 ID 回答。取消或超时后拒绝
  迟到的回答。敏感、格式有误或题目重复导致无法唯一映射的问题组在
  前台交还终端，在 stream-json 中明确拒绝，避免一直等待。
- 两条路径都先验证题号完整、单选数量、多选去重，再将原始输入和
  `answers` 一起放进 `updatedInput`。按 Claude 要求用原题文本作键，
  多选值用逗号加空格连接。只回答一次，无需另发提示或模拟键盘输入。

## 影响与验证

升级 Bridge 和连接服务后，浏览器需要刷新，Android 需要更新 APK。
已启动的 Claude 进程仍使用旧集成。原生终端可先处理待答问题，再恢复会话。
在隔离目录中用 Claude Code 2.1.312 和本地模拟的模型响应验证了两条路径。
Android 模拟器和 Chrome 分别提交单选与多选组合，原工具收到一次回答，
随后当前轮完成。自动化覆盖原生先答、重复回答、无效选项组合和取消。

参考 [PermissionRequest](https://code.claude.com/docs/en/hooks#permissionrequest-decision-control)
和 [Claude Agent SDK 用户输入](https://code.claude.com/docs/en/agent-sdk/user-input#handle-clarifying-questions)。
