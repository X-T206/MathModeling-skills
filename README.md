# 数学建模 Agent

本项目是一个本地运行的数学建模竞赛 Agent，核心代码位于 `skills/math-modeling-agent/`。

## 目录结构

```text
.
├── README.md
├── start_math_modeling_ui.ps1
└── skills/
    └── math-modeling-agent/
        ├── SKILL.md
        ├── README.md
        ├── workflow.yaml
        └── scripts/
            ├── api_clients.py
            ├── web_app.py
            └── workflow_runner.py
```

## 启动 Web UI

```powershell
.\start_math_modeling_ui.ps1
```

或直接运行：

```powershell
python skills\math-modeling-agent\scripts\web_app.py --host 127.0.0.1 --port 8765
```

浏览器打开：

```text
http://127.0.0.1:8765
```

## 输出说明

运行结果默认生成在 `math_modeling_output/`，历史 zip 可放在 `math_modeling_archives/`。这些都是运行产物，不属于核心项目文件。
