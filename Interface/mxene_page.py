import json
import csv
import os
from datetime import datetime

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


class MXenePage(ctk.CTkFrame):
    def __init__(self, master, serial_interface, on_back):
        super().__init__(master)
        self.serial = serial_interface
        self.on_back = on_back

        # =========================
        # Estado runtime
        # =========================
        self.last_sample = None
        self.last_channels = []

        # selector 4x4 / 5x5 (default 4x4)
        self.matrix_size = ctk.IntVar(value=4)

        # thresholds + baseline
        self.default_thresholds = {}
        self.thresholds = {}
        self.thr_entries = {}

        self.baseline_n = 50
        self._baseline_buf = []
        self._baseline_ready = False
        self.baseline = []

        # =========================
        # Visibilidad (DEFAULT: HIDE)
        # =========================
        self.console_visible = False
        self.step_visible = False
        self.thr_visible = False

        # =========================
        # Recording / Session
        # =========================
        self.session_state = "STOPPED"   # "STOPPED" | "SAMPLING" | "PAUSED"
        self.session_rows = []           # list[dict] para CSV
        self.session_started_at = None   # datetime
        self.session_n = None            # n congelado en el inicio de sesión
        self.session_k = None            # k = 2*n congelado
        self.samples_var = ctk.StringVar(value="Muestras capturadas: 0")
        self.file_var = ctk.StringVar(value="Archivo: (sin guardar)")
        self.session_state_var = ctk.StringVar(value="Estado: STOPPED")

        # nombres/canales activos
        self.n = 4
        self.channel_names = []  # RF.. + RC..
        self._apply_matrix_size(4)  # default

        # =========================
        # Layout base (scrollable)
        # =========================
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.scroll = ctk.CTkScrollableFrame(self, corner_radius=0)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        # =========================
        # Header
        # =========================
        title = ctk.CTkLabel(self.scroll, text="MXene", font=("Helvetica", 22, "bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        self.mode_var_top = ctk.StringVar(value="MODE: ?")
        self.status_var = ctk.StringVar(
            value="Connected ✅" if self.serial.is_connected() else "Disconnected ❌"
        )

        info = ctk.CTkFrame(self.scroll, corner_radius=12)
        info.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        info.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(info, textvariable=self.status_var, font=("Helvetica", 14, "bold")).grid(
            row=0, column=0, padx=12, pady=12, sticky="w"
        )
        ctk.CTkLabel(info, textvariable=self.mode_var_top).grid(
            row=0, column=1, padx=12, pady=12, sticky="e"
        )

        # =========================
        # Botones START/PAUSE/STOP
        # =========================
        btns = ctk.CTkFrame(self.scroll, corner_radius=12)
        btns.grid(row=2, column=0, padx=20, pady=10, sticky="ew")
        btns.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkButton(btns, text="START", height=44, command=self._on_start).grid(
            row=0, column=0, padx=12, pady=12, sticky="ew"
        )
        ctk.CTkButton(btns, text="PAUSE", height=44, command=self._on_pause).grid(
            row=0, column=1, padx=12, pady=12, sticky="ew"
        )
        ctk.CTkButton(btns, text="STOP", height=44, command=self._on_stop).grid(
            row=0, column=2, padx=12, pady=12, sticky="ew"
        )

        # =========================
        # Recording panel (debajo de botones)
        # =========================
        rec = ctk.CTkFrame(self.scroll, corner_radius=12)
        rec.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="ew")
        rec.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(rec, text="Recording", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, padx=12, pady=(12, 6), sticky="w"
        )

        line1 = ctk.CTkFrame(rec, corner_radius=10)
        line1.grid(row=1, column=0, padx=12, pady=(0, 6), sticky="ew")
        line1.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(line1, textvariable=self.samples_var).grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )
        ctk.CTkLabel(line1, textvariable=self.session_state_var).grid(
            row=0, column=1, padx=8, pady=8, sticky="e"
        )

        line2 = ctk.CTkFrame(rec, corner_radius=10)
        line2.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="ew")
        line2.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(line2, textvariable=self.file_var).grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )
        self.btn_save = ctk.CTkButton(line2, text="Guardar CSV", command=self._save_session_csv)
        self.btn_save.grid(row=0, column=1, padx=8, pady=8, sticky="e")
        self._refresh_save_button()

        # =========================
        # Consola + HIDE/SHOW (DEFAULT: HIDDEN)
        # =========================
        console_wrap = ctk.CTkFrame(self.scroll, corner_radius=12)
        console_wrap.grid(row=4, column=0, padx=20, pady=(0, 10), sticky="ew")
        console_wrap.grid_columnconfigure(0, weight=1)

        self.btn_toggle_console = ctk.CTkButton(
            console_wrap, text="SHOW", height=34, command=self._toggle_console
        )
        self.btn_toggle_console.grid(row=0, column=0, padx=12, pady=(12, 6), sticky="e")

        self.console = ctk.CTkTextbox(console_wrap, height=160)
        self.console.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="ew")
        self.console.grid_remove()  # hidden by default

        # =========================
        # NUEVA SECCIÓN (dinámica)
        # =========================
        self.new_section = ctk.CTkFrame(self.scroll, corner_radius=12)
        self.new_section.grid(row=5, column=0, padx=20, pady=(10, 10), sticky="ew")
        self.new_section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.new_section, text="NUEVA SECCION", font=("Helvetica", 24, "bold")).grid(
            row=0, column=0, padx=16, pady=(16, 8), sticky="w"
        )

        selector = ctk.CTkFrame(self.new_section, corner_radius=10)
        selector.grid(row=1, column=0, padx=16, pady=(0, 12), sticky="ew")
        selector.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(selector, text="Tamaño de matriz:", font=("Helvetica", 14, "bold")).grid(
            row=0, column=0, padx=12, pady=12, sticky="w"
        )

        self.rb_4 = ctk.CTkRadioButton(
            selector, text="4×4", variable=self.matrix_size, value=4,
            command=self._on_change_matrix_size
        )
        self.rb_4.grid(row=0, column=1, padx=12, pady=12, sticky="w")

        self.rb_5 = ctk.CTkRadioButton(
            selector, text="5×5", variable=self.matrix_size, value=5,
            command=self._on_change_matrix_size
        )
        self.rb_5.grid(row=0, column=2, padx=12, pady=12, sticky="w")

        self.dynamic_container = ctk.CTkFrame(self.new_section, corner_radius=12)
        self.dynamic_container.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")
        self.dynamic_container.grid_columnconfigure(0, weight=1)

        self._build_dynamic_ui()

        # =========================
        # Bottom
        # =========================
        bottom = ctk.CTkFrame(self.scroll, corner_radius=12)
        bottom.grid(row=6, column=0, padx=20, pady=(0, 20), sticky="ew")
        ctk.CTkButton(bottom, text="Back (Disconnect)", command=self._back).pack(
            padx=12, pady=12, anchor="w"
        )

        # Hook serial (UI-safe)
        self.serial.on_line = lambda line: self.after(0, self._on_line, line)

        self._send("STATUS")
        self._draw_3d([0.0] * (self.n * self.n))

    # =========================================================
    # START / PAUSE / STOP (con reglas actualizadas)
    # =========================================================
    def _on_start(self):
        """
        Reglas:
          - STOPPED: inicia NUEVA sesión + START (graba)
          - PAUSED: reanuda MISMA sesión + START (continúa grabando)
          - SAMPLING: ignora
        """
        if self.session_state == "STOPPED":
            self._begin_new_session()
            self._send("START")
            self._set_state("SAMPLING")
        elif self.session_state == "PAUSED":
            self._log("[REC] Reanudando sesión (PAUSE -> START)")
            self._send("START")
            self._set_state("SAMPLING")
        else:
            self._log("[UI] START ignorado: ya estás muestreando.")

    def _on_pause(self):
        if self.session_state != "STOPPED":
            self._send("PAUSE")
            self._set_state("PAUSED")
        else:
            self._send("PAUSE")
            self._set_state("PAUSED")

    def _on_stop(self):
        self._send("STOP")
        self._set_state("STOPPED")

    def _set_state(self, st: str):
        self.session_state = st
        self.session_state_var.set(f"Estado: {st}")
        self._refresh_save_button()

    def _begin_new_session(self):
        self.session_rows = []
        self.session_started_at = datetime.now()
        self.session_n = int(self.n)
        self.session_k = 2 * self.session_n
        self.samples_var.set("Muestras capturadas: 0")
        self.file_var.set("Archivo: (sin guardar)")
        self._log(f"[REC] Nueva sesión iniciada: {self.session_n}x{self.session_n}")

    def _refresh_save_button(self):
        can_save = (self.session_state == "STOPPED" and len(self.session_rows) > 0)
        try:
            self.btn_save.configure(state=("normal" if can_save else "disabled"))
        except Exception:
            pass

    # =========================
    # Matrix size dynamic
    # =========================
    def _apply_matrix_size(self, n: int):
        self.n = int(n)
        self.channel_names = [f"RF{i+1}" for i in range(self.n)] + [f"RC{i+1}" for i in range(self.n)]

        self.default_thresholds = {name: 20000.0 for name in self.channel_names}

        new_thr = {}
        for name in self.channel_names:
            new_thr[name] = self.thresholds.get(name, self.default_thresholds[name])
        self.thresholds = new_thr

        self._baseline_buf = []
        self._baseline_ready = False
        self.baseline = [1.0] * (2 * self.n)

        self.last_channels = [0.0] * (2 * self.n)
        self.last_sample = None

    def _on_change_matrix_size(self):
        if self.session_state != "STOPPED":
            self._log("[UI] No puedes cambiar 4x4/5x5 mientras no estés en STOP.")
            self.matrix_size.set(self.n)
            return

        n = int(self.matrix_size.get())
        self._apply_matrix_size(n)
        self._build_dynamic_ui()
        self._draw_3d([0.0] * (self.n * self.n))

    # =========================
    # Dynamic UI (Step/Thresholds/3D) - DEFAULT HIDE
    # =========================
    def _build_dynamic_ui(self):
        for w in self.dynamic_container.winfo_children():
            w.destroy()

        # ========== STEP ACTUAL ==========
        self.step_frame = ctk.CTkFrame(self.dynamic_container, corner_radius=12)
        self.step_frame.grid(row=0, column=0, padx=0, pady=(0, 12), sticky="ew")
        self.step_frame.grid_columnconfigure(0, weight=1)

        step_header = ctk.CTkFrame(self.step_frame, corner_radius=10)
        step_header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")
        step_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(step_header, text="Step actual (último JSON)", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, sticky="w"
        )

        self.btn_step_toggle = ctk.CTkButton(
            step_header, text="SHOW", width=80, height=30, command=self._toggle_step_section
        )
        self.btn_step_toggle.grid(row=0, column=1, padx=(8, 0), sticky="e")

        self.step_body = ctk.CTkFrame(self.step_frame, corner_radius=10)
        self.step_body.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="ew")
        self.step_body.grid_columnconfigure(0, weight=1)

        meta = ctk.CTkFrame(self.step_body, corner_radius=10)
        meta.grid(row=0, column=0, padx=0, pady=(0, 8), sticky="ew")
        meta.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.lbl_id = ctk.StringVar(value="id: -")
        self.lbl_t = ctk.StringVar(value="t_ms: -")
        self.lbl_fs = ctk.StringVar(value="fs_ms: -")
        self.lbl_pot = ctk.StringVar(value="pot: -")

        ctk.CTkLabel(meta, textvariable=self.lbl_id).grid(row=0, column=0, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_t).grid(row=0, column=1, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_fs).grid(row=0, column=2, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_pot).grid(row=0, column=3, padx=8, pady=8, sticky="w")

        chans = ctk.CTkFrame(self.step_body, corner_radius=10)
        chans.grid(row=1, column=0, padx=0, pady=(0, 0), sticky="ew")
        for c in range(self.n):
            chans.grid_columnconfigure(c, weight=1)

        self.chan_vars = [ctk.StringVar(value=f"{name}: -") for name in self.channel_names]

        for i in range(self.n):
            ctk.CTkLabel(chans, textvariable=self.chan_vars[i]).grid(
                row=0, column=i, padx=6, pady=6, sticky="w"
            )
        for i in range(self.n):
            ctk.CTkLabel(chans, textvariable=self.chan_vars[self.n + i]).grid(
                row=1, column=i, padx=6, pady=6, sticky="w"
            )

        # DEFAULT HIDE
        self.step_body.grid_remove()

        # ========== UMBRALES ==========
        self.thr_frame = ctk.CTkFrame(self.dynamic_container, corner_radius=12)
        self.thr_frame.grid(row=1, column=0, padx=0, pady=(0, 12), sticky="ew")
        self.thr_frame.grid_columnconfigure(0, weight=1)

        thr_header = ctk.CTkFrame(self.thr_frame, corner_radius=10)
        thr_header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")
        thr_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(thr_header, text="Umbrales por canal", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, sticky="w"
        )

        self.btn_thr_toggle = ctk.CTkButton(
            thr_header, text="SHOW", width=80, height=30, command=self._toggle_thr_section
        )
        self.btn_thr_toggle.grid(row=0, column=1, padx=(8, 0), sticky="e")

        self.thr_body = ctk.CTkFrame(self.thr_frame, corner_radius=10)
        self.thr_body.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="ew")
        self.thr_body.grid_columnconfigure(0, weight=1)

        global_set = ctk.CTkFrame(self.thr_body, corner_radius=10)
        global_set.grid(row=0, column=0, padx=0, pady=(0, 8), sticky="ew")
        global_set.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(global_set, text="Umbral global:").grid(row=0, column=0, padx=8, pady=8, sticky="w")
        self.ent_global_thr = ctk.CTkEntry(global_set, placeholder_text="Ej. 20000")
        self.ent_global_thr.grid(row=0, column=1, padx=8, pady=8, sticky="ew")
        ctk.CTkButton(global_set, text="Set", width=70, command=self._set_global_threshold).grid(
            row=0, column=2, padx=8, pady=8, sticky="e"
        )

        thr_grid = ctk.CTkFrame(self.thr_body, corner_radius=10)
        thr_grid.grid(row=1, column=0, padx=0, pady=(0, 8), sticky="ew")
        for c in range(self.n):
            thr_grid.grid_columnconfigure(c, weight=1)

        self.thr_entries = {}

        for i in range(self.n):
            ctk.CTkLabel(thr_grid, text=self.channel_names[i]).grid(
                row=0, column=i, padx=6, pady=(6, 0), sticky="w"
            )
        for i in range(self.n):
            name = self.channel_names[i]
            e = ctk.CTkEntry(thr_grid)
            e.insert(0, str(self.thresholds[name]))
            e.grid(row=1, column=i, padx=6, pady=(0, 6), sticky="ew")
            self.thr_entries[name] = e

        for i in range(self.n):
            ctk.CTkLabel(thr_grid, text=self.channel_names[self.n + i]).grid(
                row=2, column=i, padx=6, pady=(6, 0), sticky="w"
            )
        for i in range(self.n):
            name = self.channel_names[self.n + i]
            e = ctk.CTkEntry(thr_grid)
            e.insert(0, str(self.thresholds[name]))
            e.grid(row=3, column=i, padx=6, pady=(0, 6), sticky="ew")
            self.thr_entries[name] = e

        thr_actions = ctk.CTkFrame(self.thr_body, corner_radius=10)
        thr_actions.grid(row=2, column=0, padx=0, pady=(0, 0), sticky="ew")
        ctk.CTkButton(thr_actions, text="Aplicar umbrales", command=self._apply_thresholds).pack(
            side="left", padx=8, pady=8
        )
        ctk.CTkButton(thr_actions, text="Reset default", command=self._reset_thresholds).pack(
            side="left", padx=8, pady=8
        )

        # DEFAULT HIDE
        self.thr_body.grid_remove()

        # ========== 3D + MODOS ==========
        plot_frame = ctk.CTkFrame(self.dynamic_container, corner_radius=12)
        plot_frame.grid(row=2, column=0, padx=0, pady=(0, 0), sticky="nsew")
        plot_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(plot_frame, text=f"Matriz 3D ({self.n}×{self.n})", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, padx=12, pady=(12, 8), sticky="w"
        )

        mode_bar = ctk.CTkFrame(plot_frame, corner_radius=10)
        mode_bar.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")
        mode_bar.grid_columnconfigure(10, weight=1)

        self.height_mode = ctk.StringVar(value="Delta Umbral")
        self.auto_scale = ctk.BooleanVar(value=True)
        self.max_height = ctk.DoubleVar(value=20.0)

        ctk.CTkLabel(mode_bar, text="Modo de altura:").grid(row=0, column=0, padx=8, pady=8, sticky="w")
        self.mode_combo = ctk.CTkOptionMenu(
            mode_bar,
            variable=self.height_mode,
            values=["Delta Umbral", "Raw Promedio", "Delta R/R0", "Delta R/R0 (filtrado)"],
            command=lambda _v: self._update_3d()
        )
        self.mode_combo.grid(row=0, column=1, padx=8, pady=8, sticky="w")

        self.chk_auto = ctk.CTkCheckBox(
            mode_bar, text="Auto-escalar (por muestra)", variable=self.auto_scale, command=self._update_3d
        )
        self.chk_auto.grid(row=0, column=2, padx=12, pady=8, sticky="w")

        ctk.CTkLabel(mode_bar, text="Altura máx.:").grid(row=0, column=3, padx=(12, 4), pady=8, sticky="w")
        self.ent_max = ctk.CTkEntry(mode_bar, width=80)
        self.ent_max.insert(0, str(self.max_height.get()))
        self.ent_max.grid(row=0, column=4, padx=8, pady=8, sticky="w")
        ctk.CTkButton(mode_bar, text="Set", width=50, command=self._set_max_height).grid(
            row=0, column=5, padx=8, pady=8, sticky="w"
        )

        self.fig = Figure(figsize=(6.4, 4.2), dpi=100)
        self.ax3d = self.fig.add_subplot(111, projection="3d")
        self.ax3d.view_init(elev=28, azim=-60)

        self.canvas3d = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas3d.get_tk_widget().grid(row=2, column=0, padx=12, pady=(0, 12), sticky="nsew")
        plot_frame.grid_rowconfigure(2, weight=1)

    # =========================
    # Toggle handlers
    # =========================
    def _toggle_step_section(self):
        self.step_visible = not self.step_visible
        if self.step_visible:
            self.step_body.grid()
            self.btn_step_toggle.configure(text="HIDE")
        else:
            self.step_body.grid_remove()
            self.btn_step_toggle.configure(text="SHOW")

    def _toggle_thr_section(self):
        self.thr_visible = not self.thr_visible
        if self.thr_visible:
            self.thr_body.grid()
            self.btn_thr_toggle.configure(text="HIDE")
        else:
            self.thr_body.grid_remove()
            self.btn_thr_toggle.configure(text="SHOW")

    # =========================
    # SAVE CSV
    # =========================
    def _save_session_csv(self):
        if not (self.session_state == "STOPPED" and len(self.session_rows) > 0):
            return

        out_dir = os.path.join(os.getcwd(), "measurements")
        os.makedirs(out_dir, exist_ok=True)

        n = int(self.session_n or self.n)
        k = int(self.session_k or (2 * n))
        ts = self.session_started_at.strftime("%Y%m%d_%H%M%S") if self.session_started_at else datetime.now().strftime("%Y%m%d_%H%M%S")

        out_path = os.path.join(out_dir, f"mxene_{n}x{n}_{ts}.csv")

        headers = ["id", "t_ms", "fs_ms", "pot"]
        headers += [f"SDP_{i+1}" for i in range(k)]
        headers += [f"CLS_{i+1}" for i in range(k)]

        try:
            with open(out_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=headers)
                w.writeheader()
                for r in self.session_rows:
                    w.writerow(r)
            self.file_var.set(f"Archivo: {out_path}")
            self._log(f"[REC] Guardado: {out_path}")
        except Exception as e:
            self._log(f"[REC] ERROR al guardar CSV: {e}")
            return

        self._refresh_save_button()

    # =========================
    # Console helpers (DEFAULT hidden)
    # =========================
    def _toggle_console(self):
        self.console_visible = not self.console_visible
        if self.console_visible:
            self.console.grid()
            self.btn_toggle_console.configure(text="HIDE")
        else:
            self.console.grid_remove()
            self.btn_toggle_console.configure(text="SHOW")

    def _log(self, s: str):
        # aunque esté hidden, seguimos guardando texto
        self.console.insert("end", s + "\n")
        self.console.see("end")

    def _send(self, cmd: str):
        if self.serial.is_connected():
            self.serial.send(cmd)
            self._log(f">>> {cmd}")
        else:
            self._log("ERROR: not connected")

    # =========================
    # Serial line handler
    # =========================
    def _on_line(self, line: str):
        line = line.strip()
        if not line:
            return

        self._log(line)

        if line.startswith("MODE:"):
            self.mode_var_top.set(line)
            return
        if line.startswith("STATUS:serial_connected"):
            self.status_var.set("Connected ✅")
            return

        if not line.startswith("{"):
            return

        try:
            data = json.loads(line)
        except Exception:
            return

        self._handle_sample(data)

    # =========================
    # Sample processing
    # =========================
    def _adapt_vector_to_k(self, vec, k: int):
        if not isinstance(vec, list):
            return None
        try:
            vf = [float(x) for x in vec]
        except Exception:
            return None

        if len(vf) == k:
            return vf
        if len(vf) > k:
            return vf[:k]
        return vf + [None] * (k - len(vf))

    def _adapt_vector_to_current_n(self, vec):
        try:
            vecf_full = [float(x) for x in vec]
        except Exception:
            return None

        expected = 2 * self.n

        if len(vecf_full) == expected:
            return vecf_full
        if self.n == 4 and len(vecf_full) == 10:
            return vecf_full[:8]
        if self.n == 5 and len(vecf_full) == 8:
            return vecf_full + [0.0, 0.0]
        return None

    def _handle_sample(self, data: dict):
        # ====== Captura para sesión (solo en SAMPLING) ======
        if self.session_state == "SAMPLING":
            n = int(self.session_n or self.n)
            k = int(self.session_k or (2 * n))

            sdp_vec = data.get("SDP") if isinstance(data.get("SDP"), list) else None
            cls_vec = data.get("CLS") if isinstance(data.get("CLS"), list) else None

            if sdp_vec is None and cls_vec is not None:
                sdp_vec = cls_vec
            if cls_vec is None and sdp_vec is not None:
                cls_vec = sdp_vec

            if sdp_vec is not None and cls_vec is not None:
                sdp = self._adapt_vector_to_k(sdp_vec, k)
                cls = self._adapt_vector_to_k(cls_vec, k)
                if sdp is not None and cls is not None:
                    row = {
                        "id": data.get("id", ""),
                        "t_ms": data.get("t_ms", ""),
                        "fs_ms": data.get("fs_ms", ""),
                        "pot": data.get("pot", ""),
                    }
                    for i in range(k):
                        row[f"SDP_{i+1}"] = "" if sdp[i] is None else int(sdp[i])
                    for i in range(k):
                        row[f"CLS_{i+1}"] = "" if cls[i] is None else int(cls[i])
                    self.session_rows.append(row)

                    self.samples_var.set(f"Muestras capturadas: {len(self.session_rows)}")
                    self._refresh_save_button()

        # ====== UI/3D (tiempo real) ======
        vec = data.get("CLS") if isinstance(data.get("CLS"), list) else data.get("SDP")
        if not isinstance(vec, list):
            return

        vecf = self._adapt_vector_to_current_n(vec)
        if vecf is None:
            return

        self.last_sample = data
        self.last_channels = vecf

        # baseline
        if not self._baseline_ready:
            self._baseline_buf.append(vecf)
            if len(self._baseline_buf) >= self.baseline_n:
                self._compute_baseline()
                self._baseline_ready = True

        # UI meta
        self.lbl_id.set(f"id: {data.get('id', '-')}")
        self.lbl_t.set(f"t_ms: {data.get('t_ms', '-')}")
        self.lbl_fs.set(f"fs_ms: {data.get('fs_ms', '-')}")
        self.lbl_pot.set(f"pot: {data.get('pot', '-')}")

        for i, name in enumerate(self.channel_names):
            try:
                self.chan_vars[i].set(f"{name}: {int(vecf[i])}")
            except Exception:
                self.chan_vars[i].set(f"{name}: {vecf[i]}")

        self._update_3d()

    def _compute_baseline(self):
        nbuf = len(self._baseline_buf)
        if nbuf == 0:
            self.baseline = [1.0] * (2 * self.n)
            return
        sums = [0.0] * (2 * self.n)
        for v in self._baseline_buf:
            for i in range(2 * self.n):
                sums[i] += float(v[i])
        self.baseline = [max(1e-9, sums[i] / nbuf) for i in range(2 * self.n)]

    # =========================
    # Threshold setters
    # =========================
    def _set_global_threshold(self):
        txt = (self.ent_global_thr.get() or "").strip()
        if not txt:
            return
        try:
            v = float(txt)
        except Exception:
            self.ent_global_thr.delete(0, "end")
            return

        for name in self.channel_names:
            self.thresholds[name] = v

        for name, ent in self.thr_entries.items():
            ent.delete(0, "end")
            ent.insert(0, str(v))

        self._update_3d()

    def _apply_thresholds(self):
        updated = {}
        for name, ent in self.thr_entries.items():
            txt = ent.get().strip()
            if txt == "":
                updated[name] = self.thresholds.get(name, self.default_thresholds[name])
                continue
            try:
                updated[name] = float(txt)
            except Exception:
                ent.delete(0, "end")
                ent.insert(0, str(self.thresholds.get(name, self.default_thresholds[name])))
                return
        self.thresholds.update(updated)
        self._update_3d()

    def _reset_thresholds(self):
        self.thresholds = dict(self.default_thresholds)
        for name, ent in self.thr_entries.items():
            ent.delete(0, "end")
            ent.insert(0, str(self.thresholds[name]))
        self._update_3d()

    # =========================
    # 3D
    # =========================
    def _set_max_height(self):
        try:
            v = float(self.ent_max.get().strip())
            v = max(1.0, v)
            self.max_height.set(v)
            self._update_3d()
        except Exception:
            self.ent_max.delete(0, "end")
            self.ent_max.insert(0, str(self.max_height.get()))

    def _update_3d(self):
        if not self.last_channels or len(self.last_channels) != (2 * self.n):
            self._draw_3d([0.0] * (self.n * self.n))
            return

        rf = self.last_channels[:self.n]
        rc = self.last_channels[self.n:]

        mode = self.height_mode.get()
        max_h = float(self.max_height.get())

        def diff_norm(v, thr):
            thr = float(thr) if float(thr) != 0 else 1.0
            return max(0.0, (float(v) - thr) / thr)

        metrics = []

        if mode in ("Delta R/R0", "Delta R/R0 (filtrado)"):
            if not self._baseline_ready:
                self._draw_3d([0.0] * (self.n * self.n))
                return

            d = [(self.last_channels[i] - self.baseline[i]) / self.baseline[i] for i in range(2 * self.n)]

            if mode == "Delta R/R0 (filtrado)":
                win = min(len(self._baseline_buf), 20)
                if win >= 3:
                    avg = [0.0] * (2 * self.n)
                    for vv in self._baseline_buf[-win:]:
                        for i in range(2 * self.n):
                            avg[i] += (vv[i] - self.baseline[i]) / self.baseline[i]
                    avg = [a / win for a in avg]
                    d = [abs(d[i] - avg[i]) for i in range(2 * self.n)]
                else:
                    d = [abs(x) for x in d]
            else:
                d = [abs(x) for x in d]

            rf_metric = d[:self.n]
            rc_metric = d[self.n:]

            for i in range(self.n):
                for j in range(self.n):
                    ok_rf = rf[i] > self.thresholds[self.channel_names[i]]
                    ok_rc = rc[j] > self.thresholds[self.channel_names[self.n + j]]
                    m = 0.5 * (rf_metric[i] + rc_metric[j])
                    metrics.append(m if (ok_rf and ok_rc) else 0.0)

        elif mode == "Raw Promedio":
            for i in range(self.n):
                for j in range(self.n):
                    ok_rf = rf[i] > self.thresholds[self.channel_names[i]]
                    ok_rc = rc[j] > self.thresholds[self.channel_names[self.n + j]]
                    m = 0.5 * (rf[i] + rc[j])
                    metrics.append(m if (ok_rf and ok_rc) else 0.0)

        else:  # Delta Umbral
            for i in range(self.n):
                for j in range(self.n):
                    thr_rf = self.thresholds[self.channel_names[i]]
                    thr_rc = self.thresholds[self.channel_names[self.n + j]]
                    ok_rf = rf[i] > thr_rf
                    ok_rc = rc[j] > thr_rc
                    m = 0.5 * (diff_norm(rf[i], thr_rf) + diff_norm(rc[j], thr_rc))
                    metrics.append(m if (ok_rf and ok_rc) else 0.0)

        if self.auto_scale.get():
            mmax = max(metrics) if metrics else 0.0
            if mmax <= 1e-12:
                heights = [0.0] * (self.n * self.n)
            else:
                scale = max_h / mmax
                heights = [m * scale for m in metrics]
        else:
            heights = [max_h * m for m in metrics]

        self._draw_3d(heights)

    def _draw_3d(self, heights_nn):
        self.ax3d.cla()

        max_h = float(self.max_height.get())
        self.ax3d.set_title("Pulsos (modo seleccionable)")
        self.ax3d.set_xlabel(f"Columnas (RC1..RC{self.n})")
        self.ax3d.set_ylabel(f"Filas (RF1..RF{self.n})")
        self.ax3d.set_zlabel(f"Altura (0..{int(max_h)})")
        self.ax3d.set_zlim(0, max_h)
        self.ax3d.view_init(elev=28, azim=-60)

        xs_ticks = list(range(self.n))
        ys_ticks = list(range(self.n))
        self.ax3d.set_xticks(xs_ticks, labels=[f"RC{i+1}" for i in range(self.n)])
        self.ax3d.set_yticks(ys_ticks, labels=[f"RF{i+1}" for i in range(self.n)])

        xs = []
        ys = []
        for i in range(self.n):
            for j in range(self.n):
                xs.append(j)
                ys.append(i)

        zs = [0.0] * (self.n * self.n)
        dx = [0.78] * (self.n * self.n)
        dy = [0.78] * (self.n * self.n)

        self.ax3d.bar3d(xs, ys, zs, dx, dy, heights_nn, shade=True)
        self.canvas3d.draw_idle()

    # =========================
    # Back
    # =========================
    def _back(self):
        self.serial.on_line = None
        self.on_back()
