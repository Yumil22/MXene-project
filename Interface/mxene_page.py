import customtkinter as ctk


class MXenePage(ctk.CTkFrame):
    def __init__(self, master, serial_interface, on_back):
        super().__init__(master)
        self.serial = serial_interface
        self.on_back = on_back

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(self, text="MXene 5x5", font=("Helvetica", 22, "bold"))
        title.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        self.mode_var = ctk.StringVar(value="MODE: ?")
        self.status_var = ctk.StringVar(value="Connected ✅" if self.serial.is_connected() else "Disconnected ❌")

        info = ctk.CTkFrame(self, corner_radius=12)
        info.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        info.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(info, textvariable=self.status_var, font=("Helvetica", 14, "bold")).grid(
            row=0, column=0, padx=12, pady=12, sticky="w"
        )
        ctk.CTkLabel(info, textvariable=self.mode_var).grid(
            row=0, column=1, padx=12, pady=12, sticky="e"
        )

        # Solo 3 botones
        btns = ctk.CTkFrame(self, corner_radius=12)
        btns.grid(row=2, column=0, padx=20, pady=10, sticky="nsew")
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

        # Consola (recomendado)
        self.console = ctk.CTkTextbox(self, height=240)
        self.console.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="nsew")

        bottom = ctk.CTkFrame(self, corner_radius=12)
        bottom.grid(row=4, column=0, padx=20, pady=(0, 20), sticky="ew")
        ctk.CTkButton(bottom, text="Back (Disconnect)", command=self._back).pack(padx=12, pady=12, anchor="w")

        # Hook de lectura serial (UI-safe con after)
        self.serial.on_line = lambda line: self.after(0, self._on_line, line)

        # Pregunta estado inicial
        self._send("STATUS")

    def _log(self, s: str):
        self.console.insert("end", s + "\n")
        self.console.see("end")

    def _send(self, cmd: str):
        if self.serial.is_connected():
            self.serial.send(cmd)
            self._log(f">>> {cmd}")
        else:
            self._log("ERROR: not connected")

    def _on_line(self, line: str):
        self._log(line)
        if line.startswith("MODE:"):
            self.mode_var.set(line)
        if line.startswith("STATUS:serial_connected"):
            self.status_var.set("Connected ✅")

    def _back(self):
        self.serial.on_line = None
        self.on_back()
