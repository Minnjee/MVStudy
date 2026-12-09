"""03/13 号票的本地测试宿主。

01 号交付正式 create_app() 后，只需 app.register_blueprint(experiments_api)，
本文件的测试宿主不再需要。它只注册本域 Blueprint，不定义任何路由。
"""
from __future__ import annotations

import os
import tempfile

from flask import Flask

from .routes import experiments_api


def create_experiments_app() -> Flask:
    app = Flask(__name__)
    app.config["EXPERIMENTS_DEMO"] = True  # 只在本测试宿主允许 X-Actor 身份兜底
    app.extensions["experiments_output_dir"] = tempfile.gettempdir()
    app.register_blueprint(experiments_api)
    return app
