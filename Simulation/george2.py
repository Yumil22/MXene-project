# matriz_4x4_pulsos_interseccion_tablas.py
# Requisitos: numpy, matplotlib
# Ejecuta: python matriz_4x4_pulsos_interseccion_tablas.py

import csv
import math
import re
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button, Slider
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
import tkinter as tk
from tkinter import filedialog
from pathlib import Path

# ==========================
# Parámetros generales
# ==========================
N = 4                           # tamaño de la matriz (4x4)
INTERVAL_MS = 60                # base de refresco; la velocidad real la da el slider (steps/seg)
Z_MAX = 1.2                     # altura máxima en Z para visualizar
FORCE_EQ_TOL = 1e-9             # tolerancia "Force igual" entre steps
DEFAULT_SPEED = 0.50            # steps/seg inicial (lento por defecto)
DEFAULT_THRESH = 250.0          # ΔΩ inicial para detectar pulso
DECAY = 0.92                    # decaimiento por frame

# Canales: RF => Filas, RC => Columnas (se ignoran RF5D+ y RC5D+)
RF_CHANNELS = ["RF1D+", "RF2D+", "RF3D+", "RF4D+"]  # filas 0..3
RC_CHANNELS = ["RC1D+", "RC2D+", "RC3D+", "RC4D+"]  # columnas 0..3

# ==========================
# Estado de datos
# ==========================
data_loaded = False
channel_matrix = {}   # canal -> np.array valores
force = None          # np.array con Force
step_index = 0
paused = True
current_mat = np.zeros((N, N), dtype=float)
DELTA_REF_RF = 1.0
DELTA_REF_RC = 1.0

# ==========================
# Ventana y ejes
# ==========================
fig = plt.figure(figsize=(12, 8))
ax3d = fig.add_subplot(111, projection='3d')
fig.canvas.manager.set_window_title("Matriz 4x4 (Intersección Fila×Columna) con tablas")

fig.subplots_adjust(left=0.05, right=0.60, top=0.95, bottom=0.18)

ax_rows = fig.add_axes([0.63, 0.55, 0.34, 0.35])   # panel tabla RF
ax_cols = fig.add_axes([0.63, 0.15, 0.34, 0.35])   # panel tabla RC

_x = np.arange(N); _y = np.arange(N)
xx, yy = np.meshgrid(_x, _y)
x = xx.ravel(); y = yy.ravel()
z = np.zeros_like(x, dtype=float)
dx = dy = 0.8
dz = np.zeros_like(x, dtype=float)

ax3d.set_xlim(-0.5, N - 0.5)
ax3d.set_ylim(-0.5, N - 0.5)
ax3d.set_zlim(0.0, Z_MAX)
ax3d.set_xticks(range(N))
ax3d.set_yticks(range(N))
ax3d.set_xlabel("Columna (RC)")
ax3d.set_ylabel("Fila (RF)")
ax3d.set_zlabel("Intensidad (pulso)")
bars = None
info_text = ax3d.text2D(0.02, 0.95, "Cargue un archivo CSV (botón)", transform=ax3d.transAxes)

# ==========================
# Sliders y Botones
# ==========================
slider_h = 0.035
ax_slider_speed   = fig.add_axes([0.05, 0.135, 0.40, slider_h])
ax_slider_dummy   = fig.add_axes([0.50, 0.135, 0.08, slider_h])
ax_slider_thresh  = fig.add_axes([0.60, 0.135, 0.25, slider_h])

slider_speed = Slider(ax_slider_speed, "Velocidad (steps/s)", 0.01, 10.0, valinit=DEFAULT_SPEED, valstep=0.01)
_ = Slider(ax_slider_dummy, "", 0, 1, valinit=0, valstep=1)  # espaciador
slider_thresh = Slider(ax_slider_thresh, "Umbral ΔΩ", 0.0, 5000.0, valinit=DEFAULT_THRESH, valstep=10.0)

btn_w, btn_h = 0.12, 0.06
ax_btn_load  = fig.add_axes([0.05, 0.05, btn_w, btn_h])
ax_btn_play  = fig.add_axes([0.21, 0.05, btn_w, btn_h])
ax_btn_step  = fig.add_axes([0.37, 0.05, btn_w, btn_h])
ax_btn_reset = fig.add_axes([0.53, 0.05, btn_w, btn_h])

btn_load  = Button(ax_btn_load,  "Cargar archivo…", hovercolor="0.85")
btn_play  = Button(ax_btn_play,  "Play ▶︎",         hovercolor="0.85")
btn_step  = Button(ax_btn_step,  "Paso ▶︎",         hovercolor="0.85")
btn_reset = Button(ax_btn_reset, "Reset",           hovercolor="0.85")

def update_play_button():
    if paused:
        btn_play.label.set_text("Play ▶︎")
        btn_play.ax.set_facecolor("#cf2f2f")  # rojo
    else:
        btn_play.label.set_text("Pausa ⏸")
        btn_play.ax.set_facecolor("#2faf55")  # verde
    fig.canvas.draw_idle()
update_play_button()

# ==========================
# Helpers de parsing robusto
# ==========================
_non_num_re = re.compile(r"[^0-9eE+\-\.]")

def safe_float(s):
    """Convierte string a float de forma robusta. Devuelve NaN si está vacío o no parseable."""
    if s is None:
        return math.nan
    s = str(s).strip()
    if not s:
        return math.nan
    # Limpia caracteres raros (NBSP, tabs, etc.)
    s = _non_num_re.sub("", s)
    try:
        return float(s)
    except Exception:
        return math.nan

def norm_colname(name: str) -> str:
    """
    Normaliza un nombre de columna:
      - lower()
      - quita BOM/espacios/tabs
      - quita guiones y underscores
      - NO elimina '+' pero lo tolera si falta
    """
    if name is None:
        return ""
    s = name.replace("\ufeff", "").strip().lower()
    s = s.replace(" ", "").replace("\t", "").replace("-", "").replace("_", "")
    return s

def variants_for(target: str):
    """
    Devuelve variantes normalizadas para buscar una columna.
    Ej: 'RF1D+' -> ['rf1d+', 'rf1d'] para tolerar headers sin '+'
    """
    t = norm_colname(target)
    return [t, t.replace("+", "")]

def choose_file_dialog():
    root = tk.Tk(); root.withdraw()
    filetypes = [("CSV or TXT files", "*.csv *.txt"), ("All files", "*.*")]
    path = filedialog.askopenfilename(title="Seleccione el archivo de datos", filetypes=filetypes)
    root.update(); root.destroy()
    return Path(path) if path else None

def _looks_numeric_first_field(line: str) -> bool:
    s = line.lstrip("\ufeff").strip()
    if not s:
        return False
    first = s.split(",", 1)[0].strip()
    return first[:1].isdigit()

def _find_header_index(lines):
    candidates = []
    for idx, line in enumerate(lines):
        s = line.lstrip("\ufeff").strip()
        if not s:
            continue
        first = s.split(",", 1)[0].strip().lower()
        if first == "id":
            candidates.append(idx)
    if not candidates:
        return None
    for idx in candidates:
        j = idx + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and _looks_numeric_first_field(lines[j]):
            return idx
    return candidates[-1]

def parse_file(path: Path):
    """
    Lee el archivo (con una o más “cabeceras”), localiza la real 'id,ms,...',
    normaliza los encabezados y devuelve:
      - chan_values: dict canalCanonico -> np.array(float)
      - force_arr: np.array(float)
    """
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    header_idx = _find_header_index(lines)
    if header_idx is None:
        raise ValueError("No se encontró una cabecera válida 'id,...' seguida de datos.")

    # Leer header y normalizar
    header_line = lines[header_idx].lstrip("\ufeff").strip()
    raw_header = [h for h in csv.reader([header_line]).__next__()]
    header = [h.strip() for h in raw_header]
    header_norm = [norm_colname(h) for h in header]

    # Mapa: nombre_normalizado -> índice
    name_to_idx = {header_norm[i]: i for i in range(len(header_norm))}
    # También sin '+'
    for i, h in enumerate(header_norm):
        if "+" in h:
            name_to_idx.setdefault(h.replace("+", ""), i)

    # Filtrado de filas de datos
    rows = []
    reader = csv.reader(lines[header_idx + 1:], skipinitialspace=True)
    for r in reader:
        if not r or len(r) < len(header):
            continue
        # id numérico?
        id_str = r[name_to_idx.get("id", 0)]
        try:
            _ = int(str(id_str).strip())
        except Exception:
            continue
        rows.append(r)

    if not rows:
        raise ValueError("No se detectaron filas de datos tras la cabecera 'id,...'.")

    # Función para obtener columna por variantes
    def col_values_for(target_name: str):
        for v in variants_for(target_name):
            if v in name_to_idx:
                idx = name_to_idx[v]
                return [safe_float(r[idx]) for r in rows]
        # Si no existe, devolvemos todo NaN (y luego avisaremos)
        return [math.nan for _ in rows]

    # Construir arreglos para RF y RC
    chan_values = {}
    for cname in RF_CHANNELS + RC_CHANNELS:
        chan_values[cname] = np.array(col_values_for(cname), dtype=float)

    # Force (tolerando 'force', 'Force', espacios, etc.)
    force_candidates = ["force"]
    force_arr = None
    for v in force_candidates:
        if v in name_to_idx:
            idx = name_to_idx[v]
            force_arr = np.array([safe_float(r[idx]) for r in rows], dtype=float)
            break
    if force_arr is None:
        # último intento: buscar cualquier col cuyo normalized == 'force'
        for k, idx in name_to_idx.items():
            if k == "force":
                force_arr = np.array([safe_float(r[idx]) for r in rows], dtype=float)
                break
    if force_arr is None:
        # si no hay Force, rellena con ceros (no romper; pero se perderá la condición de “igual”)
        force_arr = np.zeros(len(rows), dtype=float)

    return chan_values, force_arr, header, name_to_idx

def precompute_delta_ref_rf_rc(chan_values):
    rf_deltas = []
    for cname in RF_CHANNELS:
        v = chan_values[cname]
        if len(v) >= 2:
            rf_deltas.append(np.abs(np.diff(v)))
    rc_deltas = []
    for cname in RC_CHANNELS:
        v = chan_values[cname]
        if len(v) >= 2:
            rc_deltas.append(np.abs(np.diff(v)))

    rf_ref = 1.0
    rc_ref = 1.0
    if rf_deltas:
        rf_merged = np.concatenate(rf_deltas)
        mask = ~np.isnan(rf_merged)
        if np.any(mask):
            rf_ref = float(np.percentile(rf_merged[mask], 95))
    if rc_deltas:
        rc_merged = np.concatenate(rc_deltas)
        mask = ~np.isnan(rc_merged)
        if np.any(mask):
            rc_ref = float(np.percentile(rc_merged[mask], 95))

    return max(rf_ref, 1.0), max(rc_ref, 1.0)

# ==========================
# Dibujo
# ==========================
def draw_3d(intensity_matrix):
    global bars, dz
    dz = intensity_matrix.ravel(order="C")
    if bars is not None:
        try: bars.remove()
        except Exception: pass
    cmap = plt.get_cmap('viridis')
    colors = cmap(dz / max(1e-9, dz.max())) if dz.max() > 0 else cmap(dz)
    bars = ax3d.bar3d(xx.ravel() - dx/2, yy.ravel() - dy/2, z, dx, dy, dz, shade=True, color=colors, zsort='max')

def _make_table(ax, title, headers, rows, font_size=10):
    ax.clear(); ax.set_axis_off(); ax.set_title(title, fontsize=11, pad=6)
    table = ax.table(cellText=rows, colLabels=headers, loc='center', cellLoc='center')
    table.auto_set_font_size(False); table.set_fontsize(font_size)
    for k, cell in table.get_celld().items():
        cell.set_height(0.12)
        if k[0] == 0: cell.set_facecolor('#e8e8e8')
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)

def draw_side_tables(i):
    rf_vals = np.array([channel_matrix[c][i] if i < len(channel_matrix[c]) else math.nan for c in RF_CHANNELS], dtype=float)
    rc_vals = np.array([channel_matrix[c][i] if i < len(channel_matrix[c]) else math.nan for c in RC_CHANNELS], dtype=float)

    if i > 0:
        rf_prev = np.array([channel_matrix[c][i-1] for c in RF_CHANNELS], dtype=float)
        rc_prev = np.array([channel_matrix[c][i-1] for c in RC_CHANNELS], dtype=float)
        rf_deltas = np.abs(rf_vals - rf_prev)
        rc_deltas = np.abs(rc_vals - rc_prev)
    else:
        rf_deltas = np.zeros_like(rf_vals); rc_deltas = np.zeros_like(rc_vals)

    thr = slider_thresh.val
    rf_rows = [[c.replace("D+", ""), f"{v:.0f}" if np.isfinite(v) else "NaN", f"{d:.0f}", "Sí" if d >= thr else "No"]
               for c, v, d in zip(RF_CHANNELS, rf_vals, rf_deltas)]
    rc_rows = [[c.replace("D+", ""), f"{v:.0f}" if np.isfinite(v) else "NaN", f"{d:.0f}", "Sí" if d >= thr else "No"]
               for c, v, d in zip(RC_CHANNELS, rc_vals, rc_deltas)]

    _make_table(ax_rows, f"Filas RF (step {i})", ["Canal", "Valor (Ω)", "Δ (Ω)", "Disparo"], rf_rows, font_size=10)
    _make_table(ax_cols, f"Columnas RC (step {i})", ["Canal", "Valor (Ω)", "Δ (Ω)", "Disparo"], rc_rows, font_size=10)

def build_matrix_intersection(i, threshold):
    global current_mat
    new_mat = DECAY * current_mat
    if i == 0:
        return new_mat
    if not np.isclose(force[i], force[i-1], atol=FORCE_EQ_TOL, rtol=0.0):
        return new_mat

    rf_delta = np.array([abs(channel_matrix[c][i] - channel_matrix[c][i-1]) for c in RF_CHANNELS], dtype=float)
    rc_delta = np.array([abs(channel_matrix[c][i] - channel_matrix[c][i-1]) for c in RC_CHANNELS], dtype=float)

    rows_hit = np.where(rf_delta >= threshold)[0]
    cols_hit = np.where(rc_delta >= threshold)[0]
    if rows_hit.size == 0 or cols_hit.size == 0:
        return new_mat

    rf_norm = rf_delta / max(1.0, DELTA_REF_RF)
    rc_norm = rc_delta / max(1.0, DELTA_REF_RC)

    for r in rows_hit:
        for c in cols_hit:
            val = min(1.0, rf_norm[r] * rc_norm[c])
            new_mat[r, c] = max(new_mat[r, c], val)
    return new_mat

# ==========================
# Callbacks
# ==========================
def on_load_clicked(_):
    global data_loaded, channel_matrix, force, step_index, DELTA_REF_RF, DELTA_REF_RC, current_mat
    p = choose_file_dialog()
    if not p: return
    try:
        chan_values, force_arr, raw_header, name_to_idx = parse_file(p)
    except Exception as e:
        info_text.set_text(f"Error al leer: {e}")
        fig.canvas.draw_idle(); return

    data_len = len(force_arr)
    if data_len < 2:
        info_text.set_text(f"Archivo con pocos steps (≥2). Detectados: {data_len}.")
        fig.canvas.draw_idle(); return

    channel_matrix = chan_values
    force = force_arr
    data_loaded = True
    step_index = 0
    current_mat = np.zeros((N, N), dtype=float)

    DELTA_REF_RF, DELTA_REF_RC = precompute_delta_ref_rf_rc(channel_matrix)

    # Diagnóstico rápido: cuántos NaN por canal
    diag = []
    for cname in RF_CHANNELS + RC_CHANNELS:
        arr = channel_matrix[cname]
        n_nan = int(np.isnan(arr).sum())
        diag.append(f"{cname}:{len(arr)-n_nan} ok / {n_nan} NaN")
    diag_txt = " | ".join(diag)

    info_text.set_text(
        f"Cargado: {p.name} | Steps: {data_len} | Δref_RF≈{DELTA_REF_RF:.1f} Ω, Δref_RC≈{DELTA_REF_RC:.1f} Ω | Umbral: {slider_thresh.val:.1f} Ω\n"
        f"{diag_txt}"
    )
    draw_3d(current_mat)
    draw_side_tables(step_index)
    fig.canvas.draw_idle()

def on_play_clicked(_):
    global paused
    if not data_loaded:
        info_text.set_text("Primero cargue un archivo (botón)."); fig.canvas.draw_idle(); return
    paused = not paused
    update_play_button()
    fig.canvas.draw_idle()

def on_step_clicked(_):
    global paused
    if not data_loaded:
        info_text.set_text("Primero cargue un archivo (botón)."); fig.canvas.draw_idle(); return
    paused = True
    update_play_button()
    step_once()
    fig.canvas.draw_idle()

def on_reset_clicked(_):
    global step_index, paused, current_mat
    step_index = 0; paused = True; update_play_button()
    current_mat[:] = 0.0
    draw_3d(current_mat); draw_side_tables(step_index)
    info_text.set_text("Reset. Presione Play o Paso ▶︎.")
    fig.canvas.draw_idle()

def on_speed_changed(val):
    info_text.set_text(f"Vel: {slider_speed.val:.2f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}")
    fig.canvas.draw_idle()

def on_thresh_changed(val):
    info_text.set_text(f"Vel: {slider_speed.val:.2f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}")
    fig.canvas.draw_idle()

btn_load.on_clicked(on_load_clicked)
btn_play.on_clicked(on_play_clicked)
btn_step.on_clicked(on_step_clicked)
btn_reset.on_clicked(on_reset_clicked)
slider_speed.on_changed(on_speed_changed)
slider_thresh.on_changed(on_thresh_changed)

# ==========================
# Step y animación
# ==========================
def step_once():
    global step_index, current_mat
    if not data_loaded: return
    thr = slider_thresh.val
    current_mat = build_matrix_intersection(step_index, thr)
    draw_3d(current_mat); draw_side_tables(step_index)
    step_index = min(step_index + 1, len(force) - 1)

def update(_frame):
    if not data_loaded or paused: return ()
    speed = max(0.0, slider_speed.val)
    steps_per_tick = speed * (INTERVAL_MS / 1000.0)
    whole = int(steps_per_tick); frac = steps_per_tick - whole
    n_iter = max(1, whole) if speed > 0 else 0
    for _ in range(n_iter):
        step_once()
        if step_index >= (len(force) - 1): break
    if np.random.rand() < frac and step_index < (len(force) - 1):
        step_once()
    info_text.set_text(
        f"Step: {step_index}/{len(force)-1}  |  Vel: {slider_speed.val:.2f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}"
    )
    return ()

def on_key(event):
    if event.key == ' ': on_play_clicked(None)
    elif event.key in ('right', 'rightarrow'): on_step_clicked(None)
    elif event.key in ('r', 'R'): on_reset_clicked(None)
    elif event.key in ('escape', 'q', 'Q'): plt.close(fig)

fig.canvas.mpl_connect('key_press_event', on_key)

anim = FuncAnimation(fig, update, interval=INTERVAL_MS, blit=False, cache_frame_data=False)
plt.show()
