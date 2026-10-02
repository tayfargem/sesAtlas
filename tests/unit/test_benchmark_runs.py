from pathlib import Path
from typing import Any

from sa_app.api.benchmark_runs import list_benchmark_datasets


class _StubSources:
    def __init__(self, sources: list[dict[str, Any]]) -> None:
        self._sources = sources

    def list(self) -> list[dict[str, Any]]:
        return self._sources


def test_list_benchmark_datasets_skips_missing_folder(tmp_path: Path) -> None:
    """A registered folder that no longer exists must not break the listing."""
    missing = tmp_path / "rec"
    stub = _StubSources(
        [
            {
                "id": "gone",
                "name": "Gone",
                "path": str(missing),
                "sourceType": "folder",
                "enabled": True,
            }
        ]
    )
    datasets = list_benchmark_datasets(stub)["datasets"]
    assert not any(dataset.get("dataSourceId") == "gone" for dataset in datasets)
