"""02 号业务域：案例目录、材料可见范围、案例版本与算法绑定。

对外只导出跨域需要的用例；模型与私有函数留在域内。
3 号的 A1/A2 通过 ``case_version_exists`` / ``list_algorithm_bindings`` /
``is_algorithm_bound`` 读本域的绑定，不再依赖 registry 里的硬编码样例。
"""

from .bindings import case_version_exists, is_algorithm_bound, list_algorithm_bindings
from .catalog import list_cases, read_case, read_material
from .errors import CatalogError
from .models import Case, CaseAlgorithm, CaseVersion, Material

__all__ = [
    "Case",
    "CaseAlgorithm",
    "CaseVersion",
    "CatalogError",
    "Material",
    "case_version_exists",
    "is_algorithm_bound",
    "list_algorithm_bindings",
    "list_cases",
    "read_case",
    "read_material",
]
