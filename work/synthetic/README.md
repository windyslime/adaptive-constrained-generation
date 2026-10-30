# 合成评分夹具（不是真人数据）

本目录所有文件由 `scripts/generate_synthetic_ratings.py` 生成，**不是**人工盲评结果。

- 每一行 `rating_origin` = `SYNTHETIC_FIXTURE_NOT_HUMAN`
- 文件名含 `SYNTHETIC` 与 `NOT_HUMAN`
- 生成模型：每个维度从「现有 AI 代理评分的、跨条件合并后的」边际分布抽样，
  叠加一个样本级共享隐因子与对称的评分者噪声；**不含任何条件效应**，
  因此四组之间的差异纯属抽样噪声，不构成证据。
- seed = `4601`，重跑可完全复现。
- 评分者间一致性由 `--disagreement`（默认 0.50）控制，本夹具跑出 κ≈
  `0.841`。**这个 κ 是旋钮的产物，
  不是可靠性证据**，不能用来论证「κ≥0.60 门槛已通过」。

## 允许的用途

跑通统计脚本、绘图、κ 计算、导出/导入流程、界面对齐。

## 不允许的用途

- 写进 `results/formal/`；
- 写进研究报告、答辩 PPT、申报书；
- 作为「人工盲评」「真人偏好」的证据引用；
- 删除 `rating_origin` 字段或改名规避识别。

## 一个已知缺口

`src/adaptive_constraints/scoring_db.py` 的 CSV 导出不含 `rater_id`，无法直接算评分者间
一致性。本夹具的 CSV 额外带了 `rater_id`、`condition`、`run_id`，可以直接接
`reliability.py`。
