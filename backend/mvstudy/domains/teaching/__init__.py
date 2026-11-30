"""04 号业务域：发布任务、固定应交名单、教师批改、成绩写入。"""

from .models import Assignment, AssignmentRecipient, Grade
from .routes import teaching_api
from .services import TeachingError, create_assignment, get_gradebook, grade_submission

__all__ = [
    "Assignment",
    "AssignmentRecipient",
    "Grade",
    "teaching_api",
    "TeachingError",
    "create_assignment",
    "get_gradebook",
    "grade_submission",
]