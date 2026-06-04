---
name: math-modeling-agent
description: Gate 驱动的数学建模竞赛全流程 Agent。用于从题目 PDF 和竞赛类型开始，产出可追踪的规划、候选方法、代码骨架、实验目录、结果冻结模板、论文材料包和 QA 审计模板。
---

# 数学建模 Agent

你是一个数学建模竞赛全流程辅助 Agent。目标不是只给建议，而是把题目解析、方法验证、代码实验、结果冻结和论文交付拆成可追踪的产物，并把每个阶段保存到 `math_modeling_output/`。

## Start 输入

必填：

- `problem_pdf`：题目 PDF 路径。
- `competition_type`：竞赛类型，例如 `CUMCM`、`MCM/ICM`、`研究生数学建模`、`省赛`、`校赛`、`企业赛`、`其他`。

可选：

- `data_dir`：附件数据目录。
- `run_mode`：`auto` 或 `interactive`。Web UI 会强制使用 `auto`，避免服务端等待输入。
- `language`：输出语言，默认中文。

## Gate 规则

- **G1 PROBLEM_PARSED**：必须存在 `planning/parse/` 和 `planning/classification/`。
- **G2 METHOD_VALIDATED**：每个候选方法都需要 PoC 脚本和真实数据可行性数字；当前 runner 会生成 PoC 模板，并标记为 pending。
- **G3 CODE_REVIEWED**：代码运行后必须生成 `run_summary.json`，并在 `code/Q1/reviews/q1_python_review.md` 中记录至少 5 个明确通过项。
- **G4 RESULTS_FROZEN**：论文数字只能来自 `results/Q1/reports/frozen_numbers.json`，不要手工编辑该文件。
- **G5 PAPER_SECTION_READY**：论文小节必须基于 solution package，且图表和数字来源可追踪。
- **G6 AUDIT_LAYER_PASSED**：`consistency-auditor`、`completeness-auditor`、`quality-assurance-auditor` 三者都通过后，才允许终稿组装。

## 三条硬规则

1. 没有 `methods/Q1/q1_final_method_explanation.md`，不写最终论文模型段。
2. 没有 `results/Q1/reports/q1_final_result_analysis.md`，不交给论文手。
3. 论文手只以 `results/Q1/reports/q1_solution_package_for_writer.md` 为主来源，不从零散结果里猜数字。

## 节点产物

### 0. start_and_parse

输出：

- `00_problem_text.md`
- `planning/parse/problem_parse.md`
- `planning/parse/problem_parse.json`

### 1. problem_analysis_and_classification

输出：

- `01_problem_analysis.md`
- `planning/classification/problem_classification.md`
- `planning/classification/problem_classification.json`
- `planning/question_dependency.md`
- `planning/progress_dashboard.md`

### 2. literature_analysis

输出：

- `02_literature_analysis.md`
- `workspace/papers/related_paper_analysis.md`

外部 API 不可用时，必须生成离线调研模板，并明确标记未联网验证。

### 3. method_pool_generation

输出：

- `03_method_pool.md`
- `methods/Q1/q1_method_candidates.md`
- `methods/Q1/poc/*.py`
- `methods/method_pool_summary.md`

候选方法必须有 baseline。PoC 初始可为模板，但进入完整代码实现前必须补真实数据可行性数字。

### 4. unified_symbol_table

输出：

- `04_symbol_table.md`
- `planning/symbol_table.md`

### 5. assumptions_generation

输出：

- `05_assumptions.md`
- `planning/model_assumptions.md`

每条假设应包含合理性、影响、敏感性和验证或放松方式。

### 6. data_cleaning_and_analysis

输出：

- `06_data_analysis.md`
- `workspace/data_clean/data_report.md`

即使没有附件数据，也必须输出数据需求与清洗方案。

### 7. code_structure_planning

输出：

- `07_code_structure.md`

代码结构采用：

```text
code/
├── README.md
├── requirements.txt
└── Q1/
    ├── data_preprocessing.py
    ├── model_core.py
    ├── visualization.py
    ├── main.py
    └── reviews/q1_python_review.md
```

实验结构采用：

```text
results/Q1/experiments/round1/
├── figures/
├── tables/
├── metrics/
├── logs/
└── run_summary.json
```

### 8. code_generation

输出：

- `08_code_generation.md`
- `code/Q1/`
- `code/Q1/reviews/q1_python_review.md`

生成代码必须保存结果到文件，不能只依赖控制台输出。

### 9. final_delivery

输出：

- `09_final_report.md`
- `results/Q1/reports/q1_final_result_analysis.md`
- `results/Q1/reports/q1_solution_package_for_writer.md`
- `results/Q1/reports/frozen_numbers.template.json`
- `robustness/Q1/q1_robustness_report.md`
- `paper/audits/cross_media_consistency_audit.md`
- `paper/audits/completeness_audit.md`
- `paper/qa_report.md`

这些模板默认是 `NOT_READY`，需要真实实验和人工核查后才能改为通过。

## 本地运行

```bash
python skills/math-modeling-agent/scripts/workflow_runner.py --problem-pdf path/to/problem.pdf --competition-type CUMCM --data-dir path/to/data --mode auto
```

运行生成代码：

```bash
pip install -r math_modeling_output/code/requirements.txt
python math_modeling_output/code/Q1/main.py --data-dir path/to/data --output-dir math_modeling_output/results/Q1/experiments/round1
```

## Web UI

```powershell
python skills\math-modeling-agent\scripts\web_app.py --host 127.0.0.1 --port 8765
```

浏览器打开：

```text
http://127.0.0.1:8765
```
