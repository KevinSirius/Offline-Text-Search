import os

# --- DeepSeek API ---
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL   = "deepseek-v4-pro"

# --- Thinking mode (per-pass reasoning effort) ---
# "high" = moderate complexity   "max" = correctness-critical
THINKING_PASS0 = "high"   # Pass 0: merge & normalize (volume)
THINKING_PASS2 = "max"    # Pass 2: section extraction
THINKING_PASS3 = "max"    # Pass 3: case verification (legal accuracy)
THINKING_PASS4 = "max"    # Pass 4: edge builder (structural analysis)

# --- Indexing ---
MAX_SECTION_CONTENT_CHARS = 3000   # truncate before sending to DeepSeek
MAX_EDGES_FROM_EDGE_BUILDER = 40   # cap on Pass 4 edges to avoid hallucination bloat
MAX_COMBINED_OUTLINE_CHARS = 80000 # truncate total input to Pass 0 merge call
CASE_REGEX = r'\b([A-Z][\w\s,\.&]+?)\s+v\.\s+([A-Z][\w\s,\.&]+?)(?=\s*[,;\(\n]|\s+\d)'

# --- Search ---
BFS_MAX_DEPTH        = 2      # how many hops from seed nodes
MIN_SCORE_THRESHOLD  = 0.4   # prune BFS branches below this score
DEFAULT_TOP_K        = 8     # max result cards shown
SEARCH_DEBOUNCE_MS   = 180   # keystroke debounce

# --- TF-IDF field weights ---
W_TITLE    = 6.0
W_KEYWORDS = 5.0
W_RULES    = 3.0
W_CONCEPTS = 2.5
W_SUMMARY  = 2.0
W_CONTENT  = 1.0

# --- Case confidence ---
CONFIDENCE_WARN_THRESHOLD = 70   # below this → red ⚠ badge

# --- Paths ---
DEFAULT_INDEX_PATH = os.path.join(os.path.expanduser("~"), "law_outline_index.json")

# --- UI colours ---
COLOR = {
    "bg":     "#12121f",
    "panel":  "#1c1c30",
    "card":   "#1e2040",
    "accent": "#0d3b6e",
    "red":    "#e94560",
    "teal":   "#4ecdc4",
    "gold":   "#f7b731",
    "purple": "#a78bfa",
    "text":   "#e8e8f0",
    "muted":  "#7a7a9a",
}
