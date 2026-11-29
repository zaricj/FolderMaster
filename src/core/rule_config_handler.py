import json
import os
import tempfile
from pathlib import Path

DEFAULT_RULES_FILE = Path(__file__).resolve().parents[1] / "rules" / "rules.json"


class RuleConfigHandler:
    """Loads and persists organisation rules: {name: {"extensions": [...], "folder": str}}."""

    def __init__(self, config_file: str | Path = DEFAULT_RULES_FILE):
        self.config_file = Path(config_file)
        self.data = self.load_config()

    def load_config(self) -> dict[str, dict]:
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                # A valid but empty JSON file ({}) falls back to the default configuration
                if isinstance(data, dict) and data:
                    return data
            except (OSError, json.JSONDecodeError):
                print(f"Warning: {self.config_file} is corrupted or invalid. Using default configuration.")
        return self.get_default_config()

    def get_default_config(self) -> dict[str, dict]:
        return {"Default": {"extensions": [".*"], "folder": ""}}

    def save_config(self) -> None:
        """Atomic write: a crash mid-save can never leave a truncated rules file behind."""
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.config_file.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=4, ensure_ascii=False)
            os.replace(tmp, self.config_file)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def add_custom_rule(self, name: str, extensions: list[str], folder: str = "") -> None:
        """Adds or updates a rule."""
        self.data[name] = {"extensions": extensions, "folder": folder}
        self.save_config()

    def get_custom_rule(self, name: str) -> dict:
        return self.data.get(name, {})

    def remove_custom_rule(self, name: str) -> None:
        if name in self.data:
            del self.data[name]
            self.save_config()
