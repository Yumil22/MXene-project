# app.py
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

from data_utils import load_steps_from_file, parse_float, norm_name
from ui_utils import autofit_columns, flash_button
from pulse3d_view import Pulse3DView
from processing import compute_baselines, compute_pulse_heights

class StepViewerApp:
    # columnas a mostrar en el panel de Step actual
    DETAILS_COLS = ["ID", "time", "RF1D+", "RF2D+", "RF3D+", "RF4D+",
                    "RC1D+", "RC2D+", "RC3D+", "RC4D+", "Force"]

    # columnas con umbral por canal
    THRESH_COLS = ["RF1D+", "RF2D+", "RF3D+", "RF4D+",
                   "RC1D+", "RC2D+", "RC3D+", "RC4D+"]

    FORCE_COL = "Force"

    RF_NAMES = ["RF1D+", "RF2D+", "RF3D+", "RF4D+"]
    RC_NAMES = ["RC1D+", "RC2D+", "RC3D+", "RC4D+"]

    # Altura máxima por defecto
    DEFAULT_MAX_HEIGHT = 20.0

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
        self.name_to_idx = {}

        self.details_visible = True
        self._updating_slider = False

        # Baselines Delta R/R0
        self.baseline_rf = [1.0] * len(self.RF_NAMES)
        self.baseline_rc = [1.0] * len(self.RC_NAMES)

        # N0 para baseline (editable por el usuario)
        self.baseline_n0_var = tk.IntVar(value=50)

        # ====== UMBRALES POR DEFECTO ======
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

        # Status de step actual
        self.lbl_status = ttk.Label(ctrl, text="Sin archivo", anchor="w")
        self.lbl_status.grid(row=1, column=3, padx=(16, 4), pady=(4, 2), sticky="w")

        # ---- Controles de baseline a la derecha del status ----
        ttk.Label(ctrl, text="Baseline N₀:").grid(row=1, column=4, padx=(4, 2), pady=(4, 2), sticky="e")
        self.entry_baseline = ttk.Entry(ctrl, width=6, textvariable=self.baseline_n0_var, justify="center")
        self.entry_baseline.grid(row=1, column=5, padx=(0, 4), pady=(4, 2), sticky="w")

        self.btn_apply_baseline = ttk.Button(
            ctrl,
            text="Aplicar baseline",
            style="Small.TButton",
            command=self.on_apply_baseline
        )
        self.btn_apply_baseline.grid(row=1, column=6, padx=(2, 0), pady=(4, 2), sticky="w")

        # Slider de steps
        ttk.Label(ctrl, text="Step (slider):").grid(row=2, column=0, padx=(0, 6), pady=(4, 0), sticky="w")
        self.step_slider = ttk.Scale(
            ctrl,
            from_=1,
            to=1,
            orient="horizontal",
            command=self.on_step_slider
        )
        self.step_slider.grid(row=2, column=1, columnspan=6, padx=(0, 8), pady=(4, 0), sticky="ew")
        self.step_slider.state(["disabled"])

        # ==== Step actual (incluye umbrales) ====
        self.details_frame = ttk.LabelFrame(root, text="Step actual", padding=(8, 8, 8, 8))
        self.details_frame.pack(fill="x", padx=8, pady=(0, 8))

        header = ttk.Frame(self.details_frame)
        header.pack(fill="x", pady=(0, 6))
        self.btn_details_toggle = ttk.Button(
            header,
            text="🟩 Ocultar Step actual ▾",
            style="Toggle.TButton",
            command=self.on_details_toggle
        )
        self.btn_details_toggle.pack(side="left")

        # Contenedor de los contenidos colapsables (valores + umbrales)
        self.details_wrap = ttk.Frame(self.details_frame)
        self.details_wrap.pack(fill="x")

        # --- Sub-sección: tabla de valores de Step actual ---
        self.step_values_frame = ttk.Frame(self.details_wrap)
        self.step_values_frame.pack(fill="x")

        self.detail_header_labels = []
        self.detail_value_labels = []

        # --- Sub-sección: umbrales por canal, dentro de Step actual ---
        self.thresholds_frame = ttk.LabelFrame(
            self.details_wrap,
            text="Umbrales por canal (verde si valor > umbral)",
            padding=(8, 8, 8, 8)
        )
        self.thresholds_frame.pack(fill="x", pady=(8, 0))

        self.thresholds_grid = ttk.Frame(self.thresholds_frame)
        self.thresholds_grid.pack(fill="x", pady=(0, 8))

        th_actions = ttk.Frame(self.thresholds_frame)
        th_actions.pack(fill="x")
        self.btn_apply_all = ttk.Button(th_actions, text="Aplicar umbrales", style="Small.TButton", command=self.on_apply_thresholds)
        self.btn_apply_all.pack(side="left")
        self.btn_reset_all = ttk.Button(th_actions, text="Reset a default", style="Small.TButton", command=self.on_reset_thresholds)
        self.btn_reset_all.pack(side="left", padx=(8, 0))

        # ==== Matriz 3D + modo ====
        self.pulse3d_frame = ttk.LabelFrame(root, text="Matriz 3D (filas RF1..RF4 × columnas RC1..RC4)", padding=(8, 8, 8, 8))
        self.pulse3d_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        mode_bar = ttk.Frame(self.pulse3d_frame)
        mode_bar.pack(fill="x", pady=(0, 6))
        ttk.Label(mode_bar, text="Modo de altura:").pack(side="left")
        self.mode_var = tk.StringVar(value="Fuerza + Delta Umbral")
        self.mode_combo = ttk.Combobox(
            mode_bar,
            state="readonly",
            textvariable=self.mode_var,
            values=[
                "Fuerza",
                "Fuerza + Delta Umbral",
                "Delta Umbral",
                "Delta R/R0",
                "Delta R/R0 (filtrado)"
            ],
            width=26
        )
        self.mode_combo.pack(side="left", padx=(8, 16))
        self.mode_combo.bind("<<ComboboxSelected>>", lambda _e: self._update_pulse3d())

        self.auto_scale_var = tk.BooleanVar(value=True)
        self.max_height_var = tk.DoubleVar(value=self.DEFAULT_MAX_HEIGHT)

        self.chk_auto = ttk.Checkbutton(
            mode_bar, text="Auto-escalar (por step)",
            variable=self.auto_scale_var, command=self._update_pulse3d
        )
        self.chk_auto.pack(side="left")

        ttk.Label(mode_bar, text="Altura máx.:").pack(side="left", padx=(12, 4))
        self.spn_max_h = ttk.Spinbox(
            mode_bar, from_=5.0, to=200.0, increment=1.0,
            textvariable=self.max_height_var, width=6, command=self._update_pulse3d
        )
        self.spn_max_h.pack(side="left")

        # ==== NUEVO: condición de contacto basada en Force ====
        self.force_contact_only_var = tk.BooleanVar(value=False)
        self.force_contact_thr_var = tk.DoubleVar(value=0.05)  # ejemplo: 0.05 N

        self.chk_force_contact = ttk.Checkbutton(
            mode_bar,
            text="Solo contacto si Force >",
            variable=self.force_contact_only_var,
            command=self._update_pulse3d
        )
        self.chk_force_contact.pack(side="left", padx=(16, 4))

        self.entry_force_thr = ttk.Entry(
            mode_bar,
            width=6,
            textvariable=self.force_contact_thr_var,
            justify="center"
        )
        self.entry_force_thr.pack(side="left")

        ttk.Label(mode_bar, text="N").pack(side="left", padx=(2, 0))

        # Vista 3D encapsulada
        self.pulse_view = Pulse3DView(self.pulse3d_frame, self.max_height_var)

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

        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        root.bind("<space>", lambda e: self.on_play_pause())
        root.bind("<Right>", lambda e: self.on_step_once())
        root.bind("<r>", lambda e: self.on_stop())
        root.bind("<R>", lambda e: self.on_stop())
        root.bind("<Escape>", lambda e: root.quit())

        self.build_details_grid()
        self.build_thresholds_grid()

    # ===== Grids =====

    def build_details_grid(self):
        for w in self.step_values_frame.winfo_children():
            w.destroy()
        self.detail_header_labels.clear()
        self.detail_value_labels.clear()

        for j, col in enumerate(self.DETAILS_COLS):
            hl = ttk.Label(self.step_values_frame, text=col, anchor="center")
            hl.grid(row=0, column=j, padx=2, pady=2, sticky="ew")
            self.detail_header_labels.append(hl)

        for j, _ in enumerate(self.DETAILS_COLS):
            vl = ttk.Label(self.step_values_frame, text="", anchor="center", background="#ffffff", relief="groove")
            vl.grid(row=1, column=j, padx=2, pady=2, sticky="ew")
            self.detail_value_labels.append(vl)

        for j in range(len(self.DETAILS_COLS)):
            self.step_values_frame.columnconfigure(j, weight=1)

    def build_thresholds_grid(self):
        for w in self.thresholds_grid.winfo_children():
            w.destroy()
        self.col_thresh_entries = {}

        for j, name in enumerate(self.THRESH_COLS):
            lbl = ttk.Label(self.thresholds_grid, text=name, anchor="center")
            lbl.grid(row=0, column=j, padx=4, pady=(2, 0), sticky="ew")

        for j, name in enumerate(self.THRESH_COLS):
            ent = ttk.Entry(self.thresholds_grid, width=8, justify="center")
            ent.insert(0, str(self.col_thresholds.get(name, self.default_col_thresholds.get(name, 200.0))))
            ent.grid(row=1, column=j, padx=4, pady=(0, 6), sticky="ew")
            self.col_thresh_entries[name] = ent

        for j in range(len(self.THRESH_COLS)):
            self.thresholds_grid.columnconfigure(j, weight=1)

    # ===== 3D update =====

    def _update_pulse3d(self):
        """Refresca la matriz 3D según el step actual, modo, umbrales y condición de Force."""
        if self.current_idx is None or not self.rows or not self.headers:
            self.pulse_view.draw([0.0] * 16)
            return

        row = self.rows[self.current_idx]
        row_vals = {}
        for name, idx in zip(self.THRESH_COLS, self.thresh_idx):
            if idx is not None and idx < len(row):
                row_vals[name] = parse_float(row[idx])
            else:
                row_vals[name] = None
        if self.force_idx is not None and self.force_idx < len(row):
            row_vals["Force"] = parse_float(row[self.force_idx])
        else:
            row_vals["Force"] = None

        # ---- NUEVA LÓGICA: sólo mostrar contacto si Force supera umbral ----
        if self.force_contact_only_var.get():
            force_val = row_vals.get("Force")
            thr = None
            try:
                thr = float(self.force_contact_thr_var.get())
            except Exception:
                thr = 0.0

            if force_val is None or force_val <= thr:
                # Sin contacto → no se dibujan barras
                self.pulse_view.draw([0.0] * 16)
                return

        heights = compute_pulse_heights(
            mode=self.mode_var.get(),
            row_vals=row_vals,
            col_thresholds=self.col_thresholds,
            default_col_thresholds=self.default_col_thresholds,
            default_max_height=self.DEFAULT_MAX_HEIGHT,
            rf_names=self.RF_NAMES,
            rc_names=self.RC_NAMES,
            rows=self.rows,
            name_to_idx=self.name_to_idx,
            current_idx=self.current_idx,
            baseline_rf=self.baseline_rf,
            baseline_rc=self.baseline_rc,
            auto_scale=self.auto_scale_var.get(),
            max_height=float(self.max_height_var.get()),
        )
        self.pulse_view.draw(heights)

    # ===== Mostrar/ocultar =====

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
            # Oculta todo el bloque (valores + umbrales) a la vez
            self.details_wrap.pack_forget()
            self.details_visible = False
            self.btn_details_toggle.configure(text="🟥 Mostrar Step actual ▸")
        else:
            # Muestra de nuevo todo el bloque (valores + umbrales)
            self.details_wrap.pack(fill="x")
            self.details_visible = True
            self.btn_details_toggle.configure(text="🟩 Ocultar Step actual ▾")

    # ===== Control de reproducción =====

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
        if self.rows:
            self._updating_slider = True
            try:
                self.step_slider.set(1)
            finally:
                self._updating_slider = False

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

    # ===== Navegación =====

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

        if self.rows:
            self._updating_slider = True
            try:
                self.step_slider.set(idx + 1)
            finally:
                self._updating_slider = False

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

    # ===== Slider de steps =====

    def update_step_slider_limits(self):
        if not self.rows:
            self.step_slider.state(["disabled"])
            self._updating_slider = True
            try:
                self.step_slider.configure(from_=1, to=1)
                self.step_slider.set(1)
            finally:
                self._updating_slider = False
            return

        n = len(self.rows)
        self.step_slider.state(["!disabled"])
        self._updating_slider = True
        try:
            self.step_slider.configure(from_=1, to=n)
            val = (self.current_idx + 1) if self.current_idx is not None else 1
            self.step_slider.set(val)
        finally:
            self._updating_slider = False

    def on_step_slider(self, value):
        if self._updating_slider or not self.rows:
            return
        try:
            s = int(float(value) + 0.5)
        except Exception:
            return
        s = max(1, min(len(self.rows), s))
        self.goto_index(s - 1, update_selection=True)

    # ===== Umbrales =====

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

    # ===== Step actual (colores) =====

    def update_details_row(self):
        default_bg = "#ffffff"
        green_bg = "#c8f7c5"
        blue_bg = "#cfe8ff"

        for lbl in self.detail_value_labels:
            lbl.configure(text="", background=default_bg)

        if self.current_idx is None or not self.rows:
            return

        row = self.rows[self.current_idx]

        for j, idx in enumerate(self.details_idx):
            val = row[idx] if (idx is not None and idx < len(row)) else ""
            self.detail_value_labels[j].configure(text=str(val), background=default_bg)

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

        if self.force_idx is not None and self.force_idx < len(row):
            fval = parse_float(row[self.force_idx])
            if fval is not None and fval > 0:
                try:
                    j = self.DETAILS_COLS.index(self.FORCE_COL)
                    self.detail_value_labels[j].configure(background=blue_bg)
                except ValueError:
                    pass

    # ===== Baseline controls =====

    def on_apply_baseline(self):
        """Recalcula el baseline usando N₀ steps indicado en el textbox."""
        if not self.rows:
            messagebox.showinfo("Info", "Primero abra un archivo para calcular el baseline.")
            return

        txt = self.entry_baseline.get().strip()
        if not txt.isdigit():
            messagebox.showwarning("Dato inválido", "El valor de Baseline N₀ debe ser un entero positivo.")
            return
        n0 = int(txt)
        if n0 <= 0:
            messagebox.showwarning("Dato inválido", "El valor de Baseline N₀ debe ser mayor que cero.")
            return

        self.baseline_n0_var.set(n0)

        # Recalcular baselines
        self.baseline_rf, self.baseline_rc = compute_baselines(
            rows=self.rows,
            name_to_idx=self.name_to_idx,
            rf_names=self.RF_NAMES,
            rc_names=self.RC_NAMES,
            n0=n0,
        )

        # Refrescar vista 3D con el nuevo baseline
        self._update_pulse3d()

    # ===== Archivo / columnas =====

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

        self.prepare_details_mapping()

        # Baselines para Delta R/R0 usando el N0 actual
        n0 = max(1, int(self.baseline_n0_var.get()))
        self.baseline_rf, self.baseline_rc = compute_baselines(
            rows=self.rows,
            name_to_idx=self.name_to_idx,
            rf_names=self.RF_NAMES,
            rc_names=self.RC_NAMES,
            n0=n0,
        )

        self.update_step_slider_limits()

        self.root.title(f"Visor de Steps con Control — {path.name}")
        self.file_label.configure(text=path.name, foreground="#222")
        self.lbl_status.configure(text=f"Archivo: {path.name} | Steps: {len(self.rows)}")
        self.btn_toggle.state(["!disabled"])
        if self.table_visible:
            self.hide_table()
        self.set_toggle_text()

        self.clear_highlight()
        self.update_details_row()
        self._update_pulse3d()

    def prepare_details_mapping(self):
        name_to_idx = {}
        for i, h in enumerate(self.headers):
            name_to_idx.setdefault(norm_name(h), i)
        self.name_to_idx = name_to_idx

        self.details_idx = []
        for col in self.DETAILS_COLS:
            self.details_idx.append(self.name_to_idx.get(norm_name(col)))

        self.thresh_idx = [self.name_to_idx.get(norm_name(c)) for c in self.THRESH_COLS]
        self.force_idx = self.name_to_idx.get(norm_name(self.FORCE_COL))

        self.build_details_grid()
        self.build_thresholds_grid()
