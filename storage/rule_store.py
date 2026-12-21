import logging
from collections.abc import Callable, Iterable
from pathlib import Path
from uuid import uuid4

from events.rule import Rule
from storage.file_manager import FileManager

logger = logging.getLogger(__name__)


class RuleStore:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._rejected = []
        self._load_failed = False

    @staticmethod
    def _parse_rule(data):
        if not isinstance(data, dict):
            raise TypeError("Rule must be a JSON object")
        for key in ("triggers", "conditions", "actions"):
            if key == "conditions" and key not in data:
                continue
            if not isinstance(data[key], list):
                raise TypeError(f"{key} must be a JSON array")
            if not all(isinstance(item, dict) for item in data[key]):
                raise TypeError(f"{key} must contain JSON objects")
        return Rule.from_dict(data)

    def load_rules(self, *, validate: Callable | None = None) -> list[Rule]:
        try:
            data = FileManager.load_json(self._path)
            if not isinstance(data, list):
                raise ValueError("Rule file must contain a JSON array")
        except (OSError, ValueError, UnicodeError):
            self._load_failed = True
            raise

        rules = []
        rejected = []
        names = set()
        for index, item in enumerate(data, 1):
            try:
                rule = self._parse_rule(item)
                if validate is not None:
                    rule = validate(rule, existing_names=names)
                    names.add(rule.name)
                rules.append(rule)
            except (ValueError, TypeError, KeyError) as exc:
                name = item.get("name") if isinstance(item, dict) else None
                logger.error("Skipping rule #%s (%r): %s", index, name, exc)
                rejected.append(item)

        self._rejected = rejected
        self._load_failed = False
        logger.info("Loaded %s rules; skipped %s", len(rules), len(rejected))
        return rules

    def save_rules(self, rules: Iterable[Rule]):
        if self._load_failed:
            raise ValueError("Cannot overwrite a rule file that failed to load; fix it and reload first")
        data = [rule.to_dict() for rule in rules]
        if self._rejected:
            backup = self._path.with_name(
                f"{self._path.stem}.rejected-{uuid4().hex[:12]}.json"
            )
            FileManager.save_json(backup, self._rejected)
            logger.warning("Preserved %s rejected rules in %s", len(self._rejected), backup)
        FileManager.save_json(self._path, data)
        self._rejected = []
        logger.info("Saved %s rules", len(data))
