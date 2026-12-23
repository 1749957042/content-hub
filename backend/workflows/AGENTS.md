# 流程定义（评审区）

这里决定「哪一步调哪个子 Agent、得到什么结果走向哪里」。改动必须架构组批准。AI 工具只在架构组明确要求时修改这里。

## 文件

- `flows/<流程名>.yaml`：一个流程一个文件，`id` 必须和文件名一样
- `schedules.yaml`：定时启动（时间一律沙特时间）

## 写法

```yaml
id: video_pipeline
title: 成片发布
owner: 架构组
enabled: false              # 子 Agent 都写好、测试通过后才改成 true
environments: [dev, test]   # 可选：只在这些环境运行
start: wait_video
stuck_after_minutes: 4320   # 可选：超过这么久没完成就告警

steps:
  upload:
    title: 上传并定时
    agent: tiktok_publisher           # 子 Agent 名字
    input_from: $input                # 输入取自哪里：$input = 流程输入；步骤名 = 那一步的输出；不写 = 上一步的输出
    exclusive: ["account:{account_code}", "window:{browser_window}"]   # 独占资源，同一时间只有一个任务能用
    retry: {max_attempts: 3, backoff_seconds: [60, 300, 900]}
    timeout_seconds: 900
    on_uncertain: verify              # 结果不确定时去哪（有外部动作的步骤必须写）
    on_failure: notify_failed         # 重试用完后去哪（不写 = 流程失败并告警）
    max_visits: 3                     # 这一步最多进入几次（防止「核实没找到 → 重新上传」无限循环）
    priority: 50                      # 越小越先执行，默认 100
    next:
      ok: verify
  verify:
    agent: publish_verifier
    next: {found: end, not_found: upload}

  collect:
    type: map                         # 逐项处理：拆开列表，每项一个任务，并发执行，各自重试
    agent: collect_account
    map_over: accounts                # 拆输入里的哪个列表
    item_key: account_code            # 每项用哪个字段当编号
    next: {ok: match, partial: match, failed: fail}

  approve:
    type: wait                        # 等人或外部信号（页面上点按钮、飞书机器人发信号）
    timeout_minutes: 1440
    next: {approved: upload, rejected: end, timeout: fail}
```

特殊去向：`end`（流程成功结束）、`fail`（流程失败并告警）。

## 规则

1. 子 Agent 可能返回的每个结果，`next` 里都要写去向（检查会拦）。
2. 有外部动作（`side_effects: external`）的步骤必须写 `on_uncertain`，并配 `max_visits`。
3. 占用账号、浏览器窗口的步骤必须写 `exclusive`。
4. **不要用 `yes`、`no`、`on`、`off` 当名字或结果名**：YAML 会把它们当成真假值。
5. 改完运行 `uv run qima-hub flow check`，再 `uv run qima-hub flow show 流程名 --mermaid` 看图确认。
6. 正式环境启用一个新流程前，先用预览模式（`dry_run`）在页面上跑一遍。
