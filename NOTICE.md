# NOTICE · 来源、归属与独立实现声明

StatLab v1.1.0（基于 2026-12-20 的 v1.0.0）是为 Agentic Science Playground 题目 `challenge-c0e1e220`（统计分析与结果解读）新写的原创 Skill。它不复用、不改编其它比赛的基线 Skill 代码或数据；没有复制第三方源码、图片、模板或受限数据。

## 第三方依赖

* **运行**：Python 3.10+ 标准库。仅此即可运行内置后备路径；不需要联网。
* **可选增强**：如果评测环境已安装 SciPy，代码会调用 `scipy.stats` 的 Shapiro–Wilk/精确检验/非中心 t 等；SciPy 按 BSD-3-Clause 许可，本包**不分发** SciPy 轮子、源码或库文件。无 SciPy 时按 [`references/methods.md`](references/methods.md) 的后备运行，并在结果中记录实际版本/后端，不假称使用了不存在的包。
* **本地验证才用到**：在作者本机验证时临时用了 SciPy 1.18.1（官方 PyPI wheel；仅测试交叉核对，不在本提交包内），以及评测 Python 自带的 NumPy 2.3.5 做 OLS 对照；它们不是提交资源，也不是运行必需安装步骤。测试不依赖作者个人路径进入正式 Skill 行为。

## 方法的公开学术来源（标准方法，未复制论文文本/代码）

StatLab 的数值实现从数学定义/公开统计公式独立编写，并由合成测试和（若本地有）SciPy 对照校验。方法归属示例（完整公式口径见 `references/methods.md`）：

* Shapiro, S. S. & Wilk, M. B. (1965). An analysis of variance test for normality. *Biometrika* 52(3–4), 591–611. Weiss/ D'Agostino for larger n; Jarque, C. M. & Bera, A. K. (1980). Efficient tests for normality, homoscedasticity and serial independence of regression residuals. *Economics Letters* 6, 255–259（纯 Python 后备）.
* Levene, H. (1960). Robust tests for equality of variances; Brown, M. B. & Forsythe, A. B. (1974). Robust tests for the equality of variances. *JASA* 69, 364–367.
* Student (1908); Welch, B. L. (1947). The generalization of "Student's" problem when several different population variances are involved. *Biometrika* 34, 28–35; Welch (1951) for heteroscedastic one-way ANOVA.
* Mann, H. B. & Whitney, D. R. (1947). On a test of whether one of two random variables is stochastically larger than the other. *Annals of Mathematical Statistics* 18, 50–60; Wilcoxon, F. (1945). Individual comparisons by ranking methods. *Biometrics Bulletin* 1, 80–83.
* Kruskal, W. H. & Wallis, W. A. (1952). Use of ranks in one-criterion variance analysis. *JASA* 47, 583–621.
* Hedges, L. V. (1981). Distribution theory for Glass's estimator of effect size and related estimators. *Journal of Educational Statistics* 6, 107–128; Hedges & Olkin (1985). *Statistical Methods for Meta-Analysis*.（Hedges' g 小样本校正、d_z 非中心 t CI 的标准依据）.
* Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics* 6, 65–70; Benjamini, Y. & Hochberg, Y. (1995). Controlling the false discovery rate. *JRSS-B* 57, 289–300.
* Pearson, K. (1895/1896); Spearman, C. (1904). The proof and measurement of association between two things. *American Journal of Psychology* 15, 72–101; Kendall, M. G. (1938). A new measure of rank correlation. *Biometrika* 30, 81–93; Fisher, R. A. (1915/1921) z 变换的方差（CI 按标准近似）.
* Fisher, R. A. (1922/1935) 精确列联检验; Yates, F. (1934). Contingency tables involving small numbers and the χ² test. *JRSS Suppl.* 1, 217–235; Cramér, H. (1946). *Mathematical Methods of Statistics*; Woolf, B. (1955). On estimating the relation between blood group and disease. *Annals of Human Genetics* 19, 251–253; Haldane, J. B. S. & Anscombe, F. J. (1956) 零格校正.
* Breusch, T. S. & Pagan, A. R. (1979). A simple test for heteroscedasticity and random coefficient variation. *Econometrica* 47, 1287–1294; Cook, R. D. (1977). Detection of influential observation in linear regression. *Technometrics* 19, 15–18; 经典 OLS/t 区间/VIF 为通用标准教材方法.
* SVG 输出按 W3C SVG 1.1 标准由本作品自己写字符串生成，无外部绘图库、无远程资源、无追踪。未内嵌任何第三方字体文件（font-family 仅为本地可用字体名回退）。

## 数据与示例

* 本包**不包含**组织方 UCI Concrete / Iris / Wine 正式案例快照、隐藏数据、白板或预先写好的答案；平台提供的案例输入由评估时原样读取。
* `examples/minimal_case.json` 与 `scripts/selftest.py` 中的数据均为本作品自行生成的合成数值，显著标注“示例/非正式案例/自测”；不是实验结果、外部数据库导出或正式评分依据。
* 报告中的案例名称/变量若来自运行时用户输入，其权利属于相应数据提供者；本包只在运行时处理，不随包分发原始数据。

## 生成与责任

* 作者：StatLab contributors（本提交包的模型/会话贡献者）。
* 若发现公式/数值/文档错误，应作为可复现 issue 记录输入、计划、版本、后端与期望/实际；不要静默修改已报告结果。v1.1.0 是当前交付版本，变更记录见 `CHANGELOG.md`。
* 公开仓库：https://github.com/winter8161026/statlab-c0e1e220（2026-12-25 在用户授权下创建并推送；以未登录访问验证了仓库页与 `SKILL.md` 可读）。`GITHUB_URL.txt` 指向该仓库与 `SKILL.md`；是否获得公开链接附加分由平台判定。
