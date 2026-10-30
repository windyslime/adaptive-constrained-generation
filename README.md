# 自适应约束工作流研究

本项目研究一种“有限自由度的受控生成”方式：AI 第一次识别需求时，把用户长期稳定的要求整理成流程图、规则表、模板、检查清单等结构化文本，再在明确边界内编辑 Markdown 或普通文档，同时保留调整结构和表达方式的空间。

正式需求见：[docs/项目需求说明.md](docs/项目需求说明.md)

项目从需求、题库、实验协议和结果开始建立，所有正式材料均以本项目目录中的文件为准。

## 当前正式设计（协议 v2.0）

- 唯一被测模型：`zai-org/GLM-4.5-Air`（配置 ID `model_a`），硅基流动托管 API。**不是本地推理**；该模型 106B MoE，本机 24GB 内存无法本地部署。
- judge：`deepseek-flash`（DeepSeek），独立于被测模型；仍只作辅助证据，冲突交人工复核。
- 语料：v2.0，已清除“必须保留1：…”模板占位检查值，`must_include`/`forbidden` 和 `contains`/`forbidden` 检查值均为任务主题词或明确禁用语。
- 20 个任务（10 basic + 10 stress）× C1--C4 × 3/5/7 次重复 = **456 个 run、2904 轮调用**。
- 正式运行目录：`results/formal/runs`。v1.1 的 API 结果已按用户要求丢弃。
- 凭证：DeepSeek judge 读取项目根目录 `API`（gitignored）；SiliconFlow 被测模型读取本机 `.env`（默认 `/Users/jerrywu/Documents/jrjs/.env`，可用 `SILICONFLOW_ENV_FILE` 覆盖），密钥不写入仓库或结果。

## 目录

- `docs/`：方法说明、实验协议和研究报告
- `experiments/`：实验配置、任务清单和运行记录
- `data/`：文档题库、规范、标注和示例资料
- `scripts/`：规范处理、任务生成、运行和评分脚本
- `results/`：原始输出、汇总结果和统计分析
- `figures/`：研究图表和示例文档
- `archive/`：暂存材料，不作为正式实验输入
