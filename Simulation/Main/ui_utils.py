# ui_utils.py
from tkinter import ttk
import tkinter.font as tkfont

def autofit_columns(tree: ttk.Treeview, sample_rows=200, min_w=60, max_w=260):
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
