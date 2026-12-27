"""Shared data structures and report formatting helpers for 3D model checks."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.detail import Detail, Unwrapped
from modeling_3d.capabilities.create_3d_model.check.glb import Node, Scene, Vector
from modeling_3d.capabilities.create_3d_model.check.palette import Palette
from modeling_3d.capabilities.create_3d_model.record import REPORT
from modeling_3d.schemas import CheckName, CheckResult

CHECKS = REPORT.parent
RAY_DIRECTIONS = 64
POSE_SIZE = 320


@dataclass
class ModelData:
    """The model as the checks measure it."""

    target: Path
    scene: Scene
    max_triangles: int | None
    max_draw_calls: int | None
    screen_size: tuple[int, int] | None
    low: Vector
    high: Vector
    references: list[Path]

    @property
    def longest(self) -> float:
        return max(high - low for low, high in zip(self.low, self.high, strict=True))


@dataclass
class Measured:
    """What the library measured, and what it asks Blender to."""

    model: ModelData
    sha256: str
    names: list[CheckName]
    results: dict[CheckName, CheckResult]
    motions: list[dict[str, Any]] = field(default_factory=list)
    palette: Palette | None = None
    detail: Detail | None = None
    unwraps: list[tuple[Node, Unwrapped]] = field(default_factory=list)
    blender: list[CheckName] = field(default_factory=list)


def no_size(model: ModelData, which: str) -> str | None:
    """Why a check that measures at a size on screen cannot, if it cannot."""
    if model.screen_size is None:
        return f"No screen size budget, so no {which} size on screen to measure at."
    if model.longest == 0:
        return "The model has no size."
    return None


def skipped(name: CheckName, why: str) -> CheckResult:
    return CheckResult(name=name, summary=why, skipped=True)


def against(total: int, budget: int | None, noun: str) -> str:
    if budget is None:
        return f"with no {noun} budget"
    if total <= budget:
        return f"{budget - total} under the budget of {budget}"
    return f"{total - budget} over the budget of {budget}"


def count(total: int, noun: str, plural: str | None = None) -> str:
    return f"{total} {noun if total == 1 else plural or noun + 's'}"


def share(part: float, whole: float) -> str:
    ratio = part / whole if whole else 0.0
    return "under 1%" if 0 < ratio < 0.01 else f"{ratio:.0%}"


def listed(items: list[str]) -> str:
    if len(items) < 3:
        return " and ".join(items)
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def point(coordinates: Any) -> str:
    # Rounded before it is written, so a value a hair under 0 reads as 0.000 rather than -0.000.
    return "(" + ", ".join(f"{round(float(value), 3) + 0.0:.3f}" for value in coordinates) + ")"
