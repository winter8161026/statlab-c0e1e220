# 运行、适配与失败处理

## 1. 启动自检

需要 Python 3.10+。脚本只需要标准库；SciPy 是可选增强（`import scipy` 成功时用于 Shapiro–Wilk、SciPy 精确秩检验、非中心 t），NumPy 不参与运行，不需要 pip 安装或网络。先在任务环境确认入口：

```text
python <skill>/scripts/statlab.py --version
python <skill>/scripts/statlab.py --help
```

不要尝试安装/升级包来改变环境后声称验证过；不要打印或写入任何 API token。若解释器名是 `python3` 或绝对路径，相应替换即可。工作目录/输出路径在评估时按题面 `/input`、`/app/work`、`/app/output`；本地示例先 `cd` 到示例目录/用绝对路径。

## 2. 计划/输入错误（退出码 2）

stderr 是 JSON `{status:error,error_type,error}`。常见原因与修复：

| 错误关键词 | 原因 | 处理 |
|---|---|---|
| `plan needs source` / `path not found` | 没有 source 或 JSON path 不对 | 重跑 `inspect`，复制 `candidate_tables[].path`；真实读 `case_inspection.json`。 |
| `not an unambiguous table` | path 指到对象/文本/元数据，不是 records/columns+rows | 选真正的列表路径，或用 file/inline/sqlite；必要时提取到 work 文件。 |
| `column ... not found` | `variables`/分析引用了不存在列名 | 对照 `columns_profile[].name` 精确大小写；不要凭 memory 猜。 |
| `unsupported analysis kind` | kind 拼错 | 用 SKILL 表中 6 种 kind 小写。 |
| `requires ... outcome/group/predictors` | 必填字段省略 | 补齐，例如 regression 用 `response` 不是 `outcome`。 |
| `method ... requires at least three groups` | 显式 `anova` 给 2 组 | 去掉 method 用 auto 或改 welch_t/student_t/mann_whitney。 |
| `only flags or retains outliers` | 设 action=exclude/winsorize | 改 `action:"flag"`；自动删改 v1 不支持，需另写透明补充分析，不能绕过静默。 |
| `SQLite database not found` / `table ... not found` | 相对路径错或表名错 | 路径相对 **case.json 目录**；`inspect.candidate_files`/SQLite `PRAGMA` 的 `tables_available` 是实际值。 |
| `only read-only SELECT/WITH` | SQL 写语句 | 不改数据库；用 SELECT。 |
| `design matrix is singular` | 预测变量共线/常数 | 删除冗余预测变量（有依据）或改用更合适模型；结果会 testable:false；不要乱加常数/造系数。 |
| `each group needs n>=2` / 全缺失 | 小样本/缺失 | 不造检验；保留描述、缺失/剔除数、写限制，状态 partial/not_testable。 |

修正计划后同输出目录重跑会覆盖该次运行产物（不修改原始 case）；`/app/work` 旧日志不应混入结果。建议保留计划版本。

## 3. 退出码 3 / `partial` / `not_testable` 不是让你换方法

引擎成功写出文件但某分析没有合法 p 或某次分析执行异常 → `status:"partial"`，退出 3。此时：

1. 读 `warnings` 与 `inferences[id].status/notes/error`，确定哪个分析不可检验、为什么（不是引擎整体失败）。
2. 如实向用户说明并保留描述统计、数据质量、其他可完成分析；不要把 `not_testable` 的 result 改写成显著/不显著。
3. 若只是计划笔误（列名/类型/缺失码错），改计划重跑；若是数据/设计不足，不通过调 alpha、换单侧、删组或换检验“制造”p 值。任务明确要求的方法可显式覆盖但要写理由与假设局限。
4. `statlab.py check result.json` 对诚实 partial 仍可能 `valid:true`（如果内部自检都过）；`complete:false`。如果 `self_checks.all_passed:false`，逐项看 `checks[].id/detail`：证据指针未解析通常因手工修改 result 的字段名/漏复制结构，应修输出再检查，不要直接忽略。

## 4. 输入形态特殊

* `case.json` 可能把表格放在深层键或字符串里。`inspect` 的 `fields` / `instruction_like_fields` 显示字符串摘录；`candidate_tables` 只列规则形状；`candidate_files` 只列确实存在文件。没有候选表时**不要放弃/猜 data**：读所有字段和 `task.md`，看是否 CSV/TSV 文本文本、列式对象、SQLite 附件、需 SQL 查询、编码/分隔符错误。可在 `/app/work` 用 Python 读实际文件、写中间 CSV（保留来源、编码、原始哈希），再以 `source.type=file,path=...`。
* CSV 含 BOM/GBK：`file encoding:auto` 会尝试；如自动探测错，显式传 `encoding:"gb18030"` 等并记录用了什么。分隔符 `,`/`;`/`\t`/`|`；错误分隔导致一列可设 `delimiter`。处理后在 `input.source.delimiter/encoding` 有记录。
* SQLite 有多张表/视图：先读 `inspect.candidate_files`，运行 `sqlite3` 只读查 `SELECT name,sql FROM sqlite_master`，选真正数据表。`storage_class_audit` 里一个“数值列”可能 text + null + real 混合；清洗按计划转 numeric，`change_log.jsonl` 保留每个字符串→float 记录和原值。不要把 SQLite 导出看成“本来就干净数值”。
* 重复/缺失码：只有题面/字典明确说 `-999`/`<LOD`/`未检测` 是什么，才写入 missing_codes；`0` 必须保留为 0。若任务要求“删除重复”，先确认主键/全字段语义：`drop_key` 需真实主键；模糊“同一样本近似重复”不能冒充完全相等，需人工/领域规则并说明未做自动实体消歧。
* 单位/数据库字段：`source` 是 SQLite 时报告原始 `storage_class_audit` 和规范化日志；单位未知不能假定 `μg=mg`。如果题面给换算因子用 `unit_conversions`，不要自己发明密度/分子量；需要跨单位/温度换算并没给依据时列为人工确认。
* 配对长表：先按 `subject_id`+测量次序/条件 pivot 成 `before/after` 宽表；检查每 id 恰两行、无重复/冲突。pivot 后行数变化要在补充说明与 `data_quality`/计划注记里报告；不要在未确认配对时使用 `paired`。
* 多组分类水平顺序：`levels` 按任务/字典顺序；没有参考时明确“所有两两比较”而非假设某个是 placebo。成对方向与标签见 comparisons。

## 5. 解释/合同/输出常见问题

* `contract_alignment.missing_top_level_fields` 非空：先读原文，若只是任务用词不同，把已有结果字段映射到合同字段名并写 `field_mapping`；若是真正问题本引擎未算，补充计算或如实 partial。不要删除原 evidence 字段，避免 claims 指针失效。改完重新 `check`。
* 若用户指定额外字段/图型，可另写 `/app/output/supplementary.json` 或在 result 加 `supplementary` 节点并保持原始 `claims`；报告补充代码位置/输入哈希/假设/结果。不要伪造模型分数、软件可用性或已运行对照。
* 自检 `claim_evidence_pointers_resolve` 失败：看 detail 的 claim_id/pointer；通常手工改字段名造成。引擎原始输出全部指针自洽；重跑或修 pointer。
* 报告没有 PNG：SVG 是文本可渲染预览（浏览器打开）；文件是 UTF-8 XML。若平台要求位图再渲染导出，记录派生文件，不删除/替换 SVG。不要为图表安装未知大包或联网上传数据。
* 文件约束（Skill 提交包，不是运行 `/app/output`）：≤50 个 UTF-8 文本文件、单文件≤500 KB、总计≤2 MB、无符号链接；测试/运行产物留 `/app/work` 与 `/app/output`，不要把原始数据或大日志塞回 Skill 目录。正式平台提交动作只由用户/编排方决定；本会话用户明确说“不要提交”。
