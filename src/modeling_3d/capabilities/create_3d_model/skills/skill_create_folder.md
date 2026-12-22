`create-folder` makes a folder to organize a workspace's models in, and any folder above it. A folder
is a directory in the workspace's `.modeling-3d` that is not a model, and it stays until
`delete-folder` removes it, with or without a model in it.

```bash
modeling-3d create-folder --name animals/arctic
```

```python
from modeling_3d.lib import create_folder

create_folder("animals/arctic")
```

A model in a folder has the folder in its name, such as `animals/arctic/bear`, and every command takes
that name. `create-3d-model` makes the folders its `--name` puts the model in, and
`rename-3d-model` those of its `--new-name`, so making one first is only needed for an empty one.

## Arguments

- `--name NAME`: the folder, by its path in the models directory. Each part uses letters, digits, `.`,
  `_`, and `-`, starting with a letter or digit. Nothing else there may hold the name, ignoring case,
  and it cannot be inside a model.
- `--workspace DIR`: the top-level directory of the project, whose `.modeling-3d` holds the
  models; the working directory when omitted.

## Result

The folder's name on stdout, with the folders above it spelled as they are on disk:

```
animals/arctic
```
