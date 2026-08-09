import argparse

from speaker_recognition.config import load_config
from speaker_recognition.pipeline import create_services


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/application.yaml")
    args = parser.parse_args()
    runtime = create_services(load_config(args.config))
    try:
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        runtime.search.rebuild(profiles, runtime.repository.catalog_revision)
        print(f"Rebuilt {len(profiles)} vectors for {runtime.embedder.model_key}")
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
