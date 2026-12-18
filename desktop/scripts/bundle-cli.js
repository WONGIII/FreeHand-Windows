// Build the self-contained CLI that desktop installers ship (PyInstaller onedir) on every OS/arch, then place
// Git Bash beside it on Windows. Never copies a developer's home, settings or credentials into the bundle.
"use strict";
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const root = path.resolve(__dirname, "..", "..");
const desktop = path.join(root, "desktop");
const args = [
  "run", "--with", "pyinstaller", "pyinstaller", "--noconfirm", "--clean", "--onedir", "--name", "freehand",
  "--distpath", "desktop/runtime", "--workpath", "desktop/.pyinstaller", "--specpath", "desktop/.pyinstaller",
  "--collect-all", "freehand", "--collect-all", "anthropic", "--collect-all", "prompt_toolkit", "--collect-all", "rich",
  "--hidden-import", "freehand.terminal_child", "--hidden-import", "freehand.__main__", "desktop/bundle_entry.py",
];

function run(command, argv, options = {}) {
  const result = spawnSync(command, argv, { stdio: "inherit", cwd: root, ...options });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} exited with status ${result.status}`);
}

run("uv", args);
const exe = path.join(desktop, "runtime", "freehand", process.platform === "win32" ? "freehand.exe" : "freehand");
const home = fs.mkdtempSync(path.join(os.tmpdir(), "freehand-bundle-check-"));
try {
  const check = spawnSync(exe, ["--version"], { env: { ...process.env, FREEHAND_HOME: home }, encoding: "utf8" });
  if (check.error) throw check.error;
  const version = (check.stdout || "").trim();
  if (check.status !== 0 || !/^freehand \d/.test(version)) {
    throw new Error(`Bundled CLI check failed: ${(check.stdout || "") + (check.stderr || "")}`);
  }
  console.log(`Bundled CLI: ${version}`);
} finally {
  fs.rmSync(home, { recursive: true, force: true });
}
if (process.platform === "win32") run(process.execPath, [path.join(__dirname, "bundle-git.js")]);
