"""Prompt loader: reads versioned markdown prompt templates from this directory."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

PROMPTS_DIR = Path(__file__).parent


@dataclass
class Prompt:
    name: str
    version: str
    inputs: list[str]
    template: str

    def render(self, **kwargs: str) -> str:
        """Replace {{key}} placeholders with the provided values."""
        text = self.template
        for key, val in kwargs.items():
            text = text.replace("{{" + key + "}}", val)
        return text


def load_prompt(filename: str) -> Prompt:
    """Load a prompt from a versioned markdown file in the prompts directory."""
    path = PROMPTS_DIR / filename
    content = path.read_text()

    # Parse optional YAML front matter delimited by ---
    name = filename.replace(".md", "")
    version = "v1"
    inputs: list[str] = []
    template = content

    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            front_matter = content[3:end].strip()
            try:
                meta = yaml.safe_load(front_matter) or {}
                name = meta.get("name", name)
                version = meta.get("version", version)
                inputs = meta.get("inputs", inputs)
            except yaml.YAMLError:
                pass
            template = content[end + 3 :].strip()

    return Prompt(name=name, version=version, inputs=inputs, template=template)
