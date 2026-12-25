# `statlab-plan/1` 分析计划契约

计划是一个 UTF-8 JSON 对象，放在 `/app/work/analysis_plan.json`。它是外部可读、可版本控制的统计分析协议；不要把临时猜测写进原始 `case.json`。引擎会先校验列名和必需字段，错误以退出码 2 返回。

## 1. 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `schema_version` | 建议 | 固定 `"statlab-plan/1"`。 |
| `draft` | 可选 | `true` 表示该计划由 `statlab draft-plan` 机械生成、尚未人工确认；引擎忽略此键，仅作提示。 |
| `case_id` | 建议 | 从 `case.json` 读取，原样写入结果；缺失时才回退到 case 的 `case_id/id/task_id`。不得编造。 |
| `title` | 否 | 报告标题。 |
| `question` | 强烈建议 | 任务原问题或忠实改写，写清比较/关联/估计目标。 |
| `source` | 是 | 数据源对象，见 §2。 |
| `variables` | 是 | 列名 → 元数据对象，见 §3。至少覆盖分析引用的所有列。 |
| `primary` | 否 | 主要分析对象。仅描述统计时省略。 |
| `secondary` | 否 | 次要/探索性分析对象数组。也可用 `analyses` 数组（首项为 primary，其余视为 secondary）。 |
| `cleaning` | 否 | 清洗声明，见 §4。 |
| `options` | 否 | 推断选项，见 §5。 |
| `example` | 否 | 布尔。合成示例必须为 `true`，报告显式标注示例；正式案例不得设置。 |

分析对象共同字段：`id`（唯一字符串；primary 默认 `primary`，secondary 默认 `secondary_1` …）、`kind`、可选 `family`。

## 2. `source`：数据源定位

```json
{"type":"case_json","path":"tables.measurements"}
```
* `type` 可省略，默认 `case_json`。
* `path` 从 `inspect` 的 `candidate_tables[].path` 复制。支持点路径 `tables.measurements` 和 RFC6901 JSON Pointer `/tables/measurements`。不许留占位符。

```json
{"type":"file","path":"data/cohort.csv","encoding":"auto","delimiter":","}
```
* 相对路径从 **case.json 所在目录** 解析。CSV/TSV 按扩展名/嗅探；`encoding:"auto"` 检查 UTF-8-BOM/UTF-16/UTF-8/GB18030/cp1252。JSON 文件须是可直接转换的 records / columns+rows / 列式等长数组。
* 同目录存在的 SQLite 文件也可直接 `{"type":"file","path":"x.sqlite"}`，但推荐明确：

```json
{"type":"sqlite","path":"data/research.sqlite","table":"measurements"}
{"type":"sqlite","path":"data/research.sqlite","sql":"SELECT arm, score FROM measurements WHERE qc_flag = 1"}
```
* 只读连接（`mode=ro` + `PRAGMA query_only`），只允许 `SELECT/WITH/PRAGMA` 开头。`sql` 会原样记录；表名优先取 `table`，只有一个非系统表时可自动选。多表时必须阅读 schema 并选研究表，不能抓 `data_dictionary` 当样本。
* SQLite provenance 保存 `tables_available`、`schema`、`storage_class_audit`（每列 `text/integer/real/null` 计数）、数据库 SHA-256、SQLite 版本、查询文本。原始存储类型不改；按元数据转换时有逐格日志。

```json
{"type":"inline","columns":["group","score"],"rows":[["control",10.2],["treated",12.1]]}
```
* 引擎内部/人工小数据可显式内联；`rows` 可为对象数组或和 `columns` 对齐的数组。正式 case 优先保留真实来源，不手抄。

`type:"csv_text"` / `"tsv_text"` 可接受 `text` 字符串（`inspect` 若在字符串字段里识别到 CSV 会报告 `kind:"csv_text"`，此时用脚本在 work 写成 `.csv` 再 `file` 通常更稳）。

## 3. `variables`：数据字典与角色方向

```json
{
  "score": {"type":"numeric","label":"压裂后产量","unit":"m3/d","missing_codes":["-999"]},
  "group": {"type":"categorical","label":"处理组","levels":["control","treated"]}
}
```

* 键必须是**加载后的实际列名**。`inspect` 的 `columns_profile[].name` 可用于核对。引擎不会自行猜列名或规范你的 `variables` 键（它只把数值字符串/分类空格转换在数据层记录）。
* `type`：`numeric`（同义 `continuous/integer/float/number/double`）或 `categorical`（同义 `nominal/ordinal/binary/factor/string`）。未指定时按分析角色推断并在结果中记 `_type_inferred_from_role`；正式案例应显式写。
* `label`：报告展示名，默认列名。
* `unit`：仅限题面/数据字典给出；未知请省略或 `null`，报告会写“单位未提供”，不会补造。
* `levels`：分类水平的有序数组。**顺序即方向**：两组比较计算 `第一水平 − 第二水平`；多组成对比较按组合顺序 `i<j` 前者减后者；秩效应正值表示前者倾向更高。建议按题面/字典顺序写清；未给时字符串标签排序（可能不是医学/科学参考顺序，应尽量指定）。水平字符串需匹配清洗后的值：数字编码使用 `0/1` 等原值；前导尾随空格会在声明的分类列修剪。
* 可在列元数据中放 `missing_codes`；分析 spec 的 `levels` 也可覆盖变量级 levels。未知额外键会被忽略/保留。

## 4. `cleaning` 声明

```json
"cleaning": {
  "missing_codes": {"*": ["NA","未检测"], "concrete": [-999, -9999], "age": ["<LOD"]},
  "numeric_columns": ["derived_col"],
  "decimal_comma": {"european_value": true},
  "trim_strings": true,
  "casefold_categories": false,
  "unit_conversions": [
    {"column":"concentration","from_unit":"g/L","to_unit":"mg/L","factor":1000,"offset":0}
  ],
  "duplicates": {"mode":"flag"},
  "outliers": {"method":"iqr","multiplier":1.5,"modified_z_threshold":3.5,"action":"flag"}
}
```

### 4.1 缺失与数值

* 只把 `null`、默认保守 NA 词（`""`, `NA`, `N/A`, `NAN`, `NULL`, `NONE`, `MISSING`, `#N/A`，大小写不敏感、首尾空白忽略）和**计划中声明的码**转缺失。`missing_codes` 可为列表（全局）或对象：`"*"/"all"/"default"/"global"` 为全局，其他键为列名。`use_default_missing_tokens:false` 可关闭默认词（不建议）。
* 数值哨兵要明确声明，如 `{"score":[-999]}`；文本码如 `"<LOD"`, `"ND"`, `"未检测"` 必须显式放在列表里，除非题面/字典要求不要自行当缺失。`0` 永不因默认规则变缺失。
* 数值列中纯数值字符串解析成 float（逐格记录 `numeric_string_to_float`）。支持 Unicode 负号、科学计数法、正常千分位 `1,234.5`、混合小数 `1.234,56`、小数逗号；`decimal_comma` 可显式强制某列用逗号作小数点。像 `"12 mg"` 的带单位文本不自动剥离，会记 `numeric_parse_failed` 为缺失并保存原值；这属于数据问题，应在局限/人工确认中说明。不要为了“能算”而编造单位换算。
* **不插补**、不填补均值/中位数、不假定真值 0 缺失。分类列缺失也保留 `None`；分析按完整病例排除并报告 n。

### 4.2 来源内的单位转换（可选，仅明确依据）

`unit_conversions` 逐条 `{column, from_unit, to_unit, factor, offset}`。公式 `新值 = 解析值 × factor + offset`。例如 mg/L→μg/L 是 factor=1000；℃→K 是 factor=1, offset=273.15。每条转换记录原单位/目标单位/公式和逐格 from/to。**未在题面或数据字典找到换算式就不要写**；报告会注明未声明转换。

### 4.3 重复

* `mode:"flag"`（默认）: 仅报告原始精确重复组、清洗后规范完全重复组；**不删除**。分组比较会对“每组精确重复只保留第一行”做敏感性。
* `mode:"drop_exact"`: 对清洗后的全部列（含数值规范化）逐行比较，保留每组第一行（或 `keep:"last"`）；逐行记录被删行号与保留行。**只有任务明确要求去重/存在完整重复记录且规则成立时使用。**
* `mode:"drop_key"` 或 `"drop_duplicates"` + `key:["id_col",...]`: 按指定主键判重，`keep:"first"|"last"`。主键必须来自领域/任务语义，不能因为某列重复多就选它当主键。删除只发生在这两个显式 mode。

### 4.4 极端值

* 引擎对计划中所有数值变量计算两种标记（只标记、保留，不自动删除/盖帽）：
  * Tukey IQR：低于 `Q1 − multiplier×IQR` 或高于 `Q3 + multiplier×IQR`（默认 multiplier=1.5）。
  * 修正 z：`0.6745×(x−中位数)/MAD`，`|z|>3.5` 标记。
* `method:"iqr"`（默认）或 `"mad"`/`"modified_z"` 决定分组比较“排除极端值”的敏感性用哪组标记。`action` 只接受 `flag/flag_only/retain/report_only/keep`；其他值会报错，提醒本版不自动剔除或 Winsorize。若题面明确要求剔除/盖帽，在 `/app/work` 另写有说明、可审计的补充分析，并保留主分析及影响说明。

## 5. `options`

| 字段 | 默认 | 含义 |
|---|---|---|
| `alpha` | `0.05` | 显著性阈值；若未显式给 confidence_level 且 alpha≠.05，CI 默认 1−alpha。 |
| `confidence_level` | `0.95` | 置信水平；非95%时报告字段名仍叫 ci，但 `level` 记录实际值。 |
| `normality_alpha` | `0.05` | Shapiro–Wilk/后备正态筛查阈值。 |
| `variance_alpha` | `0.05` | Brown–Forsythe Levene 阈值。 |
| `balance_ratio_threshold` | `1.5` | 多组门控 v2：`max n / min n` 不超过该值视为设计平衡；平衡且正态时方差不齐仍以经典 ANOVA 为主检验。 |
| `large_sample_min_n` | `30` | 多组门控 v2：非正态但设计平衡且每组 n 不低于该值时，以经典 ANOVA 为主检验（CLT）；否则走 Kruskal–Wallis。 |
| `multiple_comparison` | `"holm"` | 主判定 `holm`；`bh` 仅探索性 FDR；`none` 保留 raw。Holm 与 BH 均总是同时存储。 |
| `bootstrap.enabled` | `true` | 是否做百分位 bootstrap CI。 |
| `bootstrap.n_resamples` | `999` | 重复次数。正式分析建议 ≥999，示例可少。 |
| `bootstrap.seed` / `random_seed` | `20261219` | 确定性随机种子；每个分析按索引派生偏移种子（记录在相应 CI/结果）。 |

## 6. 分析对象

### 6.1 `group_comparison`

```json
{"id":"primary","kind":"group_comparison","outcome":"score","group":"group",
 "method":"auto","alternative":"two-sided","pairwise":true,"family":"primary"}
```
* `outcome` 数值；`group` 分类。`levels` 可放变量元数据或本对象。若声明的水平中有未观测水平/观测到未声明值，会按稳定字符串键匹配、记录并尽量处理；两组以下非空 → `not_testable`。
* `method`：默认 `auto`。可显式 `student_t`/`welch_t`/`mann_whitney`（2组）或 `anova`/`welch_anova`/`kruskal`（≥3组）；引擎仍做假设诊断和所有替代方法敏感性，但主路线用指定方法并在报告注明。`alternative` 针对 2 组：`two-sided`（默认）、`greater`、`less`，方向是前水平−后水平；多组的 omnibus 始终两侧。
* `pairwise:false` 可关闭多组 posthoc；默认 `true`，对所有非空水平两两比较，自动 Holm 族 `<id>:pairwise` 并保存 BH。两种参数方法用成对 Welch t（比 Tukey HSD 更稳健于方差不等）；Kruskal 路线用成对 Mann–Whitney（bootstrap rank-biserial CI）。
* 结果为效应/区间/假设/替代路线/离群值与重复敏感性，全部保存在 `inferences[id]`。

### 6.2 `correlation`

```json
{"id":"age_score","kind":"correlation","x":"age","y":"score","method":"auto","alternative":"two-sided"}
```
* `x`,`y` 数值。`method:"auto"` 按两变量各自正态筛查选 Pearson（均通过）或 Spearman（否则）；可显式 `pearson`/`spearman`/`kendall`。`alternative` 支持 `two-sided|greater|less`（按 x-y 方向）。
* Pearson 给 t/df/p、Fisher-z CI；Spearman 给秩相关、t 近似 p、成对 percentile bootstrap CI；Kendall 为 τ-b 正态近似（CI 不提供，会为 null）。`auto` 的替代相关及离群值敏感性（如标记）都输出。相关是双变量观察关联，不控制混杂。

### 6.3 `contingency`

```json
{"id":"sex_group","kind":"contingency","row":"group","column":"outcome_binary",
 "row_levels":["control","treated"],"column_levels":["no","yes"]}
```
* `row`,`column` 分类（0/1 数值编码也可若值作为水平标签匹配）。`row_levels/column_levels` 可选；否则变量 `levels`；否则排序唯一值。
* 2×2 最小期望<5 → Fisher 精确两侧；否则 Pearson χ² 带 Yates 连续校正。更大表：最小期望≥1 且期望<5 的格≤20% → Pearson χ²；否则 Monte-Carlo 置换 p（≥4999 次，种子）。Cramér's V、bootstrap CI；2×2 统计 OR 及 CI（零格 Haldane–Anscombe +0.5，标签记录）与风险差。不处理配对/分层列联表。

### 6.4 `linear_regression`

```json
{"id":"score_ols","kind":"linear_regression","response":"score","predictors":["age","dose"],"family":"models"}
```
* 全数值、无自动 dummy（分类预测变量须先在 work 中明确编码并根据字典命名，或改用 group_comparison/ANOVA）。带截距；`predictors` 非空。
* 完整病例；输出系数表（b、SE、t、p、CI、标准化 β）、整体 F/p（`primary_test.p_value` 与 `f_p_value` 同值）、R²、adj R²、Cohen f²、RMSE、残差正态筛查、Breusch–Pagan、VIF、Cook 距离>4/n 和高杠杆行号。非截距系数族 `<id>:coefficients` 另给 Holm/BH（`primary_test.coefficients[j].p_value_holm`）。
* 不提供稳健 HC3、交互项/样条/非线性/因果或外推声明；若题面要求这些，作为补充分析且不要冒充 OLS 内建。

### 6.5 `one_sample`

```json
{"id":"one","kind":"one_sample","outcome":"v","mu":4.5,"alternative":"two-sided"}
```
* 正态筛查通过→单样本 t：均值、CI、t/df/p、Cohen's dz 非中心 t CI；否则 Wilcoxon 符号秩（相对 mu 的差，去零；秩双列相关；v1 无 Hodges–Lehmann CI，会记 null）。n<2/不可检验如实 `not_testable`。

### 6.6 `paired`

```json
{"id":"paired_change","kind":"paired","columns":["after","before"],"alternative":"two-sided"}
```
* **宽表**：同一行两列是同一单元的配对观测；`columns[0] − columns[1]` 为配对差。若原表是长表（subject, condition, value），先在 `/app/work` 明确按 subject 重塑成宽表文件，再在 `variables` 和 `columns` 指向。不要按相邻行随意配对。
* 配对差正态筛查通过→配对 t（平均差、CI、Cohen's dz CI）；否则 Wilcoxon 符号秩（配对秩双列相关）。n<2 → `not_testable`。

## 7. 最小计划示例

```json
{
  "schema_version":"statlab-plan/1",
  "case_id":"EXAMPLE-NOT-A-CASE",
  "title":"合成示例（非正式案例）",
  "question":"两组合成评分的均值是否不同？",
  "example": true,
  "source":{"type":"case_json","path":"records"},
  "variables":{
    "group":{"type":"categorical","label":"组别","levels":["control","treated"]},
    "score":{"type":"numeric","label":"评分","unit":"points"}
  },
  "cleaning":{"missing_codes":{"score":[-999]},"duplicates":{"mode":"flag"},"outliers":{"method":"iqr","multiplier":1.5}},
  "primary":{"id":"primary","kind":"group_comparison","outcome":"score","group":"group"},
  "options":{"alpha":0.05,"confidence_level":0.95,"multiple_comparison":"holm","bootstrap":{"enabled":true,"n_resamples":999,"seed":20261219}}
}
```

一个可真实运行的示例（含输入、计划、输出说明）在 [`../examples/README.md`](../examples/README.md)。**示例只用于解释接口，绝不代表任何正式平台案例或评测结果。**
