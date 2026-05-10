import tkinter as tk
from tkinter import ttk, scrolledtext
from collections import defaultdict
import math

from config import COLOR


def _blend_hex(fg: str, bg: str, alpha: float) -> str:
    """Blend fg over bg with alpha, return 6-digit hex (tkinter-safe)."""
    fr, fg_r, fb = int(fg[1:3], 16), int(fg[3:5], 16), int(fg[5:7], 16)
    br, bg_g, bb = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
    r = int(fr * alpha + br * (1 - alpha))
    g = int(fg_r * alpha + bg_g * (1 - alpha))
    b = int(fb * alpha + bb * (1 - alpha))
    return f"#{r:02x}{g:02x}{b:02x}"
from models import SectionNode, OutlineGraph


class GraphTab(ttk.Frame):
    def __init__(self, parent, app, **kw):
        super().__init__(parent, **kw)
        self.app = app
        self._graph = None
        self._keyword_map = {}     # keyword → [section_ids]
        self._node_positions = {}  # keyword → (x, y)
        self._node_items = {}      # keyword → canvas oval id
        self._selected_keyword = None

        self._build()

    def set_graph(self, graph: OutlineGraph):
        self._graph = graph
        self._build_keyword_index()
        self._render_graph()

    def _build(self):
        # Left: graph canvas
        left = tk.Frame(self, bg=COLOR["bg"])
        left.pack(side="left", fill="both", expand=True)

        self._canvas = tk.Canvas(
            left, bg=COLOR["bg"], highlightthickness=0, cursor="hand2")
        self._canvas.pack(fill="both", expand=True, padx=(8, 4), pady=8)

        # Right: detail panel
        right = tk.Frame(self, bg=COLOR["panel"], width=320)
        right.pack(side="right", fill="y", padx=(0, 0), pady=0)
        right.pack_propagate(False)

        tk.Label(right, text="Sections", fg=COLOR["text"], bg=COLOR["panel"],
                 font=("Helvetica", 12, "bold")).pack(pady=(12, 4))

        # Section list (clickable entries)
        self._section_list = tk.Frame(right, bg=COLOR["panel"])
        self._section_list.pack(fill="x", padx=8)

        # Separator
        ttk.Separator(right, orient="horizontal").pack(fill="x", padx=8, pady=8)

        # Content viewer
        content_frame = tk.Frame(right, bg=COLOR["panel"])
        content_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self._content_title = tk.Label(
            content_frame, text="", fg=COLOR["teal"], bg=COLOR["panel"],
            font=("Helvetica", 11, "bold"), anchor="w", justify="left",
        )
        self._content_title.pack(fill="x")

        self._content_text = scrolledtext.ScrolledText(
            content_frame, bg=COLOR["card"], fg=COLOR["text"],
            font=("Helvetica", 10), wrap="word", relief="flat",
            highlightthickness=0,
        )
        self._content_text.pack(fill="both", expand=True, pady=(4, 0))
        self._content_text.config(state="disabled")

        self._placeholder = tk.Label(
            right, text="← Click a keyword\nto see related sections",
            fg=COLOR["muted"], bg=COLOR["panel"], font=("Helvetica", 10),
            justify="center",
        )
        self._placeholder.place(relx=0.5, rely=0.35, anchor="center")

        # Canvas click handler
        self._canvas.bind("<Button-1>", self._on_canvas_click)

    def _build_keyword_index(self):
        self._keyword_map = defaultdict(list)
        for section in self._graph.sections:
            for kw in section.keywords:
                self._keyword_map[kw.lower()].append(section.id)

    def _render_graph(self):
        self._canvas.delete("all")
        self._node_positions.clear()
        self._node_items.clear()

        keywords = list(self._keyword_map.keys())
        if not keywords:
            self._canvas.create_text(
                300, 200, text="No keywords indexed yet.\nRun indexing from the Setup tab.",
                fill=COLOR["muted"], font=("Helvetica", 12), justify="center")
            return

        # Filter to keywords appearing in ≥2 sections
        kw_freq = {kw: len(sids) for kw, sids in self._keyword_map.items()}
        keywords = sorted(
            [kw for kw, f in kw_freq.items() if f >= 2],
            key=lambda k: kw_freq[k], reverse=True,
        )[:60]

        if len(keywords) < 2:
            return

        n = len(keywords)
        cx, cy = 340, 340
        R = min(n * 14, 280)

        # Layout nodes in a circle
        for i, kw in enumerate(keywords):
            angle = (2 * math.pi * i / n) - (math.pi / 2)
            x = cx + R * math.cos(angle)
            y = cy + R * math.sin(angle)
            self._node_positions[kw] = (x, y)

        # Draw edges between co-occurring keywords
        section_kw = defaultdict(set)
        for section in self._graph.sections:
            s_kws = {k.lower() for k in section.keywords}
            section_kw[section.id] = s_kws

        edge_weights = defaultdict(int)
        for s_kws in section_kw.values():
            kws_in_graph = s_kws & set(keywords)
            for a in kws_in_graph:
                for b in kws_in_graph:
                    if a < b:
                        edge_weights[(a, b)] += 1

        max_w = max(edge_weights.values()) if edge_weights else 1
        drawn_edges = set()
        for (a, b), w in sorted(edge_weights.items(), key=lambda x: -x[1])[:200]:
            if (a, b) in drawn_edges:
                continue
            drawn_edges.add((a, b))
            x1, y1 = self._node_positions[a]
            x2, y2 = self._node_positions[b]
            alpha = int(80 + 175 * (w / max_w))
            color = _blend_hex("#4ecdc4", "#12121f", alpha / 255) if alpha > 127 else _blend_hex("#7a7a9a", "#12121f", alpha / 255)
            width = max(1, int(3 * w / max_w))
            self._canvas.create_line(x1, y1, x2, y2, fill=color, width=width, tags="edge")

        # Draw nodes
        for kw in keywords:
            freq = kw_freq[kw]
            r = 10 + min(freq * 4, 30)
            x, y = self._node_positions[kw]
            oid = self._canvas.create_oval(
                x - r, y - r, x + r, y + r,
                fill=COLOR["accent"], outline=COLOR["teal"], width=1,
                tags=("node", kw),
            )
            self._node_items[kw] = oid
            # Label (truncate long keywords)
            label = kw if len(kw) <= 16 else kw[:14] + "…"
            self._canvas.create_text(
                x, y, text=label, fill=COLOR["text"],
                font=("Helvetica", min(7 + r // 3, 11)), tags=("label", kw),
            )

        # Hover effects
        self._canvas.tag_bind("node", "<Enter>", self._on_node_enter)
        self._canvas.tag_bind("node", "<Leave>", self._on_node_leave)

    def _on_node_enter(self, event):
        items = self._canvas.find_withtag("current")
        if items:
            tags = self._canvas.gettags(items[0])
            for t in tags:
                if t != "node" and t != "current":
                    self._canvas.itemconfig(items[0], fill="#1565c0")

    def _on_node_leave(self, event):
        items = self._canvas.find_withtag("current")
        if items:
            self._canvas.itemconfig(items[0], fill=COLOR["accent"])

    def _on_canvas_click(self, event):
        items = self._canvas.find_overlapping(event.x - 5, event.y - 5, event.x + 5, event.y + 5)
        for item_id in items:
            tags = self._canvas.gettags(item_id)
            for t in tags:
                if t in self._keyword_map:
                    self._select_keyword(t)
                    return

    def _select_keyword(self, keyword: str):
        self._selected_keyword = keyword
        self._placeholder.place_forget()

        # Highlight selected node
        for kw, oid in self._node_items.items():
            if kw == keyword:
                self._canvas.itemconfig(oid, fill="#1565c0", outline="#ffffff", width=2)
            else:
                self._canvas.itemconfig(oid, fill=COLOR["accent"], outline=COLOR["teal"], width=1)

        # Show sections containing this keyword
        for w in self._section_list.winfo_children():
            w.destroy()

        section_ids = self._keyword_map.get(keyword, [])
        id_to_section = {s.id: s for s in self._graph.sections}
        title_font = ("Helvetica", 10, "underline")

        for sid in section_ids[:12]:
            section = id_to_section.get(sid)
            if not section:
                continue
            btn = tk.Label(
                self._section_list, text=f"{'#' * section.level} {section.title}",
                fg=COLOR["teal"], bg=COLOR["panel"], font=title_font,
                anchor="w", justify="left", cursor="hand2",
            )
            btn.pack(fill="x", pady=1)
            btn.bind("<Button-1>", lambda e, s=section: self._show_section(s))

        if not section_ids:
            tk.Label(self._section_list, text="(no sections)",
                     fg=COLOR["muted"], bg=COLOR["panel"],
                     font=("Helvetica", 10)).pack()

        # Show first section by default
        if section_ids:
            first = id_to_section.get(section_ids[0])
            if first:
                self._show_section(first)

    def _show_section(self, section: SectionNode):
        self._content_title.config(text=f"{'#' * section.level} {section.title}")

        self._content_text.config(state="normal")
        self._content_text.delete("1.0", "end")

        # Simple markdown rendering with text tags
        content = section.content.strip() if section.content else "(no content)"

        # Configure tags
        self._content_text.tag_configure("bold", font=("Helvetica", 10, "bold"))
        self._content_text.tag_configure("italic", font=("Helvetica", 10, "italic"))
        self._content_text.tag_configure("h1", font=("Helvetica", 13, "bold"), foreground=COLOR["red"])
        self._content_text.tag_configure("h2", font=("Helvetica", 12, "bold"), foreground=COLOR["purple"])
        self._content_text.tag_configure("h3", font=("Helvetica", 11, "bold"), foreground=COLOR["teal"])
        self._content_text.tag_configure("code", font=("Courier", 9), background=COLOR["accent"])

        # Also show metadata
        if section.keywords:
            self._content_text.insert("end", "Keywords: ", "bold")
            self._content_text.insert("end", ", ".join(section.keywords) + "\n")
        if section.rules:
            self._content_text.insert("end", "Rules: ", "bold")
            self._content_text.insert("end", " | ".join(section.rules) + "\n")
        if section.summary:
            self._content_text.insert("end", section.summary + "\n", "italic")

        self._content_text.insert("end", "\n" + "─" * 50 + "\n\n")

        # Insert content line-by-line with basic markdown parsing
        for line in content.split("\n"):
            stripped = line.strip()
            if stripped.startswith("### "):
                self._content_text.insert("end", stripped[4:] + "\n", "h3")
            elif stripped.startswith("## "):
                self._content_text.insert("end", stripped[3:] + "\n", "h2")
            elif stripped.startswith("# "):
                self._content_text.insert("end", stripped[2:] + "\n", "h1")
            elif stripped.startswith("**") and "**" in stripped[2:]:
                # Bold segments
                parts = stripped.split("**")
                for j, part in enumerate(parts):
                    if j % 2 == 1:
                        self._content_text.insert("end", part, "bold")
                    else:
                        self._content_text.insert("end", part)
                self._content_text.insert("end", "\n")
            elif stripped.startswith("* ") or stripped.startswith("- "):
                self._content_text.insert("end", "  • " + stripped[2:] + "\n")
            elif stripped.startswith("`") and stripped.endswith("`"):
                self._content_text.insert("end", stripped + "\n", "code")
            else:
                self._content_text.insert("end", line + "\n")

        self._content_text.config(state="disabled")
