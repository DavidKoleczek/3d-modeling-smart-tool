# Windows app

`Modeling3DSetup.exe` installs the tool on Windows and adds an app that serves the [app](features/app.md) from the tray and opens it in the browser. Everything is installed for the current user, so Windows does not ask for an administrator.

## Install

Download [Modeling3DSetup.exe](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest/download/Modeling3DSetup.exe) and open it. The exe is not signed, so Windows warns first: choose More info, then Run anyway.

Setup asks for:

- First workspace: `Documents\3D Models` by default. Browse picks an existing folder, or leave it empty to pick one in the app. Not asked when the app has workspaces already (uninstalling keeps them).
- Agent providers: Claude, Codex, or both (both selected by default). Each ships its own runtime, so Claude Code and the Codex CLI do not need to be installed separately. The other provider can be installed later from the app's settings.
- Desktop shortcut, Start menu shortcut, and Start when I sign in.
- Agent Skill: Installed with the [skills CLI](https://github.com/vercel-labs/skills) in `~\.agents\skills` and linked or copied for each detected agent ticked. If Node.js is absent or too old, setup downloads a verified Node.js binary from nodejs.org (checked against the SHA-256 built into the exe) and deletes it once installation finishes.

Setup installs:

1. [uv](https://docs.astral.sh/uv/getting-started/installation/) when missing, adding it to `PATH`.
1. The tool via `uv tool install` with the chosen agent providers, putting `modeling-3d` on `PATH` and replacing any manual install.
1. The first workspace, Agent Skill, shortcuts, and Windows installed apps entry.

Last, setup checks whether each installed provider is signed in, linking to the [Quickstart](../README.md#quickstart) for sign-in steps. Both providers read existing Claude Code and Codex credentials from the user folder. Opening the exe again shows what is installed and reinstalls with whatever is chosen then.

The tool cannot be replaced or removed while something runs from it, such as a run building a model, an agent session's `modeling-3d mcp`, or a CLI command. Setup and updates list what is running and offer to wait or stop them (stopped runs remain resumable).

## Tray

Opening 3D Modeling serves the app in the background, opens it in the browser, and puts its icon in the tray. Opening it again only opens the browser; closing the browser tab does not stop the server.

It serves at `http://127.0.0.1:8788`, or at a free port (which is remembered) when another program holds that port. The first time, it opens on the workspace setup created; afterward, on the last opened workspace.

Clicking the icon opens the app. Its menu has:

- Open
- Start when I sign in: Starts the app with Windows without opening the browser.
- Check for updates
- Quit: Stops serving the app. Runs started from it keep going.

When started from the tray, the app's settings menu also shows the version and updates, Start when I sign in, the agents the skill is installed for, and Install beside any missing agent provider. Installing a provider opens a setup window, restarts the app, and reloads the browser page automatically once the app is back.

## Updates

The app checks GitHub for the latest release when it starts and once a day, sending only its name and version. A newer release adds a dot to the tray icon and offers the update in the tray menu and app settings without popping up a dialog.

Updating downloads the new `Modeling3DSetup.exe`, verifies it against the SHA-256 GitHub publishes for it, installs over the existing setup (updating the tool and skill), and restarts the app.

Because the tool's version is bundled with the app, `uv tool upgrade` finds nothing to upgrade.

## Files and registry

- `%LOCALAPPDATA%\Programs\3D Modeling\Modeling3D.exe`: The app (the same exe as setup).
- `%LOCALAPPDATA%\3D Modeling`: The bundled wheel, downloaded updates, setup WebView data, and skill install metadata.
- `%APPDATA%\modeling-3d\windows-app.json`: The app's port and initial workspace, beside the tool's settings.
- `~\.agents\skills\modeling-3d`: The Agent Skill, plus links or copies in each chosen agent's skills folder.
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Modeling3D`: Registers the app in Windows installed apps.
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value `Modeling3D`: Present only while Start when I sign in is enabled.

## Uninstall

Uninstall 3D Modeling from Windows installed apps. This removes the app, the tool, the Agent Skill, shortcuts, and registry entries.

It keeps your workspaces and models, `%APPDATA%\modeling-3d`, `%LOCALAPPDATA%\modeling-3d`, provider sign-ins, and `uv` with its Python installations.

## Command line

```text
Modeling3DSetup.exe --install [--workspace <dir>] [--agent-provider claude|codex]... [--desktop-shortcut]
                              [--start-menu-shortcut] [--start-at-sign-in]
Modeling3DSetup.exe --uninstall [--quiet]
```

- `--install`: Installs non-interactively with the given options. Omitted shortcuts are not created. Both agent providers are installed unless `--agent-provider` is passed. `--workspace` sets the first workspace only when the app has none yet. Updates the Agent Skill where already installed, and does not install it otherwise. Prints provider sign-in status.
- `--uninstall`: Asks before stopping running processes unless `--quiet` is passed.
- `--install` and `--uninstall --quiet` fail while anything runs from the tool and list the active processes.

In PowerShell, append `| Out-Host` to wait for the exe and display its output.
