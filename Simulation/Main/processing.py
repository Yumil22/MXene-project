# processing.py
from typing import List, Tuple
from data_utils import parse_float, norm_name

def compute_baselines(
    rows: List[list],
    name_to_idx: dict,
    rf_names: List[str],
    rc_names: List[str],
    n0: int = 50,
) -> Tuple[List[float], List[float]]:
    """
    Calcula R0 por canal (RF y RC) usando los primeros n0 steps.
    """
    baseline_rf = [1.0] * len(rf_names)
    baseline_rc = [1.0] * len(rc_names)

    if not rows:
        return baseline_rf, baseline_rc

    n_rows = len(rows)
    limit = min(n0, n_rows)

    # RF
    for i, name in enumerate(rf_names):
        idx_col = name_to_idx.get(norm_name(name))
        if idx_col is None:
            continue
        acc = 0.0
        count = 0
        for k in range(limit):
            v = parse_float(rows[k][idx_col])
            if v is None:
                continue
            acc += v
            count += 1
        if count > 0:
            baseline_rf[i] = acc / count

    # RC
    for j, name in enumerate(rc_names):
        idx_col = name_to_idx.get(norm_name(name))
        if idx_col is None:
            continue
        acc = 0.0
        count = 0
        for k in range(limit):
            v = parse_float(rows[k][idx_col])
            if v is None:
                continue
            acc += v
            count += 1
        if count > 0:
            baseline_rc[j] = acc / count

    return baseline_rf, baseline_rc

def compute_deltaR_norm_channels(
    rows: List[list],
    current_idx: int,
    name_to_idx: dict,
    baseline_rf: List[float],
    baseline_rc: List[float],
    rf_names: List[str],
    rc_names: List[str],
    filtered: bool = False,
    window: int = 50,
) -> Tuple[List[float], List[float]]:
    """
    Devuelve (rf_vals, rc_vals) con Delta R/R0 (no filtrado o filtrado por media móvil).
    """
    rf_vals = [0.0] * len(rf_names)
    rc_vals = [0.0] * len(rc_names)

    if not rows or current_idx is None:
        return rf_vals, rc_vals

    n_rows = len(rows)

    def deltaR_norm_for_channel(col_name, baseline, filtered_local):
        col_idx = name_to_idx.get(norm_name(col_name))
        if col_idx is None or baseline <= 0:
            return 0.0
        if not filtered_local:
            v = parse_float(rows[current_idx][col_idx])
            if v is None:
                return 0.0
            return (v - baseline) / baseline
        else:
            start = max(0, current_idx - window + 1)
            acc = 0.0
            count = 0
            for k in range(start, current_idx + 1):
                vv = parse_float(rows[k][col_idx])
                if vv is None:
                    continue
                acc += (vv - baseline) / baseline
                count += 1
            if count == 0:
                return 0.0
            avg = acc / count
            v_now = parse_float(rows[current_idx][col_idx])
            if v_now is None:
                return 0.0
            dn_now = (v_now - baseline) / baseline
            return dn_now - avg

    # RF
    for i, name in enumerate(rf_names):
        baseline = baseline_rf[i] if i < len(baseline_rf) else 1.0
        rf_vals[i] = deltaR_norm_for_channel(name, baseline, filtered)

    # RC
    for j, name in enumerate(rc_names):
        baseline = baseline_rc[j] if j < len(baseline_rc) else 1.0
        rc_vals[j] = deltaR_norm_for_channel(name, baseline, filtered)

    return rf_vals, rc_vals

def compute_pulse_heights(
    mode: str,
    row_vals: dict,
    col_thresholds: dict,
    default_col_thresholds: dict,
    default_max_height: float,
    rf_names: List[str],
    rc_names: List[str],
    rows: List[list],
    name_to_idx: dict,
    current_idx: int,
    baseline_rf: List[float],
    baseline_rc: List[float],
    auto_scale: bool,
    max_height: float,
) -> List[float]:
    """
    Calcula alturas finales (0..max_height) según:
      - Modo seleccionado (Fuerza, Delta Umbral, Fuerza+Delta, Delta R/R0, Delta R/R0 (filtrado))
      - Auto-escalado o manual
    """
    if not rows or current_idx is None:
        return [0.0] * 16

    # fuerza normalizada 0..1 con base en default_max_height
    force_val = row_vals.get("Force")
    force_norm = 0.0
    if force_val is not None:
        try:
            f = float(force_val)
            f = max(0.0, min(default_max_height, f))  # cap
            force_norm = f / default_max_height
        except Exception:
            force_norm = 0.0

    # diffs normalizados por canal: (valor-umbral)/umbral, mínimo 0
    def diff_norm(chan_name):
        v = row_vals.get(chan_name)
        thr = col_thresholds.get(chan_name, default_col_thresholds.get(chan_name, 1.0))
        try:
            v = float(v)
            thr = float(thr) if float(thr) != 0 else 1.0
            return max(0.0, (v - thr) / thr)
        except Exception:
            return 0.0

    rf_dn = [diff_norm(n) for n in rf_names]
    rc_dn = [diff_norm(n) for n in rc_names]

    # Delta R/R0
    rf_dR = None
    rc_dR = None
    if mode in ("Delta R/R0", "Delta R/R0 (filtrado)"):
        filtered = (mode == "Delta R/R0 (filtrado)")
        rf_dR, rc_dR = compute_deltaR_norm_channels(
            rows=rows,
            current_idx=current_idx,
            name_to_idx=name_to_idx,
            baseline_rf=baseline_rf,
            baseline_rc=baseline_rc,
            rf_names=rf_names,
            rc_names=rc_names,
            filtered=filtered,
        )

    metrics = []
    mask_ok = []

    for i in range(4):          # filas RF
        for j in range(4):      # columnas RC
            rf_val = row_vals.get(rf_names[i])
            rc_val = row_vals.get(rc_names[j])
            thr_rf = col_thresholds.get(rf_names[i], 0)
            thr_rc = col_thresholds.get(rc_names[j], 0)

            ok_rf = False
            ok_rc = False
            try:
                ok_rf = float(rf_val) > float(thr_rf)
            except Exception:
                ok_rf = False
            try:
                ok_rc = float(rc_val) > float(thr_rc)
            except Exception:
                ok_rc = False

            ok = ok_rf and ok_rc
            mask_ok.append(ok)

            dn_avg = 0.5 * (rf_dn[i] + rc_dn[j])

            if mode == "Fuerza":
                m = force_norm
            elif mode == "Delta Umbral":
                m = dn_avg
            elif mode == "Fuerza + Delta Umbral":
                m = force_norm * dn_avg
            elif mode in ("Delta R/R0", "Delta R/R0 (filtrado)"):
                if rf_dR is None or rc_dR is None:
                    m = 0.0
                else:
                    d_rf = rf_dR[i]
                    d_rc = rc_dR[j]
                    m = max(0.0, 0.5 * (abs(d_rf) + abs(d_rc)))
            else:
                m = 0.0

            metrics.append(m if ok else 0.0)

    # Escalado
    if mode == "Fuerza":
        return [max_height * m for m in metrics]

    if auto_scale:
        current_max = max(metrics) if metrics else 0.0
        if current_max <= 1e-12:
            return [0.0] * 16
        scale = max_height / current_max
        return [m * scale for m in metrics]
    else:
        return [max_height * m for m in metrics]
