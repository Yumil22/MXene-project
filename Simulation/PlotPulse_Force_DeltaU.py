# visor_steps_con_control_umbral_por_canal_3d.py
# Requisitos:
#   - Python 3.x
#   - tkinter (incluido con Python)
#   - matplotlib (pip install matplotlib)
#
# Ejecuta: python visor_steps_con_control_umbral_por_canal_3d.py

import csv
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from pathlib import Path

# --- 3D (matplotlib)
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import numpy as np

# ---------- Utilidades de detección ----------

def _first_token(line: str) -> str:
    s = line.lstrip("\ufeff").strip()
    if not s:
        return ""
    return s.split(",", 1)[0].strip()

def looks_numeric_first_field(line: str) -> bool:
    first = _first_token(line)
    return first[:1].isdigit()

def find_data_header_index(lines):
    candidates = []
    for idx, line in enumerate(lines):
        first = _first_token(line).lower()
        if first == "id":
            candidates.append(idx)
    if not candidates:
        return None
    for idx in candidates:
        j = idx + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and looks_numeric_first_field(lines[j]):
            return idx
    return candidates[-1]

def find_titles_header_index_before(lines, data_header_idx):
    if data_header_idx is None:
        return None
    for idx in range(data_header_idx - 1, -1, -1):
        first = _first_token(lines[idx]).lower()
        if first == "id":
            return idx
    return None

def parse_float(x):
    try:
        return float(str(x).strip())
    except Exception:
        return None

def norm_name(s: str) -> str:
    if s is None:
        return ""
    s = s.replace("\ufeff", "").strip().lower()
    s = s.replace(" ", "").replace("\t", "").replace("_", "")
    return s  # conservamos '+' (RF1D+)

# ---------- Carga de archivo ----------

def load_steps_from_file(path: Path):
    """
    Devuelve:
      headers_display : list[str] -> encabezados de la LÍNEA 3 (ID, Time_..., etc.)
      rows            : list[list[str]] -> filas de datos (steps) desde la cabecera real (línea 4: id,ms,...)
    """
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    data_hdr_idx = find_data_header_index(lines)
    if data_hdr_idx is None:
        raise ValueError("No se encontró una cabecera de datos válida que inicie con 'id,'.")

    titles_hdr_idx = find_titles_header_index_before(lines, data_hdr_idx)
    if titles_hdr_idx is not None:
        titles_line = lines[titles_hdr_idx].lstrip("\ufeff").strip()
        headers_display = next(csv.reader([titles_line], skipinitialspace=True))
    else:
        titles_line = lines[data_hdr_idx].lstrip("\ufeff").strip()
        headers_display = next(csv.reader([titles_line], skipinitialspace=True))

    data_header_line = lines[data_hdr_idx].lstrip("\ufeff").strip()
    headers_parse = next(csv.reader([data_header_line], skipinitialspace=True))

    rows = []
    reader = csv.reader(lines[data_hdr_idx + 1:], skipinitialspace=True)
    for r in reader:
        if not r:
            continue
        try:
            _ = int(str(r[0]).strip())
        except Exception:
            continue
        if len(r) < len(headers_parse):
            r = r + [""] * (len(headers_parse) - len(r))
        elif len(r) > len(headers_parse):
            r = r[:len(headers_parse)]
        rows.append(r)

    if not rows:
        raise ValueError("No se detectaron filas de datos (steps) tras la cabecera de datos.")

    if len(headers_display) < len(headers_parse):
        headers_display = headers_display + [""] * (len(headers_parse) - len(headers_display))
    elif len(headers_display) > len(headers_parse):
        headers_display = headers_display[:len(headers_parse)]

    return headers_display, rows

# ---------- UI Helpers ----------

def autofit_columns(tree: ttk.Treeview, sample_rows=200, min_w=60, max_w=260):
    import tkinter.font as tkfont
    style = ttk.Style(tree)
    fontname = style.lookup("Treeview", "font")
    try:
        f = tkfont.nametofont(fontname) if fontname else tkfont.nametofont("TkDefaultFont")
    except Exception:
        f = tkfont.nametofont("TkDefaultFont")
    cols = tree["columns"]
    texts_by_col = {c: [tree.heading(c, option="text")] for c in cols}
    for i, item in enumerate(tree.get_children()):
        if i >= sample_rows:
            break
        vals = tree.item(item, "values")
        for c, t in zip(cols, vals):
            texts_by_col[c].append(str(t))
    for c in cols:
        w = max(f.measure(t) for t in texts_by_col[c]) + 24
        w = max(min_w, min(max_w, w))
        tree.column(c, width=w, minwidth=min_w, stretch=True)

def flash_button(widget, ms=90):
    try:
        old_relief = widget['relief']
        widget.configure(relief='sunken')
        widget.after(ms, lambda: widget.configure(relief=old_relief))
    except Exception:
        pass

# ---------- App ----------

class StepViewerApp:
    # columnas a mostrar en el panel de Step actual
    DETAILS_COLS = ["ID", "time", "RF1D+", "RF2D+", "RF3D+", "RF4D+",
                    "RC1D+", "RC2D+", "RC3D+", "RC4D+", "Force"]

    # columnas con umbral por canal
    THRESH_COLS = ["RF1D+", "RF2D+", "RF3D+", "RF4D+",
                   "RC1D+", "RC2D+", "RC3D+", "RC4D+"]

    FORCE_COL = "Force"

    # Límite superior solicitado para la altura (N → normalizado a 0..1 y altura 0..20)
    MAX_HEIGHT = 20.0

    def __init__(self, root):
        self.root = root
        root.title("Visor de Steps con Control (umbrales por canal + matriz 3D)")

        # Estilos
        style = ttk.Style(root)
        style.configure("Toggle.TButton", padding=6)
        style.configure("Primary.TButton", padding=6)
        style.configure("Play.TButton", padding=6)
        style.configure("Small.TButton", padding=4)

        # Estado
        self.headers = []
        self.rows = []
        self.iids = []
        self.file_path = None
        self.table_visible = False
        self.is_playing = False
        self.after_id = None
        self.current_idx = None

        # mapeos de columnas
        self.details_idx = []
        self.thresh_idx = []
        self.force_idx = None

        self.details_visible = True

        # ====== UMBRALES POR DEFECTO (propuestos) ======
        # (puedes ajustar estos defaults si lo deseas)
        self.default_col_thresholds = {
            "RF1D+": 20000.0,
            "RF2D+": 20000.0,
            "RF3D+": 40000.0,
            "RF4D+": 18000.0,
            "RC1D+": 31500.0,
            "RC2D+": 21500.0,
            "RC3D+": 11200.0,
            "RC4D+":  9800.0,
        }
        self.col_thresholds = dict(self.default_col_thresholds)

        # ==== Top bar ====
        top = ttk.Frame(root, padding=(8, 8, 8, 4))
        top.pack(fill="x")
        self.btn_open = ttk.Button(top, text="Abrir archivo…", style="Primary.TButton", command=self.on_open)
        self.btn_open.pack(side="left")
        self.btn_toggle = ttk.Button(top, text="🟥 Mostrar tabla ▸", style="Toggle.TButton", command=self.on_toggle)
        self.btn_toggle.state(["disabled"])
        self.btn_toggle.pack(side="left", padx=(10, 10))
        self.file_label = ttk.Label(top, text="(ningún archivo cargado)", foreground="#555")
        self.file_label.pack(side="left")

        # ==== Control de Steps ====
        ctrl = ttk.LabelFrame(root, text="Control de steps", padding=(8, 8, 8, 8))
        ctrl.pack(fill="x", padx=8, pady=(0, 8))

        self.btn_play = ttk.Button(ctrl, text="Play ▶︎", style="Play.TButton", command=self.on_play_pause)
        self.btn_step = ttk.Button(ctrl, text="Paso ▶︎", command=self.on_step_once)
        self.btn_stop = ttk.Button(ctrl, text="Stop / Reset", command=self.on_stop)
        self.btn_play.grid(row=0, column=0, padx=(0, 6), pady=4, sticky="w")
        self.btn_step.grid(row=0, column=1, padx=6, pady=4, sticky="w")
        self.btn_stop.grid(row=0, column=2, padx=6, pady=4, sticky="w")

        ttk.Label(ctrl, text="Velocidad (steps/s):").grid(row=0, column=3, padx=(16, 6), pady=4, sticky="e")
        self.s_speed = ttk.Scale(ctrl, from_=0.05, to=12.0, value=0.50, orient="horizontal", command=self.on_speed_change)
        self.s_speed.grid(row=0, column=4, padx=(0, 8), pady=4, sticky="ew")
        ctrl.columnconfigure(4, weight=1)
        self.lbl_speed = ttk.Label(ctrl, text="0.50")
        self.lbl_speed.grid(row=0, column=5, padx=(0, 6), sticky="w")

        ttk.Label(ctrl, text="Ir a step (1…N):").grid(row=1, column=0, padx=(0, 6), pady=(4, 2), sticky="w")
        self.entry_goto = ttk.Entry(ctrl, width=10)
        self.entry_goto.grid(row=1, column=1, padx=(0, 6), pady=(4, 2), sticky="w")
        self.btn_goto = ttk.Button(ctrl, text="Ir a step", style="Small.TButton", command=self.on_goto)
        self.btn_goto.grid(row=1, column=2, padx=(0, 6), pady=(4, 2), sticky="w")
        self.lbl_status = ttk.Label(ctrl, text="Sin archivo", anchor="w")
        self.lbl_status.grid(row=1, column=3, columnspan=3, padx=(16, 0), pady=(4, 2), sticky="w")

        # ==== Step actual + toggle ====
        self.details_frame = ttk.LabelFrame(root, text="Step actual", padding=(8, 8, 8, 8))
        self.details_frame.pack(fill="x", padx=8, pady=(0, 8))

        header = ttk.Frame(self.details_frame)
        header.pack(fill="x", pady=(0, 6))
        self.btn_details_toggle = ttk.Button(header, text="🟩 Ocultar Step actual ▾",
                                             style="Toggle.TButton", command=self.on_details_toggle)
        self.btn_details_toggle.pack(side="left")

        # Contenido del step actual
        self.details_wrap = ttk.Frame(self.details_frame)
        self.details_wrap.pack(fill="x")

        self.detail_header_labels = []
        self.detail_value_labels = []

        # ==== Umbrales por canal (horizontales) ====
        self.thresholds_frame = ttk.LabelFrame(root, text="Umbrales por canal (verde si valor > umbral)", padding=(8, 8, 8, 8))
        self.thresholds_frame.pack(fill="x", padx=8, pady=(0, 8))

        self.thresholds_grid = ttk.Frame(self.thresholds_frame)
        self.thresholds_grid.pack(fill="x", pady=(0, 8))

        th_actions = ttk.Frame(self.thresholds_frame)
        th_actions.pack(fill="x")
        self.btn_apply_all = ttk.Button(th_actions, text="Aplicar umbrales", style="Small.TButton", command=self.on_apply_thresholds)
        self.btn_apply_all.pack(side="left")
        self.btn_reset_all = ttk.Button(th_actions, text="Reset a default", style="Small.TButton", command=self.on_reset_thresholds)
        self.btn_reset_all.pack(side="left", padx=(8, 0))

        # ==== Matriz 3D de pulsos ====
        self.pulse3d_frame = ttk.LabelFrame(root, text="Matriz 3D (filas RF1..RF4 × columnas RC1..RC4)", padding=(8, 8, 8, 8))
        self.pulse3d_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._build_pulse3d_canvas()

        # ==== Tabla principal ====
        self.tbl_container = ttk.Frame(root, padding=(8, 0, 8, 8))
        self.table_frame = ttk.Frame(self.tbl_container)
        self.tree = ttk.Treeview(self.table_frame, show="headings", selectmode="browse")
        self.vsb = ttk.Scrollbar(self.table_frame, orient="vertical", command=self.tree.yview)
        self.hsb = ttk.Scrollbar(self.table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscroll=self.vsb.set, xscroll=self.hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.hsb.grid(row=1, column=0, sticky="ew")
        self.table_frame.rowconfigure(0, weight=1)
        self.table_frame.columnconfigure(0, weight=1)
        self.table_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("current_step", background="#cde7ff")

        # Eventos
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        root.bind("<space>", lambda e: self.on_play_pause())
        root.bind("<Right>", lambda e: self.on_step_once())
        root.bind("<r>", lambda e: self.on_stop())
        root.bind("<R>", lambda e: self.on_stop())
        root.bind("<Escape>", lambda e: root.quit())

        # Construcción de grids base
        self.build_details_grid()
        self.build_thresholds_grid()

    # ========== Construcción de grids ==========

    def build_details_grid(self):
        for w in self.details_wrap.winfo_children():
            w.destroy()
        self.detail_header_labels.clear()
        self.detail_value_labels.clear()

        for j, col in enumerate(self.DETAILS_COLS):
            hl = ttk.Label(self.details_wrap, text=col, anchor="center")
            hl.grid(row=0, column=j, padx=2, pady=2, sticky="ew")
            self.detail_header_labels.append(hl)

        for j, _ in enumerate(self.DETAILS_COLS):
            vl = ttk.Label(self.details_wrap, text="", anchor="center", background="#ffffff", relief="groove")
            vl.grid(row=1, column=j, padx=2, pady=2, sticky="ew")
            self.detail_value_labels.append(vl)

        for j in range(len(self.DETAILS_COLS)):
            self.details_wrap.columnconfigure(j, weight=1)

    def build_thresholds_grid(self):
        for w in self.thresholds_grid.winfo_children():
            w.destroy()
        self.col_thresh_entries = {}

        # Encabezados
        for j, name in enumerate(self.THRESH_COLS):
            lbl = ttk.Label(self.thresholds_grid, text=name, anchor="center")
            lbl.grid(row=0, column=j, padx=4, pady=(2, 0), sticky="ew")

        # Entries
        for j, name in enumerate(self.THRESH_COLS):
            ent = ttk.Entry(self.thresholds_grid, width=8, justify="center")
            ent.insert(0, str(self.col_thresholds.get(name, self.default_col_thresholds.get(name, 200.0))))
            ent.grid(row=1, column=j, padx=4, pady=(0, 6), sticky="ew")
            self.col_thresh_entries[name] = ent

        for j in range(len(self.THRESH_COLS)):
            self.thresholds_grid.columnconfigure(j, weight=1)

    # ========== 3D Pulse Matrix ==========

    def _build_pulse3d_canvas(self):
        # Figura 3D
        self.fig = Figure(figsize=(5.6, 3.8), dpi=100)
        self.ax3d = self.fig.add_subplot(111, projection="3d")
        self.ax3d.set_title("Pulsos proporcional a fuerza y diferencial (valor-umbral)")
        self.ax3d.set_xlabel("Columnas (RC1..RC4)")
        self.ax3d.set_ylabel("Filas (RF1..RF4)")
        self.ax3d.set_zlabel("Altura (0..20)")
        self.ax3d.set_zlim(0, self.MAX_HEIGHT)
        self.ax3d.view_init(elev=28, azim=-60)

        self.canvas3d = FigureCanvasTkAgg(self.fig, master=self.pulse3d_frame)
        self.canvas3d.get_tk_widget().pack(fill="both", expand=True)

        # precalcular rejilla 4x4 de posiciones de barras
        self._bar_x = []
        self._bar_y = []
        for i in range(4):      # filas RF (y)
            for j in range(4):  # columnas RC (x)
                self._bar_x.append(j)  # x = columna
                self._bar_y.append(i)  # y = fila

        self._bar_dx = 0.78
        self._bar_dy = 0.78

        # Contenedor de referencia de parches
        self._bar_artists = None
        self._last_heights = [0.0] * 16
        self._draw_bars([0.0] * 16)

    def _draw_bars(self, heights):
        # elimina barras anteriores
        self.ax3d.cla()
        self.ax3d.set_title("Pulsos proporcional a fuerza y diferencial (valor-umbral)")
        self.ax3d.set_xlabel("Columnas (RC1..RC4)")
        self.ax3d.set_ylabel("Filas (RF1..RF4)")
        self.ax3d.set_zlabel("Altura (0..20)")
        self.ax3d.set_zlim(0, self.MAX_HEIGHT)
        self.ax3d.set_xticks([0, 1, 2, 3], labels=["RC1","RC2","RC3","RC4"])
        self.ax3d.set_yticks([0, 1, 2, 3], labels=["RF1","RF2","RF3","RF4"])
        self.ax3d.view_init(elev=28, azim=-60)

        x = np.array(self._bar_x, dtype=float)
        y = np.array(self._bar_y, dtype=float)
        z = np.zeros_like(x)
        dx = np.full_like(x, self._bar_dx)
        dy = np.full_like(y, self._bar_dy)
        dz = np.array(heights, dtype=float)

        # Colorear barras con un gradiente suave según la altura
        # (usamos una paleta básica del cmap 'viridis' sin setear un estilo global)
        try:
            import matplotlib.cm as cm
            import matplotlib.colors as mcolors
            norm = mcolors.Normalize(vmin=0, vmax=self.MAX_HEIGHT)
            colors = cm.viridis(norm(dz))
        except Exception:
            colors = None

        self.ax3d.bar3d(x, y, z, dx, dy, dz, shade=True, color=colors)
        self.canvas3d.draw_idle()
        self._last_heights = heights

    def _compute_pulse_heights(self, row_vals):
        """
        row_vals: dict con valores actuales del step para RF1..RF4 y RC1..RC4 + force
        Retorna: lista de 16 alturas (RF filas 0..3 × RC columnas 0..3)
        """
        # Normalización de fuerza (0..20 N) → 0..1
        force_val = row_vals.get("Force")
        force_norm = 0.0
        if force_val is not None:
            try:
                f = float(force_val)
                f = max(0.0, min(self.MAX_HEIGHT, f))  # cap a 0..20
                force_norm = f / self.MAX_HEIGHT
            except Exception:
                force_norm = 0.0

        # diffs normalizados por canal: (valor-umbral)/umbral, mínimo 0
        def diff_norm(chan_name):
            v = row_vals.get(chan_name)
            thr = self.col_thresholds.get(chan_name, self.default_col_thresholds.get(chan_name, 1.0))
            try:
                v = float(v)
                thr = float(thr) if float(thr) != 0 else 1.0
                return max(0.0, (v - thr) / thr)
            except Exception:
                return 0.0

        rf_names = ["RF1D+", "RF2D+", "RF3D+", "RF4D+"]
        rc_names = ["RC1D+", "RC2D+", "RC3D+", "RC4D+"]

        rf_dn = [diff_norm(n) for n in rf_names]
        rc_dn = [diff_norm(n) for n in rc_names]

        heights = []
        for i in range(4):          # filas RF
            for j in range(4):      # columnas RC
                # condición: ambos canales superan umbral
                rf_val = row_vals.get(rf_names[i])
                rc_val = row_vals.get(rc_names[j])
                thr_rf = self.col_thresholds.get(rf_names[i], 0)
                thr_rc = self.col_thresholds.get(rc_names[j], 0)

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

                if ok_rf and ok_rc:
                    # promedio de diff_norm RF y RC
                    dn_avg = 0.5 * (rf_dn[i] + rc_dn[j])
                    h = self.MAX_HEIGHT * force_norm * dn_avg
                    if h > self.MAX_HEIGHT:
                        h = self.MAX_HEIGHT
                else:
                    h = 0.0
                heights.append(h)
        return heights

    def _update_pulse3d(self):
        """Refresca el gráfico 3D con el step actual."""
        if self.current_idx is None or not self.rows or not self.headers:
            self._draw_bars([0.0] * 16)
            return

        row = self.rows[self.current_idx]
        # recolecta valores de interés
        row_vals = {}
        # RF y RC
        for name, idx in zip(self.THRESH_COLS, self.thresh_idx):
            if idx is not None and idx < len(row):
                row_vals[name] = parse_float(row[idx])
            else:
                row_vals[name] = None
        # force
        if self.force_idx is not None and self.force_idx < len(row):
            row_vals["Force"] = parse_float(row[self.force_idx])
        else:
            row_vals["Force"] = None

        heights = self._compute_pulse_heights(row_vals)
        self._draw_bars(heights)

    # ========== Mostrar/ocultar tabla y step-actual ==========

    def show_table(self):
        if not self.table_visible:
            self.tbl_container.pack(fill="both", expand=True)
            self.table_visible = True
            self.set_toggle_text()

    def hide_table(self):
        if self.table_visible:
            self.tbl_container.pack_forget()
            self.table_visible = False
            self.set_toggle_text()

    def set_toggle_text(self):
        self.btn_toggle.configure(text="🟩 Ocultar tabla ▾" if self.table_visible else "🟥 Mostrar tabla ▸")

    def on_toggle(self):
        flash_button(self.btn_toggle)
        if not self.file_path:
            messagebox.showinfo("Info", "Primero abra un archivo.")
            return
        if self.table_visible:
            self.hide_table()
        else:
            self.show_table()

    def on_details_toggle(self):
        if self.details_visible:
            self.details_wrap.pack_forget()
            self.details_visible = False
            self.btn_details_toggle.configure(text="🟥 Mostrar Step actual ▸")
        else:
            self.details_wrap.pack(fill="x")
            self.details_visible = True
            self.btn_details_toggle.configure(text="🟩 Ocultar Step actual ▾")

    # ========== Control de reproducción ==========

    def on_play_pause(self):
        if not self.rows:
            messagebox.showinfo("Info", "Primero abra un archivo.")
            return
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if self.current_idx is None:
            self.goto_index(0, update_selection=True)
        self.is_playing = True
        self.update_play_button()
        self.schedule_next_tick()

    def pause(self):
        self.is_playing = False
        self.update_play_button()
        self.stop_timer()

    def on_step_once(self):
        self.pause()
        if not self.rows:
            return
        if self.current_idx is None:
            self.goto_index(0, update_selection=True)
            return
        if self.current_idx >= len(self.rows) - 1:
            self.reset_to_start()
            return
        self.goto_index(self.current_idx + 1, update_selection=True)

    def on_stop(self):
        self.pause()
        self.reset_to_start()

    def reset_to_start(self):
        self.clear_highlight()
        self.current_idx = None
        self.update_details_row()
        self._update_pulse3d()
        self.lbl_status.configure(text=f"Listo. Steps: {len(self.rows)} (pausado)")

    def update_play_button(self):
        self.btn_play.configure(text=("Pausa ⏸" if self.is_playing else "Play ▶︎"))

    def on_speed_change(self, _val):
        spd = max(0.05, float(self.s_speed.get()))
        self.lbl_speed.configure(text=f"{spd:.2f}")

    def schedule_next_tick(self):
        self.stop_timer()
        if not self.is_playing:
            return
        spd = max(0.05, float(self.s_speed.get()))
        interval_ms = int(1000.0 / spd)
        self.after_id = self.root.after(interval_ms, self.on_timer)

    def stop_timer(self):
        if self.after_id is not None:
            try:
                self.root.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def on_timer(self):
        if not self.is_playing or not self.rows:
            return
        if self.current_idx is None:
            self.goto_index(0, update_selection=True)
            self.schedule_next_tick()
            return
        if self.current_idx >= len(self.rows) - 1:
            self.reset_to_start()
            self.pause()
            return
        self.goto_index(self.current_idx + 1, update_selection=True)
        self.schedule_next_tick()

    # ========== Selección y navegación ==========

    def on_tree_select(self, _event):
        if self.is_playing:
            self.sync_highlight_only()
            return
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        try:
            idx = self.iids.index(iid)
        except ValueError:
            return
        self.goto_index(idx, update_selection=False)

    def on_goto(self):
        if not self.rows:
            messagebox.showinfo("Info", "Primero abra un archivo.")
            return
        txt = self.entry_goto.get().strip()
        if not txt.isdigit():
            messagebox.showwarning("Dato inválido", "Escriba un número entero entre 1 y N.")
            return
        s = int(txt)
        if s < 1 or s > len(self.rows):
            messagebox.showwarning("Fuera de rango", f"Escriba un número entre 1 y {len(self.rows)}.")
            return
        self.goto_index(s - 1, update_selection=True)

    def goto_index(self, idx: int, update_selection: bool):
        if idx < 0 or idx >= len(self.rows):
            return
        self.current_idx = idx
        iid = self.iids[idx]
        self.clear_highlight()
        self.tree.item(iid, tags=("current_step",))
        if update_selection:
            self.tree.selection_set(iid)
            self.tree.see(iid)
        self.update_details_row()
        self._update_pulse3d()
        self.lbl_status.configure(text=f"Step actual: {idx+1}/{len(self.rows)}")

    def clear_highlight(self):
        for iid in self.tree.get_children():
            self.tree.item(iid, tags=())

    def sync_highlight_only(self):
        if self.current_idx is None:
            self.clear_highlight()
            return
        want_iid = self.iids[self.current_idx]
        for iid in self.tree.get_children():
            self.tree.item(iid, tags=("current_step",) if iid == want_iid else ())

    # ========== Umbrales por canal ==========

    def on_apply_thresholds(self):
        updated = {}
        for name, ent in self.col_thresh_entries.items():
            txt = ent.get().strip()
            if txt == "":
                updated[name] = self.col_thresholds.get(name, self.default_col_thresholds.get(name, 200.0))
                continue
            try:
                v = float(txt)
            except Exception:
                messagebox.showwarning("Valor inválido", f"El umbral de '{name}' debe ser numérico.")
                ent.delete(0, tk.END)
                ent.insert(0, str(self.col_thresholds.get(name, self.default_col_thresholds.get(name, 200.0))))
                return
            updated[name] = v
        self.col_thresholds.update(updated)
        self.update_details_row()
        self._update_pulse3d()

    def on_reset_thresholds(self):
        for name in self.THRESH_COLS:
            default_v = self.default_col_thresholds.get(name, 200.0)
            self.col_thresholds[name] = default_v
            ent = self.col_thresh_entries.get(name)
            if ent is not None:
                ent.delete(0, tk.END)
                ent.insert(0, str(default_v))
        self.update_details_row()
        self._update_pulse3d()

    # ========== Render del Step actual con colores ==========

    def update_details_row(self):
        default_bg = "#ffffff"
        green_bg = "#c8f7c5"  # valor > umbral por canal
        blue_bg = "#cfe8ff"   # force > 0

        for lbl in self.detail_value_labels:
            lbl.configure(text="", background=default_bg)

        if self.current_idx is None or not self.rows:
            return

        row = self.rows[self.current_idx]

        # Textos
        for j, idx in enumerate(self.details_idx):
            val = row[idx] if (idx is not None and idx < len(row)) else ""
            self.detail_value_labels[j].configure(text=str(val), background=default_bg)

        # Regla por canal: valor > umbral → verde
        for col_name, idx in zip(self.THRESH_COLS, self.thresh_idx):
            if idx is None:
                continue
            curr_v = parse_float(row[idx])
            if curr_v is None:
                continue
            thr = self.col_thresholds.get(col_name, self.default_col_thresholds.get(col_name, 200.0))
            try:
                j = self.DETAILS_COLS.index(col_name)
            except ValueError:
                j = None
            if j is not None and curr_v > thr:
                self.detail_value_labels[j].configure(background=green_bg)

        # Force (>0 → azul)
        if self.force_idx is not None and self.force_idx < len(row):
            fval = parse_float(row[self.force_idx])
            if fval is not None and fval > 0:
                try:
                    j = self.DETAILS_COLS.index(self.FORCE_COL)
                    self.detail_value_labels[j].configure(background=blue_bg)
                except ValueError:
                    pass

    # ========== Gestión de archivo / columnas ==========

    def on_open(self):
        flash_button(self.btn_open)
        path_str = filedialog.askopenfilename(
            title="Seleccione el archivo de datos",
            filetypes=[("CSV or TXT files", "*.csv *.txt"), ("All files", "*.*")]
        )
        if not path_str:
            return
        path = Path(path_str)
        try:
            headers, rows = load_steps_from_file(path)
        except Exception as e:
            messagebox.showerror("Error al leer", str(e))
            return

        self.file_path = path
        self.headers = headers
        self.rows = rows
        self.current_idx = None
        self.stop_timer()
        self.is_playing = False
        self.update_play_button()

        # Tabla principal
        for c in self.tree["columns"]:
            self.tree.heading(c, text="")
        self.tree.delete(*self.tree.get_children())

        self.tree["columns"] = self.headers
        for c in self.headers:
            self.tree.heading(c, text=c if c else "(col)")
            self.tree.column(c, width=80, anchor="center", stretch=True)

        self.iids = []
        for r in self.rows:
            iid = self.tree.insert("", "end", values=r)
            self.iids.append(iid)
        autofit_columns(self.tree)

        # Preparar mapping de columnas y grids
        self.prepare_details_mapping()

        # UI estado
        self.root.title(f"Visor de Steps con Control — {path.name}")
        self.file_label.configure(text=path.name, foreground="#222")
        self.lbl_status.configure(text=f"Archivo: {path.name} | Steps: {len(self.rows)}")
        self.btn_toggle.state(["!disabled"])
        if self.table_visible:
            self.hide_table()
        self.set_toggle_text()

        # Reset visual
        self.clear_highlight()
        self.update_details_row()
        self._update_pulse3d()

    def prepare_details_mapping(self):
        name_to_idx = {}
        for i, h in enumerate(self.headers):
            name_to_idx.setdefault(norm_name(h), i)

        self.details_idx = []
        for col in self.DETAILS_COLS:
            self.details_idx.append(name_to_idx.get(norm_name(col)))

        self.thresh_idx = [name_to_idx.get(norm_name(c)) for c in self.THRESH_COLS]
        self.force_idx = name_to_idx.get(norm_name(self.FORCE_COL))

        # reconstruir grids (p.ej. si cambian headers)
        self.build_details_grid()
        self.build_thresholds_grid()

# ---------- Main ----------

if __name__ == "__main__":
    root = tk.Tk()
    app = StepViewerApp(root)
    root.minsize(1150, 820)
    root.mainloop()
