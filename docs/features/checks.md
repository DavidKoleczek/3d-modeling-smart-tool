# Checks

`check-3d-model` is a deterministic capability that measures a model's exported `model.glb` against its budgets and the modeling workflow. Checks are informational only: each check reports what it measured and never passes or fails, leaving judgement to the agent or person reading the report.

## How checks run

- Mesh-only metrics and PNG palettes are inspected directly from `model.glb` in Python.
- Buried-face raycasts, motion sweeps, detail-under-role sampling, and renders run a standalone Blender script through `uv run --script` using `BPY_REQUIREMENT` from `modeling_3d.schemas` (which downloads `bpy` on first use). If Blender cannot run, those checks are skipped with an explanation while all Python checks still report.
- A check is skipped (with a reason in `summary`) when what it measures is absent, such as a missing budget, declared motion, palette, or detail texture.
- Checking reads `model.glb` and writes only inside `<model>/checks/` (`checks/report.json` and check renders). It never modifies `model.json` or `runs.json`, so it is safe to run while an agent is working on the model.
- Omitting a budget parameter measures against the model's own budget from its last run (never the defaults assigned to new models). Passing `None` (`none` on the CLI) disables that budget for the check.

## Check groups

Checks can be selected individually (from `CHECK_NAMES`) or by stage group (from `CHECK_GROUPS`):

### `shape`

- `triangles`: Total triangle count against `max_triangles`.
- `sub-pixel`: Triangles smaller than one pixel at the smallest on-screen size.
- `round-parts`: How far smooth-shaded curves deviate from true curves at the largest on-screen size, and where.
- `buried-faces`: Triangles unreachable by any ray from outside the model, and where.
- `on-screen`: Renders at both the smallest and largest on-screen sizes, scaled up beside the model's image references.

### `rig`

- `draw-calls`: Draw call count against `max_draw_calls`. Each swap group is counted once as its costliest part because only one part in a group renders at a time.
- `static-parts`: Mesh objects that neither declare a motion nor have a skin.
- `moving-parts`: Each declared motion and any geometry its part intersects across its motion range that it does not touch at rest. Parts moved by bones are listed without sweep collision checks.
- `skeleton`: Armature and bone structure.
- `markers`: Empty objects with no children.
- `poses`: Renders of each declared object motion across its range.

### `color`

- `palette`: Swatch colors per role and scheme, texture sampling mode, parts drawn with another material, and swatches that changed since the previous check.
- `face-roles`: Which role each triangle's UVs land on, each role's surface area share and parts, and triangles crossing swatches, off swatch center, or outside the palette.
- `emission`: Roles lit by the emission palette.
- `schemes`: Flat-lit renders of every color scheme showing stored swatch colors directly.

### `detail`

- `detail-texture`: Dimensions, bit depth, channels, and PNG chunks that could cause a loader to treat the grayscale detail map as color data.
- `detail-uvs`: UV2 coverage by part and role, texels per meter and per pixel at the largest on-screen size, texels per pixel at the smallest size, and stretched or overlapping triangles.
- `detail-colors`: Detail value range under each role, darkest and lightest resulting color per scheme, and clipping at full brightness.
- `detail-renders`: Flat-lit renders without detail, with detail, detail alone on mid gray, and the texture with UV islands outlined.

## glTF custom property contracts

The `rig`, `color`, and `detail` stages declare metadata as Blender custom properties exported into glTF `extras`. Standard glTF loaders (such as three.js and Godot) preserve `extras` on nodes and materials, so runtime code can read the same declarations that `check-3d-model` and the app read.

### Motion contract

Declared as a `motion` custom property (an object or JSON string in `node.extras.motion`) on a moving object, or on its bone when moved by a skeleton, with `kind`:

- `slide`: Translating part with `axis` (3-number vector) and `range` (`[min, max]` in parent units).
- `hinge`: Rotating part with `axis` (3-number vector) and `range` (`[min, max]` in degrees).
- `spin`: Continuously rotating part with `axis` (3-number vector).
- `swap`: Swappable variant part with `group` (non-empty string).
- `hide`: Toggleable part (`{"kind": "hide"}`).

All axes use glTF coordinate axes, expressed in parent space through the part's origin.

### Palette contract

Declared as a `palette` custom property (`material.extras.palette`, object or JSON string such as `{"roles": ["body", "trim"], "schemes": ["default"]}`) on the primary palette material (the base color texture used by most triangles), naming its `roles` (columns) and `schemes` (rows). When omitted, each pixel of the palette image is treated as a swatch named by its coordinates.

### Detail contract

Declared as a `detail` custom property (`material.extras.detail`, a filename string such as `"model-detail.png"`) naming the grayscale PNG file beside `model.glb`, sampled on the second UV set (`UV1` / `TEXCOORD_1`). A detail file not declared by any material is not read.

## Python API

In `modeling_3d.lib` (see [Library overview](../03-library.md) for `workspace`, `NOT_GIVEN`, and `Modeling3dError`):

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
- `checks`: Check names or group names (`shape`, `rig`, `color`, `detail`); runs all checks when omitted. Unknown names raise `no-such-check` listing valid values.
- Returns `ModelCheck` (also written to `checks/report.json`):
  - `name`, `directory`, `checked`, `glb_sha256` (hash of the checked `model.glb` to detect later rebuilds).
  - `max_triangles`, `max_draw_calls`, `screen_size`: Budgets used.
  - `dimensions` and `bounds`: Size and min/max corners in meters along glTF axes.
  - `triangles`, `mesh_objects`, `materials`: Overall counts.
  - `checks`: List of `CheckResult` (`name`, one-line `summary`, `skipped`, `lines`, `figures`, `files` relative to the model directory).

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, budget syntax, and exit codes.

### `check-3d-model`

Measures the model and prints `ModelCheck` as JSON. Exits `0` once checked regardless of findings, and `1` if the check cannot run (for example, missing model, missing `model.glb`, or unknown check name).

```bash
modeling-3d check-3d-model --name <name> [--check <name-or-group>]...
    [--max-triangles <n|none>] [--max-draw-calls <n|none>] [--screen-size <smallest-largest|none>]
    [--workspace <dir>]
```

- `--check`: Repeatable check name or group (`shape`, `rig`, `color`, `detail`). Runs all checks when omitted.
