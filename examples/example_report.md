# 统计分析报告 · StatLab 最小合成示例（非正式案例）

- 案例 ID：`STATLAB-EXAMPLE-001`　状态：**complete**　置信水平：95%　α=0.05
- 本报告由 `StatLab` 依据 `result.json` 的同一组计算结果渲染；叙述性声明与 JSON 指针见 `claims`。**［合成示例，仅用于演示接口，不是正式平台案例结果］**

## 1. 结果摘要

1. 对 评分 （单位：points） 的两独立组比较，按预设假设门控选择 Welch 两独立样本 t 检验：均值差（control−treated）=-4.963 points，95% CI [-7.22, -2.706]；t(28.111)=-4.504，原始 p=0.0001，Holm 校正后 p=0.0001（该族仅此一项，与原始 p 相同）；在 α=0.05 下达到统计显著。 标准化效应 Hedges' g=-1.428（95% CI [-2.018, -0.8202]；小样本校正的合并 SD 标准化均值差，方向同均值差）。差异有统计学意义；实际意义仍需结合效应量量级、区间与领域阈值判断，不能据此推断因果。

> 统计显著 ≠ 实际重要 ≠ 因果。未校正的名义显著在多重校正后可能改变；未能拒绝原假设不等于证明无差异或等效。

## 2. 研究问题、估计目标与边界

- **研究问题/计划说明**：在一个明确标注为合成示例的小型研究表中，比较 control 与 treated 的 score，并探索 score 与 baseline_score 的线性关联。
- **推断边界**：Observed dataset. No external validity or causal claims without design justification.
- **不负责**：实验方案设计、样本量/功效论证、因果识别、复杂抽样/聚类模型、论文写作及临床决策。

## 3. 数据来源、口径与清洗

- 数据源：类型 `case_json`；json_path=records。原始表 SHA-256（规范化）：`79874b031007a923b25038e45c35416d0e987b1143d812f4321479bd6bcad90a`。
- 数据规模：原始 **39** 行 → 主分析输入 **39** 行；列数 4。源行号为从 1 开始的数据行序（不含表头）。

**数据字典/字段口径（来自交付时的分析计划，不从未知处推断单位）**

| 列名 | 标签 | 类型 | 单位 | 分析角色 |
| --- | --- | --- | --- | --- |
| group | 研究组 | categorical | — | group |
| score | 评分 | numeric | points | outcome, y |
| baseline_score | 基线评分 | numeric | points | x |

- **缺失与解析**：默认缺失词与计划中声明的特殊码（如哨兵 -999）才转为缺失；数值解析失败的单元格记为缺失并逐格记录。缺失值**不插补**。清洗日志共 2 格次变更：missing_code_declared_in_plan×2；完整台账：`change_log.jsonl`。

### 3.1 描述统计

| 数值变量 | n | 缺失 | 均值 | SD | 中位数 | Q1 | Q3 | 最小 | 最大 | 偏度 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| score (points) | 37 | 2 | 52.72 | 4.192 | 53.79 | 50.13 | 55.15 | 43.98 | 59.56 | -0.4915 |
| baseline_score (points) | 39 | 0 | 25.03 | 1.832 | 25.01 | 23.6 | 26.77 | 21.84 | 28.54 | 0.01078 |

口径：n 为非缺失观测；SD 为样本标准差（ddof=1）；分位数为 R type-7；偏度为样本校正 Fisher–Pearson 偏度；IQR=Q3−Q1。数值仅表示原单位下样本描述，不推断总体。

**分类变量频数**

- group（n=39，缺失 0）：control: 20（51.3%）；treated: 19（48.7%）

**数值变量双变量概览（仅描述，不作确认性推断；按 |Pearson r| 排序全部）**

| 变量 X | 变量 Y | 成对完整 n | Pearson r | Spearman ρ |
| --- | --- | --- | --- | --- |
| score | baseline_score | 37 | 0.4672 | 0.4954 |

这些是未校正的探索性概览；是否检验及效应/区间/多重性以分析计划内的 correlation 结果为准。

### 3.2 缺失、重复、极端值与清洗动作

| 列 | 缺失数 | 缺失率% |
| --- | --- | --- |
| score | 2 | 5.128 |
- 重复：原始精确重复组 1 组；规范化后精确重复组 1 组；计划声明主键 未指定；动作 `flag`；实际删除 0 行。
  - 完全重复组行号（最多列 20 组）：行 1,39（2 行）。
- 未声明单位转换；所有数值按原单位分析，未擅自把 μg 当 mg 或相反。

| 变量 | n | Q1 | Q3 | IQR 外标记数（%） | MAD 修正 z>3.5 标记数 | 主分析处理 |
| --- | --- | --- | --- | --- | --- | --- |
| score | 37 | 50.13 | 55.15 | 0（0%） | 0 | 保留并做敏感性 |
| baseline_score | 39 | 23.6 | 26.77 | 0（0%） | 0 | 保留并做敏感性 |

Tukey IQR 规则：低于 Q1−1.5×IQR 或高于 Q3+1.5×IQR 仅作标记；修正 z 使用 0.6745(x−中位数)/MAD。它们不能区分真实极端值与录入错误，故不自动删改。

## 4. 假设检查与方法路由

- **primary**：选择 `welch_t`。两组均通过正态筛查，但 Levene 检查提示方差不齐，采用 Welch t 检验
- **baseline_assoc**：选择 `pearson`。两变量均通过正态筛查，采用 Pearson 积矩相关

自动门控规则（预先固定，不按结果 p 值择优）：两组先做正态性筛查（有 SciPy：Shapiro–Wilk，n≤5000；无 SciPy 的后备：n≥20 用 Jarque–Bera）与 Brown–Forsythe Levene 方差齐性筛查；两组均通过且样本量比≤4时 Student t，否则正态时 Welch t，非正态时 Mann–Whitney U。多组在正态且方差齐时 one-way ANOVA；正态但方差不齐时，若各组样本量近似平衡（max n/min n ≤ 1.5，可在计划 options.balance_ratio_threshold 调整）仍以经典 ANOVA 为主检验并把 Welch ANOVA 作为敏感性并列报告（平衡设计下 F 检验对异方差稳健），不平衡时以 Welch ANOVA 为主检验；非正态但设计平衡且每组样本量充足（min n ≥ 30，可在 options.large_sample_min_n 调整）时，依据中心极限定理仍以经典 ANOVA 为主检验，Kruskal–Wallis 与 Welch ANOVA 作为敏感性并列报告；非正态的小样本或不平衡设计采用 Kruskal–Wallis H。参数路线另附常规 Tukey–Kramer HSD 事后对照（需 SciPy），与 Holm 校正的成对族并列。两种替代方法及（如标记）排除极端值的敏感性均同时给出。相关在双变量均通过正态筛查时用 Pearson，否则 Spearman，并并列给出 Pearson 线性对照。正态性 p 不显著不表示证明正态；报告因此不将自动路由当作假设成立的科学证明。

## 5. 主要与次要推断结果

### primary · group_comparison · 主分析
- 估计目标：mean(评分（单位：points）) difference: control minus treated
- 假设筛查：正态性 control: p=0.4938; treated: p=0.3723；Levene F(1,35)=4.221, p=0.0474。
- 方法选择：**welch_t** — 两组均通过正态筛查，但 Levene 检查提示方差不齐，采用 Welch t 检验。

| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | 最小 | 最大 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | 19 | 50.31 | 4.192 | 50.27 | 46.64 | 52.17 | 43.98 | 59.56 |
| treated | 18 | 55.27 | 2.282 | 54.84 | 54.36 | 56.86 | 49.67 | 58.93 |

- 主检验：Welch unequal-variance two-sample t-test，统计量 t/F/H=-4.504, df=28.11；p_raw=0.0001, p_adjusted=0.0001（Holm, m=1）。
- 均值差=-4.963 points，95% CI [-7.22, -2.706]；Hedges' g=-1.428, 95% CI [-2.018, -0.8202]。

**预设敏感性/替代方法（不用于替换主检验）**
| 敏感性 | 方法 | 统计量 | p | n_after | 备注 |
| --- | --- | --- | --- | --- | --- |
| alternative_student_t | Student pooled-variance two-sample t-test | -4.437 | 8.679e-05 | NA |  |
| alternative_mann_whitney | Mann-Whitney U (Wilcoxon rank-sum) | 61 | 0.0009 | NA |  |
| one_row_per_exact_duplicate_group | Welch unequal-variance two-sample t-test | -4.695 | 7.241e-05 | 18 |  |

### baseline_assoc · correlation · 次要/探索性分析
- 估计目标：association between 基线评分（单位：points） and 评分（单位：points） among complete pairs
- 方法选择：**pearson** — 两变量均通过正态筛查，采用 Pearson 积矩相关。
- 主结果：Pearson r=0.4672, n=37, p_raw=0.0035, p_adjusted=0.0035；95% CI [0.1688, 0.6872]（Fisher_z）；r²=0.2183。

**预设敏感性/替代方法（不用于替换主检验）**
| 敏感性 | 方法 | 统计量 | p | n_after | 备注 |
| --- | --- | --- | --- | --- | --- |
| alternative_spearman | spearman | 0.4954 | 0.0018 | NA |  |
| alternative_kendall_tau_b | kendall | 0.3509 | 0.0022 | NA |  |

### 5.1 多重比较族
| family | 成员 | 族大小 m | 主要校正 | p_raw | p_Holm | p_BH | p_adjusted（主判定） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| primary | primary | 1 | Holm | 0.0001 | 0.0001 | 0.0001 | 0.0001 |
| baseline_assoc | baseline_assoc | 1 | Holm | 0.0035 | 0.0035 | 0.0035 | 0.0035 |

预设选择为 Holm 时，判定用 `p_value_adjusted`（等于 p_Holm）；BH 仅作为同时保存的探索性 FDR 量，不用于替换主判定。每个 family 单独校正；默认每个不同分析自成一个 family，除非计划显式将它们归入同一 family。

## 6. 图表选择与读图

- **fig_01 · 评分 by 研究组** — [figures/01_primary.svg](figures/01_primary.svg)
  - 选择理由：Continuous outcome across independent groups: boxplot with every observation shown reveals center, spread, skew and outliers; bar-of-means/pie not chosen.
  - 可访问描述：Box plots with jittered observations of 评分 (points) by 研究组; n=37.（n=37）
- **fig_02 · 评分 vs 基线评分** — [figures/02_baseline_assoc.svg](figures/02_baseline_assoc.svg)
  - 选择理由：Two continuous variables: scatterplot shows direction, strength, curvature and influence; a linear line is drawn only for the Pearson path.
  - 可访问描述：Scatter plot of 37 complete pairs for 评分 against 基线评分; Pearson r=0.4672.（n=37）

图型原则：连续变量比较用箱线图叠加原始观测点（不用只画均值柱的条形图替代分布）；两连续变量用散点图；分类用带计数的条件比例堆叠条；回归用残差-拟合与 Q-Q 双面板。坐标与未变换数据对应，图中标注 n；图形仅作诊断和描述，推断数字以 JSON 为准。

## 7. 统计结论的边界与不确定性

- 这些数据为观察性样本，分析未随机分组或控制未测混杂；统计关联、显著性或效应量不能作为因果证明。
- 主分析对每个分析使用完整病例（逐变量齐全的观测）；若缺失并非完全随机，完整-case 估计可能有偏。未插补、未作多重插补，也未假设缺失机制。
- 数据存在完全重复行但未从主分析删除，因为任务/计划未授权该清洗动作；n 可能包含重复记录，报告已提供去重敏感性。是否删除须结合数据来源和主键语义人工确认。
- 极端值仅按 IQR/MAD 规则标记并保留在主分析；这些规则不是错误判定。剔除极端值的敏感性结果若与主结果不同，说明结论受这些观测影响，需回到原始记录核实。
- 自动方法路由在当前运行中可用的后端上进行：有 SciPy 时正态性用 Shapiro–Wilk（n≤5000），无 SciPy 的后备运行对 n≥20 用 Jarque–Bera；方差齐性用 Brown–Forsythe Levene。正态性检验在小组中功效低、在大样本中可对微小偏离显著。主检验与另两种方法均输出，不按 p 值择优。
- 多重比较仅校正显式共享同一 family 的检验及每个多组分析的成对检验族（Holm）；其他次要分析标为 exploratory，不应当作确认性结果。Benjamini–Hochberg 值同时保存，但主判定按计划默认 Holm。
- 不报告样本量论证/统计功效、等效性/非劣效性检验、复杂抽样、聚类稳健、重复测量模型或因果识别；本 Skill 不用于这些目的。

### 7.1 如何阅读这些结果

- **p 值**：在原假设和检验模型成立时，得到当前或更极端结果的概率；不是“原假设为真的概率”，也不是效应大小或证明。小 p 值 ≠ 大效应 ≠ 实际有用。
- **置信区间**：此处 95% CI 为频率学置信区间，指重复抽样下该构造覆盖被估总体参数的概率；不是“95% 个体落在此范围”，也不是看到数据后参数位于区间内的后验概率。区间宽度反映估计精度。
- **效应量**：均值差回答原单位下差多少；Hedges' g 是合并 SD 标准化且小样本校正，方向同组间差；秩双列相关/概率优势是秩口径，不能读作均值差；η²/ω²/ε² 是方差或秩解释比例；Cramér's V 与 OR 为分类关联。阈值需结合领域。
- **因果**：未随机化、未做混杂控制或工具变量/自然实验设计；结果仅为样本中的条件关联。

## 8. 可复现性、证据和自检

- 引擎：StatLab 1.1.0；Python 3.12.14；NumPy 2.5.3；SciPy 1.18.1；后端：scipy where available; documented pure-Python fallback otherwise。
- 随机种子：20261219；bootstrap 次数：299；确定性：是。计划 SHA-256：`dd14d9dfd345db955bad…`；case SHA-256：`1a77aee6339e960626a7…`。
- 调用/重跑：`python scripts/statlab.py run /input/case.json --plan analysis_plan.json --out /app/output --work /app/work`；完整命令、计划与输入哈希见 `result.json` 的 `reproducibility` 与 `input`。
- 产物：`result.json`；`report.md`；`cleaned_data.csv`；`change_log.jsonl`；`outlier_screen.json`；`figures`；`index.csv`；`claims.json`；`manifest.json`。
- 自检：**10/10** 通过。

## 9. 证据定位（声明 → JSON 指针）

- **primary:primary** — `/inferences/primary/primary_test/p_value` `/inferences/primary/primary_test/p_value_adjusted` `/inferences/primary/primary_test/mean_difference` `/inferences/primary/primary_test/ci_mean_difference` `/inferences/primary/primary_test/effect_size/hedges_g` `/inferences/primary/primary_test/effect_size/ci_hedges_g`
- **primary:descriptive:0** — `/inferences/primary/group_descriptives/0`
- **primary:descriptive:1** — `/inferences/primary/group_descriptives/1`
- **primary:assumptions** — `/inferences/primary/assumptions/normality/0/p_value` `/inferences/primary/assumptions/normality/1/p_value` `/inferences/primary/assumptions/variance_homogeneity/p_value` `/inferences/primary/method_selection`
- **baseline_assoc:association** — `/inferences/baseline_assoc/primary_test/statistic` `/inferences/baseline_assoc/primary_test/ci` `/inferences/baseline_assoc/primary_test/p_value` `/inferences/baseline_assoc/primary_test/p_value_adjusted`
- **baseline_assoc:assumptions** — `/inferences/baseline_assoc/assumptions/normality_x/p_value` `/inferences/baseline_assoc/assumptions/normality_y/p_value` `/inferences/baseline_assoc/method_selection`
- **data_quality:rows** — `/data_quality/rows_raw` `/data_quality/rows_after_deduplication` `/data_quality/rows_removed_as_duplicates` `/data_quality/missing_policy/no_imputation`
- **data_quality:duplicates** — `/data_quality/duplicates/canonical_exact_groups` `/data_quality/duplicates/action` `/data_quality/duplicates/removed_rows`
- **data_quality:outliers** — `/outlier_screen/variables`
- **data_quality:missing** — `/data_quality/missing_summary_after_cleaning`

*报告结束。* ［合成示例，非平台正式测试数据或结果］
