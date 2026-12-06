# 19 — 学生查看自己各版成绩

**Parent:** [9 号 Spec](../../../docs/task-09-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 从学⑤～⑦查看待交任务、最新进度及历次提交，用 T4 读取所选版本的成绩。

**Blocked by:** [18 — 批改教师实际选定的提交](18-grade.md)

**Status:** ready-for-agent

- [ ] 先批 v1 再交 v2：列表显示 v2 待批，历史 v1 仍显示原分和评语。
- [ ] 更换学生账号，无法通过链接访问原作业的附件、评语或成绩。

**本地联调证据：** 「我的任务」与任务详情已接入 T2、S1/S2 和 T4。浏览器使用独立 PostgreSQL 演示库实际重交 ZIP 与结果图，v2 显示待批，切换 v1 仍显示 0 分与原评语。集成测试验证另一个学生直接请求旧版成绩或附件时返回 404。正式合入仍需任务四提供 T2/T4。启动和接口见 [任务九联调说明](../../../backend/mvstudy/domains/submissions/README.md)。
