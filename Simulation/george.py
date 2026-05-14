# matriz_4x4_pulsos_archivo.py
# Requisitos: numpy, matplotlib
# Ejecuta: python matriz_4x4_pulsos_archivo.py

import csv
import math
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button, Slider
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
import tkinter as tk
from tkinter import filedialog
from pathlib import Path

# ==========================
# Parámetros de interfaz
# ==========================
N = 4                          # tamaño de la matriz (4x4)
INTERVAL_MS = 50               # base de refresco; la velocidad real la da el slider (steps/seg)
Z_MAX = 1.2                    # altura máxima en Z para visualizar
FORCE_EQ_TOL = 1e-9            # tolerancia para "Force igual" entre steps
DEFAULT_SPEED = 2.0            # steps/seg inicial
DEFAULT_THRESH = 250.0         # ΔΩ inicial para detectar pulso (ajústalo a tu escala)

# Canales (se ignoran RF5D+ y RC5D+)
CHANNEL_POS = {
    "RF1D+": (0, 3),
    "RF2D+": (1, 3),
    "RF3D+": (2, 3),
    "RF4D+": (3, 3),
    "RC1D+": (0, 1),
    "RC2D+": (1, 1),
    "RC3D+": (2, 1),
    "RC4D+": (3, 1),
}
CHANNELS = list(CHANNEL_POS.keys())

# ==========================
# Estado de datos
# ==========================
data_loaded = False
steps = []            # lista de dicts por fila con los campos necesarios
channel_matrix = {}   # nombre_canal -> np.array de valores (por step)
force = None          # np.array con Force (por step)
step_index = 0        # índice actual
paused = True

# ==========================
# Ventana principal y ejes
# ==========================
fig = plt.figure(figsize=(10, 8))
ax = fig.add_subplot(111, projection='3d')
fig.canvas.manager.set_window_title("Matriz 4x4 con pulsos desde archivo (step-by-step)")

# Ajuste de márgenes (en lugar de tight_layout)
fig.subplots_adjust(left=0.05, right=0.98, top=0.95, bottom=0.18)

# Grid 4x4
_x = np.arange(N)
_y = np.arange(N)
xx, yy = np.meshgrid(_x, _y)
x = xx.ravel()
y = yy.ravel()
z = np.zeros_like(x, dtype=float)   # base z
dx = dy = 0.8
dz = np.zeros_like(x, dtype=float)  # alturas

# Config ejes
ax.set_xlim(-0.5, N - 0.5)
ax.set_ylim(-0.5, N - 0.5)
ax.set_zlim(0.0, Z_MAX)
ax.set_xticks(range(N))
ax.set_yticks(range(N))
ax.set_xlabel("X")
ax.set_ylabel("Y")
ax.set_zlabel("Intensidad / Pulso")

bars = None  # Poly3DCollection
info_text = ax.text2D(0.02, 0.95, "Cargue un archivo CSV (botón)", transform=ax.transAxes)

# ==========================
# UI: Sliders (fila superior) y Botones (fila inferior)
# ==========================
# Sliders en fila superior (sobre los botones)
slider_h = 0.035
ax_slider_speed = fig.add_axes([0.05, 0.135, 0.40, slider_h])  # izquierda arriba
ax_slider_thresh = fig.add_axes([0.55, 0.135, 0.40, slider_h]) # derecha arriba

slider_speed = Slider(ax_slider_speed, "Velocidad (steps/s)", 0.2, 10.0, valinit=DEFAULT_SPEED, valstep=0.1)
slider_thresh = Slider(ax_slider_thresh, "Umbral ΔΩ", 0.0, 5000.0, valinit=DEFAULT_THRESH, valstep=10.0)

# Botones en fila inferior
btn_w, btn_h = 0.12, 0.06
ax_btn_load = fig.add_axes([0.05, 0.05, btn_w, btn_h])
ax_btn_play = fig.add_axes([0.21, 0.05, btn_w, btn_h])
ax_btn_step = fig.add_axes([0.37, 0.05, btn_w, btn_h])
ax_btn_reset = fig.add_axes([0.53, 0.05, btn_w, btn_h])

btn_load = Button(ax_btn_load, "Cargar archivo…", hovercolor="0.85")
btn_play = Button(ax_btn_play, "Play / Pausa", hovercolor="0.85")
btn_step = Button(ax_btn_step, "Paso ▶︎", hovercolor="0.85")
btn_reset = Button(ax_btn_reset, "Reset", hovercolor="0.85")

# ==========================
# Funciones auxiliares
# ==========================
def draw_bars(intensity_matrix):
    """Redibuja las barras 3D según intensidades."""
    global bars, dz
    dz = intensity_matrix.T.ravel()

    # Remueve colección previa (objeto único Poly3DCollection)
    if bars is not None:
        try:
            bars.remove()
        except Exception:
            pass

    cmap = plt.get_cmap('viridis')
    if dz.max() > 0:
        colors = cmap(dz / max(1e-6, dz.max()))
    else:
        colors = cmap(dz)

    # bar3d devuelve UNA Poly3DCollection
    bars = ax.bar3d(x - dx/2, y - dy/2, z, dx, dy, dz, shade=True, color=colors, zsort='max')

def build_matrix_for_step(i, threshold):
    """
    Construye la matriz 4x4 de alturas para el step i.
    Regla de 'pulso':
      - Para cada canal c:
          delta = |v[i] - v[i-1]|
          if i>0 y delta >= threshold y Force[i] == Force[i-1] (≈isclose):
              altura = min(1, delta/Δref)
          else:
              altura = 0.90 * altura_prev (aquí se reinicia por frame, así que ≈0)
    """
    mat = np.zeros((N, N), dtype=float)
    if i == 0:
        return mat

    denom = max(1.0, DELTA_REF)

    for cname, (cx, cy) in CHANNEL_POS.items():
        vals = channel_matrix.get(cname, None)
        if vals is None or i >= len(vals):
            continue
        v_prev = vals[i - 1]
        v_now = vals[i]
        delta = abs(v_now - v_prev)

        pulse = (delta >= threshold) and np.isclose(force[i], force[i - 1], atol=FORCE_EQ_TOL, rtol=0.0)

        if pulse:
            height = min(1.0, delta / denom)
        else:
            height = 0.90 * mat[cy, cx]  # en este ciclo es 0, efecto: sin pulso = 0

        mat[cy, cx] = height

    return mat

def choose_file_dialog():
    """Abre un diálogo de selección de archivo y devuelve la ruta o None."""
    root = tk.Tk()
    root.withdraw()
    filetypes = [("CSV or TXT files", "*.csv *.txt"), ("All files", "*.*")]
    path = filedialog.askopenfilename(title="Seleccione el archivo de datos", filetypes=filetypes)
    root.update()
    root.destroy()
    return Path(path) if path else None

def _looks_numeric_first_field(line: str) -> bool:
    """True si el primer campo de la línea empieza con un dígito (posible fila de datos)."""
    s = line.lstrip("\ufeff").strip()
    if not s:
        return False
    first = s.split(",", 1)[0].strip()
    return first[:1].isdigit()

def _find_header_index(lines):
    """
    Encuentra la línea de cabecera 'id,...' correcta cuando hay varias.
    - Recolecta índices cuya PRIMERA COLUMNA sea 'id' (case-insensitive).
    - Selecciona la PRIMERA cuyo siguiente renglón no vacío parezca 'datos'
      (primer campo inicia con dígito).
    - Si ninguna cumple, usa la ÚLTIMA coincidencia como fallback.
    """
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

    return candidates[-1]  # fallback

def parse_file(path: Path):
    """
    Lee el archivo mixto (cabecera libre y luego 'id,...') y devuelve:
      - steps: lista de dicts de filas
      - channel_matrix: dict canal -> np.array
      - force: np.array
    Ignora RF5D+ y RC5D+.
    """
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    header_idx = _find_header_index(lines)
    if header_idx is None:
        raise ValueError("No se encontró una línea de cabecera válida que inicie con 'id,'")

    header_line = lines[header_idx].lstrip("\ufeff").strip()
    header = [h.strip() for h in header_line.split(",")]

    rows = []
    reader = csv.reader(lines[header_idx + 1 :], skipinitialspace=True)
    for r in reader:
        if not r:
            continue
        if len(r) < len(header):
            continue
        row = {header[j]: r[j] for j in range(len(header))}
        # id numérico?
        id_cell = str(row.get("id", "")).strip()
        try:
            _ = int(id_cell)
        except Exception:
            continue
        rows.append(row)

    # Convertir campos de interés a floats
    channels = CHANNELS[:]  # RF1..4, RC1..4
    chan_values = {c: [] for c in channels}
    force_values = []

    for row in rows:
        # Fuerza
        try:
            fval = float(row.get("Force", "nan"))
        except Exception:
            fval = math.nan
        force_values.append(fval)

        # Canales
        for c in channels:
            sval = row.get(c, "")
            try:
                val = float(sval)
            except Exception:
                val = math.nan
            chan_values[c].append(val)

    # A np.array
    for c in channels:
        chan_values[c] = np.array(chan_values[c], dtype=float)
    force_arr = np.array(force_values, dtype=float)

    return rows, chan_values, force_arr

def precompute_delta_ref(chan_values):
    """Calcula un valor de referencia (percentil 95 de |Δ|) para normalizar alturas."""
    all_deltas = []
    for c, arr in chan_values.items():
        if len(arr) >= 2:
            d = np.abs(np.diff(arr))
            all_deltas.append(d)
    if not all_deltas:
        return 1.0
    merged = np.concatenate(all_deltas)
    if len(merged) == 0:
        return 1.0
    mask = ~np.isnan(merged)
    if not np.any(mask):
        return 1.0
    return float(np.percentile(merged[mask], 95))

# ==========================
# Callbacks UI
# ==========================
def on_load_clicked(_):
    global data_loaded, steps, channel_matrix, force, step_index, DELTA_REF
    p = choose_file_dialog()
    if not p:
        return
    try:
        rows, chan_values, force_arr = parse_file(p)
    except Exception as e:
        info_text.set_text(f"Error al leer: {e}")
        fig.canvas.draw_idle()
        return

    data_len = len(force_arr)
    if data_len < 2:
        info_text.set_text(f"Archivo con pocos steps (≥2). Detectados: {data_len}. "
                           f"Verifique que la fila 'id,ms,ms,...' esté antes de los datos.")
        fig.canvas.draw_idle()
        return

    steps = rows
    channel_matrix = chan_values
    force = force_arr
    data_loaded = True
    step_index = 0

    # Precompute referencia de delta para normalizar alturas
    DELTA_REF = precompute_delta_ref(channel_matrix)
    if DELTA_REF <= 0 or np.isnan(DELTA_REF):
        DELTA_REF = 1.0

    info_text.set_text(
        f"Cargado: {p.name} | Steps: {data_len} | Δref≈{DELTA_REF:.1f} Ω | Umbral actual: {slider_thresh.val:.1f} Ω"
    )
    # Render inicial
    draw_bars(np.zeros((N, N)))
    fig.canvas.draw_idle()

def on_play_clicked(_):
    global paused
    if not data_loaded:
        info_text.set_text("Primero cargue un archivo (botón).")
        fig.canvas.draw_idle()
        return
    paused = not paused
    fig.canvas.draw_idle()

def on_step_clicked(_):
    global step_index
    if not data_loaded:
        info_text.set_text("Primero cargue un archivo (botón).")
        fig.canvas.draw_idle()
        return
    step_once()
    fig.canvas.draw_idle()

def on_reset_clicked(_):
    global step_index, paused
    step_index = 0
    paused = True
    draw_bars(np.zeros((N, N)))
    info_text.set_text("Reset. Presione Play o Paso ▶︎.")
    fig.canvas.draw_idle()

def on_speed_changed(val):
    info_text.set_text(f"Velocidad: {slider_speed.val:.1f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}")
    fig.canvas.draw_idle()

def on_thresh_changed(val):
    info_text.set_text(f"Velocidad: {slider_speed.val:.1f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}")
    fig.canvas.draw_idle()

btn_load.on_clicked(on_load_clicked)
btn_play.on_clicked(on_play_clicked)
btn_step.on_clicked(on_step_clicked)
btn_reset.on_clicked(on_reset_clicked)
slider_speed.on_changed(on_speed_changed)
slider_thresh.on_changed(on_thresh_changed)

# ==========================
# Lógica step-by-step
# ==========================
def step_once():
    """Avanza un step y actualiza la visual según el umbral."""
    global step_index
    if not data_loaded:
        return

    thresh = slider_thresh.val
    mat = build_matrix_for_step(step_index, thresh)
    draw_bars(mat)

    step_index = min(step_index + 1, len(force) - 1)

def update(_frame):
    """Tick del animador. Aplica steps según la velocidad seleccionada (steps/seg)."""
    if not data_loaded or paused:
        return ()

    speed = max(0.0, slider_speed.val)
    steps_per_tick = speed * (INTERVAL_MS / 1000.0)

    whole = int(steps_per_tick)
    frac = steps_per_tick - whole

    for _ in range(max(1, whole)):
        step_once()
        if step_index >= (len(force) - 1):
            break

    if np.random.rand() < frac and step_index < (len(force) - 1):
        step_once()

    info_text.set_text(
        f"Step: {step_index}/{len(force)-1}  |  Vel: {slider_speed.val:.1f} steps/s  |  Umbral ΔΩ: {slider_thresh.val:.1f}"
    )
    return ()

# ==========================
# Teclado (atajos)
# ==========================
def on_key(event):
    global paused
    if event.key == ' ':
        on_play_clicked(None)
    elif event.key in ('right', 'rightarrow'):
        on_step_clicked(None)
    elif event.key in ('r', 'R'):
        on_reset_clicked(None)
    elif event.key in ('escape', 'q', 'Q'):
        plt.close(fig)

fig.canvas.mpl_connect('key_press_event', on_key)

# ==========================
# Animación
# ==========================
anim = FuncAnimation(
    fig,
    update,
    interval=INTERVAL_MS,
    blit=False,
    cache_frame_data=False
)

plt.show()
