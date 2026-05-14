# main.py
import tkinter as tk
from app import StepViewerApp

if __name__ == "__main__":
    root = tk.Tk()
    app = StepViewerApp(root)
    root.minsize(1150, 860)
    root.mainloop()
