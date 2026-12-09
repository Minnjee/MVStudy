"""02 / 12 / 14 号票验收：案例目录、材料可见范围、版本化读取、算法绑定。

真 PostgreSQL + 真迁移 + 真登录，不使用 create_all()。
运行：python -m pytest tests/test_cases_catalog.py -q

与手册 10.3 的两处不同：
1. **不给 teacher 角色补 ``case.write``**。团队已定案"教师靠角色兜底维护案例"，
   补了权限就等于把要验的东西绕过去了；这里反过来要证明"没有 case.write 也能读答案"。
2. **不测材料原始字节下载接口**。C1 没有开这个口子（F1 的 owner 授权接口才是正路），
   测一个不存在的路由只会得到"路由不存在的 404"，属于假通过。

14 号票的三条也在这里验：未知算法版发布失败且不留半截版本、绑定按版本独立
（升级后旧链接仍带原算法）、阅读版为空数组而实验版有绑定；另外验 A1/A2 读的
是同一份入库绑定，不是 registry 里的硬编码样例。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from mvstudy.app import create_app
from mvstudy.db import build_engine, build_session_factory
from mvstudy.domains.cases.seed import seed as seed_cases
from mvstudy.domains.experiments import registry
from mvstudy.domains.platform.seed import seed as seed_platform

TEST_URL = os.getenv("TEST_DATABASE_URL")
STUDENT = {"login": "s01", "password": "Stud@123"}
TEACHER = {"login": "t01", "password": "Teach@123"}


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", TEST_URL)
    return config


def run_sql(statement: str, params: dict | None = None) -> None:
    engine = build_engine(TEST_URL)
    try:
        with engine.begin() as connection:
            connection.execute(text(statement), params or {})
    finally:
        engine.dispose()


def scalar_sql(statement: str, params: dict | None = None):
    engine = build_engine(TEST_URL)
    try:
        with engine.connect() as connection:
            return connection.execute(text(statement), params or {}).scalar_one()
    finally:
        engine.dispose()


@unittest.skipUnless(TEST_URL, "Set TEST_DATABASE_URL to a disposable PostgreSQL database.")
class CasesCatalogTest(unittest.TestCase):
    """02 号票：读目录、读指定版本、看得到什么材料。"""

    @classmethod
    def setUpClass(cls) -> None:
        # 种子与 app 必须指向同一个临时卷，否则种子写进 var/files、测试却去
        # 临时目录读，所有材料都会莫名其妙变成"文件缺失"。
        cls.previous = {
            key: os.environ.get(key) for key in ("DATABASE_URL", "FILE_STORAGE_DIR")
        }
        os.environ["DATABASE_URL"] = TEST_URL
        cls.storage_dir = tempfile.mkdtemp(prefix="mvstudy-cases-")
        os.environ["FILE_STORAGE_DIR"] = cls.storage_dir

        run_sql("DROP SCHEMA IF EXISTS public CASCADE")
        run_sql("CREATE SCHEMA public")
        command.upgrade(alembic_config(), "head")

        session = build_session_factory(build_engine(TEST_URL))()
        try:
            seed_platform(session)
        finally:
            session.close()

        cls.app = create_app(
            {
                "DATABASE_URL": TEST_URL,
                "TESTING": True,
                "FILE_STORAGE_DIR": cls.storage_dir,
            }
        )

        session = build_session_factory(build_engine(TEST_URL))()
        try:
            seed_cases(session)
        finally:
            session.close()

        cls._tokens: dict[str, str] = {}

    def setUp(self) -> None:
        """每个用例都从"只有 v1 的干净案例"开始。

        C2 的用例会发到 v2、v3，若共用状态，"列表仍是 v1"这类断言会被
        前一个用例污染。TRUNCATE 四张表一次完成——分开删会因为
        ``cases.current_version`` 的循环外键、以及 ``case_algorithms`` 对
        ``case_versions`` 的外键在提交时失败。
        """

        run_sql("TRUNCATE materials, case_algorithms, case_versions, cases")
        session = build_session_factory(build_engine(TEST_URL))()
        try:
            seed_cases(session)
        finally:
            session.close()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.storage_dir, ignore_errors=True)
        for key, value in cls.previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def client(self):
        return self.app.test_client()

    def login(self, account: dict) -> str:
        response = self.client().post("/api/login", json=account)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["access_token"]

    def auth(self, account: dict) -> dict:
        key = account["login"]
        if key not in self._tokens:
            self._tokens[key] = self.login(account)
        return {"Authorization": f"Bearer {self._tokens[key]}"}

    def detail_for(self, case_id: str, account: dict, version: int = 1) -> dict:
        response = self.client().get(
            f"/api/cases/{case_id}/versions/{version}", headers=self.auth(account)
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def detail(self, account: dict, version: int = 1) -> dict:
        return self.detail_for("demo-edge", account, version)

    def material_of(self, detail: dict, kind: str) -> dict:
        return next(item for item in detail["materials"] if item["kind"] == kind)

    # ---- 验收第一条：按分类和关键词筛选，再进入指定版本 ----

    def test_list_requires_login(self):
        response = self.client().get("/api/cases")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["error"]["code"], "unauthenticated")

    def test_list_returns_current_version_once(self):
        response = self.client().get("/api/cases", headers=self.auth(STUDENT))
        self.assertEqual(response.status_code, 200)
        items = response.json["items"]
        self.assertEqual([item["case_id"] for item in items], ["demo-edge"])
        self.assertEqual(items[0]["version"], 1)
        self.assertEqual(
            set(items[0]), {"case_id", "version", "title", "category", "level"}
        )

    def test_list_filters_by_keyword_category_and_level(self):
        headers = self.auth(STUDENT)

        def count(query: str) -> int:
            response = self.client().get(f"/api/cases?{query}", headers=headers)
            self.assertEqual(response.status_code, 200, response.json)
            return len(response.json["items"])

        self.assertEqual(count("q=边缘"), 1)
        self.assertEqual(count("q=不存在的词"), 0)
        self.assertEqual(count("category=边缘检测"), 1)
        self.assertEqual(count("category=不存在的分类"), 0)
        self.assertEqual(count("level=入门"), 1)
        self.assertEqual(count("level=进阶"), 0)
        # 多条件叠加：同时命中才返回。
        self.assertEqual(count("q=边缘&category=边缘检测&level=入门"), 1)
        self.assertEqual(count("q=边缘&level=进阶"), 0)

    def test_keyword_wildcards_are_escaped(self):
        # 不转义的话 `%` 会命中全部案例，关键词筛选就等于失效。
        headers = self.auth(STUDENT)
        for keyword in ("%", "100%", "_"):
            response = self.client().get(f"/api/cases?q={keyword}", headers=headers)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json["items"], [], keyword)

    def test_empty_query_params_mean_no_filter(self):
        response = self.client().get(
            "/api/cases?q=&category=&level=", headers=self.auth(STUDENT)
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["items"]), 1)

    def test_bad_limit_does_not_break_list(self):
        for value in ("0", "-5", "abc", "9999"):
            response = self.client().get(
                f"/api/cases?limit={value}", headers=self.auth(STUDENT)
            )
            self.assertEqual(response.status_code, 200, (value, response.json))
            self.assertEqual(len(response.json["items"]), 1, value)

    # ---- 验收第二条：显示讲义章节、代码单元、数据与习题 ----

    def test_detail_shows_sections_and_cells(self):
        payload = self.detail(STUDENT)
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["title"], "边缘检测入门")
        self.assertTrue(payload["description"])
        self.assertEqual(payload["algorithms"], [])

        kinds = [item["kind"] for item in payload["materials"]]
        # 顺序按 models.MATERIAL_KINDS 的语义序，不是字母序。
        self.assertEqual(kinds, ["lecture", "code", "dataset", "exercise"])

        lecture = self.material_of(payload, "lecture")
        parsed = self.client().get(
            f"/api/cases/demo-edge/versions/1/materials/{lecture['material_id']}",
            headers=self.auth(STUDENT),
        ).json
        self.assertTrue(parsed["available"])
        self.assertEqual(parsed["format"], "markdown")
        self.assertEqual(parsed["sections"][0]["locator"], "边缘检测入门")
        self.assertEqual(
            [item["locator"] for item in parsed["sections"]],
            ["边缘检测入门", "为什么需要边缘", "双阈值怎么选", "常见错误"],
        )

        exercise = self.material_of(payload, "exercise")
        exercise_payload = self.client().get(
            f"/api/cases/demo-edge/versions/1/materials/{exercise['material_id']}",
            headers=self.auth(STUDENT),
        ).json
        self.assertEqual(exercise_payload["format"], "text")
        self.assertIn("高阈值", exercise_payload["text"])

    def test_dataset_material_is_readable_as_text(self):
        """验收第一条的"数据"要有实例：学生能直接看到 CSV 内容，不用先下载。"""

        payload = self.detail(STUDENT)
        dataset = self.material_of(payload, "dataset")
        self.assertEqual(dataset["visibility"], "course")

        parsed = self.client().get(
            f"/api/cases/demo-edge/versions/1/materials/{dataset['material_id']}",
            headers=self.auth(STUDENT),
        ).json
        self.assertTrue(parsed["available"])
        self.assertEqual(parsed["format"], "text")
        self.assertEqual(parsed["media_type"], "text/csv")
        rows = [line for line in parsed["text"].splitlines() if line.strip()]
        self.assertEqual(rows[0], "图像文件,低阈值,高阈值,边缘像素数")
        self.assertEqual(len(rows), 4)  # 表头 + 3 行样例

    def test_notebook_reopen_is_stable_and_static(self):
        headers = self.auth(STUDENT)
        code = self.material_of(self.detail(STUDENT), "code")
        url = f"/api/cases/demo-edge/versions/1/materials/{code['material_id']}"

        first = self.client().get(url, headers=headers).json
        second = self.client().get(url, headers=headers).json

        self.assertEqual(first, second)  # 同一 notebook 重开，结果逐字段相同
        self.assertEqual(first["format"], "notebook")
        self.assertEqual([cell["index"] for cell in first["cells"]], [1, 2, 3])
        self.assertEqual(first["cells"][0]["kind"], "markdown")
        self.assertEqual(first["cells"][1]["kind"], "code")
        self.assertEqual(first["language"], "python")
        self.assertFalse(first["truncated"])
        for cell in first["cells"]:
            # 活动内容一律不返回；outputs 里可能带 HTML/JS。
            self.assertNotIn("outputs", cell)
            self.assertIn("has_output", cell)

    def test_missing_bytes_degrade_to_unavailable(self):
        """缺件显示"未提供"：库里记录在、磁盘对象没了，也要 200 而不是 500。"""

        headers = self.auth(STUDENT)
        lecture = self.material_of(self.detail(STUDENT), "lecture")
        key = scalar_sql(
            "SELECT storage_key FROM files WHERE file_id = :file_id",
            {"file_id": lecture["file_id"]},
        )
        path = Path(self.storage_dir) / key[:2] / key
        original = path.read_bytes()
        try:
            path.unlink()
            response = self.client().get(
                f"/api/cases/demo-edge/versions/1/materials/{lecture['material_id']}",
                headers=headers,
            )
            self.assertEqual(response.status_code, 200, response.json)
            self.assertFalse(response.json["available"])
            self.assertEqual(response.json["reason"], "文件缺失")
        finally:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(original)

    # ---- 可见范围与失败路径 ----

    def test_student_never_sees_or_reads_staff_answer(self):
        student = self.auth(STUDENT)

        detail = self.detail(STUDENT)
        self.assertNotIn("answer", [item["kind"] for item in detail["materials"]])

        # 第二条路径：从教师视角拿到 material_id，再用学生 token 硬访问。
        teacher_detail = self.detail(TEACHER)
        answer = self.material_of(teacher_detail, "answer")
        self.assertEqual(answer["visibility"], "staff")

        denied = self.client().get(
            f"/api/cases/demo-edge/versions/1/materials/{answer['material_id']}",
            headers=student,
        )
        self.assertEqual(denied.status_code, 404)
        # 与"真不存在"完全同构，不泄露这份材料是否存在。
        self.assertEqual(denied.json["error"]["code"], "not_found")

    def test_teacher_reads_staff_answer_without_case_write(self):
        """教师角色兜底：种子里 teacher 没有 case.write，也必须能读答案。"""

        permissions = scalar_sql(
            "SELECT permissions FROM roles WHERE role_id = 'teacher'"
        )
        self.assertNotIn("case.write", permissions)

        detail = self.detail(TEACHER)
        answer = self.material_of(detail, "answer")
        payload = self.client().get(
            f"/api/cases/demo-edge/versions/1/materials/{answer['material_id']}",
            headers=self.auth(TEACHER),
        ).json
        self.assertTrue(payload["available"])
        self.assertEqual(payload["format"], "text")
        self.assertIn("低阈值必须小于高阈值", payload["text"])

    def test_unknown_case_version_or_material_is_404(self):
        headers = self.auth(STUDENT)
        for path in (
            "/api/cases/demo-edge/versions/99",
            "/api/cases/nope/versions/1",
            "/api/cases/demo-edge/versions/1/materials/nope",
        ):
            response = self.client().get(path, headers=headers)
            self.assertEqual(response.status_code, 404, path)
            self.assertEqual(response.json["error"]["code"], "not_found", path)

    def test_material_of_other_version_is_404(self):
        headers = self.auth(TEACHER)
        material_id = self.material_of(self.detail(TEACHER), "lecture")["material_id"]
        response = self.client().get(
            f"/api/cases/demo-edge/versions/2/materials/{material_id}", headers=headers
        )
        self.assertEqual(response.status_code, 404)

    # ---- 12 号票：C2 新建与修订 ----

    def upload(self, text: str, kind: str = "lecture", media_type: str = "text/markdown") -> str:
        response = self.client().post(
            "/api/files",
            headers=self.auth(TEACHER),
            data={"file": (BytesIO(text.encode("utf-8")), f"{kind}.md", media_type)},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["file_id"]

    def new_material(self, kind: str = "lecture", text: str = "# 新讲义\n补充推导。",
                     visibility: str = "course", media_type: str = "text/markdown") -> dict:
        return {
            "kind": kind,
            "file_id": self.upload(text, kind, media_type),
            "title": f"v2 {kind}",
            "visibility": visibility,
        }

    def payload(self, **overrides) -> dict:
        body = {
            "title": "边缘检测入门（第二版）",
            "category": "边缘检测",
            "level": "入门",
            "description": "补充了双阈值的推导。",
            "materials": [self.new_material()],
        }
        body.update(overrides)
        return body

    def publish(self, payload: dict | None = None, case_id: str = "demo-edge"):
        return self.client().post(
            f"/api/cases/{case_id}/versions",
            headers=self.auth(TEACHER),
            json=payload if payload is not None else self.payload(),
        )

    def test_publish_v2_switches_list_but_keeps_old_link(self):
        response = self.publish()
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json, {"case_id": "demo-edge", "version": 2})

        items = self.client().get("/api/cases", headers=self.auth(STUDENT)).json["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["version"], 2)
        self.assertEqual(items[0]["title"], "边缘检测入门（第二版）")

        old = self.client().get(
            "/api/cases/demo-edge/versions/1", headers=self.auth(STUDENT)
        )
        self.assertEqual(old.status_code, 200)
        self.assertEqual(old.json["version"], 1)
        self.assertEqual(old.json["title"], "边缘检测入门")

        # 教师答案只在 v1；说明 v1 的行确实没被 v2 覆盖掉。
        self.assertIn("answer", [item["kind"] for item in self.detail(TEACHER, 1)["materials"]])

    def test_published_materials_live_in_new_version_only(self):
        self.assertEqual(self.publish().status_code, 201)

        v2 = self.detail(STUDENT, 2)
        self.assertEqual([item["kind"] for item in v2["materials"]], ["lecture"])
        # v2 只有一个 course 讲义，学生读得到；ID 带版本号，不复用 v1 的行。
        self.assertTrue(v2["materials"][0]["material_id"].endswith("-v2-m1"))

        v1 = self.detail(STUDENT, 1)
        self.assertEqual(
            [item["kind"] for item in v1["materials"]],
            ["lecture", "code", "dataset", "exercise"],
        )
        self.assertNotEqual(v2["materials"][0]["material_id"], v1["materials"][0]["material_id"])

    def test_versions_increment_monotonically(self):
        self.assertEqual(self.publish().json["version"], 2)
        self.assertEqual(self.publish().json["version"], 3)
        self.assertEqual(self.publish().json["version"], 4)

        items = self.client().get("/api/cases", headers=self.auth(STUDENT)).json["items"]
        self.assertEqual(items[0]["version"], 4)

    def test_student_cannot_publish(self):
        response = self.client().post(
            "/api/cases/demo-edge/versions", headers=self.auth(STUDENT), json=self.payload()
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json["error"]["code"], "forbidden")

    def test_anonymous_cannot_publish(self):
        response = self.client().post("/api/cases/demo-edge/versions", json=self.payload())
        self.assertEqual(response.status_code, 401)

    def test_teacher_without_case_write_can_publish(self):
        """角色兜底：种子 teacher 没有 case.write，也必须能发布。"""

        permissions = scalar_sql("SELECT permissions FROM roles WHERE role_id = 'teacher'")
        self.assertNotIn("case.write", permissions)
        self.assertEqual(self.publish().status_code, 201)

    def test_student_cannot_read_staff_answer_from_f1_either(self):
        """第二条路径：绕过 cases，直接拿 file_id 走 1 号的文件下载。"""

        answer = self.material_of(self.detail(TEACHER), "answer")
        denied = self.client().get(
            f"/api/files/{answer['file_id']}", headers=self.auth(STUDENT)
        )
        self.assertEqual(denied.status_code, 404)
        # 反证：同一个 file_id，教师读得到，说明不是文件本身有问题。
        allowed = self.client().get(
            f"/api/files/{answer['file_id']}", headers=self.auth(TEACHER)
        )
        self.assertEqual(allowed.status_code, 200)

    def test_create_case_returns_version_one(self):
        response = self.client().post(
            "/api/cases",
            headers=self.auth(TEACHER),
            json={
                "case_id": "edge-case",
                "title": "新案例",
                "category": "边缘检测",
                "level": "入门",
                "description": "第一个版本。",
                "materials": [self.new_material("exercise", "1. 练习题")],
            },
        )
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json, {"case_id": "edge-case", "version": 1})

        items = self.client().get("/api/cases", headers=self.auth(STUDENT)).json["items"]
        self.assertIn("edge-case", [item["case_id"] for item in items])
        self.assertEqual(self.detail_for("edge-case", STUDENT)["version"], 1)

    def test_create_case_rejects_duplicate_id(self):
        response = self.client().post(
            "/api/cases",
            headers=self.auth(TEACHER),
            json={
                "case_id": "demo-edge",
                "title": "重复编号",
                "category": "x",
                "level": "入门",
                "description": "x",
                "materials": [self.new_material()],
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["error"]["code"], "case_exists")

    def test_create_case_rejects_bad_slug(self):
        for case_id in ("Edge Case", "../etc/passwd", "UPPER", "a", "中文编号"):
            response = self.client().post(
                "/api/cases",
                headers=self.auth(TEACHER),
                json={
                    "case_id": case_id,
                    "title": "t",
                    "category": "x",
                    "level": "入门",
                    "description": "x",
                    "materials": [self.new_material()],
                },
            )
            self.assertEqual(response.status_code, 400, case_id)

    def test_publish_rejects_unknown_kind_and_visibility(self):
        for override in (
            {"kind": "video"},
            {"visibility": "public"},
            {"title": "   "},
            {"file_id": "  "},
        ):
            material = self.new_material()
            material.update(override)
            response = self.publish(self.payload(materials=[material]))
            self.assertEqual(response.status_code, 400, override)
            self.assertEqual(response.json["error"]["code"], "invalid_material", override)

    def test_publish_rejects_missing_file(self):
        material = self.new_material()
        material["file_id"] = "f-does-not-exist"
        response = self.publish(self.payload(materials=[material]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json["error"]["code"], "invalid_material")

    def test_publishing_respects_another_uploaders_file_scope(self):
        headers = self.auth({"login": "a01", "password": "Admin@123"})
        lecture = self.material_of(self.detail(TEACHER), "lecture")
        answer = self.material_of(self.detail(TEACHER), "answer")
        private = self.new_material()
        for material, status in ((private, 400), ({**answer, "visibility": "course"}, 400),
                                 (answer, 201), (lecture, 201)):
            ref = {k: material[k] for k in ("kind", "file_id", "title", "visibility")}
            response = self.client().post("/api/cases/demo-edge/versions", headers=headers,
                                          json=self.payload(materials=[ref]))
            self.assertEqual(response.status_code, status, response.json)

    def test_publish_rejects_empty_materials_and_missing_fields(self):
        self.assertEqual(self.publish(self.payload(materials=[])).status_code, 400)
        for field in ("title", "category", "level", "description"):
            body = self.payload()
            body.pop(field)
            response = self.publish(body)
            self.assertEqual(response.status_code, 400, field)
            self.assertEqual(response.json["error"]["code"], "invalid_params", field)

    def test_publish_unknown_case_is_404(self):
        response = self.publish(self.payload(), case_id="nope")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json["error"]["code"], "not_found")

    # ---- 14 号票：C2 绑定 A1 登记版本，C1 按版本回显，A1/A2 读同一份绑定 ----

    def bound_algorithm(self, version: str = "1") -> dict:
        return {"algorithm_id": "edge", "algorithm_version": version}

    def algorithms_of(self, account: dict, version: int, case_id: str = "demo-edge") -> list:
        return self.detail_for(case_id, account, version)["algorithms"]

    def test_publish_binds_registered_algorithm_and_detail_returns_it(self):
        # v1 是阅读版：种子没有绑定算法，详情页给空数组。
        self.assertEqual(self.algorithms_of(STUDENT, 1), [])

        response = self.publish(self.payload(algorithms=[self.bound_algorithm()]))
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(self.algorithms_of(STUDENT, 2), [self.bound_algorithm()])

        # 旧版不受影响：v1 仍是"没有算法"的阅读版，这就是"旧链接永远旧版本"。
        self.assertEqual(self.algorithms_of(STUDENT, 1), [])

    def test_publish_rejects_unregistered_algorithm_and_writes_nothing(self):
        response = self.publish(self.payload(algorithms=[self.bound_algorithm("9")]))
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(response.json["error"]["code"], "unknown_algorithm")

        # 失败不能留下半截版本：v2 不存在，列表仍指向 v1。
        missing = self.client().get(
            "/api/cases/demo-edge/versions/2", headers=self.auth(STUDENT)
        )
        self.assertEqual(missing.status_code, 404)
        items = self.client().get("/api/cases", headers=self.auth(STUDENT)).json["items"]
        self.assertEqual([item["version"] for item in items], [1])

    def test_algorithm_binding_is_per_version(self):
        self.assertEqual(
            self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201
        )
        # 新版本不绑定算法（实验版退回阅读版）：v2 的绑定不能被 v3 改动或删除。
        self.assertEqual(self.publish(self.payload(algorithms=[])).status_code, 201)

        self.assertEqual(self.algorithms_of(STUDENT, 2), [self.bound_algorithm()])
        self.assertEqual(self.algorithms_of(STUDENT, 3), [])

    def test_upgraded_algorithm_preserves_previous_version(self):
        upgraded = deepcopy(registry.get_algorithm("edge", "1"))
        upgraded["algorithm_version"] = "2"
        run_sql("INSERT INTO algorithms SELECT algorithm_id, '2', name, input_schema, "
                "output_schema, timeout_s FROM algorithms WHERE algorithm_id = 'edge' "
                "AND algorithm_version = '1'")
        try:
            with patch.dict(registry._REGISTRY, {("edge", "2"): upgraded}):
                self.assertEqual(self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201)
                self.assertEqual(self.publish(self.payload(algorithms=[self.bound_algorithm("2")])).status_code, 201)
                for case_version, algorithm_version in ((2, "1"), (3, "2")):
                    self.assertEqual(self.algorithms_of(STUDENT, case_version), [self.bound_algorithm(algorithm_version)])
                    response = self.client().get(
                        f"/api/algorithms?case_id=demo-edge&version={case_version}", headers=self.auth(STUDENT))
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual([item["algorithm_version"] for item in response.json["items"]], [algorithm_version])
        finally:
            run_sql("DELETE FROM case_algorithms WHERE algorithm_id='edge' AND algorithm_version='2'")
            run_sql("DELETE FROM algorithms WHERE algorithm_id='edge' AND algorithm_version='2'")

    def test_read_only_student_cannot_upload_or_launch_experiments(self):
        headers = self.auth(STUDENT)
        self.assertEqual(self.client().post("/api/runs", headers=headers, json={}).status_code, 403)
        self.assertEqual(self.client().post("/api/experiments/local-files", headers=headers).status_code, 403)

    def test_duplicate_binding_collapses_instead_of_500(self):
        # 四列联合主键撞了会 500；C2 必须先折叠。
        double = [self.bound_algorithm(), self.bound_algorithm()]
        self.assertEqual(self.publish(self.payload(algorithms=double)).status_code, 201)
        self.assertEqual(self.algorithms_of(STUDENT, 2), [self.bound_algorithm()])

    def test_create_case_with_binding(self):
        response = self.client().post(
            "/api/cases",
            headers=self.auth(TEACHER),
            json={
                "case_id": "edge-case",
                "title": "新案例",
                "category": "边缘检测",
                "level": "入门",
                "description": "第一个版本就带实验。",
                "materials": [self.new_material("exercise", "1. 练习题")],
                "algorithms": [self.bound_algorithm()],
            },
        )
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(self.algorithms_of(STUDENT, 1, "edge-case"), [self.bound_algorithm()])

    def test_algorithm_catalog_lists_bound_algorithm_for_version(self):
        self.assertEqual(
            self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201
        )
        headers = self.auth(STUDENT)

        bound = self.client().get("/api/algorithms?case_id=demo-edge&version=2", headers=headers)
        self.assertEqual(bound.status_code, 200, bound.json)
        self.assertEqual([item["algorithm_id"] for item in bound.json["items"]], ["edge"])
        # 定义来自 A1 的登记目录，实验页据此画输入项。
        self.assertIn("input_schema", bound.json["items"][0])
        self.assertEqual(bound.json["items"][0]["timeout_s"], 30)

        reading = self.client().get("/api/algorithms?case_id=demo-edge&version=1", headers=headers)
        self.assertEqual(reading.status_code, 200, reading.json)
        self.assertEqual(reading.json["items"], [])

        absent = self.client().get("/api/algorithms?case_id=demo-edge&version=99", headers=headers)
        self.assertEqual(absent.status_code, 404)
        self.assertEqual(absent.json["error"]["code"], "not_found")

    def test_algorithms_endpoint_needs_real_login(self):
        self.assertEqual(self.client().get("/api/algorithms").status_code, 401)
        # 注册进正式应用后 X-Actor 不再能冒充身份（它只在本地测试宿主生效）。
        spoofed = self.client().get(
            "/api/algorithms",
            headers={"X-Actor": json.dumps({"user_id": "u1", "role_id": "student"})},
        )
        self.assertEqual(spoofed.status_code, 401)

    def test_run_launch_reads_published_binding(self):
        """A2 的绑定判定必须读 case_algorithms：阅读版 404，绑定版才放行到文件校验。"""

        self.assertEqual(
            self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201
        )
        headers = self.auth({"login": "a01", "password": "Admin@123"})
        body = {
            "algorithm_id": "edge",
            "algorithm_version": "1",
            "case_id": "demo-edge",
            "input_file_id": "nope",
            "params": {"low": 10, "high": 100},
        }

        unbound = self.client().post("/api/runs", headers=headers, json={**body, "version": 1})
        self.assertEqual(unbound.status_code, 404, unbound.json)
        self.assertIn("未绑定", unbound.json["error"]["message"])

        bound = self.client().post("/api/runs", headers=headers, json={**body, "version": 2})
        self.assertEqual(bound.status_code, 404, bound.json)
        # 过了绑定这一关，才轮到输入文件校验——说明判定确实来自入库的绑定。
        self.assertIn("输入文件", bound.json["error"]["message"])

    def test_database_rejects_binding_to_unregistered_algorithm(self):
        """外键（0008）是最后一道兜底：绕过 C2 直接写库，也写不进未登记的算法版本。"""

        self.assertEqual(
            self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201
        )
        with self.assertRaises(IntegrityError):
            run_sql(
                "INSERT INTO case_algorithms "
                "(case_id, version, algorithm_id, algorithm_version) "
                "VALUES ('demo-edge', 2, 'no-such-algorithm', '1')"
            )
        # 回滚后该版本仍只有那一条合法绑定，说明失败的写入没有留下半行。
        self.assertEqual(self.algorithms_of(STUDENT, 2), [self.bound_algorithm()])

    def test_bound_algorithm_row_is_protected_from_delete(self):
        """被案例版本引用的登记行不能删（RESTRICT）：删登记项前必须先处理绑定。"""

        self.assertEqual(
            self.publish(self.payload(algorithms=[self.bound_algorithm()])).status_code, 201
        )
        with self.assertRaises(IntegrityError):
            run_sql(
                "DELETE FROM algorithms "
                "WHERE algorithm_id = 'edge' AND algorithm_version = '1'"
            )


if __name__ == "__main__":
    unittest.main()
