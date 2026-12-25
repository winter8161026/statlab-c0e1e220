---
name: statlab-statistical-analysis
description: "Assumption-gated, evidence-bound statistical analysis and result interpretation for research tables (case.json, CSV/TSV, inline JSON, SQLite). Use when asked to analyze research data, compare groups, test correlations or contingency tables, fit OLS, report descriptive/inferential statistics, effect sizes, confidence intervals, multiplicity-corrected pairwise comparisons, diagnostic figures, data quality, or a reproducible result.json. Not a substitute for causal identification, complex surveys, survival, mixed models, or p-hacking."
---

# StatLab：统计分析与结果解读

**版本 1.1.0** · 原创建模/脚本，无强制第三方依赖；有 SciPy 时使用其更精确的分布与检验实现。v1.1.0 新增：设计平衡/大样本感知的多组门控（常规 ANOVA 为主检验，替代方法并列）、Tukey–Kramer 与 Pearson 常规对照、`draft-plan` 计划草稿、合同对齐在最终结果上重算。  
目标不是“跑出一个小 p 值”，而是让每个报告数字都能回到数据、清洗规则、估计目标、假设检查、效应量与区间，并诚实说明不能说到哪里。

本文件所在目录记作 `<skill>`（评估环境通常是 `/skills/weekly-skill`；先确认 `scripts/statlab.py` 在那里）。运行环境的工作目录是 `/app/work`，最终产物必须在 `/app/output`。不要把本 Skill 的示例当成正式案例答案。

## 0. 不可违反的规则

1. **先读真实任务与字段语义。** 读 `task.md`、`case.json` 实际内容和数据字典；实际输入文件和原论文才是事实。不得根据数据集名字、领域标签或本文件示例补造单位、样本量、字段含义、数据或软件状态。
2. **不改原文件、不编造。** 只在 `/app/work` 和 `/app/output` 写。缺失不插补；不把 `未检测`、`<LOD`、`ND` 或真值 `0` 擅自互等。未在计划中声明的缺失码不要自行转换。
3. **先定估计目标，再计算。** 把主要终点/主要比较写进 `analysis_plan.json`。自动方法由预先固定的假设门控决定；不得看 p 值反复换方法。计划明确要求某方法时可显式写 `method`（两种方法均会记录，计划依据须可解释）。
4. **异常值只标记，不自动删。** IQR/MAD 规则标记的是“极端值候选”，不是错误；主分析保留，敏感性分析显示其影响。重复行也先报告，只有任务/数据字典明确要求去重时才用 `drop_exact` 或 `drop_key`。
5. **报告要完整且不自相矛盾。** 每个推断给：估计目标、样本量/剔除、假设检查、检验统计量与 df、原始及校正 p、与设计匹配的效应量及区间、方向。p 显著 ≠ 实际重要 ≠ 因果；不显著 ≠ 等效/证明无差异。
6. **多重比较必须透明。** 计划内的多个终点应共享同一 `family` 时，预先标出；多组成对比较自动族内 Holm（同时存 BH）。次要分析标为探索性，不冒充确认性。不要事后改 family。
7. **不伪装支持范围。** 不能检验、字段缺失、unsupported design 或运行失败要区分写明 `not_testable` / `partial`，不得凑一个 p 值。不要报造 benchmark 分数或平台评价。

## 1. 最短工作流（每次任务照做）

### 第 1 步：检查真实输入

```text
python <skill>/scripts/statlab.py inspect /input/case.json --out /app/work/case_inspection.json
```

用文件读取工具**读完整** `/app/work/case_inspection.json` 与 `/input/task.md`（以及 task 指向的实际文件）。检查 `top_level_keys`、`fields`、`instruction_like_fields`、`candidate_tables`、`candidate_files`、`notes`。若还有 `/input` 下其他文件或 `environment/resources.yaml`，按 task 实际引用查看。

`inspect` 只做机械摘要，不替你决定研究问题。它列出候选表路径、行列数、字段类型/样例；合同字段全文也可能在 `fields[*].value` / `instruction_like_fields`。

### 第 2 步：写 `/app/work/analysis_plan.json`

这是唯一需要你写的配置；也是可复核的分析协议。**推荐先机械生成草稿再编辑**，避免手写列名/路径出错：

```text
python <skill>/scripts/statlab.py draft-plan /input/case.json --out /app/work/analysis_plan.json
```

草稿只做三件事：按实际列内容标 `numeric`/`categorical`、把 `source` 指向第一张内嵌候选表、在同时存在数值列与 2–12 水平分类列时提议一个 `group_comparison` 主分析；`unit` 一律留 `null`（单位只能来自题面/字典，不猜）。草稿带 `"draft": true` 与 `draft_note`，**运行前必须**：确认 `case_id`/`question`、按字典补 `label`/`unit`/`levels` 顺序、确认或替换主分析、按题面补次要分析与缺失码。多表或 SQLite 输入用 `--table <case_json 指针>` 或手写 `source`。

最小骨架（按实际列名替换，不要把尖括号占位符原样保留）：

```json
{
  "schema_version": "statlab-plan/1",
  "case_id": "<从 case.json 读取；不要编造>",
  "title": "<任务标题或简短说明>",
  "question": "<用任务原文/忠实改写研究的统计问题>",
  "source": {"type": "case_json", "path": "<candidate_tables[].path，例如 data.records>"},
  "variables": {
    "outcome_col": {"type": "numeric", "label": "结局名称", "unit": "<题面/字典给出的单位，或 null>"},
    "group_col": {"type": "categorical", "label": "分组名称", "levels": ["A", "B"]}
  },
  "primary": {"id": "primary", "kind": "group_comparison", "outcome": "outcome_col", "group": "group_col"},
  "secondary": [],
  "cleaning": {"missing_codes": {"outcome_col": [-999]}, "duplicates": {"mode": "flag"}},
  "options": {"alpha": 0.05, "confidence_level": 0.95, "multiple_comparison": "holm",
              "bootstrap": {"enabled": true, "n_resamples": 999, "seed": 20261219}}
}
```

* **`source`**：候选表在 `case.json` 内时用 `{"type":"case_json","path":"..."}`（从 `inspect` 的 path 原样复制，支持 `$`/`/` JSON Pointer）。CSV/TSV/JSON 文件用 `{"type":"file","path":"相对 case.json 的路径"}`；SQLite 用 `{"type":"sqlite","path":"...","table":"数据表名"}` 或 `"sql":"SELECT ..."`（只读，自动记录原始 storage class）。`inspect` 的 `candidate_files[].path` 是实际存在、相对/绝对路径一致的线索。内联手动数据可用 `{"type":"inline","columns":[...],"rows":[...]}`。
* **`variables`**：数值统计/结局/预测变量标 `type:"numeric"`；分组/分类列标 `type:"categorical"` 并尽量按数据字典写 `levels`（顺序决定差值方向：第一组减第二组）。`unit` 只能来自题面/数据字典；未给则写 `null` 或不写——引擎会在局限里声明“单位未提供”，不要猜。`label` 用于报告可读性。列名必须与加载后的列完全一致；`inspect` 中 `columns_profile[].name` 是实际列名。
* **`primary` / `secondary`**：见下方“分析类型”。`id` 必须唯一；`family` 可选。若多个主要终点要共同控制错误率，给它们相同 `family`。默认每个分析自成一族（m=1 时校正 p=raw）。`secondary` 自动标探索性。
* **`cleaning`**：`missing_codes` 可为全局列表或 `{"列名":[码]}`；默认已含 `""/NA/N/A/NAN/NULL/NONE/MISSING/#N/A`（不区分大小写）以及 JSON null。哨兵如 `-999`、`-9999` 或 `"<LOD"`、`"ND"`、`"未检测"` 必须在题面/字典有依据时明确加入。数值字符串会解析为 float 并逐格记录；`"12 mg"` 等不会偷偷剥单位。`duplicates.mode` 默认 `flag`；删除仅用 `drop_exact`（全字段规范化后完全相等）或 `drop_key`（同时给 `key:["主键列"]`，可选 `keep:"first"|"last"`），必须在计划说明中有依据。`outliers` 默认 `{"method":"iqr","multiplier":1.5,"modified_z_threshold":3.5}`，只 flag；v1 不接受自动剔除/盖帽（会报错而不是静默忽略）。
* **转换**：只有任务/字典明确给换算因子才加 `"unit_conversions":[{"column":"x","from_unit":"g/L","to_unit":"mg/L","factor":1000,"offset":0}]`。公式是 `parsed * factor + offset`；逐格留原值/新值台账并沿用声明单位。
* **`options`**：默认两侧 α=0.05、95% CI、Holm、bootstrap 999 次、种子 20261219。`multiple_comparison` 可 `holm`/`bh`/`none`；`confidence_level` 最好显式写 0.95。bootstrap 关闭时秩效应/η²/Cramér's V 的 bootstrap 区间可能缺失，应在局限中说明。

详细字段、可接受值和示例见 [`references/plan_schema.md`](references/plan_schema.md)。不要凭记忆写——对照实际列名和文档。

### 第 3 步：运行分析

```text
python <skill>/scripts/statlab.py run /input/case.json \
  --plan /app/work/analysis_plan.json --out /app/output --work /app/work
```

退出码：`0` = 完整/仅描述；`3` = 引擎正常写出但主/次分析 `not_testable` 或报错（`partial`，先读报告，不能直接重跑成“更显著”）；`2` = 计划/输入错误（看 stderr JSON，修计划后重跑，不是统计失败）。脚本可重复运行，所有输出确定（同一解释器/后端/计划下数值一致）。

引擎至少写出：

| 产物 | 作用 |
|---|---|
| `/app/output/result.json` | 权威结构化结果：`case_id`、`status`、`data_quality`、`descriptive_statistics`、`assumptions`、`inferences`、`hypothesis_tests`、`effect_sizes`、`confidence_intervals`、`multiple_comparisons`、`sensitivity_analyses`、`figures`、`claims`、`interpretation`、`limitations`、`self_checks`、`reproducibility` 等。 |
| `/app/output/report.md` | 可直接阅读的中文报告；数字由同一 result 字段渲染。含摘要、口径、假设、方法选择、结果表、图选依据、边界、证据指针。 |
| `/app/output/cleaned_data.csv`, `change_log.jsonl` | 分析用表（带 `source_row_id`，行号=从1开始的原数据行）与逐格清洗变更台账。缺失是空，绝不插补。 |
| `/app/output/outlier_screen.json`, `figures/*.svg`, `figures/index.csv` | 极端值标记及可访问 SVG 图与选图理由。 |
| `/app/output/claims.json`, `manifest.json` | 叙述性声明→`result.json` 的 RFC 6901 JSON Pointer；辅助产物 SHA-256。 |

**读取结果时的节省上下文做法**：不要打印整个 `result.json`。读取 `result.json` 的 `status`、`key_findings`、`claims`、`self_checks` 与相关 `inferences[id].primary_test`；需要完整数字再看对应节点或 `report.md`。若 `status == "partial"`，最终回答要明确说明哪一项不可检验、为什么、还保留了什么描述性证据。

### 第 4 步：自检、合同字段、最终答复

```text
python <skill>/scripts/statlab.py check /app/output/result.json
```

`check` 应返回 `valid: true` 且 `self_checks.all_passed: true`。随后读 `result.json` 的 `contract_alignment`（若 `case.json` 声明了 `output_contract`）：

* `missing_top_level_fields` 非空 → **读 task.md/合同原文**，把缺的字段作为顶层补充到 `/app/output/result.json`。对齐表在最终结果上计算，并列出 `present_but_empty_fields`（存在但为空的字段，需按题面决定是否填充）。优先引用/复用已有结果，例如合同要 `tests` 就把 `hypothesis_tests` 映射进去；要 `plots` 已有同名别名；要 `conclusion` / `answer` 用 `key_findings` 的现成证据写简短结论。不要改变原计算字段或编造新统计量。若合同要求的是一个不同结构，可在 `/app/output/` 另写 `answer.json`/`report` 并把路径写进 result。
* 合同要求的内容本引擎未覆盖（例如一个本题特有的派生指标）：先读引擎描述统计/原表，用现有科学 Python 在 `/app/work/` 写补充脚本，保存代码、输出与验证；明确标注 `supplementary_analysis`，不要冒充内置方法。若无法完成，如实写 `status:"partial"` 并说明缺口，不能猜。
* 检查 `figures` 是否包含任务需要的图；SVG 为文本图，可在浏览器/文件预览查看。若题面强制要求某图型而内置未生成，可在补充脚本中生成并登记，但不要省略选图理由或伪造图形存在。
* 最终给用户的答复：用中文先给 1–3 句主结果（效应方向/大小、区间、校正 p、统计显著与实际意义边界），列出关键产物链接，状态、缺失/异常/假设/多重性等主要限制。不写“证明有效/无效”，不报未发生的官方分数。

## 2. 分析类型速查（`kind` 必填）

| `kind` | 必填字段 | 引擎会做什么（主路线；敏感性另存） |
|---|---|---|
| `group_comparison` | `outcome` 数值列，`group` 分类列；可 `levels`、`method`、`pairwise`、`alternative`、`family` | 2 组：各组 Shapiro–Wilk + Brown–Forsythe Levene。均正态且方差齐、n比≤4→Student 合并方差 t；正态但方差不齐/失衡→Welch t；否则 Mann–Whitney U。≥3 组（门控 v2，按设计平衡与样本量决定）：全正态+方差齐→one-way ANOVA；全正态但方差不齐且各组 n 近似平衡（max/min≤1.5，`options.balance_ratio_threshold`）→仍以经典 ANOVA 为主检验、Welch ANOVA 并列作敏感性；方差不齐且不平衡→Welch ANOVA；非正态但设计平衡且每组 min n≥30（`options.large_sample_min_n`）→经典 ANOVA 为主检验（CLT），Kruskal–Wallis 并列作敏感性；非正态的小样本或不平衡设计→Kruskal–Wallis H。参数路线自动附 Tukey–Kramer HSD 常规事后对照（需 SciPy；无则如实标 unavailable），Holm 成对族仍是本 Skill 的校正族（2 组无 posthoc）。效应：Hedges' g（非中心 t CI）或 rank-biserial（bootstrap CI）、η²/ω²/ε²；每次保留另外两种方法的敏感性、标记者剔除敏感性（适用时）及重复行敏感性（适用时）。`method` 可显式指定 `student_t/welch_t/mann_whitney/anova/welch_anova/kruskal` 覆盖自动门控（仍报告假设和替代方法，并在报告中标注“明确指定”）。`alternative` 仅对 2 组 `two-sided|greater|less`，方向为 levels 顺序前−后。 |
| `correlation` | `x`,`y` 数值列；可 `method:"auto"`（默认）或 `pearson`/`spearman`/`kendall`、`alternative`、`family` | `auto`：两变量正态筛查都通过→Pearson r（Fisher z CI）；否则 Spearman ρ（成对百分位 bootstrap CI），并在 `companion_conventional` 中并列给出 Pearson r 线性对照（常规参考口径，不替换主检验）。同时给另一相关方法及 Kendall τ-b 的敏感性。r²、p、CI 明确。 |
| `contingency` | `row`,`column` 分类列；可 `row_levels`/`column_levels`（或变量的 `levels`）、`family` | 构成列联表。2×2：最小期望<5→Fisher 精确（两侧），否则带 Yates 的 Pearson χ²；更大表期望假设满足→Pearson χ²，否则 Monte-Carlo 置换 p。效应 Cramér's V（bootstrap CI）；2×2 另有 Haldane/Woolf OR 及 CI、风险差。 |
| `linear_regression` | `response` 数值列，`predictors` 数值列名列表；可 `family` | 带截距 OLS：系数、SE、t、p、95% CI、标准化 β；整体 F、R²、调整 R²、Cohen f²、RMSE；残差正态筛查、Breusch–Pagan、VIF、Cook 距离/杠杆行号（仅筛查，不删除）。非截距系数另存 Holm/BH 值。观察性条件关联，不称因果或样本外预测。 |
| `one_sample` | `outcome` 数值列，`mu`（默认0）、可 `alternative`、`family` | 正态通过→单样本 t + Cohen's dz 非中心 t CI；否则 Wilcoxon 符号秩（`not_testable` 若不足）。 |
| `paired` | `columns:[第一列,第二列]`（同行配对，宽表；差值=第一−第二），可 `alternative`、`family` | 对配对差做正态筛查：通过→配对 t（均值差+CI、Cohen's dz+CI）；否则 Wilcoxon 符号秩（配对秩双列相关）。行必须确为同一单元；无宽表就先在 `/app/work` 中按受试者 ID 重塑成宽表再指向该文件。v1 不直接接受长表。 |

**仅描述统计**：`variables` 里写数值/分类字段，不写 `primary`（或 `primary` 省略、`secondary` 为空）。引擎会输出全部变量描述、相关性概览、数据质量与最多前 4 个数值变量的直方图，`status:"complete_descriptive_only"`。

多个问题：第一个分析写 `primary`，其余放 `secondary:[{...}]` 并各有唯一 `id`。若任务要求对多个主要终点控制族错误率，给它们相同 `family`（例如 `"family":"confirmatory"`）；成对比较自动是 `<id>:pairwise` 单独族。不要为了显著改 family。多个数值变量间的粗略 Pearson/Spearman 概览在 `correlation_overview_unadjusted` 仅供描述，不是确认性检验。

## 3. 必须正确解释的统计概念（直接写进你的结论）

* **p 值**：在 H₀ 与检验模型成立下，得到当前或更极端数据的概率；不是 H₀ 为真的概率。大样本小 p 可对应微小效应；小样本不显著可能是功效不足。未校正名义显著、但 Holm 后不显著 → 称“不确定证据，不足以确认差异”，不要宣称显著。
* **95% CI**：对命名的总体参数（均值差、相关系数、效应量等）的频率学区间；不是 95% 个体范围，不是贝叶斯后验概率。效应区间比单看 p 更能说明精度；区间跨 0 与不显著一致，但仍可能包含实际重要差异，不能说等效。
* **效应量口径**：均值差保留原单位；Hedges' g = 小样本校正的合并 SD 标准化均值差（方向同均值差，正=前组高）；秩双列相关/概率优势是秩口径，不能当均值差；η²/ω²/ε² 是样本/校正方差或秩解释比例；Pearson 的 r² 仅是样本内线性方差比例；Cramér's V 是列联强度；OR 是优势比。不要用“小/中/大”阈值代替领域判断。
* **假设**：Shapiro–Wilk p≥α 不等于证明正态；小样本功效低、大样本会对微小偏离敏感。不显著方差不齐也不证明齐性。因此同时报告替代方法敏感性，主结论若随假设/极端值变化要说明“不稳健”，不要只挑主 p。
* **因果**：除非有随机化/明确因果设计，只能写“与…相关/相关于/条件均值差”。不得写“导致/使/证明有效”。不报告的混杂=未控制。
* **缺失/异常/重复**：分析采用逐分析完整病例，报告各分析 n、剔除数与缺失率。缺失机制未检验；不插补。极端值仅标记保留；去重或转换按计划规则有逐格记录。n 的变化会影响精度，不可掩盖。
* **单位与精度**：数值带原单位；未知单位写“单位未提供”。p 保留 4 位左右或合理科学计数；统计量/效应一致小数位，避免虚假精度。

## 4. 常见失败与处置

* `inspect` 没找到表：读 `case_inspection.json` 的 `fields`/`texts`/`candidate_files` 原文；数据可能嵌在 JSON 字符串（CSV/TSV 文本）、需要选 SQLite 表或数据字典，不要猜 `data` 就是数据表。必要时在 `/app/work` 写小转换，保留原始快照和列名映射，再 `source.type=file`。
* SQLite 有多个表：选择实际研究数据表，不要把 `data_dictionary`/`metadata` 当样本。原始 `storage_class_audit` 会记录 TEXT/INTEGER 等；数值列若原为 TEXT，清洗台账逐格记 `numeric_string_to_float`。只读模式不能写库。
* `ALL missing`、某组 n<2、常数变量、零方差、设计矩阵奇异：引擎会 `not_testable`/`partial` 或记 note；如实写限制，不造检验结果。
* `outliers.action != "flag"` 会被拒绝：本 Skill v1 不做自动剔除/盖帽。以 flag 重跑并解读敏感性；若题面有明确剔除规则，在 `/app/work` 另写经说明的补充分析，不能悄悄改主表。
* 显式要求的方法与假设冲突：尊重题面方法，但报告假设检查与替代方法，标注该选择的依据/限制。
* 没有 SciPy：纯 Python 后备照常运行（Shapiro 由 Jarque–Bera 替代并在 `software.scipy` 说明；Tukey 对照标 `available:false`，Holm 成对族仍完整）；有 SciPy 只是更精确，不改变结论口径。不要写不存在/未验证的版本或后端。
* `draft-plan` 报 `no inline candidate table`：数据在 SQLite/CSV 文件或嵌套 JSON 字符串中，按 `inspect` 的 `candidate_files`/`candidate_tables` 手写 `source`。

更多公式、选图依据、解释模板与排错见 [`references/methods.md`](references/methods.md)、[`references/figure_selection.md`](references/figure_selection.md)、[`references/interpretation.md`](references/interpretation.md)、[`references/troubleshooting.md`](references/troubleshooting.md)。最小完整可跑示例见 [`examples/README.md`](examples/README.md)（**合成示例，不是正式案例**）。
