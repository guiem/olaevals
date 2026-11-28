"""Read pinned runtime assets without accessing historical source archives."""

from contextlib import contextmanager
import hashlib
from importlib.resources import as_file, files
import json

LANGUAGES = ("es", "ca", "eu", "gl")


def _checked_asset(name):
    assets = files("political_affinity").joinpath("data")
    manifest = json.loads(assets.joinpath("manifest.json").read_text(encoding="utf-8"))
    asset = assets.joinpath(name)
    if hashlib.sha256(asset.read_bytes()).hexdigest() != manifest["sha256"][name]:
        raise ValueError(f"Runtime asset checksum mismatch: {name}")
    return asset


@contextmanager
def questionnaire_path(language: str):
    """Materialize a packaged JSONL path for Inspect's native reader."""
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language: {language!r}")
    with as_file(_checked_asset(f"questions_{language}.jsonl")) as path:
        yield path


def load_instrument() -> dict:
    """Load only the prepared party positions and compass data needed for scoring."""
    return json.loads(_checked_asset("scoring.json").read_text(encoding="utf-8"))
