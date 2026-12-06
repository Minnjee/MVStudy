# 任务九｜学生任务、提交和成绩

学生入口是「我的任务」。进入任务后可查要求和截止时间、预检附件、正式提交，以及查看提交记录和按版本保存的成绩。平台用 JWT 和当前班级权限控制任务与附件读取。

## 本地演示

需要 PostgreSQL 16、Python 3.12 和前端 npm 依赖。在 PostgreSQL 建立独立本地数据库 `mvstudy_task09_demo`，属主为开发账号 `mvstudy`。以下从仓库根运行。

```sh
export DATABASE_URL=postgresql+psycopg://mvstudy:mvstudy@127.0.0.1:5433/mvstudy_task09_demo
export PYTHONPATH=backend
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python -m alembic upgrade head
python -m mvstudy.domains.platform.seed
python -m flask --app mvstudy.domains.submissions.demo:create_demo_app seed-task09-demo
python -m flask --app mvstudy.domains.submissions.demo:create_demo_app run --host 127.0.0.1 --port 8000
```

另开终端运行 `npm ci --prefix frontend` 和 `npm run dev --prefix frontend`。访问 [我的任务](http://127.0.0.1:5173/student/assignments)，使用 `s01` / `Stud@123`。本地启动器仅接受本机 `*_task09_demo` 数据库，附件放在 `var/task09-demo-files`。

- 「图像阈值分割 · 首次提交」用于从空记录开始验收。选源码、ZIP 或截图，填说明，点「正式提交」。成功后显示新版本，可下载原附件。
- 「边缘检测实验 · 重交练习」预置已批改的 v1，分数为 0。提交新版本后应显示待批，点回 v1 可查看 0 分和原评语。
- 「图像去噪 · 已截止」只展示任务和历史。换 `s02` / `Stud@123` 后打开原任务链接，预期不可访问。

演示的任务和分数是开发样例，T2/T4 读取路由只在演示应用注册。正式应用使用 `mvstudy.app:create_app`。

## 联调契约

| 负责方 | 接入内容 |
|---|---|
| 任务四 | 前端在 `/api/assignments`、`/api/assignments/{assignment_id}` 读取 T2，在 `/api/submissions/{submission_id}/grade` 读取 T4。S1 从同一数据库读取 `assignments` 和 `assignment_recipients`，锁定对应应交记录。教学迁移合入后，用联合迁移增加 `submissions(assignment_id,student_id)` 到固定名单的外键。 |
| 任务一 | 前端先经 F1 上传，再把 file_id 用于 S1。演示应用将 F1 上限设为 10 MiB。正式环境按目标存储和网关容量确认 `MAX_CONTENT_LENGTH`。现有默认 F1 上限为 512 KiB。 |
| 任务四、七 | S2 读取提交及版本附件。域公开入口提供 `list_submissions(session, actor, assignment_id, student_id=None)`、`get_submission(session, actor, submission_id)`、`read_submission_text(session, actor, submission_id, file_id)`。`SubmissionError` 携带 code、status 和错误文本。教师下载走 `GET /api/submissions/{submission_id}/files/{file_id}`。 |
| 任务八 | S1 与 `submission_events` 在同一数据库事务提交。正式 worker 调用 `deliver_submission_events(session, record_event)`，使用任务八的持久 E1 接收方。异常时重放原 event_id，由 E1 去重。 |

单附件最多 10 MiB，每次最多 10 项、合计 20 MiB。ZIP 最多 200 个成员、展开最多 50 MiB，单个可评审源码最多 512 KiB。独立源码及 ZIP 子文件支持 Python、C 和 Java 的 UTF-8 文本。附件上传成功后，由 S1 确认其属于当前用户并建立版本关联。S1 失败不会新增提交记录或成功事件，已经通过 F1 上传的原附件可在原表单重试时复用。

## 自动验证

```sh
export TASK09_TEST_DATABASE_URL=postgresql+psycopg://mvstudy:mvstudy@127.0.0.1:5433/mvstudy_test_task09_demo
PYTHONPATH=backend python -m pytest backend/mvstudy/domains/submissions tests/test_task09_submissions.py -q
npm run build --prefix frontend
```

集成测试在指定测试数据库中新建独立 schema 并清理。覆盖同一学生重交、并发版本、旧版源码、ZIP 同名成员、原包下载、账号与文件混配隔离、权限撤回、截止、失败回滚和 E1 重放。
