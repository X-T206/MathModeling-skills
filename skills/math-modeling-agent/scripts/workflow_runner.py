"""Workflow runner for the math modeling agent."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

try:
    import pandas as pd  # type: ignore
except Exception:  # pragma: no cover
    pd = None

try:
    from PyPDF2 import PdfReader  # type: ignore
except Exception:  # pragma: no cover
    PdfReader = None

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from api_clients import (  # noqa: E402
    ApiClientError,
    generate_module_code,
    literature_analysis,
    refine_assumptions,
)


OUTPUT_FILES = [
    "00_problem_text.md",
    "01_problem_analysis.md",
    "02_literature_analysis.md",
    "03_method_pool.md",
    "04_symbol_table.md",
    "05_assumptions.md",
    "06_data_analysis.md",
    "07_code_structure.md",
    "08_code_generation.md",
    "09_final_report.md",
]

QUESTION_IDS = ["Q1"]


@dataclass(frozen=True)
class WorkflowConfig:
    problem_pdf: Path
    competition_type: str
    data_dir: Path | None
    output_dir: Path
    mode: str


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def write_text_if_missing(path: Path, content: str) -> None:
    if not path.exists():
        write_text(path, content)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_json_if_missing(path: Path, payload: dict) -> None:
    if not path.exists():
        write_json(path, payload)


def ensure_workspace_skeleton(output_dir: Path) -> None:
    directories = [
        "planning/parse",
        "planning/classification",
        "methods/Q1/poc",
        "code/Q1/reviews",
        "results/Q1/experiments/round1/figures",
        "results/Q1/experiments/round1/tables",
        "results/Q1/experiments/round1/metrics",
        "results/Q1/experiments/round1/logs",
        "results/Q1/reports",
        "robustness/Q1",
        "paper/sections",
        "paper/figures",
        "paper/audits",
        "workspace/data_raw",
        "workspace/data_clean",
        "workspace/archived",
        "workspace/papers",
        "scratch",
        "docs/templates",
    ]
    for directory in directories:
        (output_dir / directory).mkdir(parents=True, exist_ok=True)


def update_progress_dashboard(output_dir: Path, status: dict[str, str] | None = None) -> None:
    status = status or {}
    q1 = status.get("Q1", "Global planning in progress")
    ready_method = "✅" if (output_dir / "methods/Q1/q1_method_candidates.md").exists() else "❌"
    final_method = "✅" if (output_dir / "methods/Q1/q1_final_method_explanation.md").exists() else "❌"
    final_result = "✅" if (output_dir / "results/Q1/reports/q1_final_result_analysis.md").exists() else "❌"
    solution_pkg = "✅" if (output_dir / "results/Q1/reports/q1_solution_package_for_writer.md").exists() else "❌"
    paper_draft = "✅" if (output_dir / "paper/sections/q1.md").exists() else "❌"
    audit_pass = "✅" if read_text(output_dir / "paper/qa_report.md").find("VERDICT: PASSED") >= 0 else "❌"
    write_text(
        output_dir / "planning/progress_dashboard.md",
        f"""# Project Progress Dashboard

> Last updated: {utc_now()}

## Overall Status

| Gate / Stage | Q1 |
|---|---|
| G1 Problem Parsed | {"✅" if (output_dir / "planning/parse/problem_parse.md").exists() and (output_dir / "planning/classification/problem_classification.md").exists() else "❌"} |
| G2 Method Candidates Drafted | {ready_method} |
| G3 Code Reviewed | {"✅" if (output_dir / "code/Q1/reviews/q1_python_review.md").exists() else "❌"} |
| G4 Results Frozen | {"✅" if (output_dir / "results/Q1/reports/frozen_numbers.json").exists() else "❌"} |
| G5 Paper Section Ready | {paper_draft} |
| G6 Audit Layer Passed | {audit_pass} |

## Current Status Summary

| Subquestion | Status | Blocked By | Next Action |
|---|---|---|---|
| Q1 | {q1} | Missing validated experiments until code is run | Run generated `code/Q1/main.py`, then produce final analysis and freeze numbers |

## Three Critical Rules Check

| Rule | Q1 |
|---|---|
| 1: Final method explanation exists before paper writing | {final_method} |
| 2: Final result analysis exists before writer handoff | {final_result} |
| 3: Solution package exists as writer primary source | {solution_pkg} |

## Recommended Next Step

- If this is a new problem: verify `planning/parse/problem_parse.md` and `planning/classification/problem_classification.md`.
- If data has been uploaded: run the generated code for Q1 and fill `results/Q1/reports/q1_final_result_analysis.md`.
- Do not write final numerical paper claims until `results/Q1/reports/frozen_numbers.json` exists.
""",
    )


def extract_pdf_text(pdf_path: Path) -> str:
    if PdfReader is None:
        raise RuntimeError("PyPDF2 is not installed. Install it with: pip install PyPDF2")
    reader = PdfReader(str(pdf_path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(f"\n\n--- Page {index} ---\n{text.strip()}")
    return "\n".join(pages).strip()


def infer_sections(problem_text: str) -> dict[str, list[str]]:
    lines = [line.strip() for line in problem_text.splitlines() if line.strip()]
    return {
        "problem_lines": [
            line for line in lines
            if re.search(r"(问题|Problem|任务|要求)\s*\d+|^\d+[\.、]", line, re.I)
        ][:12],
        "data_lines": [
            line for line in lines
            if re.search(r"(附件|数据|表|csv|xlsx|xls|Appendix|data)", line, re.I)
        ][:12],
        "objective_lines": [
            line for line in lines
            if re.search(r"(建立|预测|优化|评价|分析|给出|求解|design|predict|optimi)", line, re.I)
        ][:12],
    }


def classify_problem(text: str) -> list[str]:
    rules = [
        ("优化类", r"优化|最大|最小|规划|调度|路径|选址|约束|成本|收益|optimi|schedule"),
        ("预测类", r"预测|趋势|时间序列|回归|forecast|predict|未来"),
        ("评价类", r"评价|评分|排名|指标|权重|TOPSIS|AHP|熵权|综合评价"),
        ("分类识别类", r"分类|识别|聚类|判别|图像|模式|cluster|classif"),
        ("方程建模类", r"微分|差分|动力学|传导|扩散|方程|ODE|PDE"),
        ("图与网络类", r"网络|节点|边|路径|流量|图论|network|graph"),
        ("统计建模类", r"统计|检验|方差|相关|显著|贝叶斯|抽样"),
        ("仿真模拟类", r"仿真|模拟|蒙特卡洛|元胞|系统动力学|simulation"),
        ("物理建模类", r"力学|热|流体|电磁|速度|加速度|质量|能量"),
    ]
    scores = [(name, len(re.findall(pattern, text, re.I))) for name, pattern in rules]
    selected = [name for name, score in sorted(scores, key=lambda item: item[1], reverse=True) if score > 0]
    return selected[:2] or ["综合建模类"]


def stage_00(config: WorkflowConfig) -> None:
    ensure_workspace_skeleton(config.output_dir)
    if not config.problem_pdf.exists():
        raise FileNotFoundError(f"Problem PDF not found: {config.problem_pdf}")
    try:
        text = extract_pdf_text(config.problem_pdf)
        note = ""
    except Exception as exc:
        text = "未能从 PDF 中提取有效文本，需要 OCR 或人工粘贴题面。"
        note = f"\n\n> PDF 文本提取失败：{exc}"
    write_text(
        config.output_dir / "00_problem_text.md",
        f"""# 00 题目文本

- 竞赛类型：{config.competition_type}
- 题目 PDF：{config.problem_pdf}

## 提取文本

{text}
{note}
""",
    )
    sections = infer_sections(text)
    write_text(
        config.output_dir / "planning/parse/problem_parse.md",
        f"""# Problem Parse

- Competition type: {config.competition_type}
- Source PDF: `{config.problem_pdf}`

## Goals / Outputs

{format_lines(sections["objective_lines"], "Needs manual confirmation from the full problem statement.")}

## Subquestions

{format_lines(sections["problem_lines"], "No explicit subquestion numbering was detected. Treat the first modeling target as Q1 until manually refined.")}

## Data / Attachments

{format_lines(sections["data_lines"], "No attachment line was detected automatically.")}

## Constraints To Confirm

- Units, time range, spatial range, resource limits, and submission requirements.
- Any formulas or figures that PDF text extraction may have lost.
""",
    )
    write_json(
        config.output_dir / "planning/parse/problem_parse.json",
        {
            "competition_type": config.competition_type,
            "source_pdf": str(config.problem_pdf),
            "detected_objectives": sections["objective_lines"],
            "detected_subquestions": sections["problem_lines"] or ["Q1"],
            "detected_data_lines": sections["data_lines"],
            "needs_manual_pdf_formula_check": True,
        },
    )


def stage_01(config: WorkflowConfig) -> None:
    problem_text = read_text(config.output_dir / "00_problem_text.md")
    sections = infer_sections(problem_text)
    categories = classify_problem(problem_text)
    write_text(
        config.output_dir / "01_problem_analysis.md",
        f"""# 01 题目解析与题型分类

## 题型分类

主分类：{", ".join(categories)}

判断依据：题面中出现了与上述分类相关的目标、约束、数据或任务表述。此分类是启发式结果，后续应结合人工阅读校正。

## 核心任务摘录

{format_lines(sections["objective_lines"], "暂未自动识别到明确目标句，需要人工从题面补充。")}

## 子问题拆解

{format_lines(sections["problem_lines"], "暂未自动识别到显式问题编号，需要人工拆分子问题。")}

## 数据与附件线索

{format_lines(sections["data_lines"], "题面中暂未自动识别到附件数据线索。")}

## 关键约束与已知条件

- 从题面提取所有数量、单位、范围、时间、空间、资源和规则限制。
- 区分硬约束、软约束和可由假设补充的约束。
- 对每个子问题建立“输入-模型-输出”关系。
""",
    )
    write_text(
        config.output_dir / "planning/classification/problem_classification.md",
        f"""# Problem Classification

| Subquestion | Primary Type | Secondary Type | Evidence |
|---|---|---|---|
| Q1 | {categories[0]} | {categories[1] if len(categories) > 1 else "待人工确认"} | Keyword-based first pass from extracted problem text |

> This is an initial classification. Confirm it manually before treating Gate G1 as passed.
""",
    )
    write_json(
        config.output_dir / "planning/classification/problem_classification.json",
        {
            "Q1": {
                "primary_type": categories[0],
                "secondary_type": categories[1] if len(categories) > 1 else None,
                "confidence": "heuristic",
            }
        },
    )
    write_text(
        config.output_dir / "planning/question_dependency.md",
        """# Question Dependency Map

| Subquestion | Depends On | Output Used By |
|---|---|---|
| Q1 | Problem statement and available attachments | Later subquestions or final paper sections after manual refinement |
""",
    )
    update_progress_dashboard(config.output_dir, {"Q1": "G1 parsed/classified, manual confirmation needed"})


def stage_02(config: WorkflowConfig) -> None:
    problem_text = read_text(config.output_dir / "00_problem_text.md")
    analysis = read_text(config.output_dir / "01_problem_analysis.md")
    category_match = re.search(r"主分类：(.+)", analysis)
    category = category_match.group(1) if category_match else "综合建模类"
    try:
        content = literature_analysis(problem_text, analysis, config.competition_type, category)
    except (ApiClientError, Exception) as exc:
        content = offline_literature_template(category, exc)
    write_text(config.output_dir / "02_literature_analysis.md", content)
    write_text(config.output_dir / "workspace/papers/related_paper_analysis.md", content)


def stage_03(config: WorkflowConfig) -> None:
    categories = classify_problem(
        read_text(config.output_dir / "01_problem_analysis.md")
        + read_text(config.output_dir / "02_literature_analysis.md")
    )
    method_map = {
        "优化类": ["线性/非线性规划", "整数规划", "多目标优化", "遗传算法/粒子群", "鲁棒优化"],
        "预测类": ["ARIMA/指数平滑", "灰色预测 GM(1,1)", "多元回归", "随机森林/XGBoost", "LSTM"],
        "评价类": ["熵权 TOPSIS", "AHP", "模糊综合评价", "PCA", "综合指数法"],
        "分类识别类": ["K-means", "层次聚类", "SVM", "随机森林", "神经网络"],
        "图与网络类": ["最短路", "最大流", "网络中心性", "复杂网络指标", "网络优化"],
    }
    methods: list[str] = []
    for category in categories:
        methods.extend(method_map.get(category, []))
    methods = list(dict.fromkeys(methods or ["基准统计模型", "优化模型", "评价模型", "仿真模型", "机器学习模型"]))
    table = []
    for index, method in enumerate(methods, start=1):
        match = 5 if index <= 2 else 4
        complexity = min(5, 2 + index % 4)
        innovation = 4 if index <= 3 else 3
        score = round(match * 0.4 + (6 - complexity) * 0.2 + innovation * 0.25 + 4 * 0.15, 2)
        table.append(f"| {method} | {match} | {complexity} | 需结合题面附件确认 | {innovation} | {score} |")
    write_text(
        config.output_dir / "03_method_pool.md",
        f"""# 03 候选方法池

| 方法 | 匹配度 | 实现复杂度 | 数据需求 | 创新空间 | 综合推荐度 |
|---|---:|---:|---|---:|---:|
{chr(10).join(table)}

## 主推方案

1. 选择综合推荐度最高的方法作为基准模型，保证可解释性和可复现性。
2. 选择一个复杂度较高但创新空间更大的方法作为改进模型。
3. 使用评价或敏感性分析方法比较不同模型结果，形成论文中的稳健性论证。
""",
    )
    create_q1_method_pool(config.output_dir, methods[:4])
    update_progress_dashboard(config.output_dir, {"Q1": "Candidate methods drafted; PoC validation still needs real data run"})


def stage_04(config: WorkflowConfig) -> None:
    context = "\n".join(read_text(config.output_dir / name) for name in OUTPUT_FILES[:4])
    symbols = extract_symbol_candidates(context)
    rows = "\n".join(
        f"| {symbol} | 待根据题面确认 | 变量/参数 | 待确认 | 待确认 | 题面或方法池 |"
        for symbol in symbols[:30]
    )
    if not rows:
        rows = "| x | 决策变量或核心未知量 | 变量 | 视题意而定 | 待确认 | 通用建模符号 |"
    write_text(
        config.output_dir / "04_symbol_table.md",
        f"""# 04 统一符号表

| 符号 | 含义 | 类型 | 单位 | 取值范围 | 来源 |
|---|---|---|---|---|---|
{rows}
""",
    )
    write_text(config.output_dir / "planning/symbol_table.md", read_text(config.output_dir / "04_symbol_table.md"))


def stage_05(config: WorkflowConfig) -> None:
    context = "\n\n".join(
        read_text(config.output_dir / name)
        for name in ["01_problem_analysis.md", "03_method_pool.md", "04_symbol_table.md"]
    )
    draft = """# 05 建模假设

| 类别 | 假设内容 | 合理性说明 | 对模型影响 | 敏感度 | 验证或放松方式 |
|---|---|---|---|---|---|
| 基本假设 | 题目给出的数据来源可靠，主要统计口径一致。 | 竞赛题目通常默认附件数据可用于建模。 | 保证后续分析有统一数据基础。 | 高 | 检查异常值、缺失值和口径冲突。 |
| 简化假设 | 忽略题面未明确给出的外部扰动因素。 | 可控制模型复杂度，避免不可验证变量。 | 可能降低真实场景覆盖度。 | 中 | 做敏感性分析或引入扰动项。 |
| 数据假设 | 缺失值和异常值可通过合理规则处理。 | 数据清洗是建模前置步骤。 | 影响参数估计和模型稳定性。 | 高 | 比较不同填补策略的结果。 |
| 方法假设 | 所选模型的适用条件在当前数据范围内近似成立。 | 保证模型解释和推导成立。 | 若不成立会造成偏差。 | 高 | 使用残差诊断、交叉验证或稳健性检验。 |
"""
    try:
        content = refine_assumptions(draft, context)
    except (ApiClientError, Exception):
        content = draft
    write_text(config.output_dir / "05_assumptions.md", content)
    write_text(config.output_dir / "planning/model_assumptions.md", content)


def stage_06(config: WorkflowConfig) -> None:
    if config.data_dir is None or not config.data_dir.exists():
        content = """# 06 数据清洗与分析

未提供附件数据目录。本阶段先输出数据需求与清洗方案。

## 清洗方案

- 缺失值：先统计缺失比例，再选择删除、均值/中位数填补、插值或模型填补。
- 异常值：使用 IQR、Z-score 和业务阈值共同判断。
- 标准化：距离、权重、机器学习模型前建议标准化或归一化。
- 特征工程：构造比率、增长率、时间窗口统计量和交互项。
"""
        write_text(config.output_dir / "06_data_analysis.md", content)
        write_text(config.output_dir / "workspace/data_clean/data_report.md", content)
        return
    files = [
        path for path in config.data_dir.rglob("*")
        if path.suffix.lower() in {".csv", ".tsv", ".xlsx", ".xls"}
    ]
    sections = ["# 06 数据清洗与分析", f"数据目录：`{config.data_dir}`", ""]
    sections.extend(analyze_data_file(file_path) for file_path in files)
    if not files:
        sections.append("未发现 `.csv`、`.tsv`、`.xlsx`、`.xls` 数据文件。")
    content = "\n\n".join(sections)
    write_text(config.output_dir / "06_data_analysis.md", content)
    write_text(config.output_dir / "workspace/data_clean/data_report.md", content)


def stage_07(config: WorkflowConfig) -> None:
    write_text(
        config.output_dir / "07_code_structure.md",
        """# 07 代码结构规划

```text
code/
├── README.md                 # 兼容入口说明
├── requirements.txt
└── Q1/
    ├── data_preprocessing.py
    ├── model_core.py
    ├── visualization.py
    ├── main.py
    └── reviews/q1_python_review.md

results/Q1/experiments/round1/
├── figures/
├── tables/
├── metrics/
├── logs/
└── run_summary.json
```

| 模块 | 职责 | 输入 | 输出 |
|---|---|---|---|
| data_preprocessing.py | 读取数据、缺失值处理、异常值标记、标准化 | 附件数据路径 | 清洗后 DataFrame |
| model_core.py | 实现基准模型、改进模型、评价指标 | 清洗后数据、配置参数 | 模型结果、指标 |
| visualization.py | 绘制分布、相关性、模型结果和敏感性分析图 | 数据和模型输出 | 图片文件 |
| main.py | 串联完整流程、日志、参数解析 | 命令行参数 | results/Q1/experiments/roundN |

## Gate 约束

- 代码生成前必须确认 `methods/Q1/q1_method_candidates.md`，并至少保留一个 baseline。
- 代码运行后必须生成 `run_summary.json`，否则 Gate G3 不通过。
- 论文数字只能来自 `results/Q1/reports/frozen_numbers.json`，不能直接从控制台或临时 CSV 抄写。
""",
    )


def stage_08(config: WorkflowConfig) -> None:
    code_dir = config.output_dir / "code"
    q1_code_dir = code_dir / "Q1"
    code_dir.mkdir(parents=True, exist_ok=True)
    q1_code_dir.mkdir(parents=True, exist_ok=True)
    write_text(code_dir / "requirements.txt", "pandas\nnumpy\nscipy\nscikit-learn\nmatplotlib\nopenpyxl\n")
    write_text(code_dir / "README.md", code_readme())
    write_text(q1_code_dir / "data_preprocessing.py", data_preprocessing_code())

    codex_note = "Codex/OpenAI API was not used. Offline scaffold generated."
    try:
        model_core = generate_module_code(
            module_name="model_core.py",
            module_description=(
                "核心建模模块。需要包含 baseline model、improved model placeholder、"
                "evaluate_results，并能处理通用 pandas DataFrame 字典输入。"
            ),
            code_structure=read_text(config.output_dir / "07_code_structure.md")
            + "\n\n"
            + read_text(config.output_dir / "03_method_pool.md"),
            symbol_table=read_text(config.output_dir / "04_symbol_table.md"),
            data_context=read_text(config.output_dir / "06_data_analysis.md"),
        )
        write_text(q1_code_dir / "model_core.py", strip_code_fence(model_core))
        codex_note = "Codex/OpenAI API was used to generate enhanced `model_core.py`."
    except (ApiClientError, Exception) as exc:
        write_text(q1_code_dir / "model_core.py", model_core_code())
        codex_note = f"Codex/OpenAI API was not used successfully; offline scaffold generated. Reason: {exc}"

    write_text(q1_code_dir / "visualization.py", visualization_code())
    write_text(q1_code_dir / "main.py", main_code())
    write_text(q1_code_dir / "reviews/q1_python_review.md", code_review_template())
    write_text(
        config.output_dir / "08_code_generation.md",
        f"""# 08 代码生成日志

已生成可运行代码骨架到 `{q1_code_dir}`。

## 已生成文件

- `requirements.txt`
- `README.md`
- `data_preprocessing.py`
- `model_core.py`
- `visualization.py`
- `main.py`
- `reviews/q1_python_review.md`

## API 调用状态

- {codex_note}
""",
    )
    update_progress_dashboard(config.output_dir, {"Q1": "Code scaffold generated; waiting for experiment run and review"})


def stage_09(config: WorkflowConfig) -> None:
    create_quality_templates(config.output_dir)
    update_progress_dashboard(config.output_dir, {"Q1": "Initial deliverable package generated; gates beyond G2 are not yet passed"})
    files = "\n".join(f"- `{name}`" for name in OUTPUT_FILES if (config.output_dir / name).exists())
    write_text(
        config.output_dir / "09_final_report.md",
        f"""# 09 最终交付报告

## 项目概述

本次工作流已从题目 PDF 和竞赛类型 `{config.competition_type}` 出发，完成题目解析、题型分类、文献/方法分析、方法池、符号表、假设、数据分析、代码规划和代码骨架生成。

## 产物清单

{files}
- `code/`

## 下一步

- 人工核对 PDF 公式、图表和附件说明。
- 根据真实字段完善核心模型和论文写作。
- 运行 `code/Q1/main.py` 生成 `results/Q1/experiments/round1/run_summary.json`。
- 完成 `q1_final_result_analysis.md`、`frozen_numbers.json` 和 `q1_solution_package_for_writer.md` 后，再写论文数字结论。
""",
    )


def create_q1_method_pool(output_dir: Path, methods: list[str]) -> None:
    selected = methods or ["基准统计模型", "改进模型", "稳健性检验模型"]
    poc_dir = output_dir / "methods/Q1/poc"
    write_text(poc_dir / "m1_baseline_poc.py", poc_baseline_code())
    write_text(poc_dir / "m2_improved_poc.py", poc_improved_code())
    candidates = []
    for index, method in enumerate(selected[:4], start=1):
        status = "[CHOSEN]" if index == 1 else "[BACKUP]"
        script = "m1_baseline_poc.py" if index == 1 else "m2_improved_poc.py"
        candidates.append(
            f"""### Candidate M{index}: {method} {status}

- **Math idea**: Use `{method}` as a candidate route for Q1 after the problem classification result.
- **Why it fits**: It matches the current automated type detection and can be tested on the uploaded data.
- **Strengths**: Clear baseline/comparison value; easy to explain in a contest paper.
- **Weaknesses**: Needs manual confirmation of variables, constraints, and evaluation metrics.
- **Expected programmer outputs**: metrics CSV, result tables, diagnostic figures, and `run_summary.json`.
- **Evaluation criteria**: feasibility, interpretability, runtime, baseline comparison, and robustness.
- **Implementation difficulty**: {"easy" if index == 1 else "medium"}
- **First-round priority**: {"high" if index <= 2 else "medium"}
- **Data requirements**: problem-specific cleaned data fields.
- **PoC script**: `methods/Q1/poc/{script}`
- **Feasibility number**: pending real-data run; Gate G2 is not passed until recorded.
- **PoC verdict**: PENDING
"""
        )
    write_text(
        output_dir / "methods/Q1/q1_method_candidates.md",
        f"""# Q1 Method Candidate Pool

## 1. Subquestion Summary

- **Goal**: Confirm from `planning/parse/problem_parse.md`.
- **Problem type**: See `planning/classification/problem_classification.md`.
- **Required output**: A reproducible model result plus paper-ready explanation.
- **Dependencies**: Global parse, classification, symbol table, assumptions, and data report.

## 2. Candidate Method Pool

{chr(10).join(candidates)}

## 3. Rejected Methods

| Method | Reason for Rejection |
|---|---|
| Deep model without enough samples | Rejected by default until data volume and labels justify it |
| Unconstrained heuristic with no baseline | Cannot support contest-grade traceability |

## 4. Baseline Designation

- **Baseline**: M1
- **Why this baseline**: It provides the simplest reproducible reference for later comparison.

## 5. First-Round Execution Recommendation

- **Implement first**: M1 and M2.
- **What to look for in round 1**: whether both methods run, produce interpretable metrics, and satisfy known constraints.
- **Gate note**: Every candidate needs a real-data PoC number before full code generation is considered validated.

## 6. Cross-Method Comparison Matrix

| Criterion | M1 | M2 | M3 | M4 |
|---|---|---|---|---|
| Interpretability | High | Medium | Medium | Medium |
| Data fit | Pending | Pending | Pending | Pending |
| Implementation complexity | Low | Medium | Medium | Medium |
| Robustness potential | High | Medium | Medium | Medium |

## 7. Handoff

- **Next skill/stage**: data audit and model-code analysis.
- **Required inputs**: cleaned data, confirmed fields, symbol table, and assumptions.
""",
    )
    write_text(
        output_dir / "methods/method_pool_summary.md",
        """# Method Pool Summary

| Subquestion | Type | # Candidates | Baseline | First-Round Priority | Gate Status |
|---|---:|---:|---|---|---|
| Q1 | See classification | 2-4 | M1 | M1, M2 | PoC pending |
""",
    )


def poc_baseline_code() -> str:
    return r'''from pathlib import Path
import pandas as pd

data_dir = Path("../../workspace/data_clean")
files = list(data_dir.rglob("*.csv"))
if not files:
    print("NO_DATA")
else:
    df = pd.read_csv(files[0]).head(50)
    numeric = df.select_dtypes("number")
    print("mean_of_means=", round(float(numeric.mean().mean()), 6) if not numeric.empty else "NO_NUMERIC")
'''


def poc_improved_code() -> str:
    return r'''from pathlib import Path
import pandas as pd

data_dir = Path("../../workspace/data_clean")
files = list(data_dir.rglob("*.csv"))
if not files:
    print("NO_DATA")
else:
    df = pd.read_csv(files[0]).head(50)
    numeric = df.select_dtypes("number")
    score = numeric.std().mean() / (abs(numeric.mean()).mean() + 1e-9) if not numeric.empty else None
    print("variation_score=", round(float(score), 6) if score is not None else "NO_NUMERIC")
'''


def create_quality_templates(output_dir: Path) -> None:
    write_text_if_missing(
        output_dir / "results/Q1/reports/q1_final_result_analysis.md",
        """# Q1 Final Result Analysis

VERDICT: NOT_READY

Fill this after the final experiment run. Include final method, key metrics, constraint checks, baseline comparison, and limitations.
""",
    )
    write_text_if_missing(
        output_dir / "results/Q1/reports/q1_solution_package_for_writer.md",
        """# Q1 Solution Package For Writer

VERDICT: NOT_READY

The writer should use this file as the primary source only after `frozen_numbers.json` has been generated.
""",
    )
    write_json_if_missing(
        output_dir / "results/Q1/reports/frozen_numbers.template.json",
        {
            "status": "NOT_READY",
            "instruction": "Generate frozen_numbers.json from final reviewed results. Do not edit frozen_numbers.json by hand.",
            "numbers": [],
        },
    )
    write_text_if_missing(
        output_dir / "robustness/Q1/q1_robustness_report.md",
        """# Q1 Robustness Report

VERDICT: NOT_READY

Required checks: baseline comparison, parameter sensitivity, data perturbation, missing-value strategy comparison, and limitation statement.
""",
    )
    write_text_if_missing(
        output_dir / "paper/audits/cross_media_consistency_audit.md",
        """# Cross-Media Consistency Audit

VERDICT: NOT_READY

Check that paper claims match code outputs, symbol table, solution package, and frozen numbers.
""",
    )
    write_text_if_missing(
        output_dir / "paper/audits/completeness_audit.md",
        """# Completeness Audit

VERDICT: NOT_READY

Check that every claimed stage has a substantive artifact on disk.
""",
    )
    write_text_if_missing(
        output_dir / "paper/qa_report.md",
        """# QA Report

VERDICT: NOT_READY

Gate G6 requires consistency audit, completeness audit, and QA to all pass.
""",
    )


def format_lines(lines: list[str], fallback: str) -> str:
    return "\n".join(f"- {line}" for line in lines) if lines else f"- {fallback}"


def offline_literature_template(category: str, exc: Exception) -> str:
    return f"""# 02 文献分析与方法调研

> 外部 API 未调用成功，已生成离线调研模板。原因：{exc}

## 题型

{category}

## 常用方法

| 方法 | 原理 | 适用场景 | 优点 | 局限 |
|---|---|---|---|---|
| 基准统计模型 | 用描述统计、回归或相关分析建立基础关系 | 数据量较小、解释性要求高 | 易解释、易复现 | 非线性能力有限 |
| 优化模型 | 构造目标函数和约束求最优解 | 有明确目标和约束 | 结果可操作 | 对约束表达依赖强 |
| 评价模型 | 指标归一化和加权综合评分 | 排序、优选、综合评价 | 论文表达清晰 | 权重敏感 |
| 机器学习模型 | 从数据学习复杂映射 | 样本较多、变量复杂 | 预测能力强 | 解释性需补强 |
| 仿真模型 | 通过模拟过程观察系统行为 | 机制复杂、解析困难 | 可做情景分析 | 参数校准成本高 |
"""


def extract_symbol_candidates(text: str) -> list[str]:
    candidates = set(re.findall(r"\b[a-zA-Z](?:_[a-zA-Z0-9]+)?\b", text))
    stop = {"a", "the", "to", "of", "in", "and", "or", "is", "it", "as", "on"}
    return sorted(symbol for symbol in candidates if symbol.lower() not in stop)


def analyze_data_file(file_path: Path) -> str:
    if pd is None:
        return f"## {file_path.name}\n\n未安装 pandas，无法自动读取。"
    try:
        if file_path.suffix.lower() == ".csv":
            df = pd.read_csv(file_path)
        elif file_path.suffix.lower() == ".tsv":
            df = pd.read_csv(file_path, sep="\t")
        else:
            df = pd.read_excel(file_path)
    except Exception as exc:
        return f"## {file_path.name}\n\n读取失败：{exc}"
    missing = df.isna().sum().sort_values(ascending=False)
    numeric = df.select_dtypes(include="number")
    summary = [
        f"## {file_path.name}",
        f"- 行数：{len(df)}",
        f"- 列数：{len(df.columns)}",
        f"- 数值列：{len(numeric.columns)}",
        f"- 非数值列：{len(df.columns) - len(numeric.columns)}",
        "",
        "### 缺失值最多的字段",
    ]
    for column, count in missing.head(10).items():
        summary.append(f"- `{column}`：{int(count)}")
    if not numeric.empty:
        summary.append("\n### 数值列概览")
        try:
            summary.append(numeric.describe().transpose().head(10).to_markdown())
        except Exception:
            summary.append(str(numeric.describe().transpose().head(10)))
    return "\n".join(summary)


def strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines)
    return stripped


def code_readme() -> str:
    return """# Math Modeling Code

## Install

```bash
pip install -r code/requirements.txt
```

## Run

```bash
python code/Q1/main.py --data-dir path/to/data --output-dir results/Q1/experiments/round1
```
"""


def data_preprocessing_code() -> str:
    return r'''from __future__ import annotations

from pathlib import Path

import pandas as pd


def load_datasets(data_dir: Path) -> dict[str, pd.DataFrame]:
    datasets: dict[str, pd.DataFrame] = {}
    for path in data_dir.rglob("*"):
        suffix = path.suffix.lower()
        if suffix == ".csv":
            datasets[path.stem] = pd.read_csv(path)
        elif suffix == ".tsv":
            datasets[path.stem] = pd.read_csv(path, sep="\t")
        elif suffix in {".xlsx", ".xls"}:
            datasets[path.stem] = pd.read_excel(path)
    return datasets


def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()
    for column in result.columns:
        if pd.api.types.is_numeric_dtype(result[column]):
            result[column] = result[column].fillna(result[column].median())
            q1 = result[column].quantile(0.25)
            q3 = result[column].quantile(0.75)
            iqr = q3 - q1
            if iqr > 0:
                result[column] = result[column].clip(q1 - 1.5 * iqr, q3 + 1.5 * iqr)
        else:
            mode = result[column].mode(dropna=True)
            result[column] = result[column].fillna(mode.iloc[0] if not mode.empty else "unknown")
    return result


def preprocess_datasets(datasets: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    return {name: clean_dataframe(df) for name, df in datasets.items()}
'''


def model_core_code() -> str:
    return r'''from __future__ import annotations

import pandas as pd


def run_baseline_model(data: dict[str, pd.DataFrame]) -> dict:
    results: dict[str, object] = {"tables": {}, "metrics": {}}
    for name, df in data.items():
        numeric = df.select_dtypes(include="number")
        if numeric.empty:
            continue
        results["tables"][name] = numeric.describe().to_dict()
        results["metrics"][name] = {
            "rows": int(len(df)),
            "numeric_columns": int(len(numeric.columns)),
            "mean_of_means": float(numeric.mean().mean()),
        }
    return results


def evaluate_results(results: dict) -> pd.DataFrame:
    rows = []
    for name, metrics in results.get("metrics", {}).items():
        row = {"dataset": name}
        row.update(metrics)
        rows.append(row)
    return pd.DataFrame(rows)
'''


def visualization_code() -> str:
    return r'''from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def plot_numeric_distributions(data: dict[str, pd.DataFrame], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, df in data.items():
        numeric = df.select_dtypes(include="number")
        if numeric.empty:
            continue
        axes = numeric.hist(figsize=(12, 8), bins=20)
        for axis in np.asarray(axes).ravel():
            axis.tick_params(labelsize=8)
        plt.tight_layout()
        plt.savefig(output_dir / f"{name}_hist.png", dpi=180)
        plt.close()
'''


def main_code() -> str:
    return r'''from __future__ import annotations

import argparse
import json
import logging
import platform
import time
from pathlib import Path

from data_preprocessing import load_datasets, preprocess_datasets
from model_core import evaluate_results, run_baseline_model
from visualization import plot_numeric_distributions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    datasets = load_datasets(args.data_dir)
    if not datasets:
        raise RuntimeError("No supported data files found.")
    clean_data = preprocess_datasets(datasets)
    results = run_baseline_model(clean_data)
    metrics = evaluate_results(results)
    metrics_dir = args.output_dir / "metrics"
    tables_dir = args.output_dir / "tables"
    logs_dir = args.output_dir / "logs"
    figures_dir = args.output_dir / "figures"
    for directory in [metrics_dir, tables_dir, logs_dir, figures_dir]:
        directory.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(metrics_dir / "metrics.csv", index=False)
    metrics.to_csv(tables_dir / "baseline_summary.csv", index=False)
    plot_numeric_distributions(clean_data, figures_dir)
    summary = {
        "question_id": "Q1",
        "round": 1,
        "methods_executed": ["baseline"],
        "status": "completed",
        "input_files": [str(path) for path in args.data_dir.rglob("*") if path.is_file()],
        "output_dir": str(args.output_dir),
        "random_seed": 2026,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (args.output_dir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (logs_dir / "run.log").write_text("Run completed.\n", encoding="utf-8")
    logging.info("Done. Results saved to %s", args.output_dir)


if __name__ == "__main__":
    main()
'''


def code_review_template() -> str:
    return """# Q1 Python Code Review

VERDICT: NOT_READY

Complete this after running `code/Q1/main.py`. Gate G3 requires at least five explicit pass items with file references.

## Required Pass Items

- [ ] `run_summary.json` is generated.
- [ ] Metrics are saved under `results/Q1/experiments/roundN/metrics/`.
- [ ] Tables are saved under `results/Q1/experiments/roundN/tables/`.
- [ ] Figures are saved under `results/Q1/experiments/roundN/figures/`.
- [ ] The code does not hide assumptions or hard-code final paper numbers.
"""


def run_workflow(config: WorkflowConfig) -> None:
    config.output_dir.mkdir(parents=True, exist_ok=True)
    stages = [
        stage_00,
        stage_01,
        stage_02,
        stage_03,
        stage_04,
        stage_05,
        stage_06,
        stage_07,
        stage_08,
        stage_09,
    ]
    for index, stage in enumerate(stages):
        print(f"Running stage {index}: {stage.__name__}")
        stage(config)
        if config.mode == "interactive" and index < len(stages) - 1:
            input("Stage completed. Press Enter to continue...")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the math modeling workflow.")
    parser.add_argument("--problem-pdf", type=Path, required=True)
    parser.add_argument("--competition-type", required=True)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("math_modeling_output"))
    parser.add_argument("--mode", choices=["auto", "interactive"], default="auto")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_workflow(
        WorkflowConfig(
            problem_pdf=args.problem_pdf,
            competition_type=args.competition_type,
            data_dir=args.data_dir,
            output_dir=args.output_dir,
            mode=args.mode,
        )
    )


if __name__ == "__main__":
    main()
