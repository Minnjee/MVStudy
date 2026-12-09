"""02 号域内单元测试：不依赖数据库、不依赖 Flask。

覆盖三件事：
- content.py：Markdown 切章节、notebook 静态解析（顺序、不返回 outputs、损坏降级）
- access.py：功能权限、案例维护权限、材料可见范围
- publish.py：14 号票的算法绑定校验（登记版本存在性、去重、字段类型）

运行：PYTHONPATH=backend python -m pytest backend/mvstudy/domains/cases -q
"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from mvstudy.domains.cases.access import (
    can_manage_cases,
    can_read_material,
    can_see_staff_material,
    require,
    require_case_manager,
    visible_materials,
)
from mvstudy.domains.cases.content import (
    MAX_CELLS,
    MAX_SECTIONS,
    ContentError,
    parse_material,
    parse_notebook,
    split_markdown,
)
from mvstudy.domains.cases.errors import CatalogError
from mvstudy.domains.cases.publish import _validate

STUDENT = {"user_id": "u1", "role_id": "student", "permissions": ["case.read"]}
TEACHER = {"user_id": "u2", "role_id": "teacher", "permissions": ["case.read", "case.write"]}
# 种子数据里 teacher 实际没有 case.write，这条用来锁死"角色兜底"。
TEACHER_WITHOUT_WRITE = {"user_id": "u3", "role_id": "teacher", "permissions": ["case.read"]}
MAINTAINER = {"user_id": "u4", "role_id": "admin", "permissions": ["case.read", "case.write"]}


def notebook(cells: list[dict], language: str = "python") -> bytes:
    return json.dumps(
        {"cells": cells, "metadata": {"kernelspec": {"language": language}}}
    ).encode("utf-8")


def material(visibility: str) -> SimpleNamespace:
    return SimpleNamespace(visibility=visibility)


class MarkdownSplitTest(unittest.TestCase):
    def test_sections_follow_heading_order(self):
        sections = split_markdown("# 一\n正文A\n## 二\n正文B\n")
        self.assertEqual([item["locator"] for item in sections], ["一", "二"])
        self.assertEqual([item["level"] for item in sections], [1, 2])
        self.assertEqual(sections[1]["text"], "正文B")

    def test_text_before_first_heading_goes_to_lead_section(self):
        sections = split_markdown("引言\n\n# 一\n正文\n")
        self.assertEqual(sections[0]["locator"], "开头")
        self.assertEqual(sections[0]["level"], 0)
        self.assertEqual(sections[0]["text"], "引言")
        self.assertEqual(sections[1]["locator"], "一")

    def test_leading_section_is_dropped_when_empty(self):
        sections = split_markdown("# 一\n正文\n")
        self.assertEqual([item["locator"] for item in sections], ["一"])

    def test_empty_text_has_no_section(self):
        self.assertEqual(split_markdown("   \n\n"), [])

    def test_hash_tag_is_not_a_heading(self):
        # `#` 后必须跟空格才是标题；`#话题` 这类中文话题标签要留在正文里。
        sections = split_markdown("#话题 今天讲什么\n正文\n")
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["locator"], "开头")
        self.assertIn("#话题 今天讲什么", sections[0]["text"])

    def test_seven_hashes_is_body_text(self):
        sections = split_markdown("####### 不是标题\n")
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["locator"], "开头")
        self.assertIn("####### 不是标题", sections[0]["text"])

    def test_sections_are_capped(self):
        text = "\n".join(f"# 第 {index} 节\n正文" for index in range(MAX_SECTIONS + 30))
        self.assertEqual(len(split_markdown(text)), MAX_SECTIONS)


class NotebookParseTest(unittest.TestCase):
    def test_cells_keep_original_order(self):
        raw = notebook(
            [
                {"cell_type": "markdown", "source": ["# t"]},
                {"cell_type": "code", "source": ["a = 1"]},
                {"cell_type": "markdown", "source": "说明"},
            ]
        )
        parsed = parse_notebook(raw)
        self.assertEqual([cell["index"] for cell in parsed["cells"]], [1, 2, 3])
        self.assertEqual(parsed["cells"][1]["source"], "a = 1")
        self.assertEqual(parsed["cells"][2]["source"], "说明")
        self.assertEqual(parsed["cell_count"], 3)
        self.assertFalse(parsed["truncated"])

    def test_cell_kind_is_normalised(self):
        raw = notebook([{"cell_type": "markdown", "source": "m"}, {"cell_type": "raw", "source": "r"}])
        parsed = parse_notebook(raw)
        self.assertEqual([cell["kind"] for cell in parsed["cells"]], ["markdown", "code"])

    def test_outputs_are_not_returned(self):
        raw = notebook(
            [
                {
                    "cell_type": "code",
                    "source": ["x"],
                    "outputs": [{"data": {"text/html": "<script>bad()</script>"}}],
                }
            ]
        )
        parsed = parse_notebook(raw)
        self.assertNotIn("outputs", parsed["cells"][0])
        self.assertTrue(parsed["cells"][0]["has_output"])

    def test_language_comes_from_kernelspec(self):
        self.assertEqual(parse_notebook(notebook([], "r"))["language"], "r")
        plain = json.dumps({"cells": []}).encode("utf-8")
        self.assertEqual(parse_notebook(plain)["language"], "python")

    def test_non_dict_cells_are_skipped(self):
        raw = json.dumps({"cells": ["坏数据", {"cell_type": "code", "source": "ok"}]}).encode("utf-8")
        parsed = parse_notebook(raw)
        self.assertEqual(parsed["cell_count"], 1)
        self.assertEqual(parsed["cells"][0]["source"], "ok")

    def test_large_notebook_is_truncated(self):
        raw = notebook([{"cell_type": "code", "source": "x"} for _ in range(MAX_CELLS + 1)])
        parsed = parse_notebook(raw)
        self.assertEqual(parsed["cell_count"], MAX_CELLS)
        self.assertTrue(parsed["truncated"])

    def test_invalid_payloads_raise_content_error(self):
        for raw in (b"not json", b"[1, 2]", b'{"cells": 1}', b"\xff\xfe"):
            with self.subTest(raw=raw):
                with self.assertRaises(ContentError):
                    parse_notebook(raw)


class MaterialDispatchTest(unittest.TestCase):
    def test_missing_file_is_reported_not_raised(self):
        self.assertEqual(parse_material(None, "lecture", "text/markdown"), {"available": False, "reason": "未提供"})

    def test_lecture_parses_as_markdown(self):
        payload = parse_material("# 一\n正文\n".encode("utf-8"), "lecture", "text/markdown")
        self.assertTrue(payload["available"])
        self.assertEqual(payload["format"], "markdown")
        self.assertEqual(payload["sections"][0]["locator"], "一")

    def test_notebook_media_type_wins(self):
        payload = parse_material(notebook([{"cell_type": "code", "source": "a"}]),
                                 "code", "application/x-ipynb+json")
        self.assertEqual(payload["format"], "notebook")
        self.assertEqual(payload["cells"][0]["source"], "a")

    def test_notebook_detected_by_content_for_code_material(self):
        payload = parse_material(notebook([{"cell_type": "code", "source": "b"}]), "code", "application/json")
        self.assertEqual(payload["format"], "notebook")

    def test_plain_text_is_passed_through(self):
        payload = parse_material("原始文本".encode("utf-8"), "dataset", "text/plain")
        self.assertEqual(payload, {"available": True, "format": "text", "text": "原始文本"})

    def test_binary_is_not_decoded(self):
        payload = parse_material(b"\x00\x01\x02", "dataset", "application/octet-stream")
        self.assertEqual(payload, {"available": True, "format": "binary"})

    def test_broken_markdown_degrades_instead_of_raising(self):
        payload = parse_material(b"\xff\xfe\x00", "lecture", "text/markdown")
        self.assertFalse(payload["available"])
        self.assertTrue(payload["reason"].startswith("无法解析："))

    def test_broken_notebook_degrades_instead_of_raising(self):
        payload = parse_material(b"{oops", "code", "application/x-ipynb+json")
        self.assertFalse(payload["available"])
        self.assertTrue(payload["reason"].startswith("无法解析："))


class RequirePermissionTest(unittest.TestCase):
    def test_anonymous_gets_401(self):
        with self.assertRaises(CatalogError) as caught:
            require(None, "case.read")
        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(caught.exception.code, "unauthenticated")

    def test_missing_permission_gets_403(self):
        with self.assertRaises(CatalogError) as caught:
            require(TEACHER_WITHOUT_WRITE, "case.write")
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(caught.exception.code, "forbidden")

    def test_granted_permission_returns_actor(self):
        self.assertIs(require(STUDENT, "case.read"), STUDENT)


class ManageCasesTest(unittest.TestCase):
    def test_anonymous_cannot_manage(self):
        self.assertFalse(can_manage_cases(None))

    def test_student_cannot_manage(self):
        self.assertFalse(can_manage_cases(STUDENT))

    def test_teacher_manages_without_case_write(self):
        self.assertTrue(can_manage_cases(TEACHER_WITHOUT_WRITE))

    def test_holder_of_case_write_manages(self):
        self.assertTrue(can_manage_cases(MAINTAINER))

    def test_require_case_manager_guards(self):
        with self.assertRaises(CatalogError) as anonymous:
            require_case_manager(None)
        self.assertEqual(anonymous.exception.status, 401)
        with self.assertRaises(CatalogError) as student:
            require_case_manager(STUDENT)
        self.assertEqual(student.exception.status, 403)
        self.assertIs(require_case_manager(TEACHER_WITHOUT_WRITE), TEACHER_WITHOUT_WRITE)


class VisibilityTest(unittest.TestCase):
    def test_student_cannot_read_staff_material(self):
        self.assertFalse(can_read_material(STUDENT, material("staff")))

    def test_student_can_read_course_material(self):
        self.assertTrue(can_read_material(STUDENT, material("course")))

    def test_teacher_can_read_staff_material(self):
        self.assertTrue(can_read_material(TEACHER, material("staff")))
        self.assertTrue(can_see_staff_material(TEACHER_WITHOUT_WRITE))

    def test_anonymous_cannot_read_even_course_material(self):
        # 回归：早期实现里 course 直接放行，未登录也能读。
        self.assertFalse(can_read_material(None, material("course")))
        self.assertFalse(can_see_staff_material(None))

    def test_visible_materials_filters_and_keeps_order(self):
        items = [material("staff"), material("course"), material("staff"), material("course")]
        self.assertEqual([item.visibility for item in visible_materials(STUDENT, items)],
                         ["course", "course"])
        self.assertEqual(len(visible_materials(TEACHER, items)), 4)
        self.assertEqual(visible_materials(None, items), [])


class AlgorithmBindingValidationTest(unittest.TestCase):
    """14 号票：C2 的算法绑定校验。纯函数，不连库、不依赖 Flask。

    这层校验是"未知算法版发布失败"的唯一实现点：库里没有 algorithms 表，
    后两列的外键还不存在，防住脏绑定的只能是发布时的这次查询。
    """

    def payload(self, **overrides) -> dict:
        body = {
            "title": "边缘检测入门",
            "category": "边缘检测",
            "level": "入门",
            "description": "说明",
            "materials": [
                {"kind": "lecture", "file_id": "f1", "title": "讲义", "visibility": "course"}
            ],
        }
        body.update(overrides)
        return body

    def test_omitted_or_empty_algorithms_is_allowed(self):
        self.assertEqual(_validate(self.payload())["algorithms"], [])
        self.assertEqual(_validate(self.payload(algorithms=[]))["algorithms"], [])

    def test_registered_algorithm_is_accepted_and_trimmed(self):
        body = _validate(
            self.payload(algorithms=[{"algorithm_id": " edge ", "algorithm_version": " 1 "}])
        )
        self.assertEqual(body["algorithms"], [{"algorithm_id": "edge", "algorithm_version": "1"}])

    def test_unregistered_version_is_rejected(self):
        for item in (
            {"algorithm_id": "edge", "algorithm_version": "2"},
            {"algorithm_id": "nope", "algorithm_version": "1"},
        ):
            with self.assertRaises(CatalogError, msg=str(item)) as caught:
                _validate(self.payload(algorithms=[item]))
            self.assertEqual(caught.exception.code, "unknown_algorithm", str(item))
            self.assertEqual(caught.exception.status, 400)

    def test_malformed_entries_are_rejected(self):
        for item in (
            {"algorithm_version": "1"},
            {"algorithm_id": "edge"},
            {"algorithm_id": "   ", "algorithm_version": "1"},
            {"algorithm_id": "edge", "algorithm_version": 1},
            "edge/1",
            ["edge", "1"],
        ):
            with self.assertRaises(CatalogError, msg=str(item)) as caught:
                _validate(self.payload(algorithms=[item]))
            self.assertEqual(caught.exception.code, "invalid_params", str(item))

    def test_non_list_algorithms_is_rejected(self):
        for value in (None, False, 0, "", {}, "edge/1", {"algorithm_id": "edge", "algorithm_version": "1"}):
            with self.assertRaises(CatalogError) as caught:
                _validate(self.payload(algorithms=value))
            self.assertEqual(caught.exception.code, "invalid_params")

    def test_duplicates_collapse_into_one_row(self):
        # 四列联合主键撞了会 500；这里必须先折叠。
        body = _validate(
            self.payload(
                algorithms=[
                    {"algorithm_id": "edge", "algorithm_version": "1"},
                    {"algorithm_id": " edge", "algorithm_version": "1 "},
                ]
            )
        )
        self.assertEqual(body["algorithms"], [{"algorithm_id": "edge", "algorithm_version": "1"}])


if __name__ == "__main__":
    unittest.main()
