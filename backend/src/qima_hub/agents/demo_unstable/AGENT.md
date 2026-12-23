# 演示：不稳定的步骤（`demo_unstable`）

- **负责人**：架构组
- **在哪跑**：server
- **外部动作**：none
- **用在哪些流程**：`workflows/flows/demo.yaml` 的 `unstable` 步骤

## 职责

前 `fail_times` 次故意抛 `Retryable`，之后成功。用来演示：**子 Agent 自己不写重试循环**，抛对错误类型，主 Agent 会按流程里配置的退避时间自动重试。

## 输入

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `fail_times` | 整数 | 前几次故意失败，默认 1 |

## 输出和结果分支

| 结果 | 什么时候 | 输出 |
| --- | --- | --- |
| `ok` | 失败次数用完后 | `succeeded_on_attempt`：第几次成功 |

## 出错怎么办

| 情况 | 抛什么 | 主 Agent 会怎么处理 |
| --- | --- | --- |
| 前几次 | `Retryable` | 按退避时间重试，`max_attempts` 次都失败就算失败 |
