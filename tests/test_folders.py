import os
from pathlib import Path
import shutil
import subprocess

from fakes import run_record
import pytest
from typer.testing import CliRunner

from modeling_3d import lib
from modeling_3d.capabilities.create_3d_model.record import GITIGNORE, load_record, write_record
from modeling_3d.cli import app
from modeling_3d.schemas import Modeling3dError, ModelRecord, ModelRunRecord

runner = CliRunner()
pytestmark = pytest.mark.usefixtures("working_directory")

# What versions before 0.8.0 wrote into a models directory, which held models only at its top.
EARLIER_GITIGNORE = """\
# Only each model's sources are committed; the rest are the agent's working files.
/*
!/.gitignore
!/AGENTS.md
/*/*
!/*/model.json
!/*/model.py
!/*/validate.py
!/*/README.md
"""


def make_model(name: str, runs: list[ModelRunRecord] | None = None) -> Path:
    target = Path(".modeling-3d") / name
    (target / "references").mkdir(parents=True)
    (target / "model.py").write_text("# the model", encoding="utf-8")
    (target / "references" / "model.py").write_text("# another model", encoding="utf-8")
    stored = ModelRecord(id=f"id-{name}", name=name, created=run_record().started, runs=runs or [])
    write_record(target, stored)
    return target


def test_models_go_in_folders_by_their_names_and_those_from_before_folders_are_at_the_top(
    working_directory: Path,
) -> None:
    root = working_directory / ".modeling-3d"
    make_model("bear")
    make_model("fox")
    lib.view_3d_model("bear")

    made = lib.create_folder("animals/arctic")
    placed = lib.rename_3d_model("bear", "Animals/arctic/polar-bear")
    renamed = lib.rename_3d_model("animals/arctic/polar-bear", "zoo/bear")
    listing = lib.list_3d_models()
    back = lib.rename_3d_model("zoo/bear", "bear")

    assert made == "animals/arctic"
    # The folder is spelled as it is there, whatever its case in the name given.
    assert (placed.name, placed.directory) == (
        "animals/arctic/polar-bear",
        root / "animals" / "arctic" / "polar-bear",
    )
    assert (renamed.name, renamed.id, load_record(root / "bear").name) == ("zoo/bear", "id-bear", "bear")
    assert sorted(model.name for model in listing.models) == ["fox", "zoo/bear"]
    assert listing.folders == ["animals", "animals/arctic", "zoo"]
    assert listing.last_viewed == "zoo/bear"
    assert (back.name, lib.list_3d_models().folders) == ("bear", ["animals", "animals/arctic", "zoo"])


def test_moving_a_folder_takes_everything_in_it_along(working_directory: Path) -> None:
    root = working_directory / ".modeling-3d"
    make_model("animals/arctic/bear", runs=[run_record()])
    make_model("animals/fox")
    make_model("animalistic")
    lib.view_3d_model("animals/arctic/bear")

    moved = lib.move_folder("animals", "zoo/animals")
    cased = lib.move_folder("zoo/animals", "zoo/Animals")

    listing = lib.list_3d_models()
    assert (moved, cased) == ("zoo/animals", "zoo/Animals")
    assert sorted(model.name for model in listing.models) == [
        "animalistic",
        "zoo/Animals/arctic/bear",
        "zoo/Animals/fox",
    ]
    assert listing.last_viewed == "zoo/Animals/arctic/bear"
    bear = load_record(root / "zoo" / "Animals" / "arctic" / "bear")
    assert bear.name == "zoo/Animals/arctic/bear"
    # Where its session knows it to be, so one resumed is told that it moved.
    assert bear.runs[0].directory == root / "animals" / "arctic" / "bear"


@pytest.mark.parametrize(
    ("name", "new_name", "reason", "named"),
    [
        ("gone", "zoo", "no-such-folder", "The folders there: animals, animals/arctic, plants."),
        ("Animals", "zoo", "no-such-folder", "There is no folder named 'Animals'"),
        ("fox", "zoo", "no-such-folder", "There is no folder named 'fox'"),
        ("animals", "animals/arctic/animals", "invalid-name", "cannot be moved into itself"),
        ("animals", "Plants", "name-in-use", "is already a folder"),
        ("animals", "fox", "name-in-use", "is already a model"),
        ("animals", "fox/animals", "invalid-name", "a model cannot hold others"),
        ("animals", "../animals", "invalid-name", "cannot name a model or a folder"),
    ],
)
def test_a_folder_that_cannot_be_moved_is_left_as_it_is(name: str, new_name: str, reason: str, named: str) -> None:
    make_model("animals/arctic/bear")
    make_model("fox")
    lib.create_folder("plants")
    before = lib.list_3d_models()

    with pytest.raises(Modeling3dError) as failure:
        lib.move_folder(name, new_name)

    assert failure.value.reason == reason
    assert named in str(failure.value)
    assert lib.list_3d_models() == before


def test_a_run_working_on_a_model_keeps_the_folder_it_is_in_where_it_is() -> None:
    make_model("animals/bear", runs=[run_record(status="running", pid=os.getpid())])
    make_model("animals/fox")

    with pytest.raises(Modeling3dError) as moving:
        lib.move_folder("animals", "zoo")
    with pytest.raises(Modeling3dError) as deleting:
        lib.delete_folder("animals")

    for failure in (moving, deleting):
        assert (failure.value.reason, failure.value.model) == ("model-busy", "animals/bear")
    assert sorted(model.name for model in lib.list_3d_models().models) == ["animals/bear", "animals/fox"]


def test_deleting_a_folder_deletes_its_models_and_leaves_any_other_file(working_directory: Path) -> None:
    root = working_directory / ".modeling-3d"
    make_model("animals/arctic/bear")
    make_model("animals/fox")
    make_model("cub")
    (root / "animals" / "notes.txt").write_text("", encoding="utf-8")
    (root / "animals" / "arctic" / "Thumbs.db").write_text("", encoding="utf-8")

    left = lib.delete_folder("animals")
    listing = lib.list_3d_models()
    (root / "animals" / "notes.txt").unlink()
    again = lib.delete_folder("animals")

    assert left == ["animals/notes.txt"]
    assert ([model.name for model in listing.models], listing.folders) == (["cub"], ["animals"])
    assert (again, lib.list_3d_models().folders) == ([], [])


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
@pytest.mark.parametrize("ignores", [GITIGNORE.read_text(encoding="utf-8"), EARLIER_GITIGNORE], ids=["now", "earlier"])
def test_a_model_opted_in_to_being_committed_stays_so_with_only_its_sources_as_it_and_its_folder_move(
    working_directory: Path, ignores: str
) -> None:
    root = working_directory / ".modeling-3d"
    make_model("bear")
    make_model("animals/fox")
    make_model("animals/cub")
    lib.create_folder("zoo/north")
    (root / ".gitignore").write_text(f"{ignores}!/bear/\n", encoding="utf-8")
    subprocess.run(["git", "init", "--quiet"], cwd=working_directory, check=True)

    def committed() -> list[str]:
        listed = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard", ".modeling-3d"],
            cwd=working_directory,
            check=True,
            capture_output=True,
            text=True,
        )
        return [path.removeprefix(".modeling-3d/") for path in listed.stdout.splitlines()]

    at_the_top = committed()
    lib.rename_3d_model("bear", "zoo/north/bear")
    placed = committed()
    lib.create_folder("animals/arctic")
    with (root / ".gitignore").open("a", encoding="utf-8") as file:
        file.write("!/animals/fox/\n")
    opted_in = committed()
    lib.move_folder("animals", "zoo/animals")
    moved = committed()
    lib.rename_3d_model("zoo/north/bear", "bear")
    lib.delete_folder("zoo")

    assert at_the_top == [".gitignore", "bear/model.json", "bear/model.py"]
    assert placed == [".gitignore", "zoo/north/bear/model.json", "zoo/north/bear/model.py"]
    assert opted_in == [".gitignore", "animals/fox/model.json", "animals/fox/model.py", *placed[1:]]
    assert moved == [".gitignore", "zoo/animals/fox/model.json", "zoo/animals/fox/model.py", *placed[1:]]
    assert committed() == at_the_top
    assert "zoo" not in (root / ".gitignore").read_text(encoding="utf-8")


def test_the_cli_makes_moves_and_deletes_folders_printing_their_names_and_what_is_left() -> None:
    made = runner.invoke(app, ["create-folder", "--name", "animals"])
    make_model("animals/bear")
    moved = runner.invoke(app, ["move-folder", "--name", "animals", "--new-name", "zoo"])
    Path(".modeling-3d/zoo/notes.txt").write_text("", encoding="utf-8")
    left = runner.invoke(app, ["delete-folder", "--name", "zoo"])
    again = runner.invoke(app, ["create-folder", "--name", "Zoo"])

    assert (made.stdout, moved.stdout, left.stdout) == ("animals\n", "zoo\n", "zoo/notes.txt\n")
    assert made.exit_code == moved.exit_code == left.exit_code == 0
    assert again.exit_code == 1
    assert "is already a folder" in str(again.exception)
