# 27 — 从教师和独立入口使用同一组能力

**Parent:** [7 号 Spec](../../../docs/task-07-spec.md) · [共享契约与关闭规则](../../../docs/development.md)

**What to build:** 组装师⑨三页签和独⑤/⑧等入口；Q1 显示带引用回答，G1 显示算法运行，R1～R3 显示评审，E2 展示班级情况。

**Blocked by:** [25 — 从批改页比较参考与学生版本](25-reference-diff.md)；[22 — 从助教运行实验并查看真实进度](22-agent-run.md)；[26 — 教师读取真实班级统计和周报](26-analytics.md)

**Status:** done

- [x] 两个入口对相同代码给相同规则/行号；点击算法显示真实运行编号；切问答仍保留来源定位。
- [x] 独立入口沿用登录权限；空、加载、失败、无权均有明确状态，健康显示取自探针。

**验收记录（2026-12-22）** 集成分支 `codex/integrate-task-07-ticket-27`，基线 `5a9b25f` 已包含 22、25、26 的实现与关票记录。实现提交 `ff88ad7`。本票随 PR 合入团队主线后在主线生效。[入口和复测说明](../../../backend/mvstudy/domains/review/README.md)

- Edge 连接正式 Flask 应用与隔离 PostgreSQL 16。以教师身份从 `/teacher/assistant` 和 `/assistant` 分别评审两行代码 `x = 1`、`print(y)`，均返回第 2 行、`python/undefined-name`、`potential_correctness`，且 `execution_performed=false`。切回问答仍能看到《边缘检测入门 / 双阈值怎么选 / 第1段》。
- 在测试库给教师授予 `run.create`，为示例案例绑定已登记的 `edge/1`。上传自制 PNG 后，G1 返回运行编号，独立 worker 完成计算，按原编号刷新后显示已完成。仅运行登记的教学算法，未执行学生源码或调用外部模型。
- 独立入口以 E2 读取授权班级快照，H1 读取平台存活状态。学生无学情入口，直接访问教师页显示无权。复测了登录跳转、375 像素宽屏幕、无案例、加载、探针失败、登录过期、班级切换和伪造作业链接。
- 前端 `vitest run src/features/review` 28 项通过（含 10 项新增测试），`npm run build` 和 `npm run build -- --mode review-demo --outDir dist/review-demo` 通过。仓库根目录执行 `python tools/check_layout.py` 通过。
- Python 3.12 下运行 `python -m pytest backend/mvstudy/domains/review tests/test_private_review.py tests/test_review_integration.py tests/test_submission_review.py tests/test_assistant_tools.py tests/test_layout.py -q`。首次 33 项通过，1 项与浏览器联调争用实验调度器。停止并行联调后，单独重跑 `tests/test_assistant_tools.py::test_all_five_intents_and_follow_up_use_one_model_call_per_turn` 通过。发布前另复测评审域、评审集成和布局测试，20 项通过。
