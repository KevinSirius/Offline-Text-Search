import tkinter as tk
from tkinter import scrolledtext

from config import COLOR, CONFIDENCE_WARN_THRESHOLD
from models import SectionNode, CaseNode, SearchResult


class SectionCard(tk.Frame):
    def __init__(self, parent, result: SearchResult, **kw):
        super().__init__(parent, bg=COLOR["card"], highlightthickness=0, **kw)
        node = result.node
        # Header
        header = tk.Label(
            self, text=f"{'#' * node.level} {node.title}",
            fg=COLOR["red"], bg=COLOR["card"], font=("Helvetica", 13, "bold"),
            anchor="w", justify="left",
        )
        header.pack(fill="x", padx=10, pady=(8, 2))

        # Keyword chips row
        if node.keywords:
            chips = tk.Label(
                self, text="  ".join(f"· {kw}" for kw in node.keywords[:8]),
                fg=COLOR["teal"], bg=COLOR["card"], font=("Helvetica", 9),
                anchor="w", justify="left", wraplength=500,
            )
            chips.pack(fill="x", padx=10, pady=(0, 4))

        # Excerpt
        if result.excerpt:
            excerpt_lbl = tk.Label(
                self, text=result.excerpt, fg="#b8b8cc", bg=COLOR["card"],
                font=("Helvetica", 10), anchor="w", justify="left", wraplength=500,
            )
            excerpt_lbl.pack(fill="x", padx=10, pady=(0, 2))

        # Summary in gold italic
        if node.summary:
            summary_lbl = tk.Label(
                self, text=node.summary, fg=COLOR["gold"], bg=COLOR["card"],
                font=("Helvetica", 10, "italic"), anchor="w", justify="left", wraplength=500,
            )
            summary_lbl.pack(fill="x", padx=10, pady=(0, 4))

        # Provenance
        prov = tk.Label(
            self, text=result.provenance, fg=COLOR["muted"], bg=COLOR["card"],
            font=("Helvetica", 8, "italic"), anchor="w",
        )
        prov.pack(fill="x", padx=10, pady=(0, 2))

        # Expand toggle
        self._expanded = False
        self._content_text = node.content
        self._toggle_btn = tk.Label(
            self, text="▼ Show full section", fg=COLOR["teal"], bg=COLOR["card"],
            font=("Helvetica", 9, "underline"), cursor="hand2",
        )
        self._toggle_btn.pack(fill="x", padx=10, pady=(0, 6))
        self._toggle_btn.bind("<Button-1>", self._toggle)

        # Rules shown on expand
        self._rules = node.rules
        self._detail_frame = None

        # Score badge
        score_lbl = tk.Label(
            self, text=f"score: {result.score:.1f}", fg=COLOR["muted"],
            bg=COLOR["card"], font=("Helvetica", 7),
        )
        score_lbl.place(relx=1.0, x=-10, rely=0.0, y=10, anchor="ne")

    def _toggle(self, _event=None):
        if self._expanded:
            if self._detail_frame:
                self._detail_frame.destroy()
                self._detail_frame = None
            self._toggle_btn.config(text="▼ Show full section")
            self._expanded = False
        else:
            self._detail_frame = tk.Frame(self, bg=COLOR["card"])
            self._detail_frame.pack(fill="x", padx=10, pady=(0, 8))
            txt = scrolledtext.ScrolledText(
                self._detail_frame, height=8, bg=COLOR["panel"], fg=COLOR["text"],
                font=("Helvetica", 10), wrap="word",
            )
            txt.insert("1.0", self._content_text)
            txt.config(state="disabled")
            txt.pack(fill="x")
            if self._rules:
                rules_lbl = tk.Label(
                    self._detail_frame,
                    text="Rules: " + " | ".join(self._rules),
                    fg=COLOR["teal"], bg=COLOR["card"], font=("Helvetica", 10),
                    anchor="w", justify="left", wraplength=500,
                )
                rules_lbl.pack(fill="x", pady=(4, 0))
            self._toggle_btn.config(text="▲ Hide")
            self._expanded = True


class CaseCard(tk.Frame):
    def __init__(self, parent, result: SearchResult, **kw):
        low_conf = (
            isinstance(result.node, CaseNode)
            and result.node.confidence < CONFIDENCE_WARN_THRESHOLD
        )
        border_color = COLOR["red"] if low_conf else COLOR["purple"]
        border_width = 2
        super().__init__(parent, bg=COLOR["card"], highlightthickness=border_width,
                         highlightbackground=border_color, **kw)

        if low_conf:
            # Dashed border simulated via relief
            self.config(relief="solid" if border_width else "flat")

        node = result.node

        # Header
        header = tk.Label(
            self, text=f"⚖ {node.name}",
            fg=COLOR["purple"], bg=COLOR["card"], font=("Helvetica", 13, "bold"),
            anchor="w", justify="left",
        )
        header.pack(fill="x", padx=10, pady=(8, 2))

        # Citation + court + year
        parts = []
        if node.citation:
            parts.append(node.citation)
        if node.court:
            parts.append(node.court)
        if node.year:
            parts.append(str(node.year))
        if parts:
            meta = tk.Label(
                self, text=" · ".join(parts), fg=COLOR["muted"], bg=COLOR["card"],
                font=("Helvetica", 9), anchor="w",
            )
            meta.pack(fill="x", padx=10, pady=(0, 2))

        # Holding
        if node.holding:
            holding_lbl = tk.Label(
                self, text=node.holding, fg=COLOR["teal"], bg=COLOR["card"],
                font=("Helvetica", 10), anchor="w", justify="left", wraplength=500,
            )
            holding_lbl.pack(fill="x", padx=10, pady=(0, 4))

        # Provenance
        prov = tk.Label(
            self, text=result.provenance, fg=COLOR["gold"], bg=COLOR["card"],
            font=("Helvetica", 8, "italic"), anchor="w",
        )
        prov.pack(fill="x", padx=10, pady=(0, 2))

        # Confidence badge
        conf = node.confidence
        conf_color = "#4ecdc4" if conf >= CONFIDENCE_WARN_THRESHOLD else COLOR["red"]
        conf_text = f"confidence: {conf}%"
        if conf < CONFIDENCE_WARN_THRESHOLD:
            conf_text += " — verify independently"
        conf_lbl = tk.Label(
            self, text=conf_text, fg=conf_color, bg=COLOR["card"],
            font=("Helvetica", 9),
        )
        conf_lbl.pack(fill="x", padx=10, pady=(0, 2))

        # Discrepancy banner
        if node.discrepancy:
            disc = tk.Label(
                self, text=f"⚠ {node.discrepancy}", fg=COLOR["red"],
                bg="#2a0a0a", font=("Helvetica", 9, "italic"),
                anchor="w", justify="left", wraplength=500,
            )
            disc.pack(fill="x", padx=10, pady=(2, 6))

        # Score badge
        score_lbl = tk.Label(
            self, text=f"score: {result.score:.1f}", fg=COLOR["muted"],
            bg=COLOR["card"], font=("Helvetica", 7),
        )
        score_lbl.place(relx=1.0, x=-10, rely=0.0, y=10, anchor="ne")
