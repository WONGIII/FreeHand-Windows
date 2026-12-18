"""Desktop recovery and packaging contracts; no update server or user credentials."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_desktop_source_ui_and_cli_selection():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    result = subprocess.run([node, str(Path(__file__).with_name("desktop_development.js"))], capture_output=True,
                            text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "ok\n"


@pytest.mark.parametrize("script", ["desktop_recovery.js", "desktop_service.js"])
def test_desktop_service_recovery(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    result = subprocess.run([node, str(Path(__file__).with_name(script))], capture_output=True,
      text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_packaging_includes_cli_and_signed_release_configuration():
    data = json.loads((ROOT / "desktop" / "package.json").read_text())
    assert data["build"]["extraResources"][0]["to"] == "freehand"
    # released under Microsoft's name: installed copies update in place only while this stays the same
    assert data["build"]["appId"] == "com.microsoft.freehand"
    assert data["build"]["mac"]["notarize"] and data["build"]["mac"]["hardenedRuntime"]
    assert data["build"]["mac"].get("identity") != "-"
    assert data["dependencies"]["electron-updater"]
    assert "bundle:cli" in data["scripts"]["dist"]
    assert data["scripts"]["bundle:cli"] == "node scripts/bundle-cli.js"
    # Windows: per-user NSIS installer (in-place updates) plus a portable zip, and an installed-copy marker
    win = data["build"]["win"]
    assert win["icon"] == "build/icon.ico"
    assert [item["target"] for item in win["target"]] == ["nsis", "zip"]
    nsis = data["build"]["nsis"]
    assert nsis["perMachine"] is False and nsis["allowToChangeInstallationDirectory"] is True
    assert nsis["deleteAppDataOnUninstall"] is False and nsis["include"] == "build/installer.nsh"
    assert "FileWrite $0 \"nsis\"" in (ROOT / "desktop/build/installer.nsh").read_text()
    source = (ROOT / "desktop" / "main.js").read_text()
    assert source.index('process.platform === "win32" ? "freehand.exe" : "freehand"') < source.index('const dirs =')
    assert 'windowsHide: true' in source and 'setAppUserModelId("com.microsoft.freehand")' in source
    updates = (ROOT / "desktop" / "updates.js").read_text()
    assert "updates.js" in data["build"]["files"]
    assert 'autoUpdater.autoDownload = false' in updates
    assert 'autoUpdater.autoInstallOnAppQuit = false' in updates
    assert 'event.sender === win?.webContents' in source
    assert 'if (DEVELOPMENT) return' in source
    assert 'extraMetadata.freehandDevelopment=true' in (ROOT / "desktop/scripts/dev-app.js").read_text()


def test_the_window_appears_with_its_first_frame_not_as_an_empty_window_before_it():
    main = (ROOT / "desktop/main.js").read_text()
    assert "show: false" in main and 'win.once("ready-to-show", reveal)' in main
    assert 'once("did-fail-load", reveal)' in main               # a page that failed still gets its window
    assert "nativeTheme?.shouldUseDarkColors" in main            # and its colour until then is the system's


def test_the_windows_window_is_frameless_keeps_rounded_corners_and_draws_its_own_controls():
    main = (ROOT / "desktop/main.js").read_text()
    # no native caption or border; thickFrame keeps shadow/snap/edge resizing, roundedCorners keeps Windows 11's corners
    assert '{ frame: false, roundedCorners: true, thickFrame: true }' in main
    assert 'ipcMain.on("window-control"' in main
    assert 'win.minimize()' in main and 'win.unmaximize()' in main and 'win.close()' in main
    preload = (ROOT / "desktop/preload.js").read_text()
    assert 'windowControl: (action) => ipcRenderer.send("window-control", String(action))' in preload
    assert 'onWindowState:' in preload
    css = (ROOT / "src/freehand/web/app.css").read_text()
    assert ".desktop.win #side { padding-top: 46px; }" in css
    assert ".desktop.win #head { padding-right: 150px; }" in css
    assert ".win-ctl.close:hover" in css and "-webkit-app-region: no-drag" in css
    app = (ROOT / "src/freehand/web/app.js").read_text()
    assert 'desktop.platform === "win32" ? "win" : "other"' in app
    assert "function buildWindowControls()" in app
    i18n = (ROOT / "src/freehand/web/i18n.js").read_text()
    for label in ("Minimize window", "Maximize window", "Restore window", "Close window"):
        assert label in app and label in i18n


def test_windows_close_hides_to_the_tray_and_only_quitting_stops_the_service():
    main = (ROOT / "desktop/main.js").read_text()
    # closing the window hides it to the tray; the app and its local service keep running
    assert 'if (process.platform === "win32" && !SMOKE && !app.isQuitting) {' in main
    assert "event.preventDefault();" in main and "win.hide();" in main
    assert 'app.on("window-all-closed", () => { if (process.platform !== "win32") app.quit(); });' in main
    # quitting (tray menu or File menu) stops the local service first and ends its process tree if it does not exit
    assert '{ label: "Quit Freehand", click: () => app.quit() }' in main
    assert 'app.on("second-instance", showWindow);' in main
    assert "stopLocalService()" in main and '"/api/shutdown", "POST"' in main
    assert "taskkill" in main and '"/T", "/F"' in main
    readme = (ROOT / "desktop/README.md").read_text()
    assert "system tray" in readme and "Quit Freehand" in readme and "closing the window hides" in readme
