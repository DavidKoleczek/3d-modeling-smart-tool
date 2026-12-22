`move-folder` renames a folder of models, or moves it into another, with everything in it. Each model
in it follows as `rename-3d-model` moves one, so its new name is the folder's new one and then its own.

```bash
modeling-3d move-folder --name arctic --new-name animals/arctic
```

```python
from modeling_3d.lib import move_folder

move_folder("arctic", "animals/arctic")
```

A run working on any model in the folder refuses the move with nothing moved: stop it with
`cancel-3d-model`, or wait for it to end. Two folders are never merged. Anything outside the models
directory that points at an old path, such as a project's import of a `model.glb`, needs changing by
hand.

## Arguments

- `--name NAME`: the folder to move, exactly as its directory is named.
- `--new-name NEW_NAME`: its new name, as for `create-folder`. The folders above it are made when they
  are not there, and it cannot be inside the folder itself.
- `--workspace DIR`: the top-level directory of the project, whose `.modeling-3d` holds the
  models; the working directory when omitted.

## Result

The folder's new name on stdout:

```
animals/arctic
```
