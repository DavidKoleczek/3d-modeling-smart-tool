"""Workspace-scoped app state: pins, reference library, last folder, and remembered AI model choices."""

from collections.abc import Callable, Mapping
from pathlib import Path
import threading
from typing import Any

from modeling_3d.capabilities.app.pins import (
    app_state_path,
    check_pins,
    clear_unpinned,
    keep,
    list_folder,
    read_app_state,
    remember,
    used_here,
    write_app_state,
)
from modeling_3d.capabilities.app.uploads import staged
from modeling_3d.schemas import (
    MODELS_FOLDER,
    AppIntelligence,
    AppLibrary,
    AppPins,
    AppState,
    DefaultPrompt,
    IntelligenceChoice,
    IntelligenceModels,
    Modeling3dError,
    ModelListing,
    ModelMode,
    ReferenceFolderPage,
)


class AppStateStore:
    """Reads and atomically updates per-workspace app state (pins, used references, folders, and model picks)."""

    def __init__(
        self,
        list_models: Callable[[Path], ModelListing],
        list_intelligence: Callable[[], IntelligenceModels],
        default_prompts: Mapping[ModelMode, DefaultPrompt],
        lock: threading.Lock,
    ) -> None:
        self._list_models = list_models
        self._list_intelligence = list_intelligence
        self._default_prompts = dict(default_prompts)
        self._lock = lock

    def state(self, models: Path) -> AppState:
        """What the person pinned, picked, and used in `models`; empty when never written or unreadable."""
        return read_app_state(models) or AppState()

    def update(self, change: Callable[[AppState], dict[str, Any]], models: Path) -> None:
        """Change what the app remembers in `models`, serialized under the shared lock."""
        with self._lock:
            current = self.state(models)
            try:
                write_app_state(models, current.model_copy(update=change(current)))
            except OSError as error:
                raise Modeling3dError(
                    f"Could not save what the app remembers to {app_state_path(models)}: {error}. Check that the "
                    "folder can be written."
                ) from None

    def library(self, workspace: Path) -> AppLibrary:
        current = self.state(workspace / MODELS_FOLDER)
        return AppLibrary(
            **dict(current.pins),
            used=used_here(current.used, self._list_models(workspace).models),
            last_prompt=current.last_prompt,
            closed_folders=current.closed_folders,
            default_prompts=self._default_prompts,
        )

    def pinned_folder(self, path: Path, after: str | None, models: Path) -> ReferenceFolderPage:
        pinned = [folder.path for folder in self.state(models).pins.folders if folder.shows == "files"]
        if path not in pinned:
            raise Modeling3dError(
                f"{path} is not a folder pinned to show its files. Those pinned so are: "
                f"{', '.join(str(folder) for folder in pinned) or 'none'}."
            )
        return list_folder(path, after)

    def save_pins(self, pins: dict[str, Any], models: Path) -> AppPins:
        checked = check_pins(pins)
        self.update(lambda _: {"pins": checked}, models)
        clear_unpinned(models, checked)
        return checked

    def keep_upload(self, upload: str, models: Path) -> Path:
        return keep(staged(upload), models)

    def last_folder(self, models: Path) -> Path:
        folder = self.state(models).last_folder
        return folder if folder is not None and folder.is_dir() else Path.home()

    def remember_used(self, sources: list[Path], models: Path) -> None:
        if sources:
            self.update(lambda current: {"used": remember(current.used, sources)}, models)

    def intelligence(self, models: Path) -> AppIntelligence:
        options = self._list_intelligence()
        offered = {
            mode: choice
            for mode, choice in self.state(models).last_intelligence.items()
            if any(
                model.id == choice.model and choice.reasoning_effort in model.reasoning_efforts
                for model in options.models
            )
        }
        return AppIntelligence(models=options.models, defaults=options.defaults, chosen=offered)

    def choose_intelligence(self, mode: ModelMode, model: str, reasoning_effort: str, models: Path) -> AppIntelligence:
        options = self._list_intelligence()
        picked = next((candidate for candidate in options.models if candidate.id == model), None)
        if picked is None:
            known = ", ".join(candidate.id for candidate in options.models) or "none"
            raise Modeling3dError(
                f"{model!r} is not a model the app offers. It offers: {known}.", "no-such-intelligence-model"
            )
        effort = next((candidate for candidate in picked.reasoning_efforts if candidate == reasoning_effort), None)
        if effort is None:
            raise Modeling3dError(
                f"{reasoning_effort!r} is not a reasoning effort {picked.id} takes. Pass one of: "
                f"{', '.join(picked.reasoning_efforts)}.",
                "bad-reasoning-effort",
            )
        choice = IntelligenceChoice(agent_provider=picked.agent_provider, model=picked.id, reasoning_effort=effort)
        self.update(lambda current: {"last_intelligence": {**current.last_intelligence, mode: choice}}, models)
        return self.intelligence(models)
