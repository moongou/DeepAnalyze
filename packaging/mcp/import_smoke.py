"""依赖导入冒烟：在目标平台上逐个导入随包分发的主要第三方库，报告耗时与失败原因。

供构建验证和目标机验收使用：``python import_smoke.py <site-packages 目录>``。
退出码：全部成功为 0，否则为 1。
"""
from __future__ import annotations

import importlib
import platform
import sys
import time

MODULES = """numpy pandas pyarrow scipy sklearn statsmodels xgboost lightgbm catboost matplotlib plotly duckdb prophet
numba shap ruptures statsforecast arch pingouin geopandas shapely pyogrio pyproj folium wordcloud pymssql psycopg2
pymysql sqlalchemy pyodps openai mcp uvicorn starlette fastapi docx pptx openpyxl xlrd reportlab fpdf pdfplumber
pypdfium2 lxml jieba snownlp odf factor_analyzer cryptography bcrypt jwt kaleido pypandoc seaborn holidays pymongo neo4j
graphviz chinese_calendar imblearn pyecharts xarray triad fugue cmdstanpy tzlocal chardet black defusedxml bs4 markupsafe
jinja2 httpx httpx2 pydantic pydantic_core anyio rich typer""".split()


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法：python import_smoke.py <site-packages 目录>")
        return 64
    sys.path.insert(0, argv[1])
    print(f"平台：{platform.system()} {platform.machine()}，{platform.libc_ver()}，Python {sys.version.split()[0]}")
    failed: dict[str, str] = {}
    started = time.time()
    for name in MODULES:
        tick = time.time()
        try:
            importlib.import_module(name)
            print(f"ok   {name:34s} {time.time() - tick:5.2f}s")
        except Exception as exc:  # noqa: BLE001 - 任何导入失败都要如实列出
            failed[name] = f"{type(exc).__name__}: {exc}"
            print(f"FAIL {name:34s} {type(exc).__name__}: {str(exc)[:400]}")
    print(f"合计 {len(MODULES)} 个模块，用时 {time.time() - started:.1f}s，失败 {len(failed)} 个")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
