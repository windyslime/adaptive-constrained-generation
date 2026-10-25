# Pilot execution record

状态：**模型评分与分析已完成；不构成人工盲评**。

当前配置的两个被测模型为 `deepseek-flash` 与 `deepseek-v4-pro`，独立 judge 为 `deepseek-flash`。调用凭证只在运行时映射至 `SILICONFLOW_API_KEY` / `SILICONFLOW_BASE_URL`，密钥未写入仓库、配置或结果。

已完成：

- `experiments/pilot/config.json` 通过配置校验。
- dry-run 矩阵为 16 个组合，见 [`dry_run.json`](dry_run.json)。
- `PYTHONPATH=src python3 -m pytest -q`：全套测试通过。
- API 文件对应的 DeepSeek `/models` 返回并确认 `deepseek-flash` 与 `deepseek-v4-pro`；两个模型的最小真实请求均返回 HTTP 200。完整矩阵使用这两个模型，judge 使用独立的 `deepseek-flash` 配置。
- 真实矩阵已完成：16 个 run、96 轮 request/response、确定性检查和 judge JSON 检查均通过；旧版运行器缺失的配置 SHA-256 已在结果元数据中补齐。
- 复现验证已通过：`checked_runs=16`、`checked_rounds=96`、`checked_files=304`，输入和 artifact 两个范围均为 `ok=true`。
- 离线 smoke 已验证确定性检查、judge JSON 解析、SQLite 初评/复评、盲评隐藏/揭示和分析图表生成；smoke 产物位于 `/tmp/pilot-smoke`，未纳入结果提交。

首次完整真实矩阵发现 7 轮响应在 1600 token 上限下 `finish_reason=length` 且正文为空，不能用于评分。所有原始请求、响应和 manifest 已完整归档至 `attempts/pre-budget/`，没有作为有效数据计入。最小探针确认提高 token 上限后两个模型能返回正文；当前配置将被测模型和 judge 上限设为 8192，并按相同 16 组合、repetition 1 重跑。judge 首次有 4 份 JSON 因输出截断或为空，原始检查文件归档后按新上限重试。之前 Qwen/GLM/SiliconFlow 临时批次的超时/余额错误不纳入本次结果。

用户将人工评分替换为 Codex 评分。`pilot-sample-001` 已在 `pilot-codex-reviewer` 名下完成盲态初评、参考结果揭示和复评。分析使用 [`ratings-codex.json`](ratings-codex.json)，不把旧的 `pilot-human` 初评纳入结果；原始 SQLite 保留所有只追加审计事件，不作覆盖或删除。Codex 初评为五维 `4/4/4/4/4`，揭示参考结果后的复评为 `3/3/3/3/4`。初评分数按当时盲态判断保存，复评备注记录了参考稿揭示后对任务完成度、简洁度和表达自然度的复核理由。

盲评列表还显示一个 B01 条目，但该条目没有任务说明或模型输出，页面提示应检查 artifact 记录，因此未对其评分，也未纳入人工/模型评分样本。

统计分析和图表见 [`analysis/`](analysis/)。复现命令：

```bash
PYTHONPATH=src python3 scripts/verify_reproducibility.py \
  --config experiments/pilot/config.json \
  --task-index data/tasks/index.json \
  --manifest results/pilot/runs/manifest.json \
  --run-root results/pilot/runs
```

本记录不改变正式实验假设、阈值、任务数量或重复规则。
