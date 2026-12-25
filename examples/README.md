# 最小调用示例（合成数据，非正式案例）

> **重要声明**：本目录全部为接口演示。`STATLAB-EXAMPLE-001` 是人工生成的合成小表，**不是**组织方固定案例、真实实验结果、白板或任何平台评分依据。示例报告/声明/excerpt 的真实含义仅是“把本目录输入喂给本 Skill 后可能看到的结构与字段”；不要复制其数字当任何正式案例答案。报告内也标有“合成示例”。

## 1. 输入

* [`minimal_case.json`](minimal_case.json)：39 行记录（2 个合成组、score 与 baseline_score）；其中有一行 `score:"NA"`、一行已声明哨兵 `-999`、一条重复的合成记录，用来演示缺失/重复只标记不插补、逐格留痕。
* [`minimal_plan.json`](minimal_plan.json)：`example:true`；两独立组 `score ~ group` 为主分析，`score` 与 `baseline_score` 的相关为次要探索；声明 `missing_codes:{"score":[-999]}`，`duplicates.mode:"flag"`，B=299（示例取小；正式默认 999），seed=20261219。

## 2. 调用（从 Skill 根目录执行，或把路径换为绝对路径）

```text
python scripts/statlab.py inspect examples/minimal_case.json --out work/example_inspection.json
python scripts/statlab.py run examples/minimal_case.json --plan examples/minimal_plan.json --out output_example --work work_example
python scripts/statlab.py check output_example/result.json
```

本仓库生成示例时使用 Python 3.12.14 + 本地 SciPy 1.18.1 + StatLab 1.1.0；无 SciPy 也会运行，只是正态/精确检验路线可能不同（例如后备用 Jarque–Bera，Tukey 对照标 unavailable）。因此不要把示例报告里的某个检验名当作正式环境固定结果。退出码 0、status `complete`、self_checks 10/10。

## 3. 示意输出（实际跑出的示例文件）

* [`example_report.md`](example_report.md)：可读报告（标题/页脚标注合成示例）。会看到：数据规模 39→39（重复仅标记不删；缺2为声明缺失）；两组合法观测 n=37（完整病例、无填补）；自动门控根据假设选择方法；同时给替代方法与去重敏感性；95% CI/效应量/局限/证据指针齐全。
* [`example_result_excerpt.json`](example_result_excerpt.json)：从示例 `result.json` 摘出的字段结构，明确 `disclosure` 为合成示意；真实运行还会生成完整 `result.json`、`cleaned_data.csv`、`change_log.jsonl`、`outlier_screen.json`、`claims.json`、`manifest.json` 与 SVG 图。
* [`example_claims.json`](example_claims.json)：示例的 claim ledger，展示每条陈述如何绑定 JSON Pointer。
* [`figures/01_primary.svg`](figures/01_primary.svg) 与 [`figures/02_baseline_assoc.svg`](figures/02_baseline_assoc.svg)：示例运行生成的箱线+原始点图、散点图，供查看图形形态；是合成示例图，不是正式案例图片。

示例中主分析的数值结果（仅演示）：Welch 两独立组检验显示 17 个完整 control vs 18 个完整 treated，均值差约 −4.96 points（95% CI 约 [−7.22, −2.71]），原始/Holm 校正 p≈0.0001；Hedges' g≈−1.43。该数据是人为生成的明显组差，不能用于估计真实效应或任何正式案例得分。完整精度数字以示例输出/重跑结果为准。

## 4. 换成自己的案例时

不要复制示例的 `case_id`、列名或数值结论。按 [`../SKILL.md`](../SKILL.md) 第 1–4 步：真实读 `/input/case.json` 与 `task.md` → 运行 `inspect` → 用实际列名/研究问题/单位/缺失码写计划 → `run` → `check` → 读报告并如实向用户总结。`references/plan_schema.md` 给全部可选项。
