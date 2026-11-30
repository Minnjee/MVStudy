"""04 号验收测试：Mock 掉数据库和 9 号的表，直接跑通全流程。"""
import unittest
from unittest.mock import MagicMock
from datetime import datetime, timedelta
from flask import Flask, g
from .routes import teaching_api
from .services import TeachingError

TEACHER = {"user_id": "u-t01", "role_id": "teacher", "permissions": ["grade.write"], "classes": [{"class_id": "c1", "relation": "teacher"}]}

class TeachingTest(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True
        self.app.register_blueprint(teaching_api)
        self.client = self.app.test_client()
        
        self.mock_session = MagicMock()
        self.app.extensions["session_factory"] = lambda: self.mock_session
        
        # 注入 actor
        @self.app.before_request
        def before():
            g.current_actor = TEACHER

    def test_create_assignment_success(self):
        # 模拟查出 2 个学生
        mock_stu1, mock_stu2 = MagicMock(), MagicMock()
        mock_stu1.user_id, mock_stu2.user_id = "u-s01", "u-s02"
        self.mock_session.scalars.return_value.all.return_value = [mock_stu1, mock_stu2]

        payload = {
            "class_id": "c1", "case_id": "edge", "version": 1,
            "kind": "experiment", "title": "实验1", "instructions": "交代码",
            "due_at": (datetime.now() + timedelta(days=7)).isoformat()
        }
        resp = self.client.post("/api/assignments", json=payload)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json["recipient_count"], 2)

    def test_gradebook_success(self):
        # 模拟作业
        mock_assign = MagicMock()
        mock_assign.class_id = "c1"
        self.mock_session.get.return_value = mock_assign
        
        # 模拟名单
        mock_r1 = MagicMock()
        mock_r1.student_id = "u-s01"
        self.mock_session.scalars.return_value.all.return_value = [mock_r1]

        resp = self.client.get("/api/assignments/a1/gradebook")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json["items"]), 1)
        self.assertEqual(resp.json["items"][0]["status"], "missing")

    def test_grade_submission_success(self):
        self.mock_session.get.return_value = None # 无成绩记录
        resp = self.client.put("/api/submissions/s-123/grade", json={"score": 95, "comment": "很棒"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json["score"], 95.0)
        self.mock_session.commit.assert_called_once()

    def test_invalid_score(self):
        resp = self.client.put("/api/submissions/s-123/grade", json={"score": 101})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json["error"]["code"], "invalid_score")