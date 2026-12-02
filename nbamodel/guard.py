"""Stop a board build when an input the game numbers depend on can't be loaded.

Why (Dec 1, 2026, from the football boards): a build that carries on without an input publishes
numbers that look normal and are wrong. Ryan's rule: a stale but correct board beats a fresh one
built without an input. The downloads here already retry four times and fall back to the last
saved copy (data._get), so a step that still fails has neither a download nor a saved copy, or has
hit an error.

    required(load, what, season_under_way, fallback)

runs `load`. If it raises and the season is under way (games have been played, so the input has
existed), BuildStop is raised: the pipeline exits non-zero, the Action step fails, nothing is
committed and the last board stays live. Before the season's first games the step falls back as it
always has, with a line in the log.
"""
from __future__ import annotations


class BuildStop(RuntimeError):
    """An input the game numbers depend on could not be loaded: stop, keep the last board."""


def required(load, what: str, season_under_way: bool, fallback):
    try:
        return load()
    except Exception as e:  # noqa: BLE001
        if season_under_way:
            raise BuildStop(f"{what} failed ({e!r})") from e
        print(f"{what} failed:", repr(e))
        return fallback


def stop_message(exc: BuildStop, board: str) -> str:
    return f"Build stopped: {exc}. The {board} board was not rebuilt; the last one stays live."
