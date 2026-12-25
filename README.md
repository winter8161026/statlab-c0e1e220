# StatLab — 可复核的统计分析与结果解读 Skill

StatLab 是一个为科研表格设计的、**由假设门控且以证据为约束**的统计分析 Skill：先读真实任务与字段语义，把研究问题写成显式 `analysis_plan.json`，再运行确定性的分析引擎，产出结构化 `result.json`、中文报告 `report.md`、清洗表/逐格变更台账、SVG 图、声明→证据指针与自检。它不提交正式答案、不预置隐藏案例答案、不伪造数据或评分。

**版本**：1.1.0（`statlab-plan/1`, `statlab-result/1`；v1.0.0 的修订版：设计感知门控 v2、Tukey/Pearson 常规对照、`draft-plan`、合同对齐修复）  
**入口**：[`SKILL.md`](SKILL.md)（Agent 应首先读这个）  
**作品说明**：[`SUBMISSION.md`](SUBMISSION.md)（好任务、好作品、好效果）

> 本目录本身是供平台加载/评审的 Skill 资源；本地自测数据均为合成数据。任何“示例”或“自测”结果都不是正式平台固定案例结果，也不代表官方评分或对照结论。

## 快速开始

要求 Python 3.10+；核心只用标准库。**SciPy 可选**：若环境中已安装则用 Shapiro–Wilk、SciPy 精确秩检验/非中心 t 等增强；无 SciPy 也可运行，自动使用文档中的后备并在 `result.json.software` 如实记录。无需联网、无需安装依赖、无需 API token。

```text
# 1. 只读检查真实输入（不猜列名/路径）
python scripts/statlab.py inspect /input/case.json --out /app/work/case_inspection.json

# 2. 机械生成计划草稿，再按 task.md/数据字典确认修改（单位不猜；schema 见 references/plan_schema.md）
python scripts/statlab.py draft-plan /input/case.json --out /app/work/analysis_plan.json
# 3. 运行；退出码 0=完整/仅描述，3=诚实 partial，2=计划/输入错误
python scripts/statlab.py run /input/case.json --plan /app/work/analysis_plan.json --out /app/output --work /app/work

# 4. 校验 schema/自检/证据指针
python scripts/statlab.py check /app/output/result.json
```

没有 `/input` 时从 [`examples/README.md`](examples/README.md) 的合成示例练习；示例明确标注非正式案例。

## 目录

| 路径 | 内容 |
|---|---|
| [`SKILL.md`](SKILL.md) | Agent 操作主文档：必须遵守的统计规范、4 步工作流、六种分析类型、合同适配、失败处置 |
| [`SUBMISSION.md`](SUBMISSION.md) | 面向评审的“好任务 / 好作品 / 好效果”说明、使用条件与诚实边界 |
| [`scripts/statlab.py`](scripts/statlab.py) | 可执行入口（`inspect` / `draft-plan` / `run` / `check`） |
| [`scripts/statlab/`](scripts/statlab/) | `numeric.py` 分布/描述/正态等，`procedures.py` 检验/效应/CI/OLS，`sources.py` 输入发现，`cleaning.py` 可审计清洗，`engine.py` 计划路由，`figures.py` SVG 生成，`reporting.py` 声明/报告/自检，`cli.py` |
| [`scripts/selftest.py`](scripts/selftest.py) | 合成自测：数学恒等式、SciPy 交叉验证（可选）、JSON/SQLite/CSV/缺口端到端 |
| [`references/plan_schema.md`](references/plan_schema.md) | `analysis_plan.json` 完整字段与限制 |
| [`references/methods.md`](references/methods.md) | 实际计算公式、门控、效应量/CI、多重校正、OLS 诊断、后端差异 |
| [`references/interpretation.md`](references/interpretation.md) | 证据约束的措辞、显著/实际/因果边界、常见误读 |
| [`references/figure_selection.md`](references/figure_selection.md) | 图型决策表、SVG 生成与读图规范 |
| [`references/troubleshooting.md`](references/troubleshooting.md) | 计划错误、partial、SQLite/CSV/单位/重复/配对边界与修复 |
| [`references/validation.md`](references/validation.md) | 本地合成验证环境、通过项、未验证范围；`validation_report.json` |
| [`examples/`](examples/) | 最小可跑合成输入、计划、示例报告/excerpt/claim ledger（全部标记示例） |
| [`CHANGELOG.md`](CHANGELOG.md), [`NOTICE.md`](NOTICE.md), [`LICENSE`](LICENSE) | 版本、来源归属、MIT 许可证 |

## 设计要点（可核对）

1. **先读再算**：`inspect` 不决定答案，只给候选表/字段/合同线索；Agent 在计划中明确估计目标、变量语义、单位与缺失规则。未知单位不会被补造。
2. **假设门控可解释且与常规参考对齐**：2组/多组/相关按正态 + 方差齐性预筛自动选检验（或计划显式指定）；多组门控 v2 同时考虑设计平衡与样本量——平衡异方差或大样本非正态时以经典 ANOVA 为主检验，Welch/Kruskal 并列作敏感性；参数路线附 Tukey–Kramer 对照，Spearman 主检验时并列 Pearson 对照。**不按 p 值换方法**，所有选择/阈值进入 `result.json`。
3. **结果完整**：描述统计、假设、检验统计量/df/p（原始+校正）、效应量与其 CI、样本量/缺失/剔除/变换台账、诊断图与图示选择理由、python/scipy 版本、输入与计划哈希。
4. **声明有证据指针**：每条 `claims[*].statement_zh` 带 RFC6901 JSON Pointer 指向 `result.json`；`report.md` 从同一结果渲染，`statlab.py check` 重验指针与自检。
5. **保守清洗**：默认不插补、不删极端值/重复；缺失只对声明码+保守 NA 词；异常仅 IQR/MAD 标记并保留主分析，附排除敏感性；重复仅按任务授权用 `drop_exact/drop_key` 并逐行留痕。
6. **真实限制**：不支持因果识别、复杂抽样/聚类、重复测量/混合模型、生存分析、加权/稳健 OLS、分类预测变量自动编码、等效性检验等；`partial/not_testable` 明确说明，不凑结果。

## 自测

```text
# 纯 Python 后备（无 SciPy 也可）
python scripts/selftest.py --tmp <可写临时目录> --report <本地报告.json>

# 若有 SciPy 在 PYTHONPATH，同一命令还会运行 SciPy 交叉验证
python scripts/selftest.py --tmp <可写临时目录> --report <本地报告.json>
```

`--tmp` 指定的目录会被本次自测清理/重建；不要指向重要数据目录。自测只写合成数据，不运行/访问正式隐藏案例；报告统计数字仅来自本地合成测试（详见 [`references/validation.md`](references/validation.md)）。

本地最终合成自测结果：纯 Python 后备 **170/170** 通过；在本地临时提供 SciPy 1.18.1 后 **225/225** 通过（含独立数值交叉验证；均不是官方隐藏案例成绩）。v1.0.0 的官方成绩为 69.6667/100（attempt 171448）；v1.1.0 未提交。

## 许可与来源

除另有说明，本目录为原创文本/代码，MIT 许可（[`LICENSE`](LICENSE)）。未复制第三方代码或数据；方法均为公开标准统计方法（Shapiro–Wilk、Levene、Welch/Student t、Mann–Whitney、Wilcoxon、ANOVA/Kruskal–Wallis、Pearson/Spearman/Kendall、Wilson/Fisher、OLS 等），归属与完整来源说明见 [`NOTICE.md`](NOTICE.md)。输入数据不随 Skill 分发。

**不要在未获用户明确授权时调用 `playground submit`。** v1.0.0 已于 2026-12-20 在用户授权下提交（attempt 171448，69.6667/100）；本目录为 v1.1.0 修订版，尚未提交。
