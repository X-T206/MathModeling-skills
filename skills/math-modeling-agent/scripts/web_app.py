#Local web UI for the math modeling agent.

from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
import warnings
import zipfile
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import cgi

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
WORKSPACE_DIR = SKILL_DIR.parent.parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from workflow_runner import WorkflowConfig, run_workflow  # noqa: E402


COMPETITION_TYPES = [
    "CUMCM",
    "MCM/ICM",
    "研究生数学建模",
    "省赛",
    "校赛",
    "企业赛",
    "其他",
]


@dataclass
class JobState:
    id: str
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    logs: list[str] = field(default_factory=list)
    error: str | None = None
    zip_name: str | None = None
    zip_bytes: bytes | None = None


JOBS: dict[str, JobState] = {}


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name, flags=re.UNICODE)
    return name or "upload.bin"


def html_page() -> str:
    options = "\n".join(
        f'<option value="{html.escape(item)}">{html.escape(item)}</option>'
        for item in COMPETITION_TYPES
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>数学建模 Agent</title>
  <style>
    :root {{
      --bg: #f5f7fb;
      --panel: #ffffff;
      --line: #d9e0ea;
      --text: #172033;
      --muted: #667085;
      --accent: #116b5f;
      --accent-2: #9b5c1d;
      --danger: #b42318;
      --ok: #067647;
      --shadow: 0 12px 30px rgba(15, 23, 42, .08);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.5 "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
    }}
    .app {{
      min-height: 100vh;
      display: grid;
      grid-template-columns: minmax(320px, 440px) 1fr;
    }}
    aside {{
      background: var(--panel);
      border-right: 1px solid var(--line);
      padding: 24px;
      display: flex;
      flex-direction: column;
      gap: 20px;
      overflow: auto;
    }}
    main {{
      padding: 24px;
      display: grid;
      grid-template-rows: auto 1fr;
      gap: 18px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}
    .brand img {{
      width: 48px;
      height: 48px;
      object-fit: cover;
      border-radius: 8px;
      border: 1px solid var(--line);
    }}
    h1 {{
      margin: 0;
      font-size: 22px;
      letter-spacing: 0;
    }}
    .subtitle {{
      color: var(--muted);
      margin-top: 2px;
      font-size: 13px;
    }}
    form {{
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    label {{
      display: block;
      font-weight: 700;
      margin-bottom: 7px;
    }}
    input[type="file"], input[type="password"], select {{
      width: 100%;
      min-height: 42px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fff;
      color: var(--text);
      padding: 9px 10px;
    }}
    .drop, .keybox {{
      border: 1px dashed #a7b4c7;
      border-radius: 8px;
      padding: 14px;
      background: #fafdff;
    }}
    .keybox {{
      display: grid;
      gap: 12px;
    }}
    .hint {{
      color: var(--muted);
      font-size: 12px;
      margin-top: 6px;
    }}
    .mode {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }}
    .mode label {{
      margin: 0;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px;
      cursor: pointer;
      font-weight: 600;
      display: flex;
      gap: 8px;
      align-items: center;
    }}
    button, .download {{
      min-height: 44px;
      border: 0;
      border-radius: 8px;
      background: var(--accent);
      color: white;
      font-weight: 800;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 0 14px;
      text-decoration: none;
    }}
    button:disabled {{
      cursor: not-allowed;
      opacity: .55;
    }}
    .toolbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }}
    .status {{
      display: flex;
      gap: 10px;
      align-items: center;
      color: var(--muted);
    }}
    .dot {{
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--muted);
    }}
    .dot.running {{ background: var(--accent-2); }}
    .dot.done {{ background: var(--ok); }}
    .dot.error {{ background: var(--danger); }}
    .workspace {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) minmax(240px, 340px);
      gap: 18px;
      min-height: 0;
    }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
      min-height: 0;
      overflow: hidden;
    }}
    .panel h2 {{
      margin: 0;
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
      font-size: 15px;
    }}
    pre {{
      margin: 0;
      padding: 16px;
      height: 100%;
      min-height: 420px;
      overflow: auto;
      white-space: pre-wrap;
      font: 13px/1.55 Consolas, "Courier New", monospace;
      background: #101828;
      color: #eef4ff;
    }}
    .download-box {{
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .empty {{
      color: var(--muted);
    }}
    @media (max-width: 880px) {{
      .app, .workspace {{
        grid-template-columns: 1fr;
      }}
      aside, main {{
        padding: 16px;
      }}
      pre {{ min-height: 280px; }}
    }}
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <div class="brand">
        <div>
          <h1>数学建模 Agent</h1>
          <div class="subtitle">上传题面，选择竞赛类型，下载完整产物包</div>
        </div>
      </div>
      <form id="runForm">
        <div>
          <label for="problemPdf">题目 PDF</label>
          <div class="drop">
            <input id="problemPdf" name="problem_pdf" type="file" accept=".pdf" required>
            <div class="hint">必填。用于生成题目解析、分类和方法池。</div>
          </div>
        </div>
        <div>
          <label for="competitionType">竞赛类型</label>
          <select id="competitionType" name="competition_type">{options}</select>
        </div>
        <div>
          <label for="dataFiles">附件数据</label>
          <div class="drop">
            <input id="dataFiles" name="data_files" type="file" multiple
              accept=".csv,.tsv,.xlsx,.xls,.txt,.json">
            <div class="hint">可选。上传文件只在本次运行的临时目录中使用。</div>
          </div>
        </div>
        <div>
          <label>API Key</label>
          <div class="keybox">
            <div>
              <input id="claudeKey" name="claude_api_key" type="password"
                autocomplete="off" placeholder="Claude API Key，可选">
              <div class="hint">用于文献分析和假设润色。留空则使用离线模板。</div>
            </div>
            <div>
              <input id="codexKey" name="codex_api_key" type="password"
                autocomplete="off" placeholder="Codex / OpenAI API Key，可选">
              <div class="hint">用于后续代码生成增强。当前骨架生成可离线运行。</div>
            </div>
            <div class="hint">密钥只在本次运行中临时使用，不写入 zip、不保存到磁盘、不显示到日志。</div>
          </div>
        </div>
        <div>
          <label>运行模式</label>
          <div class="mode">
            <label><input type="radio" name="mode" value="auto" checked> 自动</label>
            <label><input type="radio" name="mode" value="interactive"> 交互</label>
          </div>
          <div class="hint">Web 页面会强制使用自动模式，避免服务端等待输入。</div>
        </div>
        <button id="submitBtn" type="submit">启动工作流</button>
      </form>
    </aside>
    <main>
      <div class="toolbar">
        <div>
          <strong>运行状态</strong>
          <div class="subtitle" id="jobId">尚未启动</div>
        </div>
        <div class="status"><span class="dot" id="statusDot"></span><span id="statusText">idle</span></div>
      </div>
      <div class="workspace">
        <section class="panel">
          <h2>执行日志</h2>
          <pre id="logBox">等待上传题目 PDF。</pre>
        </section>
        <section class="panel">
          <h2>产物下载</h2>
          <div class="download-box" id="downloadBox">
            <div class="empty">完成后显示 zip 下载按钮。展开文件不会保存在工作区。</div>
          </div>
        </section>
      </div>
    </main>
  </div>
  <script>
    const form = document.getElementById('runForm');
    const submitBtn = document.getElementById('submitBtn');
    const statusText = document.getElementById('statusText');
    const statusDot = document.getElementById('statusDot');
    const logBox = document.getElementById('logBox');
    const downloadBox = document.getElementById('downloadBox');
    const jobIdBox = document.getElementById('jobId');
    let timer = null;

    function setStatus(status) {{
      statusText.textContent = status;
      statusDot.className = 'dot ' + (status === 'completed' ? 'done' : status === 'failed' ? 'error' : status === 'running' ? 'running' : '');
    }}

    function renderDownload(data) {{
      if (data.status === 'completed' && data.download_url) {{
        downloadBox.innerHTML = `
          <a class="download" href="${{data.download_url}}">下载全部产物 ZIP</a>
          <div class="hint">包含 00-09 阶段文档、planning/、methods/、code/Q1/、results/、robustness/ 和 paper/。</div>
        `;
      }} else if (data.status === 'failed') {{
        downloadBox.innerHTML = '<div class="empty">运行失败，未生成下载包。</div>';
      }} else {{
        downloadBox.innerHTML = '<div class="empty">运行中，完成后生成 zip 下载包。</div>';
      }}
    }}

    async function poll(jobId) {{
      const res = await fetch('/api/status?id=' + encodeURIComponent(jobId));
      const data = await res.json();
      setStatus(data.status);
      logBox.textContent = data.logs.join('\\n') || '等待日志...';
      logBox.scrollTop = logBox.scrollHeight;
      renderDownload(data);
      if (data.status === 'completed' || data.status === 'failed') {{
        clearInterval(timer);
        submitBtn.disabled = false;
      }}
    }}

    form.addEventListener('submit', async (event) => {{
      event.preventDefault();
      submitBtn.disabled = true;
      setStatus('uploading');
      logBox.textContent = '正在上传文件...';
      downloadBox.innerHTML = '<div class="empty">运行中。</div>';
      const formData = new FormData(form);
      try {{
        const res = await fetch('/api/start', {{ method: 'POST', body: formData }});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || '启动失败');
        jobIdBox.textContent = data.job_id;
        setStatus('running');
        await poll(data.job_id);
        timer = setInterval(() => poll(data.job_id), 1500);
      }} catch (err) {{
        setStatus('failed');
        logBox.textContent = err.message;
        submitBtn.disabled = false;
      }}
    }});
  </script>
</body>
</html>"""


class LogCapture(StringIO):
    def __init__(self, job: JobState) -> None:
        super().__init__()
        self.job = job

    def write(self, value: str) -> int:
        clean = value.rstrip()
        if clean:
            self.job.logs.append(redact_secrets(clean))
        return super().write(value)


def redact_secrets(text: str) -> str:
    text = re.sub(r"sk-ant-[A-Za-z0-9_\-]+", "sk-ant-***", text)
    text = re.sub(r"sk-[A-Za-z0-9_\-]{12,}", "sk-***", text)
    return text


@contextmanager
def temporary_api_keys(claude_key: str, codex_key: str):
    updates = {
        "CLAUDE_API": claude_key.strip(),
        "OPENAI_CODEX": codex_key.strip(),
    }
    old_values = {key: os.getenv(key) for key in updates}
    try:
        for key, value in updates.items():
            if value:
                os.environ[key] = value
        yield
    finally:
        for key, old_value in old_values.items():
            if old_value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_value


def run_job(
    job: JobState,
    problem_pdf: Path,
    competition_type: str,
    data_dir: Path | None,
    run_dir: Path,
    claude_key: str,
    codex_key: str,
) -> None:
    job.status = "running"
    job.logs.append("工作流已启动。")
    if claude_key.strip():
        job.logs.append("Claude API Key 已接收，将用于文献分析和假设润色。")
    if codex_key.strip():
        job.logs.append("Codex/OpenAI API Key 已接收，将用于可用的代码生成增强。")

    output_dir = run_dir / "math_modeling_output"
    config = WorkflowConfig(
        problem_pdf=problem_pdf,
        competition_type=competition_type,
        data_dir=data_dir,
        output_dir=output_dir,
        mode="auto",
    )
    try:
        with temporary_api_keys(claude_key, codex_key):
            with redirect_stdout(LogCapture(job)):
                run_workflow(config)
        job.zip_name = f"math_modeling_deliverables_{job.id}.zip"
        job.zip_bytes = build_zip_bytes(output_dir)
        job.logs.append("已生成 zip 下载包，包含 gate 工作区产物，展开产物目录已清理。")
        job.status = "completed"
    except Exception as exc:
        job.error = redact_secrets(str(exc))
        job.logs.append(f"错误：{job.error}")
        job.status = "failed"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def build_zip_bytes(output_dir: Path) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(output_dir).as_posix())
    return buffer.getvalue()


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def send_bytes(self, content: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, payload: dict, status: int = 200) -> None:
        self.send_bytes(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_bytes(html_page().encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/status":
            params = parse_qs(parsed.query)
            job = JOBS.get(params.get("id", [""])[0])
            if not job:
                self.send_json({"error": "job not found"}, 404)
                return
            self.send_json(
                {
                    "job_id": job.id,
                    "status": job.status,
                    "logs": job.logs[-200:],
                    "error": job.error,
                    "download_url": f"/download?id={job.id}" if job.zip_bytes else None,
                }
            )
            return
        if parsed.path == "/download":
            params = parse_qs(parsed.query)
            job = JOBS.get(params.get("id", [""])[0])
            if not job or not job.zip_bytes:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            filename = job.zip_name or f"math_modeling_deliverables_{job.id}.zip"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{quote(filename)}"')
            self.send_header("Content-Length", str(len(job.zip_bytes)))
            self.end_headers()
            self.wfile.write(job.zip_bytes)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/start":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                form = cgi.FieldStorage(
                    fp=self.rfile,
                    headers=self.headers,
                    environ={
                        "REQUEST_METHOD": "POST",
                        "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                    },
                )

            job_id = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
            run_dir = Path(tempfile.mkdtemp(prefix=f"math_modeling_{job_id}_"))
            upload_dir = run_dir / "uploads"
            data_dir = upload_dir / "data"
            upload_dir.mkdir(parents=True, exist_ok=True)
            data_dir.mkdir(parents=True, exist_ok=True)

            pdf_item = form["problem_pdf"] if "problem_pdf" in form else None
            if pdf_item is None or not getattr(pdf_item, "filename", ""):
                shutil.rmtree(run_dir, ignore_errors=True)
                self.send_json({"error": "请上传题目 PDF。"}, 400)
                return
            problem_pdf = upload_dir / safe_filename(pdf_item.filename)
            problem_pdf.write_bytes(pdf_item.file.read())

            competition_type = str(form.getfirst("competition_type", "CUMCM"))
            claude_key = str(form.getfirst("claude_api_key", ""))
            codex_key = str(form.getfirst("codex_api_key", ""))

            data_items = form["data_files"] if "data_files" in form else []
            if not isinstance(data_items, list):
                data_items = [data_items]

            saved_data = False
            for item in data_items:
                if getattr(item, "filename", ""):
                    target = data_dir / safe_filename(item.filename)
                    target.write_bytes(item.file.read())
                    saved_data = True

            job = JobState(id=job_id)
            JOBS[job_id] = job
            thread = threading.Thread(
                target=run_job,
                args=(
                    job,
                    problem_pdf,
                    competition_type,
                    data_dir if saved_data else None,
                    run_dir,
                    claude_key,
                    codex_key,
                ),
                daemon=True,
            )
            thread.start()
            self.send_json({"job_id": job_id, "status": job.status})
        except Exception as exc:
            self.send_json({"error": redact_secrets(str(exc))}, 500)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Start the math modeling web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AppHandler)
    print(f"Math Modeling Agent UI: http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
