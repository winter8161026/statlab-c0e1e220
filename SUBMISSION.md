# StatLab 提交说明（challenge-c0e1e220 · 统计分析与结果解读）

> 作品版本 **1.1.0**（v1.0.0 的修订版）。v1.0.0 已于 2026-12-20 提交，平台官方成绩 **69.6667/100**（attempt 171448，`outcome: partial`，`scoreIsFinal: true`）；平台未返回分维度明细。**v1.1.0 尚未提交，没有官方分数**；下文只报告本地合成验证与设计证据，不把自测写成平台成绩。本包不含任何正式案例数据或预置答案、平台原始 trace、凭据或 API token。**公开仓库**：https://github.com/winter8161026/statlab-c0e1e220（入口 `SKILL.md`，见 `GITHUB_URL.txt`；2026-12-25 以未登录访问验证可读）。

## 一、好任务：它解决什么真实问题

科研表格很少“干净且统计口径自明”。同样的数字可能存在：缺失词与真值 0 混用、哨兵 -999 被当观测、重复行让 n 虚增、极端真值被均值污染、三组数据被拿去做两两 t 检验、不检验正态/方差就套参数方法、只报 p 不报效应量与 CI、多组/多终点不校正、p=0.04 被写成“证明有效”、数据库导出数值列实际是 TEXT、单位不明却硬算。这些错误单点看是统计知识，实际工作中需要 Agent **稳定地按同一套可复核协议完成**，而不是每次自由发挥。

题目要求的是可被 Agent 加载的统计分析 Skill：平台用 3 个固定案例比较“基础 Agent”与“加载 Skill 的 Agent”。本作品的“好任务”取景是：把科研分析中高频、可检查、容易静默出错的 5 个环节——**描述统计、推断/假设、效应量与区间、多重性、结果解释与证据链**——做成一个不依赖预制答案、能在任意输入上真实运行的最小 workflow。它不冒称覆盖因果推断/复杂抽样/预测建模等整个统计学。

## 二、好作品：它怎么用、交付了什么

**入口**：`SKILL.md`。Agent 读完真实 `/input/case.json` 与 `task.md` 后：`inspect` → `draft-plan` 生成计划草稿并按题面/字典确认修改 → `run` → 读 `result.json/report.md` → `check` 并按合同补字段，按“结果+边界+产物路径”答复。

**方法主线**（详细公式与口径见 `references/methods.md`，不隐藏任何实现约定）：

* **先读再算、原值可回放**：`statlab.py inspect` 机械定位候选表/文本/文件/合同；计划显式声明 `source`、变量类型/标签/单位（未知不补造）、缺失码、重复规则、是否单位转换。原表快照+规范化 SHA-256；清洗逐格写 `change_log.jsonl`（原值→新值→规则），`cleaned_data.csv` 带 `source_row_id`。不插补；0 不当缺失；`"12 mg"` 不偷偷剥单位；不明单位写“未提供”。
* **计划草稿降低手写出错**（v1.1.0）：`statlab.py draft-plan` 按真实列内容机械标注 `numeric`/`categorical`、指向第一张内嵌候选表、提议一个主分析，并带 `draft:true` 提示必须人工确认；单位一律留空。自测证明草稿不改即可运行到 `complete`。
* **设计感知的假设门控，主检验与常规参考对齐**（v1.1.0，`auto_assumption_gate_v2`）：两组：各组 Shapiro–Wilk（n>5000 用 D'Agostino；无 SciPy 后备 n≥20 Jarque–Bera）+ Brown–Forsythe Levene，均正态且方差齐/平衡→Student；正态不齐/失衡→Welch；否则 Mann–Whitney。≥3 组：正态且方差齐→ANOVA；正态但方差不齐且各组 n 近似平衡（max/min≤1.5）→**经典 ANOVA 为主检验**、Welch ANOVA 并列作敏感性（平衡设计下 F 对异方差稳健）；不平衡→Welch ANOVA；非正态但平衡且每组 min n≥30→经典 ANOVA 为主（CLT）、Kruskal–Wallis 并列作敏感性；非正态小样本或不平衡→Kruskal–Wallis。每条路线同时输出另两种方法的敏感性；不按 p 值换方法。v1.0.0 的门控在平衡异方差数据上会把 Welch 定为主检验、把常规 ANOVA 沉入敏感性表，与通行参考答案的主统计量/自由度不一致；v1.1.0 在不放弃假设检查的前提下把常规方法放回主位。
* **常规事后与线性对照并列**（v1.1.0）：参数路线附 **Tukey–Kramer HSD**（SciPy `tukey_hsd`，无则如实标 unavailable），写入 `posthoc.tukey_hsd` 与每个成对比较的 `p_value_tukey_hsd`；Holm 校正的成对 Welch t 族仍是本 Skill 的校正族。相关门控选 Spearman 时，`companion_conventional` 并列给出 Pearson r、p 与 Fisher z CI，报告与声明同时呈现。
* **效应量与区间绑定结论**：均值差 Welch/Student-CI；Hedges' g 小样本校正（非中心 t 反演 CI；|g|≥3 时附“组内变异极小、以原单位均值差为主”的提示）；秩双列相关/概率优势（bootstrap CI）；ANOVA η²/ω²/ε²（分层 bootstrap CI）；单样本/配对 Cohen's dz+CI；Pearson Fisher-z CI、Spearman bootstrap CI；列联 Cramér's V、OR+Woolf CI；OLS 系数 CI、R²/调整 R²/Cohen f²/RMSE。没有区间的地方明确 null，不编造。
* **多重比较按预设族**：显式共享 `family` 的多个终点一起校正；多组分析所有成对比较自动成 `<id>:pairwise` 族。统一同时存 raw、Holm（默认主判定）、BH；不偷偷合并/拆分族。
* **极端值/重复不静默删**：Tukey 1.5×IQR 与 MAD 修正 z 两套只标记；主分析保留并做排除敏感性。重复先报；只有题面/字典授权才 `drop_exact`/`drop_key`，逐行留痕。
* **真实数据接口**：`case.json` 内嵌表、CSV/TSV/JSON 文件（编码/分隔符探测可覆盖）、SQLite（只读，`table` 或 `SELECT`；记录 schema、库 SHA-256、`storage_class_audit`）。配对为同行宽表，明确差方向。
* **可复核交付**：`result.json` 含 `case_id`、`status`、`data_quality`、`descriptive_statistics`、`assumptions`（含 `design_balance`）、`inferences`、`hypothesis_tests`、`effect_sizes`、`confidence_intervals`、`multiple_comparisons`、`sensitivity_analyses`、`figures`/`plots`、`claims`、`interpretation`、`limitations`、`uncertainty`、`reproducibility`、`software`、`self_checks`、`artifacts`、`contract_alignment` 等。报告里的每个叙述性数字都来自同一结果；每条 claim 有 RFC6901 JSONPointer，由 `check` 重验。F 检验在报告中同时给出 df1 与 df2。
* **合同对齐在最终结果上计算**（v1.1.0 修复）：v1.0.0 在补入 `figures`/`interpretation`/`summary`/`self_checks` 之前计算 `contract_alignment`，会把已存在字段误报为缺失并误导 Agent 重复补写；v1.1.0 在写出 `result.json` 前重算，并识别 JSON-Schema 式合同（`schema.required`/`properties`），另列 `present_but_empty_fields`。
* **图选有依据且真实生成**：组比较=箱线图+抖动原始点+均值菱形+n；相关=散点（仅 Pearson 画参考线）；列联=行条件 100% 堆叠条；OLS=残差-拟合+Q-Q；单样本/配对=直方图。标准库生成确定性 SVG，每图 `alt_text`、selection_rationale、n。
* **文档/示例/自测齐全**：`SKILL.md` 可执行；`references/` 有 plan schema、公式、解读模板、选图、排错、验证；`examples/` 是用 v1.1.0 实跑生成的最小合成示例（明确“非正式案例”）；`scripts/selftest.py` 为合成自测，不携带正式答案。

**适用与不适用**：适用于独立观测的数值/分类表格的描述、两组/多组位置比较、单调/线性关联、列联表关联、OLS 条件关联、单样本/配对宽表；明确不负责因果识别、复杂抽样/聚类、重复测量模型、生存分析、混合模型、加权/稳健 HC3 回归、预测模型验证、等效/非劣效、自动分类编码、自动离群剔除。字段单位未知、缺失机制未知、样本量不足或设计不受支持时按模板写明边界/partial，而不是编造。

## 三、好效果：本地实际验证什么、不能声称什么

**诚实声明**：v1.0.0 的官方成绩为 69.6667/100（attempt 171448，partial），平台只给总分与一句摘要，没有分维度明细；作者据公开题面、本地复现与提交材料推断主要失分点（主检验与常规参考答案偏离、合同对齐误报、增益证据缺位、效率与易用性、分享加分），v1.1.0 针对这些点改进，但**v1.1.0 未提交，无官方分数**，也不能声称改进幅度已被平台验证。本包没有做模型级“基础 Agent vs Skill Agent”对照；平台运行时生成该对照。

**v1.1.0 的针对性改进与本地证据**（合成数据与标准数学参考，详见 `references/validation.md`；不是隐藏题结果）：

* **主检验对齐常规参考**：新增门控 v2 夹具——平衡异方差正态三组以经典 ANOVA 为主，F 与 `scipy.stats.f_oneway` 一致到 1e-9；不平衡三组走 Welch；非正态但平衡且 min n≥40 的三组以 ANOVA 为主并把 Kruskal 列为敏感性；非正态小样本仍走 Kruskal（smoke 案例断言）。Tukey–Kramer p 与 `scipy.stats.tukey_hsd` 逐对一致到 1e-12，并挂到每个成对比较；Spearman 主检验时 Pearson 对照存在且进入声明文本。
* **合同对齐回归测试**：端到端结果中 `missing_top_level_fields == []`、关键字段不在 `present_but_empty_fields`；JSON-Schema 式合同被识别。
* **`draft-plan` 可运行**：机械生成的计划直接 `run` 得到 `complete`、自检全过。
* **数值正确性**（沿用并扩展）：纯 Python 分布函数/检验与本地 SciPy 1.18.1 独立交叉核对；手算恒等式（`F(1,df)=t²`、配对 t=单样本 t、Hedges 校正、Holm/BH 教科书值、type-7 分位、Fisher 精确 p=34/70 等）。
* **端到端合成病例**：JSON 三组含缺失码/真值 0 保留/重复标记/多终点/回归/列联；SQLite TEXT 数值列审计与逐格转换；带 BOM 的 CSV 配对；仅描述；全缺失列→诚实 partial；Student/Welch/非参数各自动路线；显式方法覆盖；共享 family；缺失/重复/极端敏感性。
* **自测结果**：无 SciPy 纯后备 **170/170 通过**；带 SciPy 1.18.1 **225/225 通过**（含独立交叉核对）。两者都是本地合成测试，**不是**官方三案例分数。
* **开发期真实数据重建（未随包提供）**：作者在公开的 UCI Iris/Wine 快照上做过流程重建，v1.1.0 的 ANOVA F/df/p、Tukey p 与 Pearson 对照均与 SciPy 同值；为避免构成对正式案例的预置答案，本包**不包含**任何此类数据、案例文件或结果数字。

**增益机制（可复核，而非已测平台差值）**：把易漏的统计规范做成预设门控与结构化自检，并让主检验与通行参考口径对齐、常规事后/线性对照并列可见。加载本 Skill 的 Agent 被引导执行 `inspect→draft-plan→确认→run→check→合同补全`，不靠临场自由选用方法；每条结论带证据指针。是否相对基础 Agent 实际提升及提升多少，需平台公平对照。

**已知局限**：纯后备正态性用 Jarque–Bera 而非 Shapiro，且无 SciPy 时 Tukey 对照标 unavailable；部分高级设计不支持；bootstrap 为小 B 时 CI 可能与检验略不一致，正式默认 B=999；门控 v2 的平衡阈值 1.5 与大样本阈值 30 是预先固定的启发式，可在计划中调整，敏感性表始终并列另两种方法。公开仓库 https://github.com/winter8161026/statlab-c0e1e220 已于 2026-12-25 在用户授权下创建并推送，并以未登录访问验证了仓库页与 `raw` `SKILL.md` 可读；`GITHUB_URL.txt` 指向该仓库与 `SKILL.md`。是否获得公开链接附加分由平台判定，本说明不预设。
