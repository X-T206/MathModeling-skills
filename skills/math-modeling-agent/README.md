# Math Modeling Agent

这是一个面向数学建模竞赛的本地 Agent skill。从顺序流水线改为带 gate 意识的产物体系，强调候选方法 PoC、代码审查、结果冻结和三重 QA。

## 输入

必填：

- `problem_pdf`：题目 PDF。
- `competition_type`：竞赛类型，例如 `CUMCM`、`MCM/ICM`。

可选：

- `data_dir`：附件数据目录。
- `mode`：`auto` 或 `interactive`。

## 本地运行

```bash
python skills/math-modeling-agent/scripts/workflow_runner.py ^
  --problem-pdf path/to/problem.pdf ^
  --competition-type CUMCM ^
  --data-dir path/to/data ^
  --mode auto
```

默认输出：

```text
math_modeling_output/
├── 00_problem_text.md
├── 01_problem_analysis.md
├── ...
├── planning/
├── methods/Q1/
├── code/Q1/
├── results/Q1/
├── robustness/Q1/
├── paper/
└── workspace/
```

运行生成的代码：

```bash
pip install -r math_modeling_output/code/requirements.txt
python math_modeling_output/code/Q1/main.py ^
  --data-dir path/to/data ^
  --output-dir math_modeling_output/results/Q1/experiments/round1
```

## Web UI

启动本地页面：

```powershell
.\start_math_modeling_ui.ps1
```

或直接运行：

```powershell
python skills\math-modeling-agent\scripts\web_app.py --host 127.0.0.1 --port 8765
```

打开：

```text
http://127.0.0.1:8765
```

页面支持上传题目 PDF、选择竞赛类型、上传附件数据、临时输入 API Key、查看日志、下载完整 zip。上传展开目录使用系统临时目录，完成后清理。

## Gate 体系

- G1：题目解析和分类完成。
- G2：候选方法有 PoC 和可行性数字。
- G3：代码运行并完成审查。
- G4：结果冻结到 `frozen_numbers.json`。
- G5：论文小节基于 solution package。
- G6：一致性、完整性、质量三个审计全部通过。

## 文件说明

- `SKILL.md`：Agent 行为规范和 gate 规则。
- `workflow.yaml`：可迁移到编排平台的节点配置。
- `scripts/workflow_runner.py`：本地工作流执行器。
- `scripts/web_app.py`：本地 Web UI。
- `scripts/api_clients.py`：可选外部 API 封装；没有 API key 时自动降级到离线模板。
