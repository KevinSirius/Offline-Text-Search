const { app, BrowserWindow, ipcMain, dialog } = require("electron");
const path = require("path");
const { spawn } = require("child_process");

let mainWindow = null;
let pythonProcess = null;
const SERVER_PORT = 8765;
const SERVER_URL = `http://127.0.0.1:${SERVER_PORT}`;

// ── Python backend management ──────────────────────────────────────

function startPythonBackend() {
  const serverPath = path.join(__dirname, "..", "server.py");
  const pythonCmd = process.platform === "darwin"
    ? path.join(__dirname, "..", ".venv", "bin", "python3")
    : "python3";

  pythonProcess = spawn(pythonCmd, [serverPath, String(SERVER_PORT)], {
    cwd: path.join(__dirname, ".."),
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  });

  pythonProcess.stdout.on("data", (data) => {
    console.log(`[python] ${data.toString().trim()}`);
  });

  pythonProcess.stderr.on("data", (data) => {
    console.error(`[python:err] ${data.toString().trim()}`);
  });

  pythonProcess.on("close", (code) => {
    console.log(`Python server exited with code ${code}`);
    pythonProcess = null;
  });
}

function stopPythonBackend() {
  if (pythonProcess) {
    pythonProcess.kill("SIGTERM");
    pythonProcess = null;
  }
}

// ── Wait for server ready ──────────────────────────────────────────

async function waitForServer(retries = 30) {
  for (let i = 0; i < retries; i++) {
    try {
      const resp = await fetch(`${SERVER_URL}/api/status`);
      if (resp.ok) return true;
    } catch {}
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

// ── Electron window ────────────────────────────────────────────────

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1100,
    height: 780,
    minWidth: 800,
    minHeight: 600,
    title: "⚖ Law Outline Search",
    backgroundColor: "#12121f",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));
  mainWindow.once("ready-to-show", () => mainWindow.show());
  mainWindow.on("closed", () => { mainWindow = null; });
}

// ── IPC handlers ───────────────────────────────────────────────────

ipcMain.handle("select-directory", async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ["openDirectory"],
    title: "Select Outline Directory",
  });
  return result.canceled ? null : result.filePaths[0];
});

ipcMain.handle("select-file", async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ["openFile"],
    title: "Select Index File",
    filters: [{ name: "JSON", extensions: ["json"] }],
  });
  return result.canceled ? null : result.filePaths[0];
});

ipcMain.handle("save-file", async () => {
  const result = await dialog.showSaveDialog(mainWindow, {
    title: "Save Index As",
    defaultPath: "law_outline_index.json",
    filters: [{ name: "JSON", extensions: ["json"] }],
  });
  return result.canceled ? null : result.filePath;
});

// ── App lifecycle ──────────────────────────────────────────────────

app.whenReady().then(async () => {
  startPythonBackend();
  const ready = await waitForServer();
  if (!ready) {
    console.error("Python backend failed to start");
    app.quit();
    return;
  }
  console.log("Backend ready");
  await createWindow();
});

app.on("window-all-closed", () => {
  stopPythonBackend();
  app.quit();
});

app.on("before-quit", stopPythonBackend);
