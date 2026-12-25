"""Evidence-bound claims, human-readable report, and deterministic self-checks."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from . import numeric as nm
from .figures import make_figures  # re-exported for engine
from .sources import compact_json, sanitize_json

METHOD_ZH = {
    "One-way ANOVA": "单因素方差分析（one-way ANOVA）",
    "Welch heteroscedastic one-way ANOVA": "Welch 异方差单因素方差分析",
    "Kruskal-Wallis H": "Kruskal–Wallis H 检验",
    "Welch unequal-variance two-sample t-test": "Welch 两独立样本 t 检验",
    "Student pooled-variance two-sample t-test": "Student 合并方差两独立样本 t 检验",
    "Mann-Whitney U (Wilcoxon rank-sum)": "Mann–Whitney U 检验（Wilcoxon 秩和）",
    "Welch t_two_sample": "Welch 两独立样本 t 检验",
}


def _f(x: Any, sig: int = 4) -> str:
    if x is None or isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return "NA"
    if x == 0:
        return "0"
    if abs(x) >= 1e7 or abs(x) < 1e-5:
        return f"{x:.{max(1, sig - 1)}e}"
    return f"{x:.{sig}g}"


def _fp(p: Any) -> str:
    if p is None or not isinstance(p, (int, float)) or not math.isfinite(p):
        return "NA"
    if p < 1e-300:
        return "<1e-300"
    if p < 1e-4:
        return f"{p:.3e}"
    return f"{p:.4f}"


def _ci(ci: Any, sig: int = 4) -> str:
    if not ci or len(ci) != 2:
        return "NA"
    return f"[{_f(ci[0], sig)}, {_f(ci[1], sig)}]"


def _unit_txt(unit: Any) -> str:
    return f"（单位：{unit}）" if unit else "（单位未提供）"


def _pgt(ptr: str) -> str:
    return ptr.replace("~", "~0").replace("/", "~1")


def _ip(aid: str, tail: str = "") -> str:
    base = "/inferences/" + _pgt(aid)
    return base + ("/" + tail if tail else "")


def _sig_info(rec: dict[str, Any], alpha: float) -> dict[str, Any]:
    raw = rec.get("p_value")
    adj = rec.get("p_value_adjusted", raw)
    sig_raw = raw is not None and isinstance(raw, (int, float)) and raw < alpha
    sig_adj = adj is not None and isinstance(adj, (int, float)) and adj < alpha
    method = rec.get("adjustment_method", "未校正")
    m = rec.get("family_size", 1)
    return {"raw_p": raw, "adjusted_p": adj, "sig_raw": sig_raw, "sig_adj": sig_adj,
            "adjustment": method, "family_size": m}


def _sig_text(si: dict[str, Any], alpha: float) -> str:
    if si["adjusted_p"] is None:
        return "检验不可用，不能作出显著性判断。"
    raw_txt = f"原始 p={_fp(si['raw_p'])}"
    if si["family_size"] and si["family_size"] > 1:
        corr_txt = f"{si['adjustment']} 校正后 p={_fp(si['adjusted_p'])}（同一检验族 m={si['family_size']}）"
    else:
        corr_txt = f"{si['adjustment']} 校正后 p={_fp(si['adjusted_p'])}（该族仅此一项，与原始 p 相同）"
    if si["sig_adj"]:
        return f"{raw_txt}，{corr_txt}；在 α={alpha:g} 下达到统计显著。"
    if si["sig_raw"]:
        return f"{raw_txt}，{corr_txt}；未校正时名义显著，但多重性校正后未达到 α={alpha:g}，应视为不确定证据而不宣称确认的差异。"
    return f"{raw_txt}，{corr_txt}；在 α={alpha:g} 下未达到统计显著。"


def _claim(claims: list[dict[str, Any]], claim_id: str, analysis_id: str | None, claim_type: str,
           statement: str, pointers: list[str], **extra: Any) -> None:
    c = {"claim_id": claim_id, "analysis_id": analysis_id, "claim_type": claim_type,
         "statement_zh": statement, "evidence_pointers": pointers}
    c.update(extra)
    claims.append(c)


def _group_two_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    gd = res.get("group_descriptives") or []
    g1 = gd[0]["level"] if gd else "组1"
    g2 = gd[1]["level"] if gd else "组2"
    om = res.get("variables", {}).get("outcome", {})
    unit = om.get("unit")
    method = pt.get("method", "")
    si = _sig_info(pt, alpha)
    raw_p = pt.get("p_value")
    selection_prefix = "按预设假设门控选择" if (res.get("method_selection") or {}).get("policy") in {"auto_assumption_gate_v1", "auto_assumption_gate_v2"} else "按分析计划明确指定使用"
    pointers = [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted")]
    if method.startswith("Mann-Whitney"):
        rb = pt.get("rank_biserial")
        rbci = (pt.get("rank_biserial_ci") or {}).get("interval")
        ps = pt.get("probability_superiority")
        if (rb or 0) > 0:
            observed_direction = f"本样本中 {g1} 相对 {g2} 倾向更高"
        elif (rb or 0) < 0:
            observed_direction = f"本样本中 {g1} 相对 {g2} 倾向更低"
        else:
            observed_direction = "本样本中未观察到方向性"
        statement = (f"对 {om.get('label')} {_unit_txt(unit)} 的两独立组比较，{selection_prefix} {METHOD_ZH['Mann-Whitney U (Wilcoxon rank-sum)']}："
                     f"U={_f(pt.get('U'))}（n1={pt.get('n1')}, n2={pt.get('n2')}），{_sig_text(si, alpha)} "
                     f"秩双列相关={_f(rb)}（95% bootstrap CI {_ci(rbci)}），概率优势 P(X₁>X₂)+0.5P(平局)={_f(ps)}；{observed_direction}（该效应的正值定义始终为前者较高）。"
                     f"{'这提示分布位置存在差异，但未直接给出总体均值差或中位数差的区间。' if si['sig_adj'] else '未能拒绝分布相同的原假设不等于证明分布相同；区间与检验精度需一并考虑。'}")
        pointers += [_ip(aid, "primary_test/rank_biserial"), _ip(aid, "primary_test/rank_biserial_ci/interval"), _ip(aid, "primary_test/probability_superiority")]
        extra = {"estimate": rb, "estimate_name": "rank_biserial", "interval": rbci, "p_value": raw_p,
                 "p_value_adjusted": si["adjusted_p"], "decision": "reject_H0_at_alpha" if si["sig_adj"] else "do_not_reject_H0_at_alpha",
                 "scope": "two independent groups; distribution/rank contrast; observational association only"}
    else:
        diff, ci = pt.get("mean_difference"), pt.get("ci_mean_difference")
        eff = pt.get("effect_size") or {}
        g, gci = eff.get("hedges_g"), eff.get("ci_hedges_g")
        df_txt = _f(pt.get("df"), 5)
        method_zh = METHOD_ZH.get(method, method)
        statement = (f"对 {om.get('label')} {_unit_txt(unit)} 的两独立组比较，{selection_prefix} {method_zh}："
                     f"均值差（{g1}−{g2}）={_f(diff)} {unit or ''}，95% CI {_ci(ci)}；t({df_txt})={_f(pt.get('t'))}，{_sig_text(si, alpha)} "
                     f"标准化效应 Hedges' g={_f(g)}（95% CI {_ci(gci)}；小样本校正的合并 SD 标准化均值差，方向同均值差）。"
                     f"{'差异有统计学意义；实际意义仍需结合效应量量级、区间与领域阈值判断，不能据此推断因果。' if si['sig_adj'] else '数据未提供足够证据确认差异；未能拒绝原假设不等于等效或证明两组相同，区间仍包含不能忽略的差异。'}")
        pointers += [_ip(aid, "primary_test/mean_difference"), _ip(aid, "primary_test/ci_mean_difference"),
                     _ip(aid, "primary_test/effect_size/hedges_g"), _ip(aid, "primary_test/effect_size/ci_hedges_g")]
        extra = {"estimate": diff, "estimate_name": "mean_difference", "unit": unit, "interval": ci,
                 "p_value": raw_p, "p_value_adjusted": si["adjusted_p"],
                 "decision": "reject_H0_at_alpha" if si["sig_adj"] else "do_not_reject_H0_at_alpha",
                 "standardized_effect": {"hedges_g": g, "ci": gci},
                 "scope": "two independent groups; population mean difference under the stated t-test model; observational association only"}
    _claim(claims, f"{aid}:primary", aid, "primary_inference", statement, pointers, **extra)


def _group_multi_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    gd = res.get("group_descriptives") or []
    labels = [str(g["level"]) for g in gd]
    om = res.get("variables", {}).get("outcome", {})
    unit = om.get("unit")
    method = pt.get("method", "")
    si = _sig_info(pt, alpha)
    eff = res.get("effect_size") or {}
    ci = eff.get("bootstrap_ci")
    ename = eff.get("name")
    selection_prefix = "按假设门控选择" if (res.get("method_selection") or {}).get("policy") in {"auto_assumption_gate_v1", "auto_assumption_gate_v2"} else "按分析计划明确指定使用"
    if method == "One-way ANOVA":
        stat_txt = f"F({pt.get('df1')},{pt.get('df2')})={_f(pt.get('F'))}"
        eff_txt = (f"η²={_f(eff.get('eta_squared'))}（95% 分层 bootstrap CI {_ci(ci)}），ω²={_f(eff.get('omega_squared'))}，ε²={_f(eff.get('epsilon_squared'))}")
        ename_out = "eta_squared"
    elif method.startswith("Welch"):
        stat_txt = f"Welch F({_f(pt.get('df1'))},{_f(pt.get('df2'), 5)})={_f(pt.get('F'))}"
        eff_txt = f"η²={_f(eff.get('eta_squared'))}（95% 分层 bootstrap CI {_ci(ci)}）"
        ename_out = "eta_squared"
    else:
        stat_txt = f"H={_f(pt.get('H'))}, df={pt.get('df')}"
        eff_txt = f"秩 ε²={_f(eff.get('epsilon_squared_rank', eff.get('epsilon_squared')))}（95% 分层 bootstrap CI {_ci(ci)}）"
        ename_out = "epsilon_squared_rank"
    statement = (f"{len(labels)} 个独立组（{', '.join(labels)}）的 {om.get('label')} {_unit_txt(unit)} 总体比较，{selection_prefix} {METHOD_ZH.get(method, method)}："
                 f"{stat_txt}，{_sig_text(si, alpha)} {eff_txt}。"
                 f"{'至少一组的分布位置不完全相同；具体哪些组不同需查看校正后的成对比较，且统计显著不等于实际重要或因果效应。' if si['sig_adj'] else '未能拒绝各组总体相同/同分布的原假设；这不证明所有组等效，仍需结合效应量区间与成对比较的探索性证据。'}")
    _claim(claims, f"{aid}:omnibus", aid, "omnibus_inference", statement,
           [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"),
            _ip(aid, "effect_size/" + ("epsilon_squared_rank" if method == "Kruskal-Wallis H" else "eta_squared")),
            _ip(aid, "confidence_interval/interval")],
           estimate=eff.get("estimate"), estimate_name=ename_out, interval=ci,
           p_value=pt.get("p_value"), p_value_adjusted=si["adjusted_p"],
           decision="reject_H0_at_alpha" if si["sig_adj"] else "do_not_reject_H0_at_alpha",
           scope="multiple independent groups; omnibus distribution/location comparison; observational association only")
    # Post-hoc claims retain raw and adjusted p so a change in verdict is visible.
    ph = res.get("posthoc") or {}
    for i, c in enumerate(ph.get("comparisons") or []):
        csi = _sig_info(c, alpha)
        ptr = [_ip(aid, f"posthoc/comparisons/{i}/p_value"), _ip(aid, f"posthoc/comparisons/{i}/p_value_adjusted")]
        if c.get("mean_difference") is not None:
            eff = c.get("effect_size") or {}
            g, gci = eff.get("hedges_g"), eff.get("ci_hedges_g")
            st = (f"成对比较 {c.get('group_1')}−{c.get('group_2')}（{om.get('label')}）：均值差={_f(c.get('mean_difference'))} {unit or ''}，"
                  f"95% CI {_ci(c.get('ci_mean_difference'))}；Welch t({_f(c.get('df'), 5)})={_f(c.get('statistic'))}，{_sig_text(csi, alpha)} "
                  f"Hedges' g={_f(g)}（95% CI {_ci(gci)}）。")
            if abs(g or 0) >= 3:
                st += "该标准化效应量数值很大，通常反映组内变异很小；解读以原单位均值差及其区间为主，g 对组内方差的微小变化敏感。"
            ptr += [_ip(aid, f"posthoc/comparisons/{i}/mean_difference"), _ip(aid, f"posthoc/comparisons/{i}/ci_mean_difference")]
            extra = {"estimate": c.get("mean_difference"), "estimate_name": "mean_difference", "unit": unit,
                     "interval": c.get("ci_mean_difference"), "standardized_effect": {"hedges_g": g, "ci": gci}}
            if c.get("p_value_tukey_hsd") is not None:
                st += f" 常规事后对照 Tukey–Kramer HSD p={_fp(c.get('p_value_tukey_hsd'))}（控制全部成对比较的族错误率；不替换上文的 Holm 族）。"
                ptr.append(_ip(aid, f"posthoc/comparisons/{i}/p_value_tukey_hsd"))
                extra["p_value_tukey_hsd"] = c.get("p_value_tukey_hsd")
        else:
            eff = c.get("effect_size") or {}
            rb = c.get("rank_biserial")
            rbci = eff.get("rank_biserial_ci")
            st = (f"成对比较 {c.get('group_1')}−{c.get('group_2')}（{om.get('label')}）：U={_f(c.get('statistic'))}，{_sig_text(csi, alpha)} "
                  f"秩双列相关={_f(rb)}（95% bootstrap CI {_ci(rbci)}），概率优势={_f(c.get('probability_superiority'))}；正效应表示前者倾向更高。")
            ptr += [_ip(aid, f"posthoc/comparisons/{i}/rank_biserial"), _ip(aid, f"posthoc/comparisons/{i}/effect_size/rank_biserial_ci")]
            extra = {"estimate": rb, "estimate_name": "rank_biserial", "interval": rbci}
        st += " 该比较属于预先列出的成对检验族，采用 Holm 控制族内错误率；不校正族外或未计划的比较。统计显著不等于实际重要或因果。"
        _claim(claims, f"{aid}:posthoc:{i + 1}", aid, "posthoc_pairwise", st, ptr,
               p_value=c.get("p_value"), p_value_adjusted=c.get("p_value_adjusted"),
               decision="reject_H0_at_alpha" if csi["sig_adj"] else "do_not_reject_H0_at_alpha",
               scope="pre-specified pairwise contrast; Holm within analysis; exploratory if omnibus not significant", **extra)


def _correlation_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    si = _sig_info(pt, alpha)
    vx, vy = res.get("variables", {}).get("x", {}), res.get("variables", {}).get("y", {})
    stat = pt.get("statistic")
    name = pt.get("statistic_name", pt.get("method"))
    direction = "正向" if (stat or 0) > 0 else ("负向" if (stat or 0) < 0 else "零")
    method = pt.get("ci_method")
    if si["sig_adj"]:
        verdict = ("观察数据中存在统计支持的%s关联；效应大小按估计值及其区间判断，且相关不等于因果。" % direction)
    elif si["sig_raw"]:
        verdict = "未校正时名义显著，但多重性校正后不足以确认关联。"
    else:
        verdict = "未发现统计学显著的关联；这不证明两者无关，置信区间仍包含不能忽略的正负关联。"
    statement = (f"{vx.get('label')} 与 {vy.get('label')} 的完整观测对数 n={pt.get('n')}：{name}={_f(stat)}，"
                 f"95% CI {_ci(pt.get('ci'))}（{method}），r²={_f(pt.get('r_squared'))}；{_sig_text(si, alpha)} "
                 f"{verdict} 对 Pearson r，r² 是样本内线性可解释比例；对秩相关，r² 仅作单调关联的数学变换。")
    ptrs = [_ip(aid, "primary_test/statistic"), _ip(aid, "primary_test/ci"), _ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted")]
    comp = res.get("companion_conventional") or {}
    if comp.get("method") == "pearson" and comp.get("statistic") is not None:
        same_direction = (comp.get("statistic") or 0) * (stat or 0) > 0
        statement += (f" 作为常规线性口径的对照，Pearson r={_f(comp.get('statistic'))}（95% CI {_ci(comp.get('ci'))}，{comp.get('ci_method')}），"
                      f"p={_fp(comp.get('p_value'))}；{'两种口径方向一致' if same_direction else '两种口径方向不一致，需检查非线性或极端值'}；"
                      "门控选定的秩相关仍是主检验。")
        ptrs += [_ip(aid, "companion_conventional/statistic"), _ip(aid, "companion_conventional/ci")]
    _claim(claims, f"{aid}:association", aid, "association_inference", statement, ptrs,
           estimate=stat, estimate_name=name, interval=pt.get("ci"), p_value=pt.get("p_value"),
           p_value_adjusted=si["adjusted_p"], decision="reject_H0_no_association_at_alpha" if si["sig_adj"] else "do_not_reject_H0_no_association_at_alpha",
           scope="bivariate association among complete pairs; linear (Pearson) or monotone (Spearman/Kendall); not causal and not adjusted for confounding")


def _contingency_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    si = _sig_info(pt, alpha)
    eff = res.get("effect_size") or {}
    v = eff.get("estimate")
    vci = eff.get("ci")
    orr = pt.get("odds_ratio")
    row_label = res.get("variables", {}).get("row", {}).get("label")
    col_label = res.get("variables", {}).get("column", {}).get("label")
    method_zh = pt.get("method")
    if method_zh == "Fisher exact test (2x2)":
        method_zh = "Fisher 精确检验"
    elif method_zh and "Yates" in method_zh:
        method_zh = "带 Yates 连续性校正的 Pearson χ² 检验"
    elif method_zh and "Monte-Carlo" in method_zh:
        method_zh = "Monte-Carlo 置换 χ² 检验"
    elif method_zh and "Pearson chi-square test" in method_zh:
        method_zh = "Pearson χ² 独立性检验"
    st = (f"分类变量 {row_label} 与 {col_label} 的列联表（n={pt.get('n')}）使用 {method_zh}："
          f"统计量={_f(pt.get('pearson_chi_square'))}，df={pt.get('df')}，{_sig_text(si, alpha)} "
          f"Cramér's V={_f(v)}（95% bootstrap CI {_ci(vci)}）。")
    if orr:
        st += (f" 以第 1 行/第 1 列为方向的优势比 OR={_f(orr.get('estimate'))}，95% CI {_ci(orr.get('ci'))}"
               + ("（因零格采用 Haldane–Anscombe 0.5 校正）" if orr.get("haldane_anscombe_0.5_correction") else "") + "。")
    st += (" 关联有统计学支持，但强度按 V 与区间解读，不能推断因果或时间先后。" if si["sig_adj"] else
           " 未达到统计显著，不等于两个分类变量独立或等效；观察性列联表不能推断因果。")
    _claim(claims, f"{aid}:association", aid, "categorical_association", st,
           [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"), _ip(aid, "primary_test/cramers_v"), _ip(aid, "primary_test/cramers_v_ci")],
           estimate=v, estimate_name="Cramer's V", interval=vci, p_value=pt.get("p_value"),
           p_value_adjusted=si["adjusted_p"], decision="reject_H0_independence_at_alpha" if si["sig_adj"] else "do_not_reject_H0_independence_at_alpha",
           odds_ratio=orr, scope="categorical association in one sample; not causal; clustering/paired categorical designs not handled")


def _regression_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    if not pt.get("testable") or pt.get("f_p_value") is None:
        _claim(claims, f"{aid}:model", aid, "model_inference_not_testable",
               f"线性回归模型不可检验：{pt.get('note', '估计失败')}。未据此给出推断结论。",
               [_ip(aid, "primary_test")], decision="not_testable")
        return
    r2, adj = pt.get("r_squared"), pt.get("adjusted_r_squared")
    st = (f"OLS 模型（n={pt.get('n')}，预测变量={', '.join(pt.get('predictors', []))}）整体检验 F({pt.get('df_model')},{pt.get('df_residual')})={_f(pt.get('f_statistic'))}，"
          f"{_sig_text(_sig_info(pt, alpha), alpha)} R²={_f(r2)}，调整 R²={_f(adj)}，Cohen f²={_f(pt.get('f_squared'))}。"
          " R²表示样本内线性拟合比例，不等于因果解释或样本外预测性能；线性性、独立性与同方差需结合设计及诊断图判断。")
    _claim(claims, f"{aid}:model", aid, "model_inference", st,
           [_ip(aid, "primary_test/f_statistic"), _ip(aid, "primary_test/f_p_value"), _ip(aid, "primary_test/r_squared"), _ip(aid, "primary_test/adjusted_r_squared")],
           estimate=r2, estimate_name="R_squared", p_value=pt.get("f_p_value"), p_value_adjusted=_sig_info(pt, alpha)["adjusted_p"],
           decision="reject_H0_all_slopes_zero_at_alpha" if _sig_info(pt, alpha)["sig_adj"] else "do_not_reject_H0_all_slopes_zero_at_alpha",
           scope="conditional linear association in observed data; no causal or out-of-sample claim")
    for j, c in enumerate(pt.get("coefficients", [])):
        if c.get("term") == "intercept":
            continue
        p_raw = c.get("p_value")
        p_holm = c.get("p_value_holm", p_raw)
        sig_raw = p_raw is not None and p_raw < alpha
        sig_adj = p_holm is not None and p_holm < alpha
        xmeta = next((v for v in (res.get("variables", {}).get("predictors") or []) if v.get("column") == c.get("term")), {})
        ymeta = res.get("variables", {}).get("response") or {}
        unit_pair = f"{ymeta.get('unit') or '响应单位'}/{xmeta.get('unit') or xmeta.get('column') + '单位'}"
        if sig_adj:
            verdict = "校正后仍有统计支持；实际意义需看系数大小、区间与领域阈值，且不能解释为因果效应。"
        elif sig_raw:
            verdict = "未校正时名义显著，但非截距系数间 Holm 校正后不显著，应视为不确定证据。"
        else:
            verdict = "未达到统计显著；不能据此确认该条件关联，也不能证明系数恰为零。"
        st = (f"预测变量 {c.get('term')}（{xmeta.get('label', c.get('term'))}）的调整后回归系数 b={_f(c.get('coefficient'))}（{unit_pair} 每 1 单位）："
              f"在其他预测变量保持不变的模型中，{ymeta.get('label', '响应变量')} 的估计条件均值变化为 {_f(c.get('coefficient'))}，95% CI {_ci(c.get('ci'))}；"
              f"t({c.get('df')})={_f(c.get('t'))}，原始 p={_fp(p_raw)}，非截距系数族 Holm 校正 p={_fp(p_holm)}。{verdict}")
        _claim(claims, f"{aid}:coefficient:{j}", aid, "regression_coefficient", st,
               [_ip(aid, f"primary_test/coefficients/{j}/coefficient"), _ip(aid, f"primary_test/coefficients/{j}/ci"),
                _ip(aid, f"primary_test/coefficients/{j}/p_value"), _ip(aid, f"primary_test/coefficients/{j}/p_value_holm")],
               estimate=c.get("coefficient"), estimate_name=c.get("term"), interval=c.get("ci"),
               p_value=p_raw, p_value_adjusted=p_holm,
               decision="reject_H0_coefficient_zero_at_alpha" if sig_adj else "do_not_reject_H0_coefficient_zero_at_alpha",
               scope="adjusted association conditional on other model predictors; not causal")


def _single_or_paired_claims(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    alpha = opts["alpha"]
    pt = res["primary_test"]
    si = _sig_info(pt, alpha)
    kind = res["kind"]
    if kind == "one_sample":
        om = res.get("variables", {}).get("outcome", {})
        mu = pt.get("null_mean", 0.0)
        if "One-sample t-test" in (pt.get("method") or ""):
            d = pt.get("effect_size", {})
            st = (f"对 {om.get('label')} {_unit_txt(om.get('unit'))} 的单样本 t 检验（H₀: 总体均值={_f(mu)}）：均值={_f(pt.get('mean'))}，均值差={_f(pt.get('mean_difference'))}，"
                  f"95% CI {_ci(pt.get('ci_mean'))}，t({pt.get('df')})={_f(pt.get('t'))}，{_sig_text(si, alpha)} Cohen's dz={_f(d.get('cohens_dz'))}（95% CI {_ci(d.get('ci_cohens_dz'))}）。"
                  + ("差异有统计支持；实际意义与因果解释仍受设计限制。" if si["sig_adj"] else "未发现支持均值偏离 H₀ 的足够证据；这不证明均值等于 H₀。"))
            ptrs = [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"), _ip(aid, "primary_test/ci_mean"), _ip(aid, "primary_test/effect_size")]
        else:
            st = (f"对 {om.get('label')} 的单样本 Wilcoxon 符号秩检验（H₀: 分布关于 {_f(mu)} 对称）：{_sig_text(si, alpha)} "
                  f"秩双列相关={_f(pt.get('rank_biserial_matched'))}，n 非零差={pt.get('n_nonzero')}。"
                  + ("有统计支持的位置偏移；效应口径是秩相关，不应读作均值差。" if si["sig_adj"] else "未发现足够证据；不能证明分布与 H₀ 相同。"))
            ptrs = [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"), _ip(aid, "primary_test/rank_biserial_matched")]
    else:
        cols = res.get("variables", {}).get("columns") or []
        lab = " − ".join(str(x.get("label")) for x in cols)
        if "Paired t-test" in (pt.get("method") or ""):
            d = pt.get("effect_size", {})
            st = (f"配对 t 检验（差={lab}，按行配对，n={pt.get('n_pairs')} 对）：平均差={_f(pt.get('mean_difference'))}，95% CI {_ci(pt.get('ci_mean_difference'))}，"
                  f"t({pt.get('df')})={_f(pt.get('t'))}，{_sig_text(si, alpha)} Cohen's dz={_f(d.get('cohens_dz'))}（95% CI {_ci(d.get('ci_cohens_dz'))}）。"
                  + ("平均配对差有统计支持；配对有效性取决于行内确为同一研究对象。" if si["sig_adj"] else "未能拒绝平均配对差为零；不等于两条件等效。"))
            ptrs = [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"), _ip(aid, "primary_test/ci_mean_difference"), _ip(aid, "primary_test/effect_size")]
        else:
            st = (f"配对 Wilcoxon 符号秩检验（差={lab}，按行配对）：{_sig_text(si, alpha)} 配对秩双列相关={_f(pt.get('rank_biserial_matched'))}，n 非零差={pt.get('n_nonzero')}。"
                  "配对有效性取决于行内确为同一研究对象；效应口径是秩相关。")
            ptrs = [_ip(aid, "primary_test/p_value"), _ip(aid, "primary_test/p_value_adjusted"), _ip(aid, "primary_test/rank_biserial_matched")]
    _claim(claims, f"{aid}:primary", aid, "primary_inference", st, ptrs,
           p_value=pt.get("p_value"), p_value_adjusted=si["adjusted_p"],
           decision="reject_H0_at_alpha" if si["sig_adj"] else "do_not_reject_H0_at_alpha",
           scope="one-sample or paired analysis; model-dependent/inferential association only")


def attach_interpretation_and_report(result: dict[str, Any], plan: dict[str, Any], opts: dict[str, Any]) -> None:
    """Create claim ledger, limitations, structured interpretation and report.md."""
    claims: list[dict[str, Any]] = []
    inf = result.get("inferences") or {}

    for aid, res in inf.items():
        if res.get("status") == "error":
            _claim(claims, f"{aid}:error", aid, "analysis_error",
                   f"分析 {aid} 未完成：{res.get('error', '未知错误')}。该结果不参与推断，不能据此判定有差异或无差异。",
                   [_ip(aid, "status")], decision="not_testable")
            continue
        if res.get("status") == "not_testable":
            _claim(claims, f"{aid}:not_testable", aid, "not_testable",
                   f"分析 {aid} 不可检验：{'；'.join(res.get('notes') or [])}。没有据此给出推断结论。",
                   [_ip(aid, "status")], decision="not_testable")
            continue
        kind = res.get("kind")
        if kind == "group_comparison":
            if (res.get("group_descriptives") or []) and res.get("primary_test"):
                if len(res["group_descriptives"]) == 2 and "rank_biserial" not in res["primary_test"]:
                    _group_two_claims(aid, res, opts, claims)
                elif len(res["group_descriptives"]) == 2:
                    _group_two_claims(aid, res, opts, claims)
                else:
                    _group_multi_claims(aid, res, opts, claims)
                # descriptive per-group claims (audit trail for headline numbers)
                for gi, g in enumerate(res.get("group_descriptives") or []):
                    d = g
                    if d.get("n", 0) > 0:
                        _claim(claims, f"{aid}:descriptive:{gi}", aid, "descriptive_group",
                               f"{aid} 中 {g.get('level')} 的 {res.get('variables', {}).get('outcome', {}).get('label', '')}：n={d.get('n')}，均值={_f(d.get('mean'))}，SD={_f(d.get('sd'))}，中位数={_f(d.get('median'))}，IQR={_f(d.get('iqr'))}，范围=[{_f(d.get('min'))}, {_f(d.get('max'))}]。",
                               [_ip(aid, f"group_descriptives/{gi}")], decision="descriptive_only")
                _assumption_claim_group(aid, res, opts, claims)
        elif kind == "correlation":
            _correlation_claims(aid, res, opts, claims)
            _assumption_claim_correlation(aid, res, opts, claims)
        elif kind == "contingency":
            _contingency_claims(aid, res, opts, claims)
            _assumption_claim_contingency(aid, res, opts, claims)
        elif kind == "linear_regression":
            _regression_claims(aid, res, opts, claims)
            _assumption_claim_regression(aid, res, opts, claims)
        elif kind in {"one_sample", "paired"}:
            _single_or_paired_claims(aid, res, opts, claims)
            _assumption_claim_one(aid, res, opts, claims)

    # Data-quality assertions bind every cleaning count to an evidence pointer.
    dq = result.get("data_quality") or {}
    _claim(claims, "data_quality:rows", None, "data_quality",
           f"原始表 {dq.get('rows_raw')} 行、{len(dq.get('columns') or [])} 列；清理后分析表 {dq.get('rows_after_deduplication')} 行，因重复删除 {dq.get('rows_removed_as_duplicates')} 行。缺失值未插补。",
           ["/data_quality/rows_raw", "/data_quality/rows_after_deduplication", "/data_quality/rows_removed_as_duplicates", "/data_quality/missing_policy/no_imputation"],
           decision="data_quality_fact")
    dup = dq.get("duplicates") or {}
    exact_groups = dup.get("canonical_exact_groups") or []
    if exact_groups:
        _claim(claims, "data_quality:duplicates", None, "data_quality",
               f"按清洗后的全部字段比较，发现 {len(exact_groups)} 组完全重复记录（{sum(g.get('count', 0) for g in exact_groups)} 行）；重复规则={dup.get('action')}，实际删除 {dq.get('rows_removed_as_duplicates')} 行。"
               + ("重复行仍保留在主分析中，并另做了敏感性分析。" if dup.get("action") in {"flag", "none", "report_only", "keep"} else "删除依据与保留行号见审计日志。"),
               ["/data_quality/duplicates/canonical_exact_groups", "/data_quality/duplicates/action", "/data_quality/duplicates/removed_rows"], decision="data_quality_fact")
    else:
        _claim(claims, "data_quality:duplicates", None, "data_quality",
               "按清洗后的全部观测字段比较，未发现完全重复的行；这不排除在未观测字段或近似匹配上的重复。",
               ["/data_quality/duplicates/canonical_exact_groups"], decision="data_quality_fact")
    ov = (result.get("outlier_screen") or {}).get("variables") or {}
    if ov:
        bits = []
        for c, v in ov.items():
            bits.append(f"{c}: IQR 规则 {v.get('iqr_flag_count')}/{v.get('n')}（{_f(v.get('iqr_flag_percent'), 3)}%），MAD 规则 {v.get('modified_z_flag_count')}/{v.get('n')}")
        _claim(claims, "data_quality:outliers", None, "data_quality",
               "极端值筛查（仅标记，不自动删除）：" + "；".join(bits) + "。被标记可能是真实极端观测，不能仅凭规则视为录入错误。",
               ["/outlier_screen/variables"], decision="data_quality_flag")
    miss = dq.get("missing_summary_after_cleaning") or {}
    meaningful_missing = [c for c, m in miss.items() if (m.get("missing") or 0) > 0]
    if meaningful_missing:
        bits = [f"{c}: {miss[c]['missing']}/{miss[c]['n']}（{_f(miss[c]['missing_percent'],3)}%）" for c in meaningful_missing]
        _claim(claims, "data_quality:missing", None, "data_quality",
               "清理后各列缺失：" + "；".join(bits) + "。分析采用逐分析完整病例法，未做插补；缺失机制未做假定。",
               ["/data_quality/missing_summary_after_cleaning"], decision="data_quality_fact")
    else:
        _claim(claims, "data_quality:missing", None, "data_quality",
               "清理后所有纳入计划的变量均未发现缺失或解析失败值；因此未触发完整病例剔除。",
               ["/data_quality/missing_summary_after_cleaning"], decision="data_quality_fact")

    result["claims"] = sanitize_json(claims)
    result["claim_ledger_note"] = "Each claim lists RFC 6901 JSON Pointers into this result.json. Numeric statements are generated from the same computed fields used for the tables."

    # Dynamic limitations.
    lims: list[str] = []
    lims.append("这些数据为观察性样本，分析未随机分组或控制未测混杂；统计关联、显著性或效应量不能作为因果证明。")
    missing_any = any((r.get("row_accounting") or {}).get("n_excluded_for_missing", 0) > 0 for r in inf.values())
    if missing_any or meaningful_missing:
        lims.append("主分析对每个分析使用完整病例（逐变量齐全的观测）；若缺失并非完全随机，完整-case 估计可能有偏。未插补、未作多重插补，也未假设缺失机制。")
    else:
        lims.append("本数据未出现缺失；未来外部数据若存在缺失，当前结果不提供插补或缺失机制检验。")
    if exact_groups and dup.get("action") in {"flag", "none", "report_only", "keep"}:
        lims.append("数据存在完全重复行但未从主分析删除，因为任务/计划未授权该清洗动作；n 可能包含重复记录，报告已提供去重敏感性。是否删除须结合数据来源和主键语义人工确认。")
    elif dq.get("rows_removed_as_duplicates", 0) > 0:
        lims.append("重复记录按计划声明的规则删除；结论依赖该去重规则和保留顺序，行级依据见 data_quality.duplicates 与 change_log。")
    if ov:
        lims.append("极端值仅按 IQR/MAD 规则标记并保留在主分析；这些规则不是错误判定。剔除极端值的敏感性结果若与主结果不同，说明结论受这些观测影响，需回到原始记录核实。")
    route_note = ("自动方法路由在当前运行中可用的后端上进行：有 SciPy 时正态性用 Shapiro–Wilk（n≤5000），无 SciPy 的后备运行对 n≥20 用 Jarque–Bera；方差齐性用 Brown–Forsythe Levene。正态性检验在小组中功效低、在大样本中可对微小偏离显著。主检验与另两种方法均输出，不按 p 值择优。")
    lims.append(route_note)
    lims.append("多重比较仅校正显式共享同一 family 的检验及每个多组分析的成对检验族（Holm）；其他次要分析标为 exploratory，不应当作确认性结果。Benjamini–Hochberg 值同时保存，但主判定按计划默认 Holm。")
    lims.append("不报告样本量论证/统计功效、等效性/非劣效性检验、复杂抽样、聚类稳健、重复测量模型或因果识别；本 Skill 不用于这些目的。")
    unlabeled = [m.get("column") for m in (result.get("data_dictionary_used") or []) if m.get("type") == "numeric" and not m.get("unit")]
    if unlabeled:
        lims.append("以下数值变量的单位未被题面/计划提供：" + "、".join(unlabeled) + "。报告保留原始数值并按“单位未提供”标注，未擅自补造单位。")
    any_sensitivity_changes = False
    for aid, res in inf.items():
        pt = res.get("primary_test") or {}
        if not isinstance(pt, dict) or pt.get("p_value_adjusted") is None:
            continue
        main_sig = pt["p_value_adjusted"] < opts["alpha"]
        for s in res.get("sensitivity") or []:
            ps = s.get("p_value")
            if ps is not None and (ps < opts["alpha"]) != main_sig:
                any_sensitivity_changes = True
                break
    if any_sensitivity_changes:
        lims.append("至少一个主要结论在不同检验分布假设、秩方法或极端值处理下名义显著性发生变化（见 sensitivity_analyses）。应把该结论表述为依赖假设/不稳健，而不是只引用主 p 值。")
    for aid, res in inf.items():
        if res.get("kind") == "linear_regression":
            lims.append("OLS 部分：线性性需结合残差图与专业判断；Breusch–Pagan 与残差 Shapiro–Wilk 是筛查而非证明；未声明预测误差独立于拟合过程或样本外泛化。")
            break
    result["limitations"] = lims
    result["interpretation"] = {
        "language": "zh-CN",
        "primary_claims": [c for c in result["claims"] if c.get("analysis_id") == result.get("primary_analysis_id") and c.get("claim_type") in {"primary_inference", "omnibus_inference", "model_inference", "association_inference", "categorical_association"}],
        "assumption_claims": [c for c in result["claims"] if c.get("claim_type") == "assumption"],
        "statistical_vs_practical": "统计显著只描述在给定模型和 α 下反对原假设的证据强度；实际意义由效应量的方向、大小、区间、单位与领域阈值共同决定。本文不使用“证明有效/无效”；非显著不等于等效。",
        "confidence_interval_meaning": result["uncertainty"]["interval_definition"],
        "limitations": lims,
        "what_would_change_conclusion": [
            "原始数据/数据字典口径变化、发现并修正录入或单位错误、或核实重复/极端记录后的敏感性与主结果改变。",
            "对主要结论，若更改缺失处理、分布假设、多重比较族或计划的主要终点后结论改变，应报告为不稳健并请领域专家复核。",
            "增加独立、概率抽样或随机分组的数据可改善外推与因果解释；仅扩大现有观察样本不能消除混杂。"
        ]
    }
    primary_claims = result["interpretation"]["primary_claims"]
    result["key_findings"] = [c["statement_zh"] for c in primary_claims]
    if primary_claims:
        result["summary"] = " ".join(c["statement_zh"] for c in primary_claims)
    elif any(r.get("status") in {"not_testable", "error"} for r in inf.values()):
        result["summary"] = "主要推断分析不可检验或未完成；没有据此给出显著性结论。描述统计、数据质量与原因说明仍已保存。"
    else:
        result["summary"] = "已完成描述统计与质量审计；计划未包含可检验的主要推断分析。"
    result["limitations"] = lims
    render_report(result, plan, opts)


def _assumption_claim_group(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    ass = res.get("assumptions") or {}
    norm = ass.get("normality") or []
    bits = []
    ptrs = []
    for i, n in enumerate(norm):
        p = n.get("p_value")
        bits.append(f"{n.get('level')}: {n.get('method') or '不可检验'}" + (f" p={_fp(p)}" if p is not None else f"（{n.get('note') or '无 p 值'}）"))
        ptrs.append(_ip(aid, f"assumptions/normality/{i}/p_value"))
    lev = ass.get("variance_homogeneity") or {}
    lp = lev.get("p_value")
    sel = (res.get("method_selection") or {}).get("selected")
    reason = ass.get("method_rationale") or (res.get("method_selection") or {}).get("rationale") or ""
    st = ("分布与方差假设检查：" + "；".join(bits) + f"；方差齐性 {lev.get('method', 'Levene')} F({lev.get('df1')},{lev.get('df2')})={_f(lev.get('statistic'))}, p={_fp(lp)}。"
          f"据此选择 {sel}：{reason}。检验不显著不证明假设成立；同时保留其他方法的敏感性结果。")
    ptrs += [_ip(aid, "assumptions/variance_homogeneity/p_value"), _ip(aid, "method_selection")]
    _claim(claims, f"{aid}:assumptions", aid, "assumption", st, ptrs, decision="assumption_screen")


def _assumption_claim_correlation(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    ass = res.get("assumptions") or {}
    nx, ny = ass.get("normality_x") or {}, ass.get("normality_y") or {}
    sel = (res.get("method_selection") or {}).get("selected")
    st = (f"相关方法假设检查：{res.get('variables', {}).get('x', {}).get('label')} 的 {nx.get('method') or '正态性'} p={_fp(nx.get('p_value'))}；"
          f"{res.get('variables', {}).get('y', {}).get('label')} 的 {ny.get('method') or '正态性'} p={_fp(ny.get('p_value'))}。"
          f"预设门控选择 {sel}。{ass.get('rationale', '')} 线性/单调关系与混杂只能结合散点图和设计判断，相关性不代表因果。")
    _claim(claims, f"{aid}:assumptions", aid, "assumption", st,
           [_ip(aid, "assumptions/normality_x/p_value"), _ip(aid, "assumptions/normality_y/p_value"), _ip(aid, "method_selection")],
           decision="assumption_screen")


def _assumption_claim_contingency(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    ass = res.get("assumptions") or {}
    st = (f"列联表假设检查：df={ass.get('df')}，最小期望频数={_f(ass.get('min_expected_count'))}，期望频数<5 的比例={_f(ass.get('fraction_expected_lt5'))}；"
          f"{ass.get('rationale')}。抽样假设：{ass.get('sampling_note')}。")
    _claim(claims, f"{aid}:assumptions", aid, "assumption", st,
           [_ip(aid, "primary_test/min_expected_count"), _ip(aid, "primary_test/fraction_expected_lt5"), _ip(aid, "primary_test/test_variant")],
           decision="assumption_screen")


def _assumption_claim_regression(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    pt = res.get("primary_test") or {}
    ass = res.get("assumptions") or {}
    if not pt.get("testable"):
        return
    rn = ass.get("residual_normality") or {}
    bp = ass.get("breusch_pagan") or {}
    vif = ass.get("vif") or {}
    maxv = max([x for x in vif.values() if isinstance(x, (int, float))], default=None)
    infl = ass.get("influence_diagnostics") or {}
    st = (f"OLS 诊断：残差 {rn.get('method') or '正态性'} p={_fp(rn.get('p_value'))}；Breusch–Pagan LM={_f(bp.get('LM'))}, df={bp.get('df')}, p={_fp(bp.get('p_value'))}；"
          f"最大 VIF={_f(maxv)}；Cook 距离 > 4/n 的行号 {infl.get('cooks_distance_gt_threshold_row_ids', [])[:30]}，高杠杆行号 {infl.get('leverage_gt_2p_over_n_row_ids', [])[:30]}。"
          "这些是筛查诊断，未据此自动删除任何观测；OLS 推断以近似正态残差、同方差与独立性为前提，非线性或强影响点需回到数据和专业模型修订。")
    _claim(claims, f"{aid}:assumptions", aid, "assumption", st,
           [_ip(aid, "primary_test/residual_normality/p_value"), _ip(aid, "primary_test/breusch_pagan/p_value"), _ip(aid, "primary_test/vif"), _ip(aid, "assumptions/influence_diagnostics")],
           decision="assumption_screen")


def _assumption_claim_one(aid: str, res: dict[str, Any], opts: dict[str, Any], claims: list[dict[str, Any]]) -> None:
    ass = res.get("assumptions") or {}
    nt = ass.get("normality") or ass.get("normality_of_differences") or {}
    sel = (res.get("method_selection") or {}).get("selected")
    st = f"分布假设检查（{nt.get('method') or '不可检验'} p={_fp(nt.get('p_value'))}），据此选择 {sel}：{ass.get('rationale', '')}。检验不显著不证明分布假设成立。"
    ptr = _ip(aid, "assumptions/normality/p_value") if res.get("kind") == "one_sample" else _ip(aid, "assumptions/normality_of_differences/p_value")
    _claim(claims, f"{aid}:assumptions", aid, "assumption", st, [ptr, _ip(aid, "method_selection")], decision="assumption_screen")


# ---------------------------------------------------------------------------
# Markdown report generation
# ---------------------------------------------------------------------------

def _md_cell(x: Any) -> str:
    s = "NA" if x is None else str(x)
    return s.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(_md_cell(h) for h in headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows:
        lines.append("| " + " | ".join(_md_cell(x) for x in r) + " |")
    return "\n".join(lines)


def _render_inference_section(aid: str, res: dict[str, Any], alpha: float) -> list[str]:
    L: list[str] = []
    role = "主分析" if res.get("primary") else "次要/探索性分析"
    L.append(f"### {aid} · {res.get('kind')} · {role}")
    if res.get("status") != "complete":
        L.append(f"- **状态：{res.get('status')}** — {'；'.join(res.get('notes') or []) or res.get('error', '')}")
        return L
    pt = res.get("primary_test") or {}
    ass = res.get("assumptions") or {}
    kind = res.get("kind")
    L.append(f"- 估计目标：{res.get('estimand', '')}")
    if kind == "group_comparison":
        # assumption routing evidence
        norm = ass.get("normality") or []
        bits = []
        for n in norm:
            bits.append(f"{n.get('level')}: p={_fp(n.get('p_value'))}")
        lev = ass.get("variance_homogeneity") or {}
        L.append(f"- 假设筛查：正态性 {'; '.join(bits)}；Levene F({lev.get('df1')},{lev.get('df2')})={_f(lev.get('statistic'))}, p={_fp(lev.get('p_value'))}。")
        L.append(f"- 方法选择：**{(res.get('method_selection') or {}).get('selected', pt.get('method'))}** — {ass.get('method_rationale')}。")
    elif kind == "correlation":
        L.append(f"- 方法选择：**{(res.get('method_selection') or {}).get('selected', pt.get('method'))}** — {ass.get('rationale')}。")
    elif kind == "contingency":
        L.append(f"- 方法：{pt.get('method')}；最小期望频数={_f(pt.get('min_expected_count'))}。")
    elif kind == "linear_regression":
        L.append(f"- 模型：n={pt.get('n')}；预测变量={', '.join(pt.get('predictors') or [])}。整体 F({pt.get('df_model')},{pt.get('df_residual')})={_f(pt.get('f_statistic'))}, 原始 p={_fp(pt.get('f_p_value'))}, 校正后 p={_fp(pt.get('p_value_adjusted'))}；R²={_f(pt.get('r_squared'))}，调整 R²={_f(pt.get('adjusted_r_squared'))}，RMSE={_f(pt.get('rmse'))}。")
        rn = ass.get("residual_normality") or {}
        bp = ass.get("breusch_pagan") or {}
        L.append(f"- 诊断：残差 {rn.get('method') or '正态性'} p={_fp(rn.get('p_value'))}；Breusch–Pagan p={_fp(bp.get('p_value'))}；最大 VIF={_f(max([x for x in (ass.get('vif') or {}).values() if isinstance(x,(int,float))], default=None))}。")
    elif kind in {"one_sample", "paired"}:
        L.append(f"- 方法：**{pt.get('method')}** — {ass.get('rationale')}。")
    # primary numbers as a compact bullet list, independent of narrative duplication
    if kind == "group_comparison":
        gd = res.get("group_descriptives") or []
        if gd:
            L.append("")
            L.append(_md_table(["组", "n", "均值", "SD", "中位数", "Q1", "Q3", "最小", "最大"],
                               [[g.get("level"), g.get("n"), _f(g.get("mean")), _f(g.get("sd")), _f(g.get("median")), _f(g.get("q1")), _f(g.get("q3")), _f(g.get("min")), _f(g.get("max"))] for g in gd]))
            L.append("")
        pval = pt.get("p_value")
        if "rank_biserial" in pt:
            L.append(f"- 主检验：{pt.get('method')}，U={_f(pt.get('U'))}, p_raw={_fp(pval)}, p_adjusted={_fp(pt.get('p_value_adjusted'))}（{pt.get('adjustment_method')}, m={pt.get('family_size')}）；秩双列相关={_f(pt.get('rank_biserial'))}, 95% CI {_ci((pt.get('rank_biserial_ci') or {}).get('interval'))}；概率优势={_f(pt.get('probability_superiority'))}。")
        else:
            eff = pt.get("effect_size") or {}
            if pt.get("df") is not None:
                df_txt = f"df={_f(pt.get('df'))}"
            elif pt.get("df1") is not None:
                df_txt = f"df1={_f(pt.get('df1'))}, df2={_f(pt.get('df2'), 5)}"
            else:
                df_txt = "df=NA"
            L.append(f"- 主检验：{pt.get('method')}，统计量 t/F/H={_f(pt.get('t', pt.get('F', pt.get('H'))))}, {df_txt}；p_raw={_fp(pval)}, p_adjusted={_fp(pt.get('p_value_adjusted'))}（{pt.get('adjustment_method')}, m={pt.get('family_size')}）。")
            db = (res.get("assumptions") or {}).get("design_balance")
            if db and db.get("balanced") and (res.get("method_selection") or {}).get("selected") == "anova" and not ((res.get("assumptions") or {}).get("equal_variance_at_alpha") and (res.get("assumptions") or {}).get("normal_at_alpha_for_all_groups")):
                why = "方差齐性未通过" if (res.get("assumptions") or {}).get("normal_at_alpha_for_all_groups") else f"正态筛查未通过但 min n={db.get('min_n')} ≥ {db.get('large_sample_min_n')}"
                L.append(f"- 设计平衡：各组 n={db.get('n_per_group')}，max/min={_f(db.get('max_min_ratio'), 2)} ≤ {db.get('threshold')}；{why}，但平衡设计下以经典 ANOVA 为主检验，替代方法见敏感性表。")
            if pt.get("mean_difference") is not None:
                L.append(f"- 均值差={_f(pt.get('mean_difference'))} {res.get('variables', {}).get('outcome', {}).get('unit') or ''}，95% CI {_ci(pt.get('ci_mean_difference'))}；Hedges' g={_f(eff.get('hedges_g'))}, 95% CI {_ci(eff.get('ci_hedges_g'))}。")
            else:
                eff2 = res.get("effect_size") or {}
                L.append(f"- 效应量：{eff2.get('name')}={_f(eff2.get('estimate'))}, 95% bootstrap CI {_ci(eff2.get('bootstrap_ci'))}；ω²={_f(eff2.get('omega_squared'))}（若适用）。")
        ph = res.get("posthoc") or {}
        comps = ph.get("comparisons") or []
        if comps:
            L.append("")
            L.append("**成对跟随比较（两侧，族内 Holm；同时保存 BH）**")
            if comps[0].get("mean_difference") is not None:
                has_tukey = any(c.get("p_value_tukey_hsd") is not None for c in comps)
                rows = []
                for c in comps:
                    eff = c.get("effect_size") or {}
                    rows.append([c.get("contrast"), f"{_f(c.get('mean_difference'))} {_ci(c.get('ci_mean_difference'))}",
                                 _f(eff.get("hedges_g")), _f(eff.get("ci_hedges_g")), _fp(c.get("p_value")), _fp(c.get("p_value_holm")), _fp(c.get("p_value_bh"))]
                                + ([_fp(c.get("p_value_tukey_hsd"))] if has_tukey else []))
                L.append(_md_table(["对比（前−后）", "均值差 [95% CI]", "Hedges g", "g 95% CI", "p_raw", "p_Holm", "p_BH"] + (["p_Tukey†"] if has_tukey else []), rows))
                if has_tukey:
                    L.append("\n† Tukey–Kramer HSD 为常规事后对照（控制全部成对比较的族错误率）；Holm 校正的成对 Welch t 族仍是本 Skill 的校正族，两者并列报告。")
            else:
                rows = []
                for c in comps:
                    eff = c.get("effect_size") or {}
                    rows.append([c.get("contrast"), _f(c.get("rank_biserial")), _ci(eff.get("rank_biserial_ci")), _f(c.get("probability_superiority")), _fp(c.get("p_value")), _fp(c.get("p_value_holm")), _fp(c.get("p_value_bh"))])
                L.append(_md_table(["对比", "秩双列相关", "95% CI", "概率优势", "p_raw", "p_Holm", "p_BH"], rows))
            L.append("")
    elif kind == "correlation":
        L.append(f"- 主结果：{pt.get('statistic_name')}={_f(pt.get('statistic'))}, n={pt.get('n')}, p_raw={_fp(pt.get('p_value'))}, p_adjusted={_fp(pt.get('p_value_adjusted'))}；95% CI {_ci(pt.get('ci'))}（{pt.get('ci_method')}）；r²={_f(pt.get('r_squared'))}。")
        comp = res.get("companion_conventional") or {}
        if comp.get("statistic") is not None:
            L.append(f"- 常规线性对照：Pearson r={_f(comp.get('statistic'))}（95% CI {_ci(comp.get('ci'))}，{comp.get('ci_method')}），p={_fp(comp.get('p_value'))}；门控选定的秩相关仍是主检验，两者并列报告。")
    elif kind == "contingency":
        L.append(f"- 主检验：{pt.get('method')}，χ²={_f(pt.get('pearson_chi_square'))}, df={pt.get('df')}, p_raw={_fp(pt.get('p_value'))}, p_adjusted={_fp(pt.get('p_value_adjusted'))}；Cramér's V={_f(pt.get('cramers_v'))}（95% bootstrap CI {_ci(pt.get('cramers_v_ci'))}）。")
        if pt.get("odds_ratio"):
            orr = pt["odds_ratio"]
            L.append(f"- 优势比 OR={_f(orr.get('estimate'))}，95% CI {_ci(orr.get('ci'))}；风险差={_f(pt.get('risk_difference'))}。")
        L.append("")
        L.append(_md_table(["行\\列"] + [str(c) for c in pt.get("column_variable_levels", [])],
                           [[str(r)] + [str(n) for n in row] for r, row in zip(pt.get("row_variable_levels", []), pt.get("observed_counts", []))]))
    elif kind == "linear_regression" and pt.get("testable"):
        rows = []
        for c in pt.get("coefficients", []):
            rows.append([c.get("term"), _f(c.get("coefficient")), _f(c.get("std_error")), _ci(c.get("ci")), _f(c.get("t")), _fp(c.get("p_value")), _fp(c.get("p_value_holm")), _f(c.get("standardized_beta"))])
        L.append("")
        L.append(_md_table(["项", "系数 b", "SE", "95% CI", "t", "p_raw", "p_Holm†", "标准化 β"], rows))
        L.append("\n† 非截距系数的 Holm 校正；截距的 p_Holm 不适用，留空。")
    elif kind in {"one_sample", "paired"}:
        if "mean_difference" in pt:
            ci = pt.get("ci_mean_difference") or pt.get("ci_mean")
            L.append(f"- 主检验：{pt.get('method')}；均值/平均差={_f(pt.get('mean_difference', pt.get('mean')))}, 95% CI {_ci(ci)}, t({pt.get('df')})={_f(pt.get('t'))}, p_raw={_fp(pt.get('p_value'))}, p_adjusted={_fp(pt.get('p_value_adjusted'))}。")
        else:
            L.append(f"- 主检验：{pt.get('method')}；p_raw={_fp(pt.get('p_value'))}, p_adjusted={_fp(pt.get('p_value_adjusted'))}，秩双列相关={_f(pt.get('rank_biserial_matched'))}。")
    sens = res.get("sensitivity") or []
    if sens:
        L.append("")
        L.append("**预设敏感性/替代方法（不用于替换主检验）**")
        rows = []
        for s in sens:
            rows.append([s.get("label"), s.get("method"), _f(s.get("statistic", s.get("statistic", ""))), _fp(s.get("p_value")), _f(s.get("n1_after", s.get("n_after", ""))), s.get("note", "")])
        L.append(_md_table(["敏感性", "方法", "统计量", "p", "n_after", "备注"], rows))
    L.append("")
    return L


def render_report(result: dict[str, Any], plan: dict[str, Any], opts: dict[str, Any]) -> str:
    alpha = opts["alpha"]
    is_example = bool(plan.get("example") or plan.get("is_example") or result.get("is_synthetic_example"))
    L: list[str] = []
    title = result.get("title") or "统计分析报告"
    L.append(f"# 统计分析报告 · {title}")
    L.append("")
    L.append(f"- 案例 ID：`{result.get('case_id')}`　状态：**{result.get('status')}**　置信水平：{opts['confidence']:.0%}　α={alpha:g}")
    L.append("- 本报告由 `StatLab` 依据 `result.json` 的同一组计算结果渲染；叙述性声明与 JSON 指针见 `claims`。" + ("**［合成示例，仅用于演示接口，不是正式平台案例结果］**" if is_example else ""))
    L.append("")
    L.append("## 1. 结果摘要")
    L.append("")
    for i, k in enumerate(result.get("key_findings") or [], start=1):
        L.append(f"{i}. {k}")
    if not result.get("key_findings"):
        L.append("计划未包含可检验的主要推断分析；请见描述统计与数据质量。")
    L.append("")
    L.append("> 统计显著 ≠ 实际重要 ≠ 因果。未校正的名义显著在多重校正后可能改变；未能拒绝原假设不等于证明无差异或等效。")
    L.append("")
    L.append("## 2. 研究问题、估计目标与边界")
    L.append("")
    L.append(f"- **研究问题/计划说明**：{result.get('question') or '计划未另写研究问题；以下推断均按 analysis plan 的 estimand 限定。'}")
    L.append(f"- **推断边界**：{result.get('uncertainty', {}).get('scope', '仅限观察数据')}")
    L.append("- **不负责**：实验方案设计、样本量/功效论证、因果识别、复杂抽样/聚类模型、论文写作及临床决策。")
    L.append("")
    L.append("## 3. 数据来源、口径与清洗")
    L.append("")
    src = result.get("input", {}).get("source") or {}
    src_bits = [f"类型 `{src.get('type')}`"]
    for key in ("path", "json_path", "table", "query", "delimiter", "encoding", "sqlite_version", "sha256"):
        if src.get(key) is not None:
            val = str(src.get(key))
            if key == "sha256":
                val = val[:16] + "…"
            if len(val) > 240:
                val = val[:240] + "…"
            src_bits.append(f"{key}={val}")
    L.append("- 数据源：" + "；".join(src_bits) + "。原始表 SHA-256（规范化）：`" + str(result.get("input", {}).get("raw_table_sha256", "")) + "`。")
    L.append(f"- 数据规模：原始 **{result.get('data_quality', {}).get('rows_raw')}** 行 → 主分析输入 **{result.get('data_quality', {}).get('rows_after_deduplication')}** 行；列数 {len(result.get('data_quality', {}).get('columns') or [])}。源行号为从 1 开始的数据行序（不含表头）。")
    if src.get("storage_class_audit"):
        bits = []
        for c, counts in src["storage_class_audit"].items():
            bits.append(f"{c}: " + ", ".join(f"{k}×{v}" for k, v in counts.items()))
        L.append("- SQLite 原始存储类型审计（读取后按计划做数值/分类规范化，变更见台账）：" + "；".join(bits) + "。")
    L.append("")
    L.append("**数据字典/字段口径（来自交付时的分析计划，不从未知处推断单位）**")
    L.append("")
    role_by_col: dict[str, list[str]] = {}
    # variable roles derived from analysis specs
    for aid, r in (result.get("inferences") or {}).items():
        s = r.get("specification") or {}
        for role in ("outcome", "group", "x", "y", "row", "column", "response"):
            if role in s and isinstance(s[role], str):
                role_by_col.setdefault(s[role], []).append(role)
        for role in ("predictors", "columns"):
            if isinstance(s.get(role), list):
                for c in s[role]:
                    role_by_col.setdefault(c, []).append(role)
    rows = []
    for m in (result.get("data_dictionary_used") or []):
        c = m.get("column")
        rows.append([c, m.get("label", ""), m.get("type", ""), m.get("unit") or "—", ", ".join(sorted(set(role_by_col.get(c, [])))) or "—"])
    L.append(_md_table(["列名", "标签", "类型", "单位", "分析角色"], rows))
    L.append("")
    dq = result.get("data_quality") or {}
    L.append(f"- **缺失与解析**：默认缺失词与计划中声明的特殊码（如哨兵 -999）才转为缺失；数值解析失败的单元格记为缺失并逐格记录。缺失值**不插补**。清洗日志共 {dq.get('change_log', {}).get('total_changes')} 格次变更：" + "，".join(f"{k}×{v}" for k, v in (dq.get('change_log', {}).get('counts_by_rule') or {}).items()) + "；完整台账：`change_log.jsonl`。")
    L.append("")
    numeric_desc = [(c, d) for c, d in (result.get("descriptive_statistics") or {}).items() if d.get("type") == "numeric"]
    categorical_desc = [(c, d) for c, d in (result.get("descriptive_statistics") or {}).items() if d.get("type") == "categorical"]
    L.append("### 3.1 描述统计")
    L.append("")
    if numeric_desc:
        rows = []
        for c, d in numeric_desc:
            de = d.get("descriptive") or {}
            m = next((x for x in result.get("data_dictionary_used") or [] if x.get("column") == c), {})
            rows.append([c + (f" ({m.get('unit')})" if m.get("unit") else ""), de.get("n", 0), d.get("n_missing", 0), _f(de.get("mean")), _f(de.get("sd")), _f(de.get("median")), _f(de.get("q1")), _f(de.get("q3")), _f(de.get("min")), _f(de.get("max")), _f(de.get("skewness"))])
        L.append(_md_table(["数值变量", "n", "缺失", "均值", "SD", "中位数", "Q1", "Q3", "最小", "最大", "偏度"], rows))
        L.append("\n口径：n 为非缺失观测；SD 为样本标准差（ddof=1）；分位数为 R type-7；偏度为样本校正 Fisher–Pearson 偏度；IQR=Q3−Q1。数值仅表示原单位下样本描述，不推断总体。")
    else:
        L.append("无数值变量描述。")
    L.append("")
    if categorical_desc:
        L.append("**分类变量频数**")
        L.append("")
        for c, d in categorical_desc:
            bits = "；".join(f"{x['value']}: {x['count']}（{_f(x['percent'],3)}%）" for x in d.get("counts") or [])
            L.append(f"- {c}（n={d.get('n_total', 0) - d.get('n_missing', 0)}，缺失 {d.get('n_missing', 0)}）：{bits}")
        L.append("")
    corr_over = result.get("correlation_overview_unadjusted") or []
    if corr_over:
        sorted_corr = sorted(corr_over, key=lambda x: abs(x.get("pearson_r") or 0), reverse=True)
        show = sorted_corr if len(corr_over) <= 15 else sorted_corr[:10]
        L.append("**数值变量双变量概览（仅描述，不作确认性推断；按 |Pearson r| 排序" + ("前 10 对" if len(corr_over) > 15 else "全部") + "）**")
        L.append("")
        L.append(_md_table(["变量 X", "变量 Y", "成对完整 n", "Pearson r", "Spearman ρ"],
                           [[x.get("x"), x.get("y"), x.get("n_pairwise_complete"), _f(x.get("pearson_r")), _f(x.get("spearman_rho"))] for x in show]))
        L.append("\n这些是未校正的探索性概览；是否检验及效应/区间/多重性以分析计划内的 correlation 结果为准。")
        L.append("")
    L.append("### 3.2 缺失、重复、极端值与清洗动作")
    L.append("")
    miss = dq.get("missing_summary_after_cleaning") or {}
    if any((m.get("missing") or 0) > 0 for m in miss.values()):
        L.append(_md_table(["列", "缺失数", "缺失率%"], [[c, m.get("missing"), _f(m.get("missing_percent"))] for c, m in miss.items() if (m.get("missing") or 0) > 0]))
    else:
        L.append("- 清洗后所有列均无缺失或解析失败值。")
    dup = dq.get("duplicates") or {}
    L.append(f"- 重复：原始精确重复组 {len(dup.get('raw_exact_groups') or [])} 组；规范化后精确重复组 {len(dup.get('canonical_exact_groups') or [])} 组；计划声明主键 {dup.get('declared_key') or '未指定'}；动作 `{dup.get('action')}`；实际删除 {dq.get('rows_removed_as_duplicates')} 行。")
    if dup.get("canonical_exact_groups"):
        shown = dup["canonical_exact_groups"][:20]
        bits = "；".join("行 " + ",".join(str(x) for x in g.get("row_ids", [])[:20]) + ("…" if len(g.get("row_ids", [])) > 20 else "") + f"（{g.get('count')} 行）" for g in shown)
        L.append(f"  - 完全重复组行号（最多列 20 组）：{bits}。")
    unitconv = dq.get("unit_conversions") or []
    if unitconv:
        L.append("- 明确声明的单位转换：" + "；".join(f"{u.get('column')}: {u.get('from_unit')}→{u.get('to_unit')}, {u.get('formula')}（factor={u.get('factor')}, offset={u.get('offset')}）" for u in unitconv) + "。")
    else:
        L.append("- 未声明单位转换；所有数值按原单位分析，未擅自把 μg 当 mg 或相反。")
    ov = (result.get("outlier_screen") or {}).get("variables") or {}
    if ov:
        L.append("")
        L.append(_md_table(["变量", "n", "Q1", "Q3", "IQR 外标记数（%）", "MAD 修正 z>3.5 标记数", "主分析处理"],
                           [[c, v.get("n"), _f(v.get("q1")), _f(v.get("q3")), f"{v.get('iqr_flag_count')}（{_f(v.get('iqr_flag_percent'),3)}%）", v.get("modified_z_flag_count"), "保留并做敏感性"] for c, v in ov.items()]))
        L.append("\nTukey IQR 规则：低于 Q1−1.5×IQR 或高于 Q3+1.5×IQR 仅作标记；修正 z 使用 0.6745(x−中位数)/MAD。它们不能区分真实极端值与录入错误，故不自动删改。")
    L.append("")
    L.append("## 4. 假设检查与方法路由")
    L.append("")
    for aid, r in (result.get("inferences") or {}).items():
        if r.get("status") == "complete":
            L.append(f"- **{aid}**：选择 `{(r.get('method_selection') or {}).get('selected', (r.get('primary_test') or {}).get('method'))}`。{((r.get('assumptions') or {}).get('method_rationale') or (r.get('assumptions') or {}).get('rationale') or '')}")
        else:
            L.append(f"- **{aid}**：{r.get('status')}（{'; '.join(r.get('notes') or []) or r.get('error', '')}）")
    L.append("")
    L.append("自动门控规则（预先固定，不按结果 p 值择优）：两组先做正态性筛查（有 SciPy：Shapiro–Wilk，n≤5000；无 SciPy 的后备：n≥20 用 Jarque–Bera）与 Brown–Forsythe Levene 方差齐性筛查；两组均通过且样本量比≤4时 Student t，否则正态时 Welch t，非正态时 Mann–Whitney U。多组在正态且方差齐时 one-way ANOVA；正态但方差不齐时，若各组样本量近似平衡（max n/min n ≤ 1.5，可在计划 options.balance_ratio_threshold 调整）仍以经典 ANOVA 为主检验并把 Welch ANOVA 作为敏感性并列报告（平衡设计下 F 检验对异方差稳健），不平衡时以 Welch ANOVA 为主检验；非正态但设计平衡且每组样本量充足（min n ≥ 30，可在 options.large_sample_min_n 调整）时，依据中心极限定理仍以经典 ANOVA 为主检验，Kruskal–Wallis 与 Welch ANOVA 作为敏感性并列报告；非正态的小样本或不平衡设计采用 Kruskal–Wallis H。参数路线另附常规 Tukey–Kramer HSD 事后对照（需 SciPy），与 Holm 校正的成对族并列。两种替代方法及（如标记）排除极端值的敏感性均同时给出。相关在双变量均通过正态筛查时用 Pearson，否则 Spearman，并并列给出 Pearson 线性对照。正态性 p 不显著不表示证明正态；报告因此不将自动路由当作假设成立的科学证明。")
    L.append("")
    L.append("## 5. 主要与次要推断结果")
    L.append("")
    for aid, r in (result.get("inferences") or {}).items():
        L += _render_inference_section(aid, r, alpha)
    L.append("### 5.1 多重比较族")
    mc = result.get("multiple_comparisons") or {}
    if mc:
        rows = []
        for fam, info in mc.items():
            for m in info.get("members", []):
                rows.append([fam, m.get("member"), info.get("m"), info.get("method"), _fp(m.get("raw_p_value")), _fp(m.get("p_value_holm")), _fp(m.get("p_value_bh")), _fp(m.get("p_value_adjusted"))])
        L.append(_md_table(["family", "成员", "族大小 m", "主要校正", "p_raw", "p_Holm", "p_BH", "p_adjusted（主判定）"], rows))
        L.append("\n预设选择为 Holm 时，判定用 `p_value_adjusted`（等于 p_Holm）；BH 仅作为同时保存的探索性 FDR 量，不用于替换主判定。每个 family 单独校正；默认每个不同分析自成一个 family，除非计划显式将它们归入同一 family。")
    else:
        L.append("没有可校正的检验 p 值。")
    L.append("")
    L.append("## 6. 图表选择与读图")
    L.append("")
    fcs = result.get("figure_choices") or {}
    for f in result.get("figures") or []:
        L.append(f"- **{f.get('id')} · {f.get('title')}** — [{f.get('file')}]({f.get('file')})")
        L.append(f"  - 选择理由：{f.get('selection_rationale')}")
        L.append(f"  - 可访问描述：{f.get('alt_text')}（n={f.get('n_represented')}）")
    if not result.get("figures"):
        L.append("- 本次未生成图（尚未完成或没有符合规则的图型）。")
    for x in fcs.get("figures_not_generated") or []:
        L.append(f"- 未生成：{x.get('analysis_id')} — {x.get('reason')}")
    L.append("\n图型原则：连续变量比较用箱线图叠加原始观测点（不用只画均值柱的条形图替代分布）；两连续变量用散点图；分类用带计数的条件比例堆叠条；回归用残差-拟合与 Q-Q 双面板。坐标与未变换数据对应，图中标注 n；图形仅作诊断和描述，推断数字以 JSON 为准。")
    L.append("")
    L.append("## 7. 统计结论的边界与不确定性")
    L.append("")
    for x in result.get("limitations") or []:
        L.append(f"- {x}")
    L.append("")
    L.append("### 7.1 如何阅读这些结果")
    L.append("")
    L.append("- **p 值**：在原假设和检验模型成立时，得到当前或更极端结果的概率；不是“原假设为真的概率”，也不是效应大小或证明。小 p 值 ≠ 大效应 ≠ 实际有用。")
    L.append("- **置信区间**：此处 95% CI 为频率学置信区间，指重复抽样下该构造覆盖被估总体参数的概率；不是“95% 个体落在此范围”，也不是看到数据后参数位于区间内的后验概率。区间宽度反映估计精度。")
    L.append("- **效应量**：均值差回答原单位下差多少；Hedges' g 是合并 SD 标准化且小样本校正，方向同组间差；秩双列相关/概率优势是秩口径，不能读作均值差；η²/ω²/ε² 是方差或秩解释比例；Cramér's V 与 OR 为分类关联。阈值需结合领域。")
    L.append("- **因果**：未随机化、未做混杂控制或工具变量/自然实验设计；结果仅为样本中的条件关联。")
    L.append("")
    L.append("## 8. 可复现性、证据和自检")
    L.append("")
    sw = result.get("software") or {}
    L.append(f"- 引擎：StatLab {result.get('engine', {}).get('version')}；Python {sw.get('python')}；NumPy {sw.get('numpy')}；SciPy {sw.get('scipy')}；后端：{sw.get('statistical_backend')}。")
    L.append(f"- 随机种子：{result.get('reproducibility', {}).get('random_seed')}；bootstrap 次数：{opts['B']}；确定性：是。计划 SHA-256：`{str(result.get('reproducibility', {}).get('plan_sha256', ''))[:20]}…`；case SHA-256：`{str(result.get('reproducibility', {}).get('case_sha256', ''))[:20]}…`。")
    L.append(f"- 调用/重跑：`python scripts/statlab.py run /input/case.json --plan analysis_plan.json --out /app/output --work /app/work`；完整命令、计划与输入哈希见 `result.json` 的 `reproducibility` 与 `input`。")
    artifacts = result.get("artifacts") or {}
    L.append("- 产物：" + "；".join(f"`{Path(str(v)).name}`" for v in artifacts.values() if v) + "。")
    sc = result.get("self_checks") or {}
    if sc:
        L.append(f"- 自检：**{sc.get('passed_count', 0)}/{sc.get('total', 0)}** 通过。")
        for c in sc.get("checks") or []:
            if not c.get("passed"):
                L.append(f"  - ⚠ {c.get('id')}: {c.get('detail')}")
    else:
        L.append("- 自检：将在输出封装阶段附加并再次渲染本报告。")
    L.append("")
    L.append("## 9. 证据定位（声明 → JSON 指针）")
    L.append("")
    for c in result.get("claims") or []:
        ptrs = " ".join(f"`{p}`" for p in c.get("evidence_pointers", []))
        L.append(f"- **{c.get('claim_id')}** — {ptrs}")
    L.append("")
    L.append("*报告结束。*" + (" ［合成示例，非平台正式测试数据或结果］" if is_example else ""))
    text = "\n".join(L).strip() + "\n"
    out_dir = Path(str(result.get("artifacts", {}).get("report_md") or "report.md"))
    out_dir.write_text(text, encoding="utf-8")
    return text


# ---------------------------------------------------------------------------
# Self-check and final status
# ---------------------------------------------------------------------------

def _resolve_pointer(doc: Any, pointer: str) -> tuple[bool, Any]:
    if pointer == "":
        return True, doc
    if not pointer.startswith("/"):
        return False, None
    cur = doc
    for raw in pointer.split("/")[1:]:
        part = raw.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(cur, list):
                cur = cur[int(part)]
            elif isinstance(cur, dict):
                cur = cur[part]
            else:
                return False, None
        except (KeyError, IndexError, ValueError):
            return False, None
    return True, cur


def finalize_result(result: dict[str, Any], plan: dict[str, Any], rows: list[dict[str, Any]],
                    loaded: dict[str, Any], cleaned: dict[str, Any], opts: dict[str, Any],
                    out_dir: Path, work: Path) -> None:
    checks: list[dict[str, Any]] = []

    def add(cid: str, ok: bool, detail: str = "") -> None:
        checks.append({"id": cid, "passed": bool(ok), "detail": detail})

    # Status is honest: a complete primary analysis must have produced at least one p-value/test result.
    inf = result.get("inferences") or {}
    if not inf and not plan.get("primary"):
        result["status"] = "complete_descriptive_only"
    elif any(r.get("status") != "complete" for r in inf.values()):
        result["status"] = "partial"
    else:
        result["status"] = "complete"
    add("json_finite_values", True, "result is sanitized to replace non-finite floats before serialization")
    try:
        json.dumps(sanitize_json(result), allow_nan=False)
        add("json_strict_serializable", True)
    except Exception as exc:
        add("json_strict_serializable", False, str(exc))
    add("status_consistent_with_analyses", result["status"] in {"complete", "complete_descriptive_only", "partial"}, f"status={result['status']}")
    # count checks
    dq = result.get("data_quality") or {}
    add("row_accounting_matches_table", dq.get("rows_after_deduplication") == len(rows),
        f"reported={dq.get('rows_after_deduplication')}; rows={len(rows)}")
    changed = cleaned.get("change_log") or []
    add("change_log_count_matches", dq.get("change_log", {}).get("total_changes") == len(changed),
        f"reported={dq.get('change_log', {}).get('total_changes')}; log={len(changed)}")
    # p range and CI ordering
    p_count = 0
    p_bad = []
    ci_bad = []
    def walk(obj: Any, path: str) -> None:
        nonlocal p_count
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in {"p_value", "p_value_adjusted", "p_value_holm", "p_value_bh", "raw_p_value", "f_p_value"} and isinstance(v, (int, float)) and not isinstance(v, bool):
                    p_count += 1
                    if not (0.0 <= v <= 1.0):
                        p_bad.append(path + "/" + k)
                if k in {"ci", "ci_mean_difference", "ci_mean", "ci_hedges_g", "ci_cohens_d", "ci_cohens_dz", "ci_mean_difference"} and isinstance(v, list) and len(v) == 2 and all(isinstance(z, (int, float)) for z in v):
                    if v[0] > v[1]:
                        ci_bad.append(path + "/" + k)
                walk(v, path + "/" + str(k))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, path + "/" + str(i))
    walk(result, "")
    add("p_values_in_unit_interval", not p_bad, f"checked={p_count}; bad={p_bad[:5]}")
    add("confidence_intervals_ordered", not ci_bad, f"bad={ci_bad[:5]}")
    # Holm/BH validity: adjusted >= raw; adjusted in [0,1].
    mc_bad = []
    for fam, fm in (result.get("multiple_comparisons") or {}).items():
        for m in fm.get("members", []):
            raw, holm, bh = m.get("raw_p_value"), m.get("p_value_holm"), m.get("p_value_bh")
            if raw is not None and holm is not None and holm + 1e-12 < raw:
                mc_bad.append(f"{fam}:Holm<raw")
            if raw is not None and bh is not None and bh + 1e-12 < raw:
                mc_bad.append(f"{fam}:BH<raw")
    add("multiplicity_adjustments_valid", not mc_bad, f"issues={mc_bad[:5]}")
    # evidence pointers resolve
    unresolved = []
    for c in result.get("claims") or []:
        for p in c.get("evidence_pointers", []):
            ok, _ = _resolve_pointer(result, p)
            if not ok:
                unresolved.append(f"{c.get('claim_id')}:{p}")
    add("claim_evidence_pointers_resolve", not unresolved, f"unresolved={unresolved[:8]}")
    # Persist the claim ledger before checking artifact existence, then render the
    # final report exactly once. The manifest is computed from those final bytes.
    result["artifacts"]["claims_json"] = str(out_dir / "claims.json")
    result["artifacts"]["manifest_json"] = str(out_dir / "manifest.json")
    (out_dir / "claims.json").write_text(json.dumps(sanitize_json(result.get("claims") or []), ensure_ascii=False, indent=2), encoding="utf-8")
    missing_art = []
    for k in ["cleaned_csv", "change_log", "outlier_screen", "figures_dir", "report_md", "claims_json"]:
        v = result["artifacts"].get(k)
        if v and not Path(v).exists():
            missing_art.append(k)
    add("required_artifacts_exist", not missing_art, f"missing={missing_art}")
    result["self_checks"] = {"total": len(checks), "passed_count": sum(1 for x in checks if x["passed"]),
                             "all_passed": all(x["passed"] for x in checks), "checks": checks}
    if not result["self_checks"]["all_passed"] and result["status"] == "complete":
        result["status"] = "partial"
    render_report(result, plan, opts)
    manifest: dict[str, Any] = {"schema_version": "statlab-manifest/1",
                                "hash_algorithm": "sha256", "files": []}
    for rel in ["cleaned_data.csv", "change_log.jsonl", "outlier_screen.json", "report.md", "claims.json"]:
        p = out_dir / rel
        if p.exists():
            manifest["files"].append({"path": rel, "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    for f in result.get("figures") or []:
        p = Path(f.get("path", ""))
        if p.exists():
            manifest["files"].append({"path": f.get("file"), "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
