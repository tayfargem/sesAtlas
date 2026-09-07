import argparse

from speaker_recognition.config import load_config
from speaker_recognition.pipeline import create_services


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/base.yaml")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=None,
        help="Override config key=value (dot notation)",
    )
    args, unknown = parser.parse_known_args()
    overrides: list[str] = list(getattr(args, "overrides", None) or [])
    index = 0
    while index < len(unknown):
        token = unknown[index]
        if token.startswith("--") and "." in token:
            if "=" in token:
                key, value = token[2:].split("=", 1)
                overrides.append(f"{key}={value}")
                index += 1
            else:
                if index + 1 >= len(unknown) or unknown[index + 1].startswith("--"):
                    raise SystemExit(f"Override {token} requires a value")
                overrides.append(f"{token[2:]}={unknown[index+1]}")
                index += 2
        else:
            parser.error(f"unrecognized arguments: {' '.join(unknown[index:])}")
    runtime = create_services(load_config(args.config, overrides if overrides else None))
    try:
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        references = runtime.repository.list_references(runtime.embedder.model_key)
        runtime.search.rebuild(
            profiles, runtime.repository.catalog_revision, references or None
        )
        print(
            f"Rebuilt {len(profiles)} speakers / "
            f"{len(references) if references else len(profiles)} references "
            f"for {runtime.embedder.model_key}"
        )
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
