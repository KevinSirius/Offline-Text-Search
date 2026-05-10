import os
import tkinter as tk
from tkinter import ttk

from config import COLOR, DEFAULT_INDEX_PATH
from graph import load as load_graph
from search import SearchEngine
from ui.search_tab import SearchTab
from ui.setup_tab import SetupTab
from ui.graph_tab import GraphTab


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("⚖ Law Outline Search")
        self.geometry("680x820")
        self.configure(bg=COLOR["bg"])
        self._graph = None
        self._status_var = tk.StringVar(value="Load a saved index or create a new one from the Setup tab.")

        self._build_header()
        self._build_notebook()
        self._auto_load()

    def _build_header(self):
        header = tk.Frame(self, bg=COLOR["accent"])
        header.pack(fill="x")
        tk.Label(header, text="⚖  Law Outline Search", fg=COLOR["text"],
                 bg=COLOR["accent"], font=("Helvetica", 18, "bold"),
                 ).pack(padx=16, pady=(14, 2))
        tk.Label(header, textvariable=self._status_var, fg=COLOR["muted"],
                 bg=COLOR["accent"], font=("Helvetica", 9),
                 ).pack(padx=16, pady=(0, 12))

    def _build_notebook(self):
        self._notebook = ttk.Notebook(self)
        self._notebook.pack(fill="both", expand=True)

        self.search_tab = SearchTab(self._notebook, self)
        self.graph_tab = GraphTab(self._notebook, self)
        self.setup_tab = SetupTab(self._notebook, self)

        self._notebook.add(self.search_tab, text="Search")
        self._notebook.add(self.graph_tab, text="Graph")
        self._notebook.add(self.setup_tab, text="Setup")

    def _auto_load(self):
        if os.path.exists(DEFAULT_INDEX_PATH):
            try:
                graph = load_graph(DEFAULT_INDEX_PATH)
                self.on_index_loaded(graph)
            except Exception as e:
                self.set_status(f"Could not auto-load index: {e}", COLOR["red"])

    def set_status(self, msg: str, color: str = COLOR["muted"]):
        self._status_var.set(msg)

    def on_index_loaded(self, graph):
        self._graph = graph
        engine = SearchEngine(graph)
        self.search_tab.set_engine(engine)
        self.search_tab.set_graph(graph)
        self.graph_tab.set_graph(graph)
        self._notebook.select(0)
        self.set_status(
            f"Index loaded: {len(graph.sections)} sections, {len(graph.cases)} cases, "
            f"{len(graph.edges)} edges — {graph.outline_file}",
            COLOR["teal"],
        )
