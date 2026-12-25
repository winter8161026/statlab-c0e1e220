# Changelog

## 1.1.0 — 2026-12-25

v1.0.0 的修订版（`statlab-plan/1`, `statlab-result/1` 不变）。动机：v1.0.0 官方成绩 69.6667/100（attempt 171448，partial）后，作者据公开题面与本地复现推断主要失分点并针对性改进；**v1.1.0 未提交，无官方分数**。

### Changed

* 多组门控升级为 `auto_assumption_gate_v2`：在假设检查之外同时考虑设计平衡（`options.balance_ratio_threshold`，默认 1.5）与样本量（`options.large_sample_min_n`，默认 30）。正态但方差不齐且平衡、或非正态但平衡且每组 min n≥30 时，以经典 one-way ANOVA 为主检验，Welch ANOVA / Kruskal–Wallis 并列作敏感性；不平衡或非正态小样本维持 Welch / Kruskal 主检验。`assumptions.design_balance` 记录依据。
* 相关门控选 Spearman 时，`companion_conventional` 并列给出 Pearson r、p、Fisher z CI，并进入声明与报告。
* 报告的 F 检验主检验行同时给出 df1 与 df2。
* 成对比较声明在 |Hedges' g|≥3 时附“组内变异极小、以原单位均值差为主”的提示。

### Added

* 参数路线的 Tukey–Kramer HSD 常规事后对照（`scipy.stats.tukey_hsd`）：`posthoc.tukey_hsd` 与每个比较的 `p_value_tukey_hsd`；无 SciPy 时如实标 `available:false`。Holm 成对族仍是本 Skill 的校正族。
* `statlab.py draft-plan`：从真实 case 机械生成计划草稿（列类型、`source`、提议主分析、`draft:true`），须经人工确认后 `run`。
* 合同对齐识别 JSON-Schema 式合同（`schema.required` / `properties`），并另列 `present_but_empty_fields`。
* 自测新增：门控 v2 四条分支、Tukey 与 SciPy 逐对一致、Pearson 对照、合同对齐无假缺失、`draft-plan` 可运行、报告 df 完整；纯 Python 170/170，SciPy 1.18.1 225/225。

### Fixed

* `contract_alignment` 在 `make_figures`/`attach_interpretation_and_report`/`finalize_result` 之前计算，导致把随后补入的 `summary`、`figures`、`interpretation`、`self_checks` 误报为缺失并可能误导 Agent 重复补写；现改为在写出 `result.json` 前重算。
* `selftest.py` 在 Windows 传统代码页控制台打印 Unicode 负号时崩溃；现把标准输出重配置为 UTF-8。

## 1.0.0 — 2026-12-20

首个完整版本（`statlab-plan/1`, `statlab-result/1`）；挑战：`challenge-c0e1e220`。

### Added

* 可执行 `scripts/statlab.py`：`inspect`、`run`、`check`。
* 纯 Python 统计数值内核：正态/t/F/χ²/不完全 beta/gamma、type-7 分位、平均秩、描述统计。
* 两组/多组独立比较：自动正态+Levene 门控；Student/Welch t、Mann–Whitney U、ANOVA、Welch ANOVA、Kruskal–Wallis H；效应 Hedges' g（非中心 t CI）、rank-biserial/probability of superiority（bootstrap CI）、η²/ω²/ε²（分层 bootstrap CI）；预设成对 Welch/MW + Holm/BH；三种主要方法敏感性、离群值与重复敏感性；可显式指定 method 并注明。
* 相关（Pearson/Spearman/Kendall τ-b）、列联表（Pearson/Yates/Fisher/Monte-Carlo 置换；Cramér's V/OR）、OLS（系数/CI/整体F/R²/adj R²/f²/诊断）、单样本与配对（t 或 Wilcoxon）。
* 计划外部配置 `statlab-plan/1`；`variables` 元数据/单位/缺失码/levels、可选转换、重复显式删除规则、极端值只 flag。
* 数据源：case.json 内嵌表、CSV/TSV/JSON 文件（编码/分隔符探测可覆盖）、只读 SQLite 表/SELECT 与存储类型审计。
* 受控清洗：缺失声明式转换、数值字符串解析、逐格 `change_log.jsonl`、raw_snapshot、cleaned CSV、原始/清洗 SHA-256；不插补、不自动删极端值；0 保留。
* 确定性 SVG 图选规则与生成（箱+点、散点、列联条、OLS 残差/Q-Q、直方图）、`figures/index.csv`、alt/rationale。
* 证据约束声明 `claims`（JSON Pointer）、中文报告 `report.md`、自检 `self_checks`、`manifest.json`、合同对齐提示 `contract_alignment`。
* 文档：SKILL、plan schema、方法公式、解释、选图、排错、验证、合成最小示例、SUBMISSION/README/NOTICE/LICENSE。
* 合成自测：纯 Python 152/152；带本地 SciPy 1.18.1 交叉验证 205/205（不是官方隐藏案例分数）。

### Explicit non-goals / known limits

* 不做因果识别、复杂抽样、重复测量/混合模型、生存分析、加权/稳健回归、自动分类编码、等效性检验；不自动删除/盖帽极端值。
* 纯 Python 后备用 Jarque–Bera 代替 Shapiro（n≥20）；不声称运行了不存在的 SciPy。
* 公开 GitHub 仓库：https://github.com/winter8161026/statlab-c0e1e220（2026-12-25 在用户授权下创建并推送；以未登录访问验证仓库页与 `SKILL.md` 可读；`GITHUB_URL.txt` 指向该仓库与 `SKILL.md`，附加分由平台判定）。v1.0.0 后于 2026-12-20 在用户授权下提交，官方成绩 69.6667/100（attempt 171448，partial）。
