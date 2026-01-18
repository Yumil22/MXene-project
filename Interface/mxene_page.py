import json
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

        # thresholds + baseline (se configuran en _apply_matrix_size)
        self.default_thresholds = {}
        self.thresholds = {}
        self.thr_entries = {}

        self.baseline_n = 50
        self._baseline_buf = []
        self._baseline_ready = False
        self.baseline = []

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

        ctk.CTkButton(btns, text="START", height=44, command=lambda: self._send("START")).grid(
            row=0, column=0, padx=12, pady=12, sticky="ew"
        )
        ctk.CTkButton(btns, text="PAUSE", height=44, command=lambda: self._send("PAUSE")).grid(
            row=0, column=1, padx=12, pady=12, sticky="ew"
        )
        ctk.CTkButton(btns, text="STOP", height=44, command=lambda: self._send("STOP")).grid(
            row=0, column=2, padx=12, pady=12, sticky="ew"
        )

        # =========================
        # Consola + HIDE/SHOW
        # =========================
        self.console_visible = True

        console_wrap = ctk.CTkFrame(self.scroll, corner_radius=12)
        console_wrap.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="ew")
        console_wrap.grid_columnconfigure(0, weight=1)

        self.btn_toggle_console = ctk.CTkButton(
            console_wrap, text="HIDE", height=34, command=self._toggle_console
        )
        self.btn_toggle_console.grid(row=0, column=0, padx=12, pady=(12, 6), sticky="e")

        self.console = ctk.CTkTextbox(console_wrap, height=160)
        self.console.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="ew")

        # =========================
        # NUEVA SECCIÓN (dinámica)
        # =========================
        self.new_section = ctk.CTkFrame(self.scroll, corner_radius=12)
        self.new_section.grid(row=4, column=0, padx=20, pady=(10, 10), sticky="ew")
        self.new_section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.new_section, text="NUEVA SECCION", font=("Helvetica", 24, "bold")).grid(
            row=0, column=0, padx=16, pady=(16, 8), sticky="w"
        )

        # selector 4x4 / 5x5 debajo del título
        selector = ctk.CTkFrame(self.new_section, corner_radius=10)
        selector.grid(row=1, column=0, padx=16, pady=(0, 12), sticky="ew")
        selector.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(selector, text="Tamaño de matriz:", font=("Helvetica", 14, "bold")).grid(
            row=0, column=0, padx=12, pady=12, sticky="w"
        )
        ctk.CTkRadioButton(
            selector, text="4×4", variable=self.matrix_size, value=4,
            command=self._on_change_matrix_size
        ).grid(row=0, column=1, padx=12, pady=12, sticky="w")
        ctk.CTkRadioButton(
            selector, text="5×5", variable=self.matrix_size, value=5,
            command=self._on_change_matrix_size
        ).grid(row=0, column=2, padx=12, pady=12, sticky="w")

        # contenedor de todo lo que cambia (step/umbrales/plot)
        self.dynamic_container = ctk.CTkFrame(self.new_section, corner_radius=12)
        self.dynamic_container.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")
        self.dynamic_container.grid_columnconfigure(0, weight=1)

        # construir UI dinámica inicial (4x4)
        self._build_dynamic_ui()

        # =========================
        # Bottom
        # =========================
        bottom = ctk.CTkFrame(self.scroll, corner_radius=12)
        bottom.grid(row=5, column=0, padx=20, pady=(0, 20), sticky="ew")
        ctk.CTkButton(bottom, text="Back (Disconnect)", command=self._back).pack(
            padx=12, pady=12, anchor="w"
        )

        # Hook serial (UI-safe)
        self.serial.on_line = lambda line: self.after(0, self._on_line, line)

        # Pregunta estado inicial (si tu firmware lo soporta)
        self._send("STATUS")

        # dibuja vacío inicial
        self._draw_3d([0.0] * (self.n * self.n))

    # =========================
    # Matrix size dynamic
    # =========================
    def _apply_matrix_size(self, n: int):
        self.n = int(n)
        self.channel_names = [f"RF{i+1}" for i in range(self.n)] + [f"RC{i+1}" for i in range(self.n)]

        # thresholds defaults (ajusta luego si quieres valores pro)
        self.default_thresholds = {name: 20000.0 for name in self.channel_names}
        # conserva thresholds previos donde coincidan, si no reinicia
        new_thr = {}
        for name in self.channel_names:
            if name in self.thresholds:
                new_thr[name] = self.thresholds[name]
            else:
                new_thr[name] = self.default_thresholds[name]
        self.thresholds = new_thr

        # baseline reset (porque cambia dimensionalidad)
        self._baseline_buf = []
        self._baseline_ready = False
        self.baseline = [1.0] * (2 * self.n)
        self.last_channels = [0.0] * (2 * self.n)
        self.last_sample = None

    def _on_change_matrix_size(self):
        n = int(self.matrix_size.get())
        self._apply_matrix_size(n)
        self._build_dynamic_ui()
        self._draw_3d([0.0] * (self.n * self.n))

    def _build_dynamic_ui(self):
        # destruir UI previa
        for w in self.dynamic_container.winfo_children():
            w.destroy()

        # ========== STEP ACTUAL ==========
        step_frame = ctk.CTkFrame(self.dynamic_container, corner_radius=12)
        step_frame.grid(row=0, column=0, padx=0, pady=(0, 12), sticky="ew")
        step_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(step_frame, text="Step actual (último JSON)", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, padx=12, pady=(12, 8), sticky="w"
        )

        meta = ctk.CTkFrame(step_frame, corner_radius=10)
        meta.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")
        meta.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.lbl_id = ctk.StringVar(value="id: -")
        self.lbl_t = ctk.StringVar(value="t_ms: -")
        self.lbl_fs = ctk.StringVar(value="fs_ms: -")
        self.lbl_pot = ctk.StringVar(value="pot: -")

        ctk.CTkLabel(meta, textvariable=self.lbl_id).grid(row=0, column=0, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_t).grid(row=0, column=1, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_fs).grid(row=0, column=2, padx=8, pady=8, sticky="w")
        ctk.CTkLabel(meta, textvariable=self.lbl_pot).grid(row=0, column=3, padx=8, pady=8, sticky="w")

        chans = ctk.CTkFrame(step_frame, corner_radius=10)
        chans.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="ew")
        for c in range(self.n):
            chans.grid_columnconfigure(c, weight=1)

        self.chan_vars = [ctk.StringVar(value=f"{name}: -") for name in self.channel_names]

        # fila 0: RF1..RFN, fila 1: RC1..RCN
        for i in range(self.n):
            ctk.CTkLabel(chans, textvariable=self.chan_vars[i]).grid(
                row=0, column=i, padx=6, pady=6, sticky="w"
            )
        for i in range(self.n):
            ctk.CTkLabel(chans, textvariable=self.chan_vars[self.n + i]).grid(
                row=1, column=i, padx=6, pady=6, sticky="w"
            )

        # ========== UMBRALES ==========
        thr_frame = ctk.CTkFrame(self.dynamic_container, corner_radius=12)
        thr_frame.grid(row=1, column=0, padx=0, pady=(0, 12), sticky="ew")
        thr_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(thr_frame, text="Umbrales por canal", font=("Helvetica", 16, "bold")).grid(
            row=0, column=0, padx=12, pady=(12, 8), sticky="w"
        )

        thr_grid = ctk.CTkFrame(thr_frame, corner_radius=10)
        thr_grid.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")
        for c in range(self.n):
            thr_grid.grid_columnconfigure(c, weight=1)

        self.thr_entries = {}

        # headers RF
        for i in range(self.n):
            ctk.CTkLabel(thr_grid, text=self.channel_names[i]).grid(
                row=0, column=i, padx=6, pady=(6, 0), sticky="w"
            )
        # entries RF
        for i in range(self.n):
            name = self.channel_names[i]
            e = ctk.CTkEntry(thr_grid)
            e.insert(0, str(self.thresholds[name]))
            e.grid(row=1, column=i, padx=6, pady=(0, 6), sticky="ew")
            self.thr_entries[name] = e

        # headers RC
        for i in range(self.n):
            ctk.CTkLabel(thr_grid, text=self.channel_names[self.n + i]).grid(
                row=2, column=i, padx=6, pady=(6, 0), sticky="w"
            )
        # entries RC
        for i in range(self.n):
            name = self.channel_names[self.n + i]
            e = ctk.CTkEntry(thr_grid)
            e.insert(0, str(self.thresholds[name]))
            e.grid(row=3, column=i, padx=6, pady=(0, 6), sticky="ew")
            self.thr_entries[name] = e

        thr_actions = ctk.CTkFrame(thr_frame, corner_radius=10)
        thr_actions.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="ew")
        ctk.CTkButton(thr_actions, text="Aplicar umbrales", command=self._apply_thresholds).pack(
            side="left", padx=8, pady=8
        )
        ctk.CTkButton(thr_actions, text="Reset default", command=self._reset_thresholds).pack(
            side="left", padx=8, pady=8
        )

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

        # matplotlib canvas (nuevo)
        self.fig = Figure(figsize=(6.4, 4.2), dpi=100)
        self.ax3d = self.fig.add_subplot(111, projection="3d")
        self.ax3d.view_init(elev=28, azim=-60)

        self.canvas3d = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas3d.get_tk_widget().grid(row=2, column=0, padx=12, pady=(0, 12), sticky="nsew")
        plot_frame.grid_rowconfigure(2, weight=1)

    # =========================
    # UI helpers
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

        # JSON NDJSON
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except Exception:
                return
            self._handle_sample(data)

    # =========================
    # Sample processing
    # =========================
    def _handle_sample(self, data: dict):
        # escoger vector (CLS preferido)
        vec = None
        if isinstance(data.get("CLS"), list):
            vec = data["CLS"]
        elif isinstance(data.get("SDP"), list):
            vec = data["SDP"]

        if vec is None:
            return

        # validar longitud vs selección (4x4 -> 8, 5x5 -> 10)
        expected_len = 2 * self.n
        if len(vec) != expected_len:
            # Si no coincide con el modo seleccionado, ignoramos ese paquete
            return

        try:
            vecf = [float(x) for x in vec]
        except Exception:
            return

        self.last_sample = data
        self.last_channels = vecf

        # baseline
        if not self._baseline_ready:
            self._baseline_buf.append(vecf)
            if len(self._baseline_buf) >= self.baseline_n:
                self._compute_baseline()
                self._baseline_ready = True

        # UI: metadata
        self.lbl_id.set(f"id: {data.get('id', '-')}")
        self.lbl_t.set(f"t_ms: {data.get('t_ms', '-')}")
        self.lbl_fs.set(f"fs_ms: {data.get('fs_ms', '-')}")
        self.lbl_pot.set(f"pot: {data.get('pot', '-')}")

        # UI: channels
        for i, name in enumerate(self.channel_names):
            try:
                self.chan_vars[i].set(f"{name}: {int(vecf[i])}")
            except Exception:
                self.chan_vars[i].set(f"{name}: {vecf[i]}")

        # plot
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
    # Thresholds
    # =========================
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
    # 3D computation + draw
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

        # construir métricas (n*n)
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

        else:  # "Delta Umbral"
            for i in range(self.n):
                for j in range(self.n):
                    thr_rf = self.thresholds[self.channel_names[i]]
                    thr_rc = self.thresholds[self.channel_names[self.n + j]]
                    ok_rf = rf[i] > thr_rf
                    ok_rc = rc[j] > thr_rc
                    m = 0.5 * (diff_norm(rf[i], thr_rf) + diff_norm(rc[j], thr_rc))
                    metrics.append(m if (ok_rf and ok_rc) else 0.0)

        # escalado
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

        # ticks dinámicos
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
