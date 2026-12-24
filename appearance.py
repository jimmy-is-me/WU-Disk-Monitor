"""Warm glass-inspired palettes for the native desktop widgets."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    background: str
    panel: str
    stripe: str
    edge: str
    ink: str
    muted: str
    accent: str
    on_accent: str
    selected: str
    track: str
    increase: str
    decrease: str


PALETTES = {
    "light": Palette("#f5f5f6", "#ffffff", "#f9f9fa", "#e7e6e3", "#222428",
                     "#595963", "#ab450c", "#ffffff", "#ffe5c7", "#eae7e4", "#9d3335", "#216246"),
    "dark": Palette("#1c1a19", "#272422", "#2e2b28", "#413d39", "#fffaf4",
                    "#c6beb6", "#ffad65", "#281603", "#50321e", "#493e34", "#ffa6a4", "#a5dfb7"),
}


def apply(style, palette):
    p = palette
    style.configure(".", font=("Microsoft JhengHei UI", 10), background=p.background,
                    foreground=p.ink, bordercolor=p.edge, lightcolor=p.edge, darkcolor=p.edge,
                    fieldbackground=p.panel, selectbackground=p.selected, selectforeground=p.ink,
                    insertcolor=p.ink, arrowcolor=p.muted, focuscolor=p.accent)
    style.configure("TButton", background=p.panel, padding=(9, 6), borderwidth=0, width=-4)
    style.layout("Pages.TNotebook.Tab", [])
    style.configure("Nav.TButton", anchor="w", padding=(12, 12), background=p.background,
                    font=("Microsoft JhengHei UI", 11, "bold"))
    style.configure("Active.Nav.TButton", background=p.selected, foreground=p.accent)
    style.configure("Treeview", rowheight=34)
    style.map("TButton", background=[("active", p.selected)])
    style.configure("Accent.TButton", background=p.accent, foreground=p.on_accent)
    style.map("Accent.TButton", background=[("active", p.ink)])
    style.configure("TEntry", padding=(5, 4))
    style.configure("TCombobox", padding=(5, 4), foreground=p.ink)
    style.map("TCombobox", fieldbackground=[("readonly", p.panel)],
              foreground=[("readonly", p.ink)])
    style.configure("TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 5))
    style.configure("TNotebook.Tab", padding=(20, 8), background=p.stripe)
    style.map("TNotebook.Tab", background=[("selected", p.selected), ("active", p.panel)],
              foreground=[("selected", p.ink)])
    style.configure("TLabelframe", borderwidth=1, relief="solid", padding=8, background=p.panel)
    style.configure("TLabelframe.Label", background=p.background,
                    font=("Microsoft JhengHei UI", 10, "bold"))
    style.configure("Card.TLabel", background=p.panel, padding=(12, 12),
                    font=("Microsoft JhengHei UI", 11, "bold"))
    style.configure("Status.TLabel", foreground=p.muted)
    style.configure("Treeview", rowheight=34, fieldbackground=p.panel, background=p.panel)
    style.configure("Treeview.Heading", background=p.selected,
                    font=("Microsoft JhengHei UI", 10, "bold"), padding=(6, 5))
    style.map("Treeview", background=[("selected", p.selected)], foreground=[("selected", p.ink)])
    style.configure("Horizontal.TProgressbar", background=p.accent, troughcolor=p.track)


def draw_panel(canvas, palette):
    """Layer an opaque highlight over the card to keep native charts legible."""
    import math

    canvas.delete("all")
    width, height = canvas.winfo_width(), canvas.winfo_height()
    radius = 11
    if width <= radius * 2 or height <= radius * 2:
        return
    start = canvas.winfo_rgb(palette.stripe)
    end = canvas.winfo_rgb(palette.panel)
    for y in range(0, height, 2):
        corner_y = max(radius - y, y - height + radius + 2, 0)
        inset = radius - math.sqrt(max(0, radius**2 - corner_y**2))
        ratio = min(1, y / (height * .7))
        channels = [round((a + (b-a)*ratio) / 257) for a, b in zip(start, end)]
        color = "#{:02x}{:02x}{:02x}".format(*channels)
        canvas.create_rectangle(inset, y, width-inset, min(y+2,height), fill=color, width=0)
    canvas.create_line(radius, 1, width-radius, 1, fill=palette.edge)
    canvas.create_line(radius, height-1, width-radius, height-1, fill=palette.edge)
