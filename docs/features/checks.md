# Checks

`check-3d-model` is a deterministic capability that measures `model.glb` against its budgets and workflow conventions. Checks are informational only: they report measurements without passing or failing so the caller or agent decides what to fix.

## How checks run

- Mesh metrics and palette textures are read directly from `model.glb` in Python.
- Buried-face raycasts, motion sweeps, detail sampling, and check renders run in Blender through `uv run --script` (downloading `bpy` on first use). If Blender cannot run, those checks are skipped with an explanation while Python checks still report.
- Checks whose inputs are absent (such as an unset budget, no declared motions, or no palette) are skipped with a reason.
- Output is written only to `.modeling-3d/<name>/checks/` (`report.json` and check renders), so checks can run safely alongside an active modeling run.
- Omitting a budget parameter checks against the model's last recorded budgets (never new-model defaults). Passing `None` (`none` on the CLI) disables that budget check.

## Check groups

Run individual checks by name or whole groups (`shape`, `rig`, `color`, `detail`):

### `shape`

- `triangles`: Total triangle count against `max_triangles`.
- `sub-pixel`: Triangles smaller than one pixel at the smallest on-screen size.
- `round-parts`: Smooth-shaded curve deviation at the largest on-screen size.
- `buried-faces`: Triangles unreachable by any ray from outside the model.
- `on-screen`: Renders at the smallest and largest on-screen sizes beside image references.

### `rig`

- `draw-calls`: Draw call count against `max_draw_calls` (each swap group counts as its costliest variant).
- `static-parts`: Mesh objects with neither a declared motion nor a skin.
- `moving-parts`: Declared motions and any geometry intersected during motion sweeps that is not touched at rest (bone-driven parts are listed without sweep collision checks).
- `skeleton`: Armature and bone hierarchy.
- `markers`: Empty objects with no children.
- `poses`: Renders of each declared object motion across its range.

### `color`

- `palette`: Swatch colors per role and scheme, texture sampling mode, parts using other materials, and swatches changed since the previous check.
- `face-roles`: Role landed on by each triangle's UVs, surface area share per role, and triangles crossing swatches, off swatch center, or outside the palette.
- `emission`: Roles lit by the emission palette.
- `schemes`: Flat-lit renders of every color scheme.

### `detail`

- `detail-texture`: Dimensions, bit depth, channels, and PNG chunks that could cause a loader to treat grayscale detail as color data.
- `detail-uvs`: UV2 coverage by part and role, texel density at target screen sizes, and stretched or overlapping triangles.
- `detail-colors`: Detail value range under each role, darkest and lightest resulting colors per scheme, and brightness clipping.
- `detail-renders`: Flat-lit renders without detail, with detail, detail alone on mid gray, and the texture with UV islands outlined.

## glTF custom property contracts

The `rig`, `color`, and `detail` stages export metadata as glTF `extras` on nodes and materials. Loaders such as three.js and Godot preserve `extras`, so runtime code can read the same contracts as `check-3d-model` and the app.

### Motion contract

Set a `motion` custom property (`node.extras.motion`, object or JSON string) on a moving object or bone:

- `slide`: `{"kind": "slide", "axis": [x, y, z], "range": [min, max]}` (parent units)
- `hinge`: `{"kind": "hinge", "axis": [x, y, z], "range": [min, max]}` (degrees)
- `spin`: `{"kind": "spin", "axis": [x, y, z]}`
- `swap`: `{"kind": "swap", "group": "<name>"}`
- `hide`: `{"kind": "hide"}`

Axes use glTF coordinates in parent space through the part's origin.

### Palette contract

Set a `palette` custom property (`material.extras.palette`, object or JSON string such as `{"roles": ["body", "trim"], "schemes": ["default"]}`) on the primary palette material to name its columns (`roles`) and rows (`schemes`). When omitted, each pixel is treated as a swatch named by its coordinates.

### Detail contract

Set a `detail` custom property (`material.extras.detail`, filename string such as `"model-detail.png"`) naming the grayscale PNG beside `model.glb`, sampled on the second UV set (`UV1` / `TEXCOORD_1`).

## Python API

In `modeling_3d.lib` (see [Library overview](../03-library.md)):

```python
def check_3d_model(
    name: str,
    workspace: Path | None = None,
    checks: list[str] | None = None,
    max_triangles: int | NotGiven | None = NOT_GIVEN,
    max_draw_calls: int | NotGiven | None = NOT_GIVEN,
    screen_size: tuple[int, int] | NotGiven | None = NOT_GIVEN,
) -> ModelCheck: ...
```

- `name`: Exact directory name of the model (case-sensitive).
- `checks`: Check or group names; runs all checks when omitted.
- Returns `ModelCheck` (also saved to `checks/report.json`) with dimensions, bounds, overall counts, `glb_sha256`, and `checks` (`CheckResult` entries with `name`, `summary`, `skipped`, `lines`, `figures`, and `files`).

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, budget syntax, and exit codes.

### `check-3d-model`

Prints `ModelCheck` as JSON and exits `0` once checked regardless of findings.

```bash
modeling-3d check-3d-model --name <name> [--check <name-or-group>]...
    [--max-triangles <n|none>] [--max-draw-calls <n|none>] [--screen-size <smallest-largest|none>]
    [--workspace <dir>]
```

- `--check`: Repeatable check name or group (`shape`, `rig`, `color`, `detail`). Runs all checks when omitted.
