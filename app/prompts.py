import re
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import get_settings

PROMPTS_PATH = Path("config/prompts.yaml")


@lru_cache
def _load() -> dict:
    return yaml.safe_load(PROMPTS_PATH.read_text(encoding="utf-8"))


def active_version() -> str:
    data = _load()
    version = get_settings().prompt_version or data["active_version"]
    if version not in data["versions"]:
        raise ValueError(
            f"Prompt version '{version}' not found in {PROMPTS_PATH}. "
            f"Available: {list(data['versions'])}"
        )
    return version


def get_prompt(name: str) -> str:
    prompts = _load()["versions"][active_version()]
    if name not in prompts:
        raise KeyError(f"Prompt '{name}' is missing from version '{active_version()}'")
    return prompts[name].strip()


def render(template: str, **values) -> str:
    """Fill {placeholders} in one pass, so text that was inserted is never re-scanned."""
    return re.sub(
        r"\{(\w+)\}",
        lambda m: str(values.get(m.group(1), m.group(0))),
        template,
    )