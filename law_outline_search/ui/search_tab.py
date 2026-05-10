import tkinter as tk
from tkinter import ttk, scrolledtext
from collections import defaultdict
import math

from config import COLOR, SEARCH_DEBOUNCE_MS, DEFAULT_TOP_K


def _blend_hex(fg: str, bg: str, alpha: float) -> str:
    """Blend fg over bg with alpha, return 6-digit hex (tkinter-safe)."""
    fr, fg_r, fb = int(fg[1:3], 16), int(fg[3:5], 16), int(fg[5:7], 16)
    br, bg_g, bb = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
    r = int(fr * alpha + br * (1 - alpha))
    g = int(fg_r * alpha + bg_g * (1 - alpha))
    b = int(fb * alpha + bb * (1 - alpha))
    return f"#{r:02x}{g:02x}{b:02x}"
from search import SearchEngine
from models import SectionNode, CaseNode, SearchResult


class SearchTab(ttk.Frame):
    def __init__(self, parent, app, **kw):
        super().__init__(parent, **kw)
        self.app = app
        self.engine = None
        self._graph = None
        self._after_id = None
        self._keyword_map = defaultdict(list)  # keyword → [section_ids]
        self._node_items = {}                   # keyword → canvas oval id
        self._node_positions = {}
        self._section_widgets = []
        self._selected_keyword = None
        self._last_results = []
        self._build()

    def set_engine(self, engine: SearchEngine):
        self.engine = engine
        if self._graph:
            self._build_keyword_index()

    def set_graph(self, graph):
        self._graph = graph
        if self.engine:
            self._build_keyword_index()

    def _build_keyword_index(self):
        if not self._graph:
            return
        self._keyword_map = defaultdict(list)
        for section in self._graph.sections:
            for kw in section.keywords:
                self._keyword_map[kw.lower()].append(section.id)

    def _build(self):
        # ── Search bar ───────────────────────────────────────────
        bar = tk.Frame(self, bg=COLOR["panel"])
        bar.pack(fill="x", padx=0, pady=0)

        self._q_var = tk.StringVar()
        self._q_var.trace_add("write", self._on_change)
        entry = tk.Entry(
            bar, textvariable=self._q_var, bg=COLOR["card"], fg=COLOR["text"],
            insertbackground=COLOR["text"], font=("Helvetica", 14),
            relief="flat", highlightthickness=0,
        )
        entry.pack(fill="x", padx=12, pady=12)
        entry.focus_set()

        # ── Main area: graph left + detail right ──────────────────
        main = tk.Frame(self, bg=COLOR["bg"])
        main.pack(fill="both", expand=True)

        # Left: Graph canvas
        self._canvas = tk.Canvas(
            main, bg=COLOR["bg"], highlightthickness=0, cursor="hand2",
            width=400,
        )
        self._canvas.pack(side="left", fill="both", expand=True, padx=(8, 4), pady=8)
        self._canvas.bind("<Button-1>", self._on_canvas_click)

        # Right: Detail panel
        right = tk.Frame(main, bg=COLOR["panel"], width=300)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        tk.Label(right, text="Sections", fg=COLOR["text"], bg=COLOR["panel"],
                 font=("Helvetica", 12, "bold")).pack(pady=(12, 4))

        self._section_list = tk.Frame(right, bg=COLOR["panel"])
        self._section_list.pack(fill="x", padx=8)

        ttk.Separator(right, orient="horizontal").pack(fill="x", padx=8, pady=8)

        self._content_title = tk.Label(
            right, text="", fg=COLOR["teal"], bg=COLOR["panel"],
            font=("Helvetica", 11, "bold"), anchor="w", justify="left",
        )
        self._content_title.pack(fill="x", padx=8)

        self._content_text = scrolledtext.ScrolledText(
            right, bg=COLOR["card"], fg=COLOR["text"],
            font=("Helvetica", 10), wrap="word", relief="flat",
            highlightthickness=0,
        )
        self._content_text.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self._content_text.config(state="disabled")

        self._placeholder = tk.Label(
            right, text="Search →\nclick keyword →\nread section",
            fg=COLOR["muted"], bg=COLOR["panel"], font=("Helvetica", 10),
            justify="center",
        )
        self._placeholder.place(relx=0.5, rely=0.35, anchor="center")

    # ── Search ────────────────────────────────────────────────────

    def _on_change(self, *_):
        if self._after_id:
            self.after_cancel(self._after_id)
        self._after_id = self.after(SEARCH_DEBOUNCE_MS, self._run_search)

    def _run_search(self):
        q = self._q_var.get().strip()
        self._last_results = []
        if self.engine is None:
            self._render_graph([])
            return
        if not q:
            self._render_graph([])
            return
        results = self.engine.search(q, top_k=DEFAULT_TOP_K)
        self._last_results = results
        # Debug
        with open("/Users/geyang/debug_search.log", "w") as df:
            df.write(f"query={q!r}\n")
            df.write(f"results={len(results)}\n")
            df.write(f"engine={self.engine is not None}\n")
            df.write(f"graph={self._graph is not None}\n")
            if results:
                for r in results[:3]:
                    t = "section" if hasattr(r.node, 'level') else "case"
                    kws = getattr(r.node, 'keywords', [])
                    df.write(f"  [{t}] {r.node.title} score={r.score:.1f} kws={kws[:3]}\n")
            secs = [r.node for r in results if hasattr(r.node, 'level')]
            df.write(f"result_sections={len(secs)}\n")
            if secs:
                kws = set()
                for s in secs:
                    for kw in s.keywords:
                        kws.add(kw.lower())
                df.write(f"unique_keywords={len(kws)}\n")
        self._render_graph(results)

    # ── Graph rendering ───────────────────────────────────────────

    def _render_graph(self, results: list[SearchResult]):
        try:
            self._render_graph_inner(results)
        except Exception as e:
            import traceback
            with open("/Users/geyang/debug_search.log", "a") as df:
                df.write(f"\nEXCEPTION: {e}\n{traceback.format_exc()}\n")

    def _render_graph_inner(self, results: list[SearchResult]):
        self._canvas.delete("all")
        self._node_items.clear()
        self._node_positions.clear()

        # No index loaded at all
        if self.engine is None:
            self._canvas.create_text(
                200, 200, text="No index loaded.\nGo to Setup → Index or Load.",
                fill=COLOR["muted"], font=("Helvetica", 12), justify="center")
            return

        # Empty query
        if not self._q_var.get().strip():
            self._canvas.create_text(
                200, 280, text="Type keywords from your\nexam question above",
                fill=COLOR["muted"], font=("Helvetica", 12), justify="center")
            return

        # No results
        if not results:
            self._canvas.create_text(
                200, 280, text=f"No results for:\n\"{self._q_var.get().strip()}\"",
                fill=COLOR["muted"], font=("Helvetica", 12), justify="center")
            return

        # Collect keywords from search results
        result_sections = [
            r.node for r in results if isinstance(r.node, SectionNode)]

        # Build keyword → sections map
        kw_sections = defaultdict(list)
        for section in result_sections:
            for kw in section.keywords:
                kw_sections[kw.lower()].append(section.id)

        # Keep keywords present in ≥1 result section (don't over-filter)
        keywords = sorted(
            [kw for kw, sids in kw_sections.items() if len(sids) >= 1],
            key=lambda k: len(kw_sections[k]), reverse=True,
        )[:50]

        # Add case name words as graph nodes too
        for r in results:
            if isinstance(r.node, CaseNode):
                for word in r.node.name.lower().split():
                    word = word.strip(".,;:()")
                    if len(word) > 3 and word not in ("the", "and", "inc.", "corp."):
                        if word not in keywords and word not in kw_sections:
                            kw_sections[word] = [r.node.id]
                            if len(keywords) < 50:
                                keywords.append(word)

        if not keywords:
            # No keywords extracted — still show sections with titles parsed from content
            self._canvas.create_text(
                200, 200,
                text=f"No keywords in index.\nRe-index from Setup tab to populate them.\n\n"
                     f"Showing section titles from search below →",
                fill=COLOR["muted"], font=("Helvetica", 10), justify="center")
            if result_sections:
                self._show_section_list(result_sections)
            return

        n = len(keywords)
        w = self._canvas.winfo_width()
        h = self._canvas.winfo_height()
        cx = w / 2 if w > 50 else 250
        cy = h / 2 if h > 50 else 300
        R = min(n * 10, min(cx, cy) * 0.38)

        # Layout nodes in a circle
        for i, kw in enumerate(keywords):
            angle = (2 * math.pi * i / n) - (math.pi / 2)
            x = cx + R * math.cos(angle)
            y = cy + R * math.sin(angle)
            self._node_positions[kw] = (x, y)

        # Draw edges between co-occurring keywords
        edge_weights = defaultdict(int)
        for s_kw_set in [set(kw_sections.get(k, [])) for k in keywords]:
            kws = [k for k in keywords if any(
                sid in kw_sections.get(k, []) for sid in s_kw_set)]
            for a in kws:
                for b in kws:
                    if a < b:
                        edge_weights[(a, b)] += 1

        max_w = max(edge_weights.values()) if edge_weights else 1
        for (a, b), w in sorted(edge_weights.items(), key=lambda x: -x[1])[:150]:
            if a not in self._node_positions or b not in self._node_positions:
                continue
            x1, y1 = self._node_positions[a]
            x2, y2 = self._node_positions[b]
            alpha = int(80 + 175 * (w / max_w))
            color = _blend_hex("#4ecdc4", "#12121f", alpha / 255) if alpha > 127 else _blend_hex("#7a7a9a", "#12121f", alpha / 255)
            width = max(1, int(3 * w / max_w))
            self._canvas.create_line(
                x1, y1, x2, y2, fill=color, width=width, tags="edge")

        # Determine which keywords match the query
        query_terms = set(self._q_var.get().strip().lower().split())

        # Draw nodes
        for kw in keywords:
            freq = len(kw_sections[kw])
            r = 10 + min(freq * 5, 28)
            x, y = self._node_positions[kw]

            # Highlight if keyword matches query
            is_match = any(qt in kw for qt in query_terms) if query_terms else False
            fill = "#1565c0" if is_match else COLOR["accent"]
            outline = "#ffffff" if is_match else COLOR["teal"]
            outline_w = 2 if is_match else 1

            oid = self._canvas.create_oval(
                x - r, y - r, x + r, y + r,
                fill=fill, outline=outline, width=outline_w,
                tags=("node", kw, "match" if is_match else ""),
            )
            self._node_items[kw] = oid

            label = kw if len(kw) <= 16 else kw[:14] + "…"
            self._canvas.create_text(
                x, y, text=label, fill=COLOR["text"],
                font=("Helvetica", min(7 + r // 3, 11), "bold" if is_match else "normal"),
                tags=("label", kw),
            )

        # Show result sections in the right panel by default
        if result_sections:
            self._show_section_list(result_sections)

    # ── Helpers ────────────────────────────────────────────────────

    def _show_section_list(self, sections: list[SectionNode]):
        """Populate the right panel with clickable section titles."""
        self._placeholder.place_forget()
        for w in self._section_list.winfo_children():
            w.destroy()

        for section in sections[:10]:
            btn = tk.Label(
                self._section_list,
                text=f"{'#' * section.level} {section.title}",
                fg=COLOR["teal"], bg=COLOR["panel"],
                font=("Helvetica", 10, "underline"), anchor="w",
                justify="left", cursor="hand2", wraplength=270,
            )
            btn.pack(fill="x", pady=1)
            btn.bind("<Button-1>", lambda e, s=section: self._show_section(s))

        if sections:
            self._show_section(sections[0])

    # ── Interaction ───────────────────────────────────────────────

    def _on_canvas_click(self, event):
        items = self._canvas.find_overlapping(
            event.x - 5, event.y - 5, event.x + 5, event.y + 5)
        for item_id in items:
            tags = self._canvas.gettags(item_id)
            for t in tags:
                if t in self._keyword_map or any(
                        r.node.id for r in self._last_results
                        if isinstance(r.node, CaseNode) and t in r.node.name.lower()):
                    self._select_keyword(t)
                    return

    def _select_keyword(self, keyword: str):
        self._selected_keyword = keyword
        self._placeholder.place_forget()

        # Highlight selected node
        for kw, oid in self._node_items.items():
            is_match = kw == keyword
            query_terms = set(self._q_var.get().strip().lower().split())
            is_query_match = any(qt in kw for qt in query_terms) if query_terms else False
            if is_match:
                self._canvas.itemconfig(oid, fill="#0d47a1", outline="#ffffff", width=3)
            elif is_query_match:
                self._canvas.itemconfig(oid, fill="#1565c0", outline="#ffffff", width=2)
            else:
                self._canvas.itemconfig(oid, fill=COLOR["accent"], outline=COLOR["teal"], width=1)

        # Find sections containing this keyword
        section_ids = self._keyword_map.get(keyword, [])
        id_to_section = {s.id: s for s in (self._graph.sections if self._graph else [])}
        matching = [id_to_section[sid] for sid in section_ids[:10] if sid in id_to_section]

        if matching:
            self._show_section_list(matching)
        else:
            for w in self._section_list.winfo_children():
                w.destroy()
            tk.Label(self._section_list, text="(no sections)",
                     fg=COLOR["muted"], bg=COLOR["panel"]).pack()

    # ── Section content viewer ────────────────────────────────────

    def _show_section(self, section: SectionNode):
        self._content_title.config(
            text=f"{'#' * section.level} {section.title}")

        self._content_text.config(state="normal")
        self._content_text.delete("1.0", "end")

        self._content_text.tag_configure("bold", font=("Helvetica", 10, "bold"))
        self._content_text.tag_configure("italic", font=("Helvetica", 10, "italic"))
        self._content_text.tag_configure("h1", font=("Helvetica", 13, "bold"),
                                         foreground=COLOR["red"])
        self._content_text.tag_configure("h2", font=("Helvetica", 12, "bold"),
                                         foreground=COLOR["purple"])
        self._content_text.tag_configure("h3", font=("Helvetica", 11, "bold"),
                                         foreground=COLOR["teal"])
        self._content_text.tag_configure("code", font=("Courier", 9),
                                         background=COLOR["accent"])

        # Metadata
        if section.keywords:
            self._content_text.insert("end", "Keywords: ", "bold")
            self._content_text.insert("end", ", ".join(section.keywords) + "\n")
        if section.rules:
            self._content_text.insert("end", "Rules: ", "bold")
            self._content_text.insert("end", " | ".join(section.rules) + "\n")
        if section.summary:
            self._content_text.insert("end", section.summary + "\n", "italic")
        self._content_text.insert("end", "\n" + "─" * 50 + "\n\n")

        # Render content with basic markdown
        content = section.content.strip() if section.content else "(no content)"
        for line in content.split("\n"):
            stripped = line.strip()
            if stripped.startswith("### "):
                self._content_text.insert("end", stripped[4:] + "\n", "h3")
            elif stripped.startswith("## "):
                self._content_text.insert("end", stripped[3:] + "\n", "h2")
            elif stripped.startswith("# "):
                self._content_text.insert("end", stripped[2:] + "\n", "h1")
            elif stripped.startswith("**") and "**" in stripped[2:]:
                parts = stripped.split("**")
                for j, part in enumerate(parts):
                    self._content_text.insert("end", part,
                                              "bold" if j % 2 == 1 else "")
                self._content_text.insert("end", "\n")
            elif stripped.startswith("* ") or stripped.startswith("- "):
                self._content_text.insert("end", "  • " + stripped[2:] + "\n")
            elif stripped.startswith("`") and stripped.endswith("`"):
                self._content_text.insert("end", stripped + "\n", "code")
            else:
                self._content_text.insert("end", line + "\n")

        self._content_text.config(state="disabled")
