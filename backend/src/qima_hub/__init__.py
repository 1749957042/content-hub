"""QIMA 内容工厂（qima-hub）。

- core/          主 Agent：流程流转、任务队列、重试、锁、告警、日志（冻结区，运营团队不改）
- sdk/           写子 Agent 时唯一允许 import 的入口（冻结区）
- agents/        子 Agent，一个文件夹一个（自由区，各自负责自己的文件夹）
- domain/        业务数据表和编号规则（评审区）
- integrations/  飞书、大模型等外部服务的封装（评审区）
- api/           HTTP 接口：platform/ 是平台接口（冻结区），business/ 是业务接口（自由区）
"""

__version__ = "0.1.0"
