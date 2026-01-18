import customtkinter as ctk

from serial_interface import SerialInterface
from control_page import ComPortMenu
from mxene_page import MXenePage


class FirstExecutionMenu(ctk.CTkFrame):
    """Selecciona COM y conecta. Board fijo: MXene 5x5."""
    def __init__(self, master, serial_interface: SerialInterface, on_connected):
        super().__init__(master)
        self.serial = serial_interface
        self.on_connected = on_connected
        self.port = ""

        self.grid(row=0, column=0, sticky="nsew")

        ctk.CTkLabel(self, text="Select a COM Port", font=("Helvetica", 16, "bold")).pack(pady=(40, 20))

        self.port_menu = ComPortMenu(self, self._set_port)
        self.port_menu.pack(pady=10)

        # Board fijo
        ctk.CTkLabel(self, text="Board: MXene 5x5", font=("Helvetica", 14)).pack(pady=(10, 20))

        ctk.CTkButton(self, text="Connect", command=self._connect).pack(pady=10)

        self.msg = ctk.CTkLabel(self, text="")
        self.msg.pack(pady=(10, 0))

    def _set_port(self, port: str):
        self.port = port

    def _connect(self):
        if not self.port or "No ports" in self.port:
            self.msg.configure(text="Select a valid port.")
            return
        try:
            self.serial.connect(self.port)
            self.on_connected()
        except Exception as e:
            self.msg.configure(text=f"Error: {e}")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Signal Visualization Interface - MXene 5x5")
        self.geometry("1000x800")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.serial_interface = SerialInterface()

        # container
        self.page_container = ctk.CTkFrame(self)
        self.page_container.grid(row=0, column=0, sticky="nsew")
        self.page_container.grid_rowconfigure(0, weight=1)
        self.page_container.grid_columnconfigure(0, weight=1)

        self.initial_page = FirstExecutionMenu(self.page_container, self.serial_interface, self.on_connected)
        self.initial_page.grid(row=0, column=0, sticky="nsew")

        self.mxene_page = None

    def on_connected(self):
        # destruir inicial y abrir MXenePage
        self.initial_page.destroy()

        def go_back():
            # destruir page, desconectar y regresar
            if self.mxene_page is not None:
                self.mxene_page.destroy()
                self.mxene_page = None
            self.serial_interface.disconnect()

            self.initial_page = FirstExecutionMenu(self.page_container, self.serial_interface, self.on_connected)
            self.initial_page.grid(row=0, column=0, sticky="nsew")

        self.mxene_page = MXenePage(self.page_container, self.serial_interface, on_back=go_back)
        self.mxene_page.grid(row=0, column=0, sticky="nsew")
        self.mxene_page.tkraise()

    def close(self):
        try:
            self.serial_interface.on_line = None
            self.serial_interface.disconnect()
        except Exception:
            pass
        self.destroy()
