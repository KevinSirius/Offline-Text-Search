import os
import threading
from datetime import datetime, timezone
from tkinter import ttk, filedialog, messagebox
import tkinter as tk

from openai import OpenAI

from config import COLOR, DEFAULT_INDEX_PATH, DEEPSEEK_BASE_URL
from models import OutlineGraph
from combiner import scan_directory, convert_files, merge_outlines
from parser import parse_outline, normalize_outline
from indexer import enrich_sections
from case_verifier import extract_all_cases, verify_cases
from edge_builder import build_structural_edges, build_cross_edges
from graph import save as save_graph, load as load_graph
from search import SearchEngine


class SetupTab(ttk.Frame):
    def __init__(self, parent, app, **kw):
        super().__init__(parent, **kw)
        self.app = app
        self._indexing = False
        self._build()

    def _build(self):
        container = tk.Frame(self, bg=COLOR["bg"])
        container.pack(fill="both", expand=True, padx=40, pady=30)

        # Directory row
        tk.Label(container, text="Outline Directory", fg=COLOR["text"], bg=COLOR["bg"],
                 font=("Helvetica", 11, "bold")).pack(anchor="w")
        tk.Label(container, text="(Select the folder containing all your outline files)",
                 fg=COLOR["muted"], bg=COLOR["bg"], font=("Helvetica", 9),
                 ).pack(anchor="w")
        dir_row = tk.Frame(container, bg=COLOR["bg"])
        dir_row.pack(fill="x", pady=(4, 16))
        self._dir_var = tk.StringVar()
        tk.Entry(dir_row, textvariable=self._dir_var, bg=COLOR["card"],
                 fg=COLOR["text"], font=("Helvetica", 11), relief="flat",
                 highlightthickness=0).pack(side="left", fill="x", expand=True)
        tk.Button(dir_row, text="Browse", command=self._browse_dir,
                  bg=COLOR["accent"], fg=COLOR["text"], font=("Helvetica", 10),
                  relief="flat", cursor="hand2").pack(side="left", padx=(8, 0))

        # API Key row
        tk.Label(container, text="DeepSeek API Key", fg=COLOR["text"], bg=COLOR["bg"],
                 font=("Helvetica", 11, "bold")).pack(anchor="w")
        self._key_var = tk.StringVar(value=os.environ.get("DEEPSEEK_API_KEY", ""))
        key_entry = tk.Entry(container, textvariable=self._key_var, show="•",
                             bg=COLOR["card"], fg=COLOR["text"], font=("Helvetica", 11),
                             relief="flat", highlightthickness=0)
        key_entry.pack(fill="x", pady=(4, 16))

        # Index path row
        tk.Label(container, text="Index Save Path", fg=COLOR["text"], bg=COLOR["bg"],
                 font=("Helvetica", 11, "bold")).pack(anchor="w")
        path_row = tk.Frame(container, bg=COLOR["bg"])
        path_row.pack(fill="x", pady=(4, 16))
        self._path_var = tk.StringVar(value=DEFAULT_INDEX_PATH)
        tk.Entry(path_row, textvariable=self._path_var, bg=COLOR["card"],
                 fg=COLOR["text"], font=("Helvetica", 11), relief="flat",
                 highlightthickness=0).pack(side="left", fill="x", expand=True)
        tk.Button(path_row, text="Change", command=self._browse_save,
                  bg=COLOR["accent"], fg=COLOR["text"], font=("Helvetica", 10),
                  relief="flat", cursor="hand2").pack(side="left", padx=(8, 0))

        # Buttons row
        btn_row = tk.Frame(container, bg=COLOR["bg"])
        btn_row.pack(fill="x", pady=(0, 12))
        self._index_btn = tk.Button(
            btn_row, text="⚡ Index Outline", command=self._start_indexing,
            bg=COLOR["accent"], fg=COLOR["text"], font=("Helvetica", 12, "bold"),
            relief="flat", cursor="hand2", padx=20, pady=6,
        )
        self._index_btn.pack(side="left")
        tk.Button(btn_row, text="📂 Load Saved Index", command=self._load_index,
                  bg=COLOR["panel"], fg=COLOR["text"], font=("Helvetica", 11),
                  relief="flat", cursor="hand2", padx=16, pady=6,
                  ).pack(side="left", padx=(8, 0))

        # Progress
        self._prog_var = tk.StringVar(value="Ready")
        tk.Label(container, textvariable=self._prog_var, fg=COLOR["muted"],
                 bg=COLOR["bg"], font=("Helvetica", 9)).pack(anchor="w", pady=(0, 4))
        self._pbar = ttk.Progressbar(container, mode="determinate", length=400)
        self._pbar.pack(fill="x")

    def _browse_dir(self):
        path = filedialog.askdirectory(title="Select Outline Directory")
        if path:
            self._dir_var.set(path)

    def _browse_save(self):
        path = filedialog.asksaveasfilename(
            title="Save Index As",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile="law_outline_index.json",
        )
        if path:
            self._path_var.set(path)

    def _start_indexing(self):
        dir_path = self._dir_var.get().strip()
        api_key = self._key_var.get().strip()
        index_path = self._path_var.get().strip()

        if not dir_path:
            messagebox.showerror("Error", "Please select an outline directory.")
            return
        if not api_key:
            messagebox.showerror("Error", "Please enter your DeepSeek API key.")
            return
        if not os.path.isdir(dir_path):
            messagebox.showerror("Error", f"Directory not found:\n{dir_path}")
            return

        self._index_btn.config(state="disabled")
        self._indexing = True
        self._pbar.config(value=0)
        thread = threading.Thread(
            target=self._index_worker, args=(dir_path, api_key, index_path),
            daemon=True,
        )
        thread.start()

    def _index_worker(self, dir_path: str, api_key: str, index_path: str):
        try:
            client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)

            # ── Pass 0a: Scan & convert ──────────────────────────
            self._update_progress("Pass 0a/4: Scanning directory…", 0)
            scanned = scan_directory(dir_path)
            if not scanned:
                raise ValueError("No readable files found in the selected directory.")

            files = convert_files(client, scanned, progress_cb=self._update_progress)
            self._update_progress(
                f"Pass 0a complete — {len(files)} file(s) loaded.", 5)

            # ── Pass 0b: Merge outlines ──────────────────────────
            if len(files) > 1:
                text = merge_outlines(client, files, progress_cb=self._update_progress)
                self._update_progress(
                    f"Pass 0b complete — merged {len(files)} files.", 12)
            else:
                text = files[0][1]

            # ── Pass 0c: Normalize ──────────────────────────────
            self._update_progress("Pass 0c/4: Normalizing outline format…", 14)
            text = normalize_outline(client, text, progress_cb=self._update_progress)
            self._update_progress("Pass 0c complete — outline normalized.", 18)

            # ── Pass 1: Parse ────────────────────────────────────
            self._update_progress("Pass 1/4: Parsing outline structure…", 20)
            sections = parse_outline(text)
            self._update_progress(
                f"Pass 1 complete — {len(sections)} sections parsed.", 22)

            # ── Pass 2: Enrich ───────────────────────────────────
            def pass2_progress(i, total, title, _cache=None):
                pct = 22 + int((i / max(total, 1)) * 28)
                self._update_progress(
                    f"Pass 2/4: Extracting keywords [{i+1}/{total}] — {title}", pct)

            enrich_sections(client, sections, progress_cb=pass2_progress)
            self._update_progress(
                f"Pass 2 complete — {len(sections)} sections enriched.", 50)

            # ── Pass 3: Verify cases ─────────────────────────────
            self._update_progress("Pass 3/4: Scanning for case citations…", 52)
            case_mentions = extract_all_cases(sections)

            def pass3_progress(i, total, name):
                pct = 52 + int((i / max(total, 1)) * 18)
                self._update_progress(
                    f"Pass 3/4: Verifying cases [{i+1}/{total}] — {name}", pct)

            cases = verify_cases(client, case_mentions, progress_cb=pass3_progress)
            self._update_progress(
                f"Pass 3 complete — {len(cases)} cases verified.", 70)

            # ── Build graph structure ────────────────────────────
            self._update_progress("Building structural edges…", 72)
            structural_edges = build_structural_edges(sections)

            graph = OutlineGraph(
                outline_file=dir_path,
                created_at=datetime.now(timezone.utc).isoformat(),
                sections=sections,
                cases=cases,
                edges=list(structural_edges),
            )

            # ── Pass 4: Cross-doctrinal edges ────────────────────
            self._update_progress(
                f"Pass 4/4: Building cross-doctrinal edges "
                f"({len(graph.sections)} sections, {len(graph.cases)} cases)…", 75)

            def pass4_progress(msg):
                self._update_progress(msg, 80)

            cross_edges = build_cross_edges(client, graph, progress_cb=pass4_progress)
            graph.edges.extend(cross_edges)
            self._update_progress(
                f"Pass 4 complete — {len(cross_edges)} cross-edges found.", 85)

            # ── Save ─────────────────────────────────────────────
            self._update_progress("Saving index to disk…", 90)
            save_graph(graph, index_path)
            self._update_progress(
                f"Index saved — {len(graph.sections)} sections, "
                f"{len(graph.cases)} cases, {len(graph.edges)} edges.", 98)

            self._update_progress("Index complete!", 100)

            self.app.after(0, lambda: self._on_index_complete(graph))

        except ValueError as e:
            self.app.after(0, lambda: self._on_index_error(str(e)))
        except Exception as e:
            msg = str(e)
            if "401" in msg or "unauthorized" in msg.lower():
                msg = "Invalid API key. Check your DeepSeek API key and try again."
            elif "429" in msg or "rate limit" in msg.lower():
                msg = "Rate limited by DeepSeek. Wait a minute and try again."
            elif "402" in msg or "insufficient" in msg.lower():
                msg = "DeepSeek account has insufficient credits. Top up at platform.deepseek.com."
            elif "connection" in msg.lower() or "timeout" in msg.lower():
                msg = "Could not reach DeepSeek API. Check your internet connection."
            self.app.after(0, lambda: self._on_index_error(msg))

    def _update_progress(self, message: str, pct: float = -1):
        def _update():
            self._prog_var.set(message)
            if pct >= 0:
                self._pbar.config(value=pct)
        self.app.after(0, _update)

    def _on_index_complete(self, graph: OutlineGraph):
        self._indexing = False
        self._index_btn.config(state="normal")
        messagebox.showinfo("Index Complete",
                            f"Outline indexed successfully.\n{len(graph.sections)} sections, "
                            f"{len(graph.cases)} cases, {len(graph.edges)} edges.")
        self.app.on_index_loaded(graph)

    def _on_index_error(self, error_msg: str):
        self._indexing = False
        self._index_btn.config(state="normal")
        self._prog_var.set("Error — " + error_msg)
        self._pbar.config(value=0)
        messagebox.showerror("Indexing Error", error_msg)

    def _load_index(self):
        path = self._path_var.get().strip()
        if not os.path.exists(path):
            messagebox.showerror("Error", f"No index file found at:\n{path}")
            return
        try:
            graph = load_graph(path)
            self.app.on_index_loaded(graph)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load index:\n{e}")
