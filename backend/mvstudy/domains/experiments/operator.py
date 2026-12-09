"""本地可再分发的小型图像算子（03 号票的受控样例算子）。

不依赖教学权重和外部服务，只用 Pillow。edge/1 对已知像素产生确定性输出：
水平方向灰度梯度 >= 阈值的列判为边缘。正式实验室算子由算法持有人提供后，
在 registry 登记新的 entry 即可复用同一执行框架。

Pillow 是**执行期**依赖，不是导入期依赖：登记目录、参数校验与 C2 的绑定校验
都不需要它，所以放在函数里导入。否则没装 Pillow 的环境连 ``mvstudy.app``
都起不来——一条发布接口也不该被图像库拖住。
"""
from __future__ import annotations

import os
from typing import Any


def run_local_edge(input_path: str, params: dict[str, Any], output_path: str) -> dict[str, Any]:
    """读图 → 按 low/high 做水平梯度双阈值 → 写边缘图。返回产物附加信息。"""
    from PIL import Image  # 延迟导入：见模块说明

    if not os.path.exists(input_path):
        raise FileNotFoundError("输入文件不存在。")
    try:
        with Image.open(input_path) as src:
            img = src.convert("L")
    except Exception as exc:  # PIL 无法识别非图片内容
        raise ValueError("输入文件不是可读取的图片。") from exc

    width, height = img.size
    low, high = params["low"], params["high"]
    out = Image.new("L", (width, height), 0)
    edge_count = 0
    for y in range(height):
        for x in range(1, width - 1):
            left = img.getpixel((x - 1, y))
            right = img.getpixel((x + 1, y))
            gradient = abs(int(right) - int(left))
            if gradient >= high:
                value = 255
            elif gradient >= low:
                value = 128
            else:
                value = 0
            if value:
                out.putpixel((x, y), value)
                edge_count += 1
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    out.save(output_path)
    return {"edge_pixel_count": edge_count, "low": low, "high": high}


ENTRYPOINTS = {"local_edge": run_local_edge}
