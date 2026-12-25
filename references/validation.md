# 本地合成验证记录（不是官方隐藏案例得分）

**重要声明**：以下全部是作者本地对 StatLab v1.1.0 的合成数据自测和数值交叉核对。v1.1.0 **没有提交**，没有官方 attempt 或分数；v1.0.0 的官方成绩为 69.6667/100（attempt 171448，2026-12-20），与本页的本地数字无关。没有运行/读取组织方三个固定隐藏案例的参考答案。这些数字只说明本地实现的数值/流程一致性，**不是**平台最终评分。

机器可读摘要：[`validation_report.json`](validation_report.json)。测试脚本：[`../scripts/selftest.py`](../scripts/selftest.py)。日期：2026-12-25（Asia/Shanghai）。

## 1. 环境

* Windows 11；Python 3.12.14；NumPy 2.3.5（随验证 Python 提供，仅用于可选的 OLS 对照）。
* 纯 Python 后备运行：当前 Python 无 SciPy（`statlab.numeric.SCIPY_VERSION is None`）。
* SciPy 交叉验证运行：在**工作临时目录**使用官方 wheel `scipy-1.18.1`，仅加入本地测试 `PYTHONPATH`；**没有放入 Skill 提交包**。Skill 运行不需要该目录；在平台环境若已有 SciPy，会自动利用并记录实际版本。
* 自测脚本会把标准输出重配置为 UTF-8，避免 Windows 传统代码页（如 GBK）控制台在打印 Unicode 负号时中断。
* 所有测试输出在可写工作目录；`--tmp` 指向的专用合成临时目录由测试脚本清理/重建；Skill 包不含测试输出或正式输入数据。

## 2. 最终运行结果

| 运行 | 解释器可发现的 SciPy | 通过 | 失败 | 总检查 | 退出码 |
|---|---:|---:|---:|---:|---:|
| 纯 Python 后备（含数学/清洗/端到端） | 无 | **170** | 0 | 170 | 0 |
| 加本地 SciPy 1.18.1 的完整自测 | 1.18.1 | **225** | 0 | 225 | 0 |

注：两项总数不同是因为纯 Python 模式会明确 SKIP 仅对 SciPy Shapiro 路径适用的参数路线 fixtures、SciPy 独立交叉验证与 NumPy OLS 对照，并把 Tukey 对照记为 `available:false`；这些不是失败。两种模式的断言都来自同一自测脚本。

执行入口（用你的 Python 替换 `python`；`--tmp` 必须是可写专用目录）：

```text
python scripts/selftest.py --tmp <writable-dir>/statlab-selftest --report <writable-dir>/report.json
```

## 3. 验证了什么

### 3.1 数值正确性 / 可手算恒等式

* 标准正态/t/F/χ² 分位/尾概率：t 临界值 df=1,2,10,30,100；χ² 常用 .95 临界；F 临界；不完全 beta `I_0.4(2,3)=0.5248`；p/分位往返在容差内。与 SciPy 1.18.1 的 `t.sf/t.ppf/chi2.sf/f.sf` 在 10^-9～10^-10 内一致。
* 描述统计：R type-7 分位、样本 SD ddof=1、均值 CI 包含均值、对称数据偏度 0、平均秩及 tie 记录。
* 两样本：Student/Welch t 统计量与 SciPy 一致；Welch 自由度手算一致；Hedges g=d×J 且 |g|<|d|；非中心 t 反演得到有序区间。
* 方差分析：两组时 ANOVA `F=t²`；Welch ANOVA F=t_W²（两组）；手算三组 → F=27, η²=0.9；与 SciPy 一致。
* 秩检验：Mann–Whitney 精确两侧 p=0.1；Wilcoxon W⁺=15；Levene–Brown–Forsythe、Kruskal 与 SciPy 一致。
* 相关/列联：Pearson/Spearman 与 SciPy 一致；Fisher 精确“女士品茶”p=34/70；Cramér's V=1/3。
* 多重性：手算 Holm 与 BH；调整满足 ≥raw 与 [0,1]；共享 family=2 时实际端到端结果成族。
* OLS：斜率/截距与公式及 NumPy `lstsq` 一致；R²=Pearson²；整体 F=t²。
* 清洗数学：`"1,234.5"`→1234.5、`"1.234,56"`→1.234.56 口径、Unicode 负号、科学计数、`"0"` 保留、`"12 mg"` 不解析并记录；哨兵 -999→缺失；不插补。

### 3.2 门控 v2 与常规对照（v1.1.0 新增）

* **平衡异方差正态三组**（30/30/30，SD 1/2.5/4）：Shapiro 三组通过、Levene 拒绝 → 以经典 ANOVA 为主检验（`auto_assumption_gate_v2`），`design_balance.balanced=true`，Welch ANOVA 在敏感性表；F 与 `scipy.stats.f_oneway` 一致到 1e-9。
* **不平衡正态三组**（20/50/80）：方差不齐且不平衡 → Welch ANOVA 为主检验，`balanced=false`。
* **非正态但大样本平衡三组**（40/40/40，对数正态）：正态筛查未通过、`large_sample=true` → 经典 ANOVA 为主检验，Kruskal–Wallis 在敏感性表。
* **非正态小样本**：smoke 案例按规则路由（含大样本分支的断言），与门控公式一致。
* **Tukey–Kramer 对照**：参数路线下 `posthoc.tukey_hsd.available=true`，三对 p 与 `scipy.stats.tukey_hsd` 一致到 1e-12，并挂到每个成对比较的 `p_value_tukey_hsd`；无 SciPy 时 `available=false` 且 Holm 成对族仍完整；秩路线按设计不附 Tukey。
* **Pearson 线性对照**：相关主检验为 Spearman 时，`companion_conventional` 含 Pearson r/p/Fisher CI，并进入声明文本；主检验为 Pearson 时不生成对照块。
* **报告自由度**：F 检验在报告中同时给出 df1 与 df2。

### 3.3 合同对齐回归（v1.1.0 修复）

* v1.0.0 在 `make_figures`/`attach_interpretation_and_report`/`finalize_result` 之前计算 `contract_alignment`，会把随后补入的 `summary`、`figures`、`interpretation`、`self_checks` 误报为缺失。v1.1.0 在写出 `result.json` 前重算；端到端断言 `missing_top_level_fields == []`、关键字段不在 `present_but_empty_fields`。
* JSON-Schema 式合同（`output_contract.schema.required`）被识别为候选字段。

### 3.4 `draft-plan`（v1.1.0 新增）

* 对真实 case 机械标注列类型、提议主分析、标记 `draft:true`；生成的计划不做修改直接 `run` 得到 `complete`、自检全过。多表/SQLite/非内嵌输入时如实报错并提示手写 `source`。

### 3.5 端到端合成病例

* **JSON 三组 smoke**：98 行含 `NA`、声明 `-999`、重复与 3 组；主分析与门控一致；敏感性、去重敏感性存在；多组 posthoc 3 个对比、Holm≥raw；相关与 OLS 产出；合同字段齐全；4 张 SVG；报告含限制与全部 claim id；自检全过；重复运行确定。
* **SQLite**：`score` 列原始为 TEXT，`storage_class_audit` 全 text；读入后逐格转 float 并记录；`-999`/`NA` 为缺失，`"0"` 保留 0；只读连接，`DELETE` 被拒绝。
* **CSV（UTF-8 BOM）+ 配对**、**单样本**、**全列缺失→诚实 partial**、**仅描述**、**参数两独立组路线（Student/Welch）**、**显式方法覆盖**、**共享 family**：均通过。

### 3.6 哪些只是设计机制、不是本地量化结果

* “质量/效率相对基础 Agent 提升”是平台固定案例公平对照要评价的。本包**没有做**模型调用对照，v1.1.0 也没有平台分数；因此只声明可审查的机制，不报提升百分比。
* 本地耗时（总计约 1–1.5 秒）只是脚本计算时间，不包含模型推理/工具往返/平台调度。

## 4. 明确未验证 / 限制

* v1.1.0 未提交，没有官方分数；官方分维度明细对作者不可见（评分日志仅题目所有者可读）。
* 组织方三个固定案例的正文、数据字典与白板为隐藏评测输入；本包不预置/不猜答案。开发期在公开 UCI Iris/Wine 上的流程重建结果**未随包提供**，以免构成对正式案例的预置答案；Concrete 因原始分发为 .xls 未做重建（OLS 路径与 v1.0.0 相同，已有 NumPy 交叉验证）。
* 没有 Linux 本地运行记录；实现只用 Python 标准库与路径无关 API。
* 门控 v2 的 `balance_ratio_threshold=1.5`、`large_sample_min_n=30` 是预先固定的启发式；敏感性表始终并列另两种方法，结论若随方法变化应在报告中说明。
* 复杂设计（因果识别、复杂抽样/权重、聚类/重复测量模型、生存、稳健回归、交互/样条、等效检验等）不在范围。
* bootstrap B 示例小只用于演示/测试；正式默认 999。
