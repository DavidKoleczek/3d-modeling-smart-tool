`delete-folder` deletes a folder and every model in it for good, each as `delete-3d-model` does, a run
working on one stopped first. It cannot be undone, so delete only a folder the person asked to delete,
once they know the models in it.

```bash
modeling-3d delete-folder --name animals/arctic
```

```python
from modeling_3d.lib import delete_folder

delete_folder("animals/arctic")
```

A file in the folder that is not a model's, such as a note, is never deleted, and the folders that hold
it stay. To keep the models, move them out first with `rename-3d-model`.

## Arguments

- `--name NAME`: the folder to delete, exactly as its directory is named.
- `--workspace DIR`: the top-level directory of the project, whose `.modeling-3d` holds the
  models; the working directory when omitted.

## Result

Nothing on stdout once the folder is gone. When files were left in it, a line for each, by its path in
the models directory; exit 0 either way:

```
animals/arctic/notes.txt
```
