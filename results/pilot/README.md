# Pilot execution record

状态：**blocked before valid live dataset**。

已完成：

- `experiments/pilot/config.json` 通过配置校验。
- dry-run 矩阵为 16 个组合，见 [`dry_run.json`](dry_run.json)。
- `PYTHONPATH=src python3 -m pytest -q`：全套测试通过。
- SiliconFlow 模型目录确认 model_a（`zai-org/GLM-5.3-Flash`）、model_b（`deepseek-ai/DeepSeek-V4.1-Flash`）和 judge 可用；pilot 配置已记录此次执行性模型替换。
- 离线 smoke 已验证确定性检查、judge JSON 解析、SQLite 初评/复评、盲评隐藏/揭示和分析图表生成；smoke 产物位于 `/tmp/pilot-smoke`，未纳入结果提交。

此前 Qwen 系列 model_a 的并发批次出现 provider 读超时，且随后按用户要求更换模型；最终 pilot model_a 为 GLM-5.3-Flash，切换原因和模型选择只涉及执行可用性。切换前的临时目录已移出结果目录，避免将失败样本误计入分析。最终批次启动时 SiliconFlow 返回账户余额不足（`code=30001`），因此没有有效真实模型结果、人工评分或统计结论。

复现命令（待真实运行完成后执行）：

```bash
PYTHONPATH=src python3 scripts/verify_reproducibility.py \
  --config experiments/pilot/config.json \
  --task-index data/tasks/index.json \
  --manifest results/pilot/runs/manifest.json \
  --run-root results/pilot/runs
```

本记录不改变正式实验假设、阈值、任务数量或重复规则。
