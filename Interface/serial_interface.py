import serial
import serial.tools.list_ports
import threading
import time
from typing import Callable, Optional


class SerialInterface:
    def __init__(self, baudrate: int = 115200):
        self.port: Optional[str] = None
        self.baudrate = baudrate
        self.ser: Optional[serial.Serial] = None

        # Callback opcional para UI: on_line("texto")
        self.on_line: Optional[Callable[[str], None]] = None

        # Control de thread lector
        self._reader_thread: Optional[threading.Thread] = None
        self._reading = False

    @staticmethod
    def list_ports():
        return list(serial.tools.list_ports.comports())

    def is_connected(self) -> bool:
        return self.ser is not None and getattr(self.ser, "is_open", False)

    def connect(self, port: str, timeout: float = 1.5) -> int:
        """
        Conecta al puerto y valida que el micro está respondiendo.
        Retorna 0 si OK, 1 si falla.
        """
        try:
            ser = serial.Serial(port, self.baudrate, timeout=0.2)
        except Exception:
            return 1

        # En Nano 33 BLE, abrir el puerto puede resetear / tardar en estar listo
        time.sleep(0.25)

        try:
            ser.reset_input_buffer()
        except Exception:
            pass

        # Handshake: intentamos provocar una respuesta conocida del firmware actual
        # (Tu firmware responde PING->PONG y STATUS->MODE:... y además imprime HB)
        try:
            ser.write(b"PING\n")
        except Exception:
            try:
                ser.close()
            except Exception:
                pass
            return 1

        t0 = time.time()
        ok = False

        while time.time() - t0 < timeout:
            try:
                line = ser.readline().decode(errors="ignore").strip()
            except Exception:
                line = ""

            if not line:
                continue

            # Señales válidas de que el micro está vivo
            if line == "PONG" or line.startswith("MODE:") or line.startswith("ACK:") or line == "HB" or "NANO33BLE_CTRL" in line:
                ok = True
                break

        if not ok:
            try:
                ser.close()
            except Exception:
                pass
            return 1

        # Guardar conexión
        self.ser = ser
        self.port = port

        # Inicia lectura en background (si quieres, puedes iniciarla manual con start_reading())
        self.start_reading()
        return 0

    def disconnect(self):
        """
        Cierra conexión y detiene el thread de lectura.
        """
        self.stop_reading()

        if self.ser:
            try:
                # Si quisieras mandar algo antes de cerrar, habilítalo:
                # self.ser.write(b"STOP\n")
                pass
            except Exception:
                pass

            try:
                if self.ser.is_open:
                    self.ser.close()
            except Exception:
                pass

        self.ser = None
        self.port = None

    def send(self, command: str):
        """
        Envía comando al micro (sincrónico).
        """
        if not self.is_connected():
            return
        try:
            self.ser.write((command.strip() + "\n").encode("utf-8", errors="ignore"))
        except Exception:
            pass

    # Compatibilidad con tu código anterior
    def send_command(self, command: str):
        self.send(command)

    def start_reading(self):
        """
        Inicia thread lector (si no está corriendo).
        """
        if not self.is_connected():
            return
        if self._reading:
            return

        self._reading = True

        def _read():
            while self._reading and self.is_connected():
                try:
                    line = self.ser.readline().decode("utf-8", errors="ignore").strip()
                except Exception:
                    break

                if line:
                    # Si hay callback, lo llamamos
                    cb = self.on_line
                    if cb:
                        try:
                            cb(line)
                        except Exception:
                            pass
                    else:
                        # fallback: imprimir
                        print(line)

            self._reading = False

        self._reader_thread = threading.Thread(target=_read, daemon=True)
        self._reader_thread.start()

    def stop_reading(self):
        """
        Detiene thread lector.
        """
        self._reading = False

    # Compatibilidad con tu firma anterior (plot callback)
    def read_lines(self, plot):
        """
        Mantengo tu API anterior: define callback y arranca lectura.
        """
        self.on_line = plot
        self.start_reading()
