"""Deterministic, dependency-free SVG figures chosen by analysis design."""
from __future__ import annotations

import html
import math
import random
import re
from pathlib import Path
from typing import Any

from . import numeric as nm

COLORS = ["#2F6DB3", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#7A5195", "#EF8636"]


def _esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def _fmt(v: float, digits: int = 4) -> str:
    if v is None or not math.isfinite(v):
        return "NA"
    if v != 0 and (abs(v) >= 1e5 or abs(v) < 1e-4):
        return f"{v:.{max(1, digits - 1)}e}"
    return f"{v:.{digits}g}"


def _nice_step(span: float, target: int = 6) -> float:
    if span <= 0 or not math.isfinite(span):
        return 1.0
    raw = span / max(1, target)
    mag = 10 ** math.floor(math.log10(raw))
    frac = raw / mag
    if frac <= 1:
        n = 1
    elif frac <= 2:
        n = 2
    elif frac <= 5:
        n = 5
    else:
        n = 10
    return n * mag


def _ticks(lo: float, hi: float, target: int = 6) -> list[float]:
    if hi <= lo:
        hi = lo + (abs(lo) * 0.1 if lo else 1.0)
    step = _nice_step(hi - lo, target)
    start = math.ceil((lo - 1e-12 * abs(step)) / step) * step
    out = []
    x = start
    k = 0
    while x <= hi + 1e-9 * abs(step) and k < 100:
        out.append(0.0 if abs(x) < 1e-15 * step else x)
        x += step
        k += 1
    return out


def _wrap_start(width: int, height: int, title: str, desc: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(desc)}">'
            f'<style>text{{font-family:"Segoe UI","Noto Sans CJK SC","Microsoft YaHei",Arial,sans-serif;fill:#1f2937}} .title{{font-size:20px;font-weight:650}} .axislabel{{font-size:13px}} .tick{{font-size:12px;fill:#4b5563}} .small{{font-size:12px;fill:#4b5563}}</style>'
            f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>'
            f'<text class="title" x="24" y="32">{_esc(title)}</text>')


def _svg_save(text: str, path: Path, alt: str) -> None:
    # Title is also accessible metadata rather than rasterized text.
    path.write_text(text + f"<title>{_esc(alt)}</title></svg>", encoding="utf-8")


def _safe_name(aid: str, index: int) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(aid)).strip("._") or "analysis"
    return f"{index:02d}_{s}.svg"


def _group_distribution_svg(res: dict[str, Any], rows: list[dict[str, Any]], width: int = 960, height: int = 580) -> tuple[str, str, int]:
    spec = res["specification"]
    outcome, group = spec["outcome"], spec["group"]
    om = (res.get("variables") or {}).get("outcome") or {}
    gm = (res.get("variables") or {}).get("group") or {}
    descs = res.get("group_descriptives") or []
    groups: list[tuple[str, Any, list[float]]] = []
    for d in descs:
        k = str(d["level_key"])
        vals = []
        for r in rows:
            if r.get(group) is None or r.get(outcome) is None:
                continue
            key = str(r[group])
            if key != k and isinstance(r[group], float) and r[group].is_integer() and str(int(r[group])) == k:
                key = str(int(r[group]))
            if key == k:
                vals.append(float(r[outcome]))
        if vals:
            groups.append((k, d["level"], vals))
    if not groups:
        return "", "no observed groups", 0
    allv = [v for _, _, g in groups for v in g]
    lo, hi = min(allv), max(allv)
    if hi == lo:
        pad = max(1.0, abs(lo) * 0.1)
    else:
        pad = (hi - lo) * 0.06
    ymin, ymax = lo - pad, hi + pad
    left, right, top, bottom = 86, 28, 86, 104
    pw, ph = width - left - right, height - top - bottom

    def yp(v: float) -> float:
        return top + (ymax - v) / (ymax - ymin) * ph

    title = f"{om.get('label', outcome)} by {gm.get('label', group)}: distribution, n and spread"
    alt = (f"Box plots with jittered observations of {om.get('label', outcome)}"
           + (f" ({om.get('unit')})" if om.get("unit") else "") + f" by {gm.get('label', group)}; n={len(allv)}.")
    parts = [_wrap_start(width, height, title, alt)]
    parts.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="#fbfdff" stroke="#cbd5e1"/>')
    for tick in _ticks(ymin, ymax, 6):
        y = yp(tick)
        if top - 1 <= y <= top + ph + 1:
            parts.append(f'<line x1="{left}" y1="{y:.2f}" x2="{left + pw}" y2="{y:.2f}" stroke="#e5e7eb" stroke-width="1"/>')
            parts.append(f'<text class="tick" x="{left - 10}" y="{y + 4:.2f}" text-anchor="end">{_esc(_fmt(tick))}</text>')
    unit = f" ({om.get('unit')})" if om.get("unit") else ""
    parts.append(f'<text class="axislabel" x="22" y="{top + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 22 {top + ph / 2:.1f})">{_esc(om.get("label", outcome) + unit)}</text>')
    slot = pw / len(groups)
    boxw = min(86.0, slot * 0.42)
    rng = random.Random(918273 + len(groups))
    for i, (key, label, vals) in enumerate(groups):
        cx = left + (i + 0.5) * slot
        color = COLORS[i % len(COLORS)]
        q1, med, q3 = nm.quantile(vals, 0.25), nm.quantile(vals, 0.5), nm.quantile(vals, 0.75)
        iqr = q3 - q1
        lowf, highf = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        within = [v for v in vals if lowf <= v <= highf]
        wlo, whi = min(within) if within else q1, max(within) if within else q3
        parts.append(f'<line x1="{cx:.1f}" y1="{yp(wlo):.2f}" x2="{cx:.1f}" y2="{yp(whi):.2f}" stroke="{color}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - boxw * .22:.1f}" y1="{yp(wlo):.2f}" x2="{cx + boxw * .22:.1f}" y2="{yp(wlo):.2f}" stroke="{color}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - boxw * .22:.1f}" y1="{yp(whi):.2f}" x2="{cx + boxw * .22:.1f}" y2="{yp(whi):.2f}" stroke="{color}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - boxw / 2:.1f}" y="{yp(q3):.2f}" width="{boxw:.1f}" height="{max(.7, yp(q1) - yp(q3)):.2f}" fill="{color}" fill-opacity=".16" stroke="{color}" stroke-width="1.7"/>')
        parts.append(f'<line x1="{cx - boxw / 2:.1f}" y1="{yp(med):.2f}" x2="{cx + boxw / 2:.1f}" y2="{yp(med):.2f}" stroke="#111827" stroke-width="2.6"/>')
        # jittered raw observations: deterministic, every observed value is represented
        for j, v in enumerate(vals):
            jx = cx + rng.uniform(-boxw * 0.39, boxw * 0.39)
            parts.append(f'<circle cx="{jx:.1f}" cy="{yp(v):.2f}" r="2.15" fill="{color}" fill-opacity="0.42"/>')
        meanv = nm.mean(vals)
        my = yp(meanv)
        parts.append(f'<path d="M {cx:.1f} {my - 5:.1f} L {cx + 5:.1f} {my:.1f} L {cx:.1f} {my + 5:.1f} L {cx - 5:.1f} {my:.1f} Z" fill="#ffffff" stroke="#111827" stroke-width="1.3"/>')
        parts.append(f'<text class="axislabel" x="{cx:.1f}" y="{top + ph + 24}" text-anchor="middle">{_esc(label)[:38]}</text>')
        parts.append(f'<text class="small" x="{cx:.1f}" y="{top + ph + 42}" text-anchor="middle">n={len(vals)}; median={_fmt(med, 4)}</text>')
    parts.append(f'<text class="small" x="{width - right}" y="{height - 20}" text-anchor="end">Box: median and IQR. Whiskers: most extreme values within 1.5×IQR. Diamond: mean. Dots: every observation, jittered horizontally.</text>')
    return "".join(parts), alt, len(allv)


def _scatter_svg(res: dict[str, Any], rows: list[dict[str, Any]], width: int = 960, height: int = 600) -> tuple[str, str, int]:
    spec = res["specification"]
    xcol, ycol = spec["x"], spec["y"]
    xm = (res.get("variables") or {}).get("x") or {}
    ym = (res.get("variables") or {}).get("y") or {}
    pairs = [(float(r[xcol]), float(r[ycol])) for r in rows if nm.finite(r.get(xcol)) and nm.finite(r.get(ycol))]
    if not pairs:
        return "", "no complete pairs", 0
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    xlo, xhi, ylo, yhi = min(xs), max(xs), min(ys), max(ys)
    xpad = (xhi - xlo) * 0.05 if xhi > xlo else max(1.0, abs(xlo) * .05)
    ypad = (yhi - ylo) * 0.07 if yhi > ylo else max(1.0, abs(ylo) * .05)
    xmin, xmax, ymin, ymax = xlo - xpad, xhi + xpad, ylo - ypad, yhi + ypad
    left, right, top, bottom = 86, 30, 86, 80
    pw, ph = width - left - right, height - top - bottom

    def xp(v: float) -> float:
        return left + (v - xmin) / (xmax - xmin) * pw

    def yp(v: float) -> float:
        return top + (ymax - v) / (ymax - ymin) * ph

    title = f"{ym.get('label', ycol)} vs {xm.get('label', xcol)}: scatter and association"
    pt = res.get("primary_test") or {}
    statname = pt.get("statistic_name") or res.get("method_selection", {}).get("selected", "correlation")
    alt = (f"Scatter plot of {len(pairs)} complete pairs for {ym.get('label', ycol)} against {xm.get('label', xcol)}; "
           f"{statname}={_fmt(pt.get('statistic'), 4)}.")
    parts = [_wrap_start(width, height, title, alt)]
    parts.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="#fbfdff" stroke="#cbd5e1"/>')
    for tick in _ticks(xmin, xmax, 7):
        x = xp(tick)
        if left <= x <= left + pw:
            parts.append(f'<line x1="{x:.2f}" y1="{top}" x2="{x:.2f}" y2="{top + ph}" stroke="#e5e7eb"/>')
            parts.append(f'<text class="tick" x="{x:.2f}" y="{top + ph + 21}" text-anchor="middle">{_esc(_fmt(tick))}</text>')
    for tick in _ticks(ymin, ymax, 6):
        y = yp(tick)
        if top <= y <= top + ph:
            parts.append(f'<line x1="{left}" y1="{y:.2f}" x2="{left + pw}" y2="{y:.2f}" stroke="#e5e7eb"/>')
            parts.append(f'<text class="tick" x="{left - 9}" y="{y + 4:.2f}" text-anchor="end">{_esc(_fmt(tick))}</text>')
    if pt.get("method") == "pearson":
        vx, cov = nm.variance(xs), math.fsum((a - nm.mean(xs)) * (b - nm.mean(ys)) for a, b in zip(xs, ys)) / (len(xs) - 1)
        slope = cov / vx if vx > 0 else 0.0
        intercept = nm.mean(ys) - slope * nm.mean(xs)
        parts.append(f'<line x1="{xp(xmin):.1f}" y1="{yp(intercept + slope * xmin):.1f}" x2="{xp(xmax):.1f}" y2="{yp(intercept + slope * xmax):.1f}" stroke="#D55E00" stroke-width="2" stroke-dasharray="6 4" opacity=".9"/>')
    for a, b in pairs:
        parts.append(f'<circle cx="{xp(a):.2f}" cy="{yp(b):.2f}" r="2.8" fill="#2F6DB3" fill-opacity="0.52"/>')
    unitx = f" ({xm.get('unit')})" if xm.get("unit") else ""
    unity = f" ({ym.get('unit')})" if ym.get("unit") else ""
    parts.append(f'<text class="axislabel" x="{left + pw / 2:.1f}" y="{height - 18}" text-anchor="middle">{_esc(xm.get("label", xcol) + unitx)}</text>')
    parts.append(f'<text class="axislabel" x="22" y="{top + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 22 {top + ph / 2:.1f})">{_esc(ym.get("label", ycol) + unity)}</text>')
    note = f"n = {len(pairs)} complete pairs; {statname} = {_fmt(pt.get('statistic'), 4)}; p = {_fmt(pt.get('p_value'), 4)}"
    parts.append(f'<text class="small" x="{left + 12}" y="{top + 22}">{_esc(note)}</text>')
    if pt.get("method") == "pearson":
        parts.append(f'<line x1="{left + 12}" y1="{top + 40}" x2="{left + 48}" y2="{top + 40}" stroke="#D55E00" stroke-width="2" stroke-dasharray="6 4"/><text class="small" x="{left + 56}" y="{top + 44}">OLS line (descriptive)</text>')
    return "".join(parts), alt, len(pairs)


def _contingency_svg(res: dict[str, Any], width: int = 960) -> tuple[str, str, int]:
    pt = res.get("primary_test") or {}
    rows_l, cols_l, tab = pt.get("row_variable_levels") or [], pt.get("column_variable_levels") or [], pt.get("observed_counts") or []
    if not tab:
        return "", "empty contingency table", 0
    nrow = len(rows_l)
    height = max(400, 210 + nrow * 66)
    left, right, top, bottom = 160, 250, 86, 70
    pw, ph = width - left - right, height - top - bottom
    title = f"Composition across {res.get('variables', {}).get('column', {}).get('label')}, within {res.get('variables', {}).get('row', {}).get('label')} groups"
    alt = f"100% stacked horizontal bars of column category composition within each row group; total n={pt.get('n')}."
    parts = [_wrap_start(width, height, title, alt)]
    for i, (lv, counts) in enumerate(zip(rows_l, tab)):
        y = top + i * (ph / max(1, nrow)) + 8
        bh = min(38, ph / max(1, nrow) - 14)
        total = sum(counts)
        parts.append(f'<text class="axislabel" x="{left - 12}" y="{y + bh / 2 + 4:.1f}" text-anchor="end">{_esc(lv)} (n={total})</text>')
        x = left
        for j, cnt in enumerate(counts):
            w = pw * cnt / total if total else 0
            if w > 0:
                parts.append(f'<rect x="{x:.2f}" y="{y:.1f}" width="{max(0.5, w):.2f}" height="{bh:.1f}" fill="{COLORS[j % len(COLORS)]}" stroke="#ffffff" stroke-width="1"/>')
                if w >= 45:
                    parts.append(f'<text x="{x + w / 2:.1f}" y="{y + bh / 2 + 4:.1f}" text-anchor="middle" style="font-size:12px;fill:#ffffff;font-weight:600">{cnt} ({100 * cnt / total:.1f}%)</text>')
                x += w
    # legend to the right in a compact vertical list
    lx, ly = width - right + 25, top + 8
    for j, cl in enumerate(cols_l):
        parts.append(f'<rect x="{lx}" y="{ly + j * 23}" width="13" height="13" fill="{COLORS[j % len(COLORS)]}"/>')
        parts.append(f'<text class="small" x="{lx + 20}" y="{ly + j * 23 + 11}">{_esc(cl)}</text>')
    parts.append(f'<text class="small" x="{left}" y="{height - 18}">Bars are row-conditional percentages; raw counts are printed where space permits. Association measured by {_esc(pt.get("method"))}.</text>')
    return "".join(parts), alt, int(pt.get("n") or 0)


def _regression_svg(res: dict[str, Any], rows: list[dict[str, Any]], width: int = 1000, height: int = 500) -> tuple[str, str, int]:
    spec = res["specification"]
    ycol, xs = spec["response"], list(spec["predictors"])
    pt = res.get("primary_test") or {}
    coefs = {c["term"]: c["coefficient"] for c in pt.get("coefficients", [])}
    valid = [r for r in rows if nm.finite(r.get(ycol)) and all(nm.finite(r.get(x)) for x in xs)]
    if not valid or not coefs:
        return "", "no valid regression data", 0
    ys = [float(r[ycol]) for r in valid]
    fitted = [coefs.get("intercept", 0.0) + math.fsum(coefs.get(x, 0.0) * float(r[x]) for x in xs) for r in valid]
    resid = [y - yh for y, yh in zip(ys, fitted)]
    n = len(valid)
    title = f"OLS diagnostics for {res.get('variables', {}).get('response', {}).get('label', ycol)}: residual vs fitted and Q-Q"
    alt = f"Two-panel diagnostic figure with n={n}: residual vs fitted values, and normal Q-Q plot of residuals."
    parts = [_wrap_start(width, height, title, alt)]
    lefts = [80, 590]
    pws, ptop, pbot = 365, 88, 430
    for panel in range(2):
        lx = lefts[panel]
        parts.append(f'<rect x="{lx}" y="{ptop}" width="{pws}" height="{pbot - ptop}" fill="#fbfdff" stroke="#cbd5e1"/>')

    def mapv(v: float, lo: float, hi: float, lx: int) -> float:
        return lx + (v - lo) / (hi - lo) * pws if hi > lo else lx + pws / 2

    # panel 1: residual vs fitted
    fl, fh = min(fitted), max(fitted)
    rl, rh = min(resid + [0.0]), max(resid + [0.0])
    if fh == fl:
        fh = fl + 1
    if rh == rl:
        rh = rl + 1
    fpad, rpad = (fh - fl) * .05, (rh - rl) * .07
    fl, fh, rl, rh = fl - fpad, fh + fpad, rl - rpad, rh + rpad
    lx = lefts[0]
    for tick in _ticks(rl, rh, 5):
        y = ptop + (rh - tick) / (rh - rl) * (pbot - ptop)
        parts.append(f'<line x1="{lx}" y1="{y:.2f}" x2="{lx + pws}" y2="{y:.2f}" stroke="#e5e7eb"/>')
        parts.append(f'<text class="tick" x="{lx - 8}" y="{y + 4:.2f}" text-anchor="end">{_esc(_fmt(tick))}</text>')
    for tick in _ticks(fl, fh, 5):
        x = mapv(tick, fl, fh, lx)
        parts.append(f'<line x1="{x:.2f}" y1="{ptop}" x2="{x:.2f}" y2="{pbot}" stroke="#e5e7eb"/>')
        parts.append(f'<text class="tick" x="{x:.2f}" y="{pbot + 18}" text-anchor="middle">{_esc(_fmt(tick))}</text>')
    y0 = ptop + (rh - 0.0) / (rh - rl) * (pbot - ptop)
    parts.append(f'<line x1="{lx}" y1="{y0:.2f}" x2="{lx + pws}" y2="{y0:.2f}" stroke="#D55E00" stroke-dasharray="5 4" stroke-width="1.4"/>')
    for fv, rv in zip(fitted, resid):
        parts.append(f'<circle cx="{mapv(fv, fl, fh, lx):.2f}" cy="{ptop + (rh - rv) / (rh - rl) * (pbot - ptop):.2f}" r="2.6" fill="#2F6DB3" fill-opacity=".5"/>')
    parts.append(f'<text class="axislabel" x="{lx + pws / 2:.1f}" y="{pbot + 42}" text-anchor="middle">Fitted value</text>')
    parts.append(f'<text class="axislabel" x="20" y="{(ptop + pbot) / 2:.1f}" text-anchor="middle" transform="rotate(-90 20 {(ptop + pbot) / 2:.1f})">Residual (observed − fitted)</text>')
    parts.append(f'<text class="small" x="{lx + 8}" y="{ptop - 10}">Residual vs fitted</text>')

    # panel 2: normal Q-Q plot of residuals
    s = sorted(resid)
    zs = [nm.normal_ppf((i + 0.375) / (n + 0.25)) for i in range(n)]
    zlo, zhi = min(zs), max(zs)
    zpad = (zhi - zlo) * .05 if zhi > zlo else 1
    zlo, zhi = zlo - zpad, zhi + zpad
    qlo, qhi = min(s + [0.0]), max(s + [0.0])
    if qhi == qlo:
        qhi = qlo + 1
    qpad = (qhi - qlo) * .07
    qlo, qhi = qlo - qpad, qhi + qpad
    lx = lefts[1]
    for tick in _ticks(qlo, qhi, 5):
        y = ptop + (qhi - tick) / (qhi - qlo) * (pbot - ptop)
        parts.append(f'<line x1="{lx}" y1="{y:.2f}" x2="{lx + pws}" y2="{y:.2f}" stroke="#e5e7eb"/>')
        parts.append(f'<text class="tick" x="{lx - 8}" y="{y + 4:.2f}" text-anchor="end">{_esc(_fmt(tick))}</text>')
    for tick in _ticks(zlo, zhi, 5):
        x = lx + (tick - zlo) / (zhi - zlo) * pws
        parts.append(f'<line x1="{x:.2f}" y1="{ptop}" x2="{x:.2f}" y2="{pbot}" stroke="#e5e7eb"/>')
        parts.append(f'<text class="tick" x="{x:.2f}" y="{pbot + 18}" text-anchor="middle">{_esc(_fmt(tick))}</text>')
    # reference line through quartiles
    z25, z75 = nm.normal_ppf(0.25), nm.normal_ppf(0.75)
    r25, r75 = nm.quantile(s, .25), nm.quantile(s, .75)
    slope = (r75 - r25) / (z75 - z25) if z75 != z25 else 0.0
    inter = r25 - slope * z25
    parts.append(f'<line x1="{lx + (zlo - zlo) / (zhi - zlo) * pws:.1f}" y1="{ptop + (qhi - (inter + slope * zlo)) / (qhi - qlo) * (pbot - ptop):.1f}" x2="{lx + (zhi - zlo) / (zhi - zlo) * pws:.1f}" y2="{ptop + (qhi - (inter + slope * zhi)) / (qhi - qlo) * (pbot - ptop):.1f}" stroke="#D55E00" stroke-width="1.8" stroke-dasharray="6 4"/>')
    for z, q in zip(zs, s):
        parts.append(f'<circle cx="{lx + (z - zlo) / (zhi - zlo) * pws:.2f}" cy="{ptop + (qhi - q) / (qhi - qlo) * (pbot - ptop):.2f}" r="2.6" fill="#009E73" fill-opacity=".55"/>')
    parts.append(f'<text class="axislabel" x="{lx + pws / 2:.1f}" y="{pbot + 42}" text-anchor="middle">Theoretical normal quantile</text>')
    parts.append(f'<text class="axislabel" x="510" y="{(ptop + pbot) / 2:.1f}" text-anchor="middle" transform="rotate(-90 510 {(ptop + pbot) / 2:.1f})">Ordered residual</text>')
    parts.append(f'<text class="small" x="{lx + 8}" y="{ptop - 10}">Normal Q-Q plot of residuals</text>')
    parts.append(f'<text class="small" x="24" y="{height - 16}">Diagnostic screening: points follow the dashed line approximately if residuals are close to normal; these plots do not by themselves prove an OLS assumption.</text>')
    return "".join(parts), alt, n


def _histogram_svg(res: dict[str, Any], rows: list[dict[str, Any]], width: int = 960, height: int = 520) -> tuple[str, str, int]:
    spec = res["specification"]
    kind = res["kind"]
    if kind == "one_sample":
        col = spec["outcome"]
        vals = [float(r[col]) for r in rows if nm.finite(r.get(col))]
        label = res.get("variables", {}).get("outcome", {}).get("label", col)
    else:
        cols = spec["columns"]
        vals = [float(r[cols[0]]) - float(r[cols[1]]) for r in rows if nm.finite(r.get(cols[0])) and nm.finite(r.get(cols[1]))]
        label = f"{cols[0]} minus {cols[1]}"
    if len(vals) < 2:
        return "", "not enough observations", 0
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1.0
    nb = min(24, max(8, int(round(math.sqrt(len(vals))))))
    counts = [0] * nb
    for v in vals:
        j = min(nb - 1, int((v - lo) / (hi - lo) * nb))
        counts[j] += 1
    top_count = max(counts)
    left, right, top, bottom = 78, 30, 86, 75
    pw, ph = width - left - right, height - top - bottom
    title = f"Distribution of {label} with histogram"
    alt = f"Histogram of {len(vals)} observations for {label}."
    parts = [_wrap_start(width, height, title, alt)]
    parts.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="#fbfdff" stroke="#cbd5e1"/>')
    for tick in _ticks(0, top_count * 1.08, 5):
        y = top + ph - tick / (top_count * 1.08) * ph
        parts.append(f'<line x1="{left}" y1="{y:.2f}" x2="{left + pw}" y2="{y:.2f}" stroke="#e5e7eb"/>')
        parts.append(f'<text class="tick" x="{left - 8}" y="{y + 4:.2f}" text-anchor="end">{_esc(_fmt(tick))}</text>')
    for j in range(nb):
        x = left + j * pw / nb
        bh = counts[j] / (top_count * 1.08) * ph
        parts.append(f'<rect x="{x + 1:.2f}" y="{top + ph - bh:.2f}" width="{pw / nb - 2:.2f}" height="{bh:.2f}" fill="#2F6DB3" fill-opacity=".72"/>')
    for tick in _ticks(lo, hi, 6):
        x = left + (tick - lo) / (hi - lo) * pw
        parts.append(f'<text class="tick" x="{x:.2f}" y="{top + ph + 19}" text-anchor="middle">{_esc(_fmt(tick))}</text>')
    parts.append(f'<text class="axislabel" x="{left + pw / 2:.1f}" y="{height - 18}" text-anchor="middle">{_esc(label)}</text>')
    parts.append(f'<text class="axislabel" x="22" y="{top + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 22 {top + ph / 2:.1f})">Count</text>')
    parts.append(f'<text class="small" x="{left + 8}" y="{top - 9}">n = {len(vals)}; bins = {nb}; bin width = {_fmt((hi - lo) / nb)}</text>')
    return "".join(parts), alt, len(vals)


def make_figures(result: dict[str, Any], out_dir: Path, plan: dict[str, Any], rows: list[dict[str, Any]], work: Path) -> None:
    fig_dir = Path(out_dir) / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    figs: list[dict[str, Any]] = []
    choices: dict[str, Any] = {
        "policy": "design_and_scale_first_v1",
        "principles": ["Show distributions and individual observations, not only bar heights of means.",
                       "For two or more independent continuous groups: boxplot + jittered raw observations (no pie, no dual axes).",
                       "For two continuous variables: scatterplot; draw a linear fit only for the Pearson path and label it descriptive.",
                       "For categorical association: row-conditional stacked bars with counts and a legend.",
                       "For OLS: residual-vs-fitted and normal Q-Q diagnostic panels.",
                       "Colors are colorblind-friendly and identical categories keep the same color within a figure."],
        "by_analysis": {}, "figures_not_generated": []
    }
    analyses = list((result.get("inferences") or {}).items())
    primary_outcome = None
    if result.get("primary_analysis_id") in result.get("inferences", {}):
        p = result["inferences"][result["primary_analysis_id"]]
        if p.get("kind") == "group_comparison":
            primary_outcome = p.get("specification", {}).get("outcome")
    for idx, (aid, res) in enumerate(analyses, start=1):
        if res.get("status") not in {"complete"}:
            choices["figures_not_generated"].append({"analysis_id": aid, "reason": "analysis status is not complete"})
            continue
        kind = res.get("kind")
        title, alt, n = "", "", 0
        try:
            if kind == "group_comparison":
                # One primary figure is sufficient; for multiple outcomes, only the primary and first secondary
                # get figures to keep the output focused, unless an analysis is itself primary.
                if idx > 3 and not res.get("primary"):
                    choices["figures_not_generated"].append({"analysis_id": aid, "reason": "secondary figure budget (avoid chart flood)"})
                    continue
                svg, alt, n = _group_distribution_svg(res, rows)
                why = "Continuous outcome across independent groups: boxplot with every observation shown reveals center, spread, skew and outliers; bar-of-means/pie not chosen."
                title = f"{res.get('variables', {}).get('outcome', {}).get('label')} by {res.get('variables', {}).get('group', {}).get('label')}"
            elif kind == "correlation":
                svg, alt, n = _scatter_svg(res, rows)
                why = "Two continuous variables: scatterplot shows direction, strength, curvature and influence; a linear line is drawn only for the Pearson path."
                title = f"{res.get('variables', {}).get('y', {}).get('label')} vs {res.get('variables', {}).get('x', {}).get('label')}"
            elif kind == "contingency":
                svg, alt, n = _contingency_svg(res)
                why = "Two categorical variables: stacked horizontal bars display conditional composition and counts; pie charts are avoided."
                title = "Categorical composition"
            elif kind == "linear_regression":
                svg, alt, n = _regression_svg(res, rows)
                why = "OLS regression diagnostics: residual-vs-fitted screens non-linearity/unequal spread; Q-Q screens residual non-normality."
                title = "OLS residual diagnostics"
            elif kind in {"one_sample", "paired"}:
                svg, alt, n = _histogram_svg(res, rows)
                why = "Single continuous sample or within-pair differences: histogram shows shape, spread and extreme values."
                title = "Distribution"
            else:
                choices["figures_not_generated"].append({"analysis_id": aid, "reason": "no figure rule for this analysis kind"})
                continue
        except Exception as exc:
            choices["figures_not_generated"].append({"analysis_id": aid, "reason": f"{type(exc).__name__}: {exc}"})
            continue
        if not svg:
            choices["figures_not_generated"].append({"analysis_id": aid, "reason": alt or "no data"})
            continue
        file = _safe_name(aid, idx)
        path = fig_dir / file
        _svg_save(svg, path, alt)
        rec = {"id": f"fig_{idx:02d}", "analysis_id": aid, "kind": kind, "title": title,
               "file": f"figures/{file}", "path": str(path), "format": "svg", "n_represented": n,
               "alt_text": alt, "selection_rationale": why}
        figs.append(rec)
        choices["by_analysis"][aid] = {"figure_id": rec["id"], "file": rec["file"], "why": why,
                                      "chart_family": kind}
    # Descriptive-only plans still need a chart when the task asks for distribution display.
    if not figs and not analyses:
        numeric_vars = [(c, m) for c, m in (plan.get("variables") or {}).items() if str(m.get("type")) == "numeric"]
        for j, (col, meta) in enumerate(numeric_vars[:4], start=1):
            mock = {"kind": "one_sample", "specification": {"outcome": col}, "variables": {"outcome": meta}}
            try:
                svg, alt, n = _histogram_svg(mock, rows)
            except Exception as exc:
                choices["figures_not_generated"].append({"analysis_id": f"descriptive:{col}", "reason": f"{type(exc).__name__}: {exc}"})
                continue
            if not svg or n < 2:
                choices["figures_not_generated"].append({"analysis_id": f"descriptive:{col}", "reason": alt or "fewer than two observations"})
                continue
            file = _safe_name(f"descriptive_{col}", j)
            path = fig_dir / file
            _svg_save(svg, path, alt)
            rec = {"id": f"fig_descriptive_{j:02d}", "analysis_id": f"descriptive:{col}", "kind": "descriptive_univariate",
                   "title": f"Distribution of {meta.get('label', col)}", "file": f"figures/{file}", "path": str(path),
                   "format": "svg", "n_represented": n, "alt_text": alt,
                   "selection_rationale": "Descriptive-only question about one continuous variable: histogram shows shape, spread and gaps; no significance claim is attached to the figure."}
            figs.append(rec)
            choices["by_analysis"][f"descriptive:{col}"] = {"figure_id": rec["id"], "file": rec["file"], "why": rec["selection_rationale"], "chart_family": "descriptive_univariate"}
    result["figures"] = figs
    result["plots"] = figs  # common output-contract alias
    result["figure_choices"] = choices
    # simple machine-readable index
    (fig_dir / "index.csv").write_text(
        "figure_id,analysis_id,file,n_represented,selection_rationale\n" +
        "\n".join('"' + rec["id"] + '","' + rec["analysis_id"] + '","' + rec["file"] + '","' + str(rec["n_represented"]) + '","' + rec["selection_rationale"].replace('"', '""') + '"' for rec in figs) + "\n",
        encoding="utf-8")
    result["artifacts"]["figures_index"] = str(fig_dir / "index.csv")
