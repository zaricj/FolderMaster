import json
import os
import tempfile
from pathlib import Path

DEFAULT_RULES_FILE = Path(__file__).resolve().parents[1] / "rules" / "rules.json"


class RuleConfigHandler:
    """Loads and persists organisation rules: {name: {"extensions": [...], "folder": str}}.

    ``config_file`` is the user's writable rules file. When it doesn't exist yet (first run),
    rules are seeded from ``defaults_file`` (the read-only rules.json shipped with the app),
    and the first save writes them to ``config_file``. Saves never touch ``defaults_file``.
    """

    def __init__(self, config_file: str | Path = DEFAULT_RULES_FILE,
                 defaults_file: str | Path | None = DEFAULT_RULES_FILE):
        self.config_file = Path(config_file)
        self.defaults_file = Path(defaults_file) if defaults_file else None
        self.data = self.load_config()

    def load_config(self) -> dict[str, dict]:
        for path in (self.config_file, self.defaults_file):
            if path is None or not path.exists():
                continue
            data = self._read(path)
            if data is not None:
                return data
        return self.get_default_config()

    @staticmethod
    def _read(path: Path) -> dict[str, dict] | None:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            print(f"Warning: {path} is corrupted or invalid. Ignoring it.")
            return None
        # A valid but empty JSON file ({}) falls through to the next source
        return data if isinstance(data, dict) and data else None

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
        previous = dict(self.data)
        self.data[name] = {"extensions": extensions, "folder": folder}
        try:
            self.save_config()
        except BaseException:
            self.data = previous  # keep memory in sync with what is actually on disk
            raise

    def get_custom_rule(self, name: str) -> dict:
        return self.data.get(name, {})

    def remove_custom_rule(self, name: str) -> None:
        if name in self.data:
            previous = dict(self.data)
            del self.data[name]
            try:
                self.save_config()
            except BaseException:
                self.data = previous
                raise
