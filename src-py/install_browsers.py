import os
import subprocess

from dotenv import load_dotenv

load_dotenv()
# AI: 准备环境变量
env = os.environ.copy()
# AI: 0表示 .venv\Lib\site-packages\playwright\driver\package\.local-browsers\...
# AI: env["PLAYWRIGHT_BROWSERS_PATH"] = "0"
# AI: env["PLAYWRIGHT_BROWSERS_PATH"] = str(PLAYWRIGHT_BROWSERS_PATH)

# AI: env["https_proxy"] = "http://127.0.0.1:33210"
# AI: env["http_proxy"] = "http://127.0.0.1:33210"
env["PLAYWRIGHT_DOWNLOAD_HOST"] = "https://npmmirror.com/mirrors/playwright/"
process = subprocess.Popen(
    ["rebrowser_playwright", "install", "chromium"],
    env=env,
    stdout=None,
    stderr=None,
    text=True,
)

raise SystemExit(process.wait())
