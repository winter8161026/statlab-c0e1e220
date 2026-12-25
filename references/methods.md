# StatLab 统计方法、公式与实现口径（v1.1.0）

本文件记录 `scripts/statlab/` 的实际计算口径。结果是**观察样本**上的统计证据，不是因果证明或临床决策。所有方法的名称、样本量、自由度、p 值、效应量与 CI 都写入 `result.json`，可按 JSON Pointer 核对。合成验证见 [`validation.md`](validation.md)。

## 1. 数据质量与清洗口径

* **行标识**：加载后的原始数据行从 1 开始编号（不含表头）；`source_row_id` 在所有日志、异常标记和分析中保持一致。删行不重编号。
* **缺失**：只转换 JSON null、保守标准 NA 词（`""`, `NA`, `N/A`, `NAN`, `NULL`, `NONE`, `MISSING`, `#N/A`）及计划声明的码（全局或逐变量）。缺失不做任何插补。数值无效/解析失败变成缺失，同时保留 raw 并逐格记录。原始值不被覆盖。
* **数值解析**：NFKC、去首尾空白、Unicode 负号/短横规范；支持有限浮点的十进制和 `e/E` 科学计数法、千分位/小数逗号规则；不猜测任意附加单位。非有限值转缺失并记录。
* **单位转换**：仅计划明确声明时 `新 = 原 × factor + offset`；每次转换逐格日志 `unit_conversion`，并保存 from/to 单位、因子、公式。否则保持原单位，即使不同列单位看起来相似也不混算。
* **规范化重复**：对清洗后的全部字段，以数值按 17 位有效数字（-0=+0）与字符串精确匹配生成规范键。`flag` 只检测；`drop_exact` 保留每组首行（或尾行）；`drop_key` 用声明的主键。原始精确重复与规范重复分开报告。`n=1` 的一组不是重复。
* **极端值标记**：对计划中每个数值列：Tukey 栅栏 `Q1−k·IQR, Q3+k·IQR`（默认 k=1.5）；修正 z `0.6745(x−median)/MAD` 绝对值>3.5（MAD=0 则不改用 IQR 判断）。两个结果都保留。**不自动删改**；`method:"iqr"` 或 `"mad"` 只决定分组比较的排除敏感性采用哪套标记。被标记 ≠ 数据错误，不应因为“异常”而默认删真实高值/低值。

## 2. 描述统计与分布形状

对每个数值变量（非缺失观测，原始/声明单位）：`n`、缺失数、均值、样本 SD（ddof=1）、SE=SD/√n、均值 95% t CI `mean ± t_{n−1,0.975}·SE`、min、Q1、中位数、Q3、max、IQR、range、CV=SD/mean（mean≠0）、偏度、超额峰度。分位数用 R type-7（NumPy/pandas 默认）：排序后 `h=(n−1)q`，线性插值。偏度/峰度为偏差校正样本矩。分类变量只报频数和百分比，不把编码当连续量。`n=0` 返回 n=0，不制造均值或检验。

## 3. 假设检查与方法门控（多组为 `auto_assumption_gate_v2`，其余为 `auto_assumption_gate_v1`）

**正态性**：SciPy 可用且 `3≤n≤5000`：Shapiro–Wilk W 与 p；`n>5000`：D'Agostino–Pearson K²。无 SciPy：对 `n≥20` 用 Jarque–Bera `JB=n/6[S²+(K_excess)²/4] ~ χ²(2)`；更小的 n 无法检验，记 `normal_at_alpha:null` 并保守走非参数路线。零方差组不宣称正态。以 `normality_alpha`（默认 .05）判断。

**方差齐性**：对各组 `|x−组中位数|` 做 one-way ANOVA 的 Brown–Forsythe Levene F；`df1=k−1, df2=n−k`，以 `variance_alpha` 判断。它同样受功效影响。

**门控规则（不按结果 p 值选择）**：

1. **两个独立组**：两组正态性均通过 (`normal_at_alpha is True`) 且 Levene 不拒绝方差齐、组样本量比≤4 → Student 合并方差 t；两组正态但方差齐被拒或样本量比>4 → Welch t；其他 → Mann–Whitney U（Wilcoxon 秩和）。`method` 显式覆盖时用指定方法，同时仍报告假设与替代敏感性，并在结果 `method_selection.policy` 标 `explicit_method_override`、理由记“明确指定”。方向由 `levels` 前组减后组。
2. **≥3 个独立组**（门控 v2，预先固定，同时看假设与设计）：
   * 全部正态且方差齐 → one-way ANOVA。
   * 全部正态但方差不齐：各组样本量近似平衡（`max n / min n ≤ options.balance_ratio_threshold`，默认 1.5）→ 仍以 one-way ANOVA 为主检验，理由是平衡设计下 F 检验对异方差稳健（Box 1953；各组 n 相等时实际显著性水平偏离名义水平很小）；不平衡 → Welch ANOVA。
   * 至少一组非正态：设计平衡且每组 `min n ≥ options.large_sample_min_n`（默认 30）→ 以 one-way ANOVA 为主检验（组均值抽样分布依中心极限定理近似正态，F 检验稳健），非正态性仍记录在假设表；否则（非正态小样本或不平衡）→ Kruskal–Wallis H。题面所批评的误用是“非正态的小样本套参数方法”，本规则把小样本保留在秩检验路线上。
   * `assumptions.design_balance` 记录各组 n、`max_min_ratio`、阈值、`balanced`、`min_n`、`large_sample`；`method_selection.selection_rule` 给出完整规则文本。每条路线都同时计算另两种 omnibus 方法作为敏感性（`alternative_*`），不因敏感性 p 更小而改主检验。
   * 每组至少 2 个观测才进行多组推断，否则 `not_testable`。默认对非空水平两两 posthoc：参数主路线用成对 Welch t、秩主路线用成对 Mann–Whitney，族内 Holm（同时存 BH）。参数路线另计算 **Tukey–Kramer HSD**（`scipy.stats.tukey_hsd`，控制全部成对比较的族错误率）作为常规事后对照，写入 `posthoc.tukey_hsd` 与每个比较的 `p_value_tukey_hsd`；无 SciPy 时如实标 `available:false`，不伪造。
3. **相关**：x、y 各自正态均通过 → Pearson；否则 Spearman。显式 `method` 可覆盖；仍给替代相关敏感性。门控选 Spearman 时，`companion_conventional` 并列给出 Pearson r、p 与 Fisher z CI（常规参考口径），报告与声明中同时呈现，主检验不变。
4. **单样本/配对**：单样本对数值（配对对差值）做正态性筛查，通过→t/配对 t；否则 Wilcoxon 符号秩。配对按行，差=第一列−第二列。
5. 所有自动路线都同时算另外两种主要替代方法（两组/多组）。不因敏感性 p 更小改主检验。

阈值规则的局限：正态性检验不显著不代表正态；小 n 功效低，大 n 对微小偏离敏感。自动门控是透明、预注册式工程启发，不是假设成立的科学证明。主结果若在替代方法或排除极端值后改变显著性，报告必须称为“依赖假设/不稳健”。

## 4. 两独立组推断与效应量

设组 A（第一水平，n₁，均值 x̄₁，样本方差 s₁²）与 B（n₂），差值恒 `Δ = x̄₁ − x̄₂`。

* **Student 合并方差 t**：`df=n₁+n₂−2`，`s_p²=[(n₁−1)s₁²+(n₂−1)s₂²]/df`，`SE=s_p√(1/n₁+1/n₂)`，`t=Δ/SE`。CI `Δ±t_{df,1−α/2}·SE`。支持右侧/左侧备择。
* **Welch t**：`SE=√(s₁²/n₁+s₂²/n₂)`；分母自由度 `df=(s₁²/n₁+s₂²/n₂)² / [(s₁²/n₁)²/(n₁−1)+(s₂²/n₂)²/(n₂−1)]`；`t=Δ/SE`，CI 用 Welch–Satterthwaite t 分位。零方差（SE=0）记不可检验，不造 p。
* **Hedges' g**（两个 t 路线与大小样本都用）：`s_p=√s_p²`，`d=Δ/s_p`；小样本校正 `J=Γ(df/2)/[√(df/2)Γ((df−1)/2)]`（实现用 lgamma 等价式），`g=J·d`。区间：将观测合并 t 统计 `d_hat·√(n₁n₂/(n₁+n₂))` 视为 `noncentral t(df, ncp=d·√(n₁n₂/(n₁+n₂)))`，数值反解 ncp 的 95% 置信界，再除 √neff、乘 J 得 g 区间（`noncentral_t_inversion(95%)`）；SciPy 不可用时用大样本方差近似并在 `ci_method` 记 `normal_approximation_fallback`。**正号=前组较高；Welch 路线下 g 仍用合并 SD（描述性标准化，区间基于等方差非中心 t 近似；Welch 的均值差 CI 才是主区间）**。同时保存 Cohen's d。
* **Mann–Whitney U**：混合排序（平均秩处理平局），`U₁=R₁−n₁(n₁+1)/2`，`U₂=n₁n₂−U₁`，报告对称 U=min；`U₁` 用于方向。`A=P(X₁>X₂)+0.5P(平局)=U₁/(n₁n₂)`，`rank_biserial=2A−1=(U₁−U₂)/(n₁n₂)`。p 值：SciPy `mannwhitneyu(method="auto")`（无平局小样本用精确分布，否则带平局校正和连续性的渐近）；无 SciPy 时小样本无平局用精确 U 动态规划（回溯计数），否则 tie 校正正态近似。CI：组内有放回重抽样 B 次的 percentile bootstrap rank-biserial（配对每侧独立抽）。**这是分布/秩口径，不是均值差估计；区间与 p 基于不同参照分布，小样本/低 B 时可能边缘不一致，应报告两者而不是隐去。**
* 敏感性：另两种检验、标记极端值的观测排除后重算（如果留有 n≥2）、精确重复组每组保留首行后重算（`one_row_per_exact_duplicate_group`，仅主分析允许重复保留时）。所有均为 `sensitivity_not_primary`，不替换主 p。

## 5. 多组 omnibus、效应量与 posthoc

设 k 组，n=Σnᵢ，x̄ᵢ、x̄。

* **One-way ANOVA**：`SSB=Σnᵢ(x̄ᵢ−x̄)²`，`SSW=ΣᵢΣⱼ(xᵢⱼ−x̄ᵢ)²`，`SST=SSB+SSW`；`F=[SSB/(k−1)]/[SSW/(n−k)] ~ F(k−1,n−k)`。效应：`η²=SSB/SST`；`ω²=(SSB−(k−1)MSW)/(SST+MSW)`；`ε²=max(0,(SSB−(k−1)MSW)/SST)`。零组内方差记参数检验不可用。
* **Welch ANOVA**：`wᵢ=nᵢ/sᵢ²`，`x̄_w=Σwᵢx̄ᵢ/Σwᵢ`，`λ=Σ[(1−wᵢ/W)²/(nᵢ−1)]`，`F_w=[Σwᵢ(x̄ᵢ−x̄_w)²/(k−1)]/[1+2(k−2)/(k²−1)·λ]`，`df1=k−1`，`df2=(k²−1)/(3λ)`；效应报 `eta_squared_effect=SSB/SST` 并给分层 bootstrap CI。需要每组 n≥2、方差>0。
* **Kruskal–Wallis H**：混合平均秩；`H=12/[n(n+1)]ΣRᵢ²/nᵢ−3(n+1)`，平局校正除以 `1−Σ(t³−t)/(n³−n)`，近似 `χ²(k−1)`。效应 `ε²_rank=max(0,(H−k+1)/(n−k))`（秩口径；已明确命名，不当经典方差解释率）。同时保存 scipy 的 H/p 供核对。
* **η²/Welch η² 与秩 ε² 的 95% CI**：组内分层有放回重抽样 B 次（每层保持原 nᵢ），每次计算同一统计量，取 2.5/97.5 百分位。不保证覆盖点估计（百分位 bootstrap 可有偏），记录方法/B/种子。
* **Posthoc**（默认全部非空水平两两）：参数路线用**两侧 Welch t**（即使 omnibus 是 classical ANOVA；比 Tukey HSD 更不要求方差齐），报未校正均值差及 Welch CI、Hedges' g 及 CI、原始 p、Holm 与 BH。Kruskal 路线用成对 **Mann–Whitney**，报 U、秩双列相关及 bootstrap CI、概率优势、原始 p、Holm/BH。**Holm** 是该 `<id>:pairwise` 检验族内的主校正；BH 仅同时存储。成对比较为计划内跟随检验；若 omnibus 不显著需谨慎、不可挑单个显著对比。未给 Games–Howell/Tukey/Dunn 的特有 q 分布值，绝不把 Welch 成对说成 Tukey。

## 6. 单样本与配对

* **单样本 t**：`t=(x̄−μ₀)/(s/√n)`，df=n−1，CI `x̄±t_{n−1,1−α/2}s/√n`。效应 `d_z=(x̄−μ₀)/s`，非中心 t 反解 `ncp=d_z·√n` 得 d_z CI。
* **配对 t**：dᵢ=前−后；`t=d̄/(s_d/√n)`，df=n−1，均值差 CI 同理；`d_z=d̄/s_d`，非中心 t ncp=d_z√n 区间。逐列描述在 `descriptive_of_differences`，还报告配对差的分布。
* **Wilcoxon 符号秩**（单样本针对 x−μ₀；配对针对差值）：精确零差剔除并报个数；对 |d| 平均秩求 W⁺、W⁻；匹配对秩双列相关 `(W⁺−W⁻)/(W⁺+W⁻)`。SciPy 可用时用 `scipy.stats.wilcoxon`（zero_method=wilcox，不连续性校正）取 p；否则带 tie 方差校正的正态近似。v1 不提供 Hodges–Lehmann 中位差 CI（明确记 null 并说明）；不编造一个 CI。

## 7. 相关

* **Pearson r**：`r=Σ(x−x̄)(y−ȳ)/√[Σ(x−x̄)²Σ(y−ȳ)²]`；`t=r√[(n−2)/(1−r²)]~t_{n−2}`。95% CI：Fisher z=`atanh r`，SE=`1/√(n−3)`，反变换 `tanh(z±z_{1−α/2}SE)`（n=3时无）。`r²` 为样本内线性可解释方差比例；不是因果或预测外泛化。
* **Spearman ρ**：两变量各自平均秩后的 Pearson；p 用 `t=ρ√[(n−2)/(1−ρ²)]~t_{n−2}`；CI 用成对观测的 percentile bootstrap（seed 固定，B 次）；r² 只作秩关联数学量。秩平局不额外校正，故报告为 Spearman ρ 及所用 p 近似。
* **Kendall τ-b**：O(n²) 逐对 concordant−discordant，分母 √[(C+D+T_x)(C+D+T_y)]；p 用 `z=τ/√[2(2n+5)/(9n(n−1))]` 两侧近似。无 CI，标 null。用于敏感性，不作为默认主方法。
* 成对完整观测 n<3 / 一方零方差 → `not_testable`。正态筛查只用于自动 Pearson/Spearman 路径；线性/单调关系和混杂需读散点与设计。观察性相关不控制混杂。

## 8. 列联表

`Oᵢⱼ` 计数，`n` 总数，行/列边际固定，`Eᵢⱼ=rᵢcⱼ/n`，`χ²=Σ(O−E)²/E`（仅 E>0），df=(r−1)(c−1)。

* **2×2**：最小期望<5 → **Fisher 精确两侧**：固定边际的超几何分布，两侧 p=Σ_{P(x)≤P(obs)}P(x)（P 用 `math.comb` 精确比）；不用卡方近似。最小期望≥5 → **Pearson χ² 带 Yates 连续性校正**：`Σ(max(0,|O−E|−0.5)²/E)`，df=1；同时存未校正 χ² 与 p 作为敏感性。不推荐在小样本复用 Yates。
* **>2×2**：若所有 E≥1 且 E<5 的格≤20% → Pearson χ² 渐近 p=Q(χ²,df)。否则 → **Monte-Carlo 置换**：保持行边际，随机置换列标签（因此列边际也保持），重算 χ²，`p=(#(χ²_sim≥χ²_obs)+1)/(B+1)`，B≥4999（seed 固定）；明确记该近似假设不满足。没有把无效渐近 p 当有效。
* **Cramér's V** `√[χ²/(n(min(r,c)−1))]`（用未校正 Pearson χ²）；95% CI：从观测列联表按多项分布重抽计数 n 次、重算 V 的 percentile bootstrap（`multinomial_percentile_bootstrap`）。2×2 V=绝对 phi，无方向。
* **OR（仅2×2）**：`OR=ad/(bc)`（a,b/c,d 按表行列顺序）；若任何格为 0，四个格各 +0.5（Haldane–Anscombe，明确 flag）。Woolf 对数 OR SE=`√(1/a+1/b+1/c+1/d)`，CI=`exp(logOR±z_{1−α/2}SE)`（校正与否用对应格计数）。另有行1/行2条件概率和风险差。OR>1 表示第一行中第一列优势更高；不能读作风险比或因果。

## 9. OLS 线性回归

设计矩阵 X（首列截距 1），`β̂=(XᵀX)⁻¹Xᵀy`；`ŷ=Xβ̂`，`e=y−ŷ`，`SSE=Σe²`，`SST=Σ(y−ȳ)²`，`SSR=SST−SSE`；`df_res=n−p`（p=预测变量数+1），`MSE=SSE/df_res`，`SE(βⱼ)=√[MSE·(XᵀX)⁻¹_{jj}]`，`tⱼ=β̂ⱼ/SE`，df=df_res，CI=`β̂ⱼ±t_{df_res,1−α/2}SE`。整体 `F=(SSR/k)/(SSE/df_res)~F(k,df_res)`，k 为斜率数；`R²=SSR/SST`，`AdjR²=1−(1−R²)(n−1)/(n−p)`，Cohen `f²=R²/(1−R²)`，RMSE=√MSE；标准化 βⱼ=β̂ⱼ·SD(xⱼ)/SD(y)。

诊断（全部筛查、**不自动删观测**）：残差正态性（同 §3，结果在 residual_normality）；Breusch–Pagan：e² 对原设计 X 回归得 R²_aux，`LM=n·R²_aux ~ χ²(k)`；VIF=1/(1−R²ⱼ)，R²ⱼ 是第 j 个预测变量对其余+截距的回归；杠杆 `hᵢ=xᵢᵀ(XᵀX)⁻¹xᵢ`，高杠杆行号 hᵢ>2p/n；Cook 距离 `Dᵢ=eᵢ²/(p·MSE)·hᵢ/(1−hᵢ)²`，行号 Dᵢ>4/n。完美拟合/零 MSE 不对 F/t 造假；奇异/共线设计 `testable:false` 并写原因。

OLS 假设线性于参数、独立观测、同方差、残差（大样本近似）正态；观察性条件系数不是因果效应，不做预测区间/样本外性能承诺。非截距系数的 Holm/BH 值是辅助的多重性透明输出，不改变标准 OLS 表；主契约报告原始系数 p 和校正 p 都列明。无稳健 HC3/加权/交互/样条/非线性/工具变量/因果识别。

## 10. 多重比较

对每个显式共享 `family` 的主要检验族及每个多组 posthoc 族，收集所有非空 p（m 个）：

* **Holm step-down**：升序 p₍₁₎≤…≤p₍ₘ₎；`p_Holm_(i)=max_{j≤i} min(1,(m−j+1)p_(j))`。
* **Benjamini–Hochberg**：升序；`q_(i)=min_{j≥i} min(1,m p_(j)/j)`。
* 计划主判定 `p_value_adjusted` 默认=Holm；`bh` 可设为主但应视为探索性 FDR（除非协议预先如此）；`none` 保留 raw。m=1 两法均等于 raw，族注说明“单检验族不产生跨分析校正”。只有同 `family` 的分析互相校正；不要为了显著把次要并入/拆出 family。所有结果 `multiple_comparisons` 记录成员/原始 p/两调整 p/主调整/显著性。

## 11. 软件与可复现性

* 引擎纯 Python 3.10+（实际环境 Python 3.12.14 测试）；NumPy 仅测试时用于 OLS 交叉检查，运行时不强依赖；SciPy 存在时用于 Shapiro–Wilk、小样本精确 MW、Wilcoxon、非中心 t 反演。无 SciPy 的后备在本文和 `result.json.software/statistical_backend` 与各检验 `test_variant/backend` 记录；不声称运行了不存在的 SciPy。
* 随机性只用 bootstrap/置换的确定性 `random.Random(seed)`；同输入/计划/后端/版本给同统计数字。输出 `result.json` 中不写运行时钟时间；`manifest.json` 存最终文件哈希。
* 产物中的 p、效应、CI、假设、原始/清洗哈希、行号、代码入口、计划 SHA-256、软件版本均可定位。`claims[*].evidence_pointers` 经自检解析；报告文本由同一结果字段格式化（浮点显示四舍五入，实际值以 result.json 高精度为准）。
