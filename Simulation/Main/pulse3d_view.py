# pulse3d_view.py
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import numpy as np

class Pulse3DView:
    """
    Encapsula la figura 3D de la matriz 4x4.
    """
    def __init__(self, parent, max_height_var):
        self.parent = parent
        self.max_height_var = max_height_var

        self.fig = Figure(figsize=(5.8, 4.0), dpi=100)
        self.ax3d = self.fig.add_subplot(111, projection="3d")
        self.canvas3d = FigureCanvasTkAgg(self.fig, master=self.parent)
        self.canvas3d.get_tk_widget().pack(fill="both", expand=True)

        # posiciones de barras 4x4
        self._bar_x = []
        self._bar_y = []
        for i in range(4):      # filas RF (y)
            for j in range(4):  # columnas RC (x)
                self._bar_x.append(j)
                self._bar_y.append(i)
        self._bar_dx = 0.78
        self._bar_dy = 0.78

        self._apply_z_axis_limits()
        self.ax3d.set_title("Pulsos (modo seleccionable)")
        self.ax3d.set_xlabel("Columnas (RC1..RC4)")
        self.ax3d.set_ylabel("Filas (RF1..RF4)")
        self.ax3d.view_init(elev=28, azim=-60)
        self.draw([0.0] * 16)

    def _apply_z_axis_limits(self):
        max_h = float(self.max_height_var.get())
        self.ax3d.set_zlabel(f"Altura (0..{int(max_h)})")
        self.ax3d.set_zlim(0, max_h)
        self.ax3d.set_xticks([0, 1, 2, 3], labels=["RC1","RC2","RC3","RC4"])
        self.ax3d.set_yticks([0, 1, 2, 3], labels=["RF1","RF2","RF3","RF4"])

    def draw(self, heights):
        """
        Dibuja las barras con alturas especificadas (lista de 16 valores).
        """
        self.ax3d.cla()
        self._apply_z_axis_limits()
        self.ax3d.set_title("Pulsos (modo seleccionable)")
        self.ax3d.set_xlabel("Columnas (RC1..RC4)")
        self.ax3d.set_ylabel("Filas (RF1..RF4)")
        self.ax3d.view_init(elev=28, azim=-60)

        x = np.array(self._bar_x, dtype=float)
        y = np.array(self._bar_y, dtype=float)
        z = np.zeros_like(x)
        dx = np.full_like(x, self._bar_dx)
        dy = np.full_like(y, self._bar_dy)
        dz = np.array(heights, dtype=float)

        try:
            import matplotlib.cm as cm
            import matplotlib.colors as mcolors
            norm = mcolors.Normalize(vmin=0, vmax=max(1e-9, float(self.max_height_var.get())))
            colors = cm.viridis(norm(dz))
        except Exception:
            colors = None

        self.ax3d.bar3d(x, y, z, dx, dy, dz, shade=True, color=colors)
        self.canvas3d.draw_idle()
