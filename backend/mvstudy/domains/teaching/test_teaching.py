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

    def test_grade_submission_success(self):
        # 1. 模拟查 Submission 和 Assignment
        mock_sub = MagicMock()
        mock_sub.assignment_id = "a1"
        mock_sub.student_id = "u-s01"
        mock_sub.revision = 1
        
        mock_assign = MagicMock()
        mock_assign.class_id = "c1" # 必须和 TEACHER 权限匹配
        
        # 根据查询的模型返回不同 mock
        def mock_get(model, id):
            if model.__name__ == "Submission":
                return mock_sub
            if model.__name__ == "Assignment":
                return mock_assign
            return None
            
        self.mock_session.get.side_effect = mock_get
        
        # 2. 模拟查找是否更新版本时，返回 None
        self.mock_session.scalars.return_value.first.return_value = None

        resp = self.client.put("/api/submissions/s-mock-1/grade", json={"score": 95, "comment": "很棒"})
        
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json["score"], 95.0)
        self.mock_session.commit.assert_called_once()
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
        # 1. 模拟作业存在
        mock_assign = MagicMock()
        mock_assign.class_id = "c1"
        self.mock_session.get.return_value = mock_assign
            
        # 2. 模拟名单里有 1 个学生
        mock_r1 = MagicMock()
        mock_r1.student_id = "u-s01"
        self.mock_session.scalars.return_value.all.return_value = [mock_r1]
            
        # 3. 模拟查最新提交记录时返回 None（证明这个学生没交）
        self.mock_session.scalars.return_value.first.return_value = None

        # 4. 发送查询请求
        resp = self.client.get("/api/assignments/a1/gradebook")
            
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json["items"]), 1)
        self.assertEqual(resp.json["items"][0]["status"], "missing")
    

    def test_invalid_score(self):
        resp = self.client.put("/api/submissions/s-123/grade", json={"score": 101})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json["error"]["code"], "invalid_score")