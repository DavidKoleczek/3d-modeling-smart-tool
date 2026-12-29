# Windows app

`Modeling3DSetup.exe` installs 3D Modeling for the current user (no administrator privileges required) and adds a tray app that serves the [app](features/app.md) in your browser.

## Install

Download [Modeling3DSetup.exe](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest/download/Modeling3DSetup.exe) and run it. Because the executable is unsigned, Windows SmartScreen prompts first: select More info, then Run anyway.

Setup lets you configure:

- First workspace (defaults to `Documents\3D Models`; skipped if workspaces already exist)
- Agent providers (`claude`, `codex`, or both; either can be added later from app settings)
- Desktop shortcut, Start menu shortcut, and Start when I sign in
- Agent Skill installation via the [skills CLI](https://github.com/vercel-labs/skills) into `~\.agents\skills`, linked or copied for selected agents (downloads a SHA-256 verified Node.js binary temporarily if Node.js is missing or outdated)

Setup installs [uv](https://docs.astral.sh/uv/getting-started/installation/) if missing, runs `uv tool install` with the chosen providers to put `modeling-3d` on `PATH` (replacing any manual install), and checks sign-in status for each installed provider. Re-running the installer modifies the existing installation.

Active processes using the tool (running builds, `modeling-3d mcp`, or CLI commands) must stop before installing, updating, or uninstalling. Setup lists them and offers to wait or stop them (stopped runs stay resumable).

## Tray app

Launching 3D Modeling starts the server in the background, opens it in your browser, and places an icon in the system tray. Closing the browser tab leaves the server running; launching again reopens the browser.

The server binds `http://127.0.0.1:8788` (or a remembered free port if 8788 is taken). On first launch it opens the initial workspace; afterward it reopens the last workspace.

Clicking the tray icon opens the app. Its menu provides Open, Start when I sign in (starts in the background without opening a browser), Check for updates, and Quit (stops the server while detached model runs continue).

When launched from the tray, the app's settings menu also manages updates, startup on sign-in, Agent Skill targets, and installing any missing agent provider.

## Updates

The tray app checks GitHub Releases on startup and once per day, sending only its name and version. When a newer release exists, a dot appears on the tray icon and an update option is shown in the tray menu and app settings.

Updating downloads the new `Modeling3DSetup.exe`, verifies its SHA-256 against the GitHub release digest, installs over the existing setup, and restarts the app. Because the package wheel is bundled with the installer, `uv tool upgrade` does not update Windows app installs.

## Files and registry

- `%LOCALAPPDATA%\Programs\3D Modeling\Modeling3D.exe`: Installed app executable
- `%LOCALAPPDATA%\3D Modeling`: Bundled wheel, downloaded updates, WebView data, and skill install state
- `%APPDATA%\modeling-3d\windows-app.json`: Remembered port and initial workspace
- `~\.agents\skills\modeling-3d`: Installed Agent Skill and agent links or copies
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Modeling3D`: Windows installed apps registration
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (`Modeling3D`): Present while Start when I sign in is enabled

## Uninstall

Uninstall 3D Modeling from Windows installed apps to remove the app, CLI, Agent Skill, shortcuts, and registry entries. Workspaces, models, `%APPDATA%\modeling-3d`, `%LOCALAPPDATA%\modeling-3d`, provider sign-ins, and `uv` are kept.

## Command line

```text
Modeling3DSetup.exe --install [--workspace <dir>] [--agent-provider claude|codex]... [--desktop-shortcut]
                              [--start-menu-shortcut] [--start-at-sign-in]
Modeling3DSetup.exe --uninstall [--quiet]
```

- `--install`: Non-interactive install. Installs both providers unless `--agent-provider` is given, creates only specified shortcuts, sets `--workspace` only when no workspace exists yet, updates already-installed skills, and prints provider sign-in status.
- `--uninstall`: Prompts before stopping running processes unless `--quiet` is passed.
- `--install` and `--uninstall --quiet` exit with a list of active processes if the tool is in use.

In PowerShell, append `| Out-Host` to wait for exit and view output.
