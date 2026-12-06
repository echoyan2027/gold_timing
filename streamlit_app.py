# -*- coding: utf-8 -*-
"""Streamlit Community Cloud 入口兜底。

Cloud 部署表单里的「Main file path」默认填的是 streamlit_app.py，而本项目的主脚本
是 app.py。如果部署时没有手动改成 app.py，Cloud 会因为找不到入口文件把 app 判成
USER_ERROR，页面只显示一句 "Oh no. Error running app."，看不到任何 traceback。

这个文件把执行转发给 app.py，所以 Main file path 填 app.py 或 streamlit_app.py
都能正常启动，不需要改部署设置。

注意：这里不能用 `import app`。Streamlit 每次重跑（点控件、切窗口）都会重新执行
本文件，而 `import` 第二次会被 sys.modules 缓存命中、不再执行 app.py，结果就是
首次能出页面、交互后页面不更新。runpy.run_path 每次都会真正重新执行 app.py。
"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().with_name("app.py")), run_name="__main__")
