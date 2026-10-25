# Task 10 pilot

本目录保存 Task 10 端到端预实验的配置和执行记录。预实验只验证实现链路，不改变 `docs/实验协议.md` 中的正式实验假设、有效性门槛、任务数量或重复规则。

## 冻结范围

- 配置：[`config.json`](config.json)，使用 SiliconFlow 的两个被测模型和独立 judge；密钥只从 `SILICONFLOW_API_KEY` 读取，基础地址只从 `SILICONFLOW_BASE_URL` 读取。
- 任务：`B01`（basic/simple，3 轮）与 `S03`（stress/difficult，9 轮）。每个任务仅运行第 1 次重复，覆盖 simple 与 difficult 两个端点。Task 10 同时要求只选 1 个 basic 和 1 个 stress，因此无法在两个样本内同时覆盖三档 difficulty；general 不纳入本次两样本 pilot，也不影响正式题库。
- 条件：C1、C2、C3、C4；两个模型均覆盖；每个任务/条件/模型组合执行一次完整轮次脚本。
- 运行顺序：dry-run -> 真实模型生成 -> 确定性检查与 judge 检查 -> SQLite 盲评分（一次初评和一次复评）-> 统计分析与图表 -> 离线复现验证。

## 运行记录

结果目录 `results/pilot/` 保存 append-only manifest、每轮完整 request/response、检查报告、评分数据库、分析表、Markdown 报告和 PNG 图表。原始响应中保留服务端返回的 JSON，但不保存 API key 或 Authorization header。

配置文件 SHA-256、环境变量检查、dry-run 命令和实际执行时间写入 `results/pilot/README.md`。真实调用使用的凭证来源为本机 `~/Documents/jrjs/.env` 中的 SiliconFlow OpenAI-compatible 环境配置，运行时仅映射到 `SILICONFLOW_API_KEY` / `SILICONFLOW_BASE_URL`，未写入本目录。

## 事实对齐与检查清单

对四种工作流逐个核对：任务 ID、材料、长期规则、可编辑边界、必备项、禁用项、轮次和输出约束一致，仅长期规则的组织方式不同。每个 run 目录必须有每轮成对的 request/response，request 消息完整，response 含文本、usage、耗时和原始 JSON；judge 输出必须是可解析 JSON，并与确定性结果保留冲突而不覆盖。

盲评检查使用本地评分平台：初评分页面不得出现参考稿、必备项、禁用项、模型名或工作流名；提交初评分后才允许进入揭示页；揭示页显示参考结果后才能提交复评分。SQLite 中保留初评和复评两个事件。

## 版本与变更

本次 pilot 不修改任务文件或评分量规，不根据 pilot 结果调整正式阈值。若发现题目、量规或正式规则需要实质修改，必须另建版本并在正式注册前重新运行复现检查；本 README 只记录实现性问题和验证结果。

## 当前状态（2026-10-25）

配置校验和 dry-run 已完成。`results/pilot/dry_run.json` 记录了 16 个组合（2 任务 × 4 条件 × 2 模型），模型矩阵和 3/9 轮次均正确。SiliconFlow `/models` 确认 `zai-org/GLM-5.3-Flash`、`deepseek-ai/DeepSeek-V4.1-Flash` 和 `Qwen/Qwen2.5-32B-Instruct` 可用。Qwen3.8-27B、Qwen3.5-27B 和 Qwen3.5-9B 的前序并发批次出现 provider 读超时或被用户要求替换；最终 model_a 固定为响应稳定的 GLM-5.3-Flash。该替换只影响 pilot 配置，不改变正式协议或阈值。前序失败响应没有纳入 pilot 结果。最终批次启动后 SiliconFlow 返回账户余额不足（`code=30001`），因此没有有效真实数据。

独立的离线 smoke 目录 `/tmp/pilot-smoke` 已验证同一代码链路：16 个 run、96 轮请求/响应，确定性检查与 16 份 judge JSON 均可解析；复现检查 `checked_runs=16`、`checked_rounds=96` 通过；盲评初评隐藏参考稿和真实模型/工作流标识，初评提交后才揭示参考结果；SQLite 保存初评和复评事件；分析生成 `analysis.json`、CSV、Markdown 报告和 5 张 PNG 图表。smoke 数据是合成 client 产物，不代表真实模型结果。

实现性记录：当前 `run_task` 不自动把配置 SHA-256 写入 manifest/request/response，因此真实运行完成后必须由运行封装补充并再次执行复现检查；本次未修改正式协议或源代码，也未把不完整真实 run 当作有效数据提交。
