import json
import os

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


class FileManager:

    @staticmethod
    def load_json(path: str | Path) -> Any:

        with Path(path).open(
            "r",
            encoding="utf-8"
        ) as file:
            return json.load(file)

    @staticmethod
    def save_json(path: str | Path, data: Any):

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        temporary_path = None

        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                delete=False
            ) as file:

                temporary_path = Path(file.name)

                json.dump(
                    data,
                    file,
                    indent=2,
                    ensure_ascii=False
                )

            os.replace(temporary_path, path)

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)