import argparse
import hashlib
import json
import re
import shutil
import tarfile
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

BASE_URL = "https://repository.voxforge1.org/downloads/tr/Trunk/Audio/Main/16kHz_16bit/"
SESSION_PATTERN = re.compile(r"^(?P<speaker>.+?)-\d{8}-[a-z]{3}\.tgz$", re.IGNORECASE)


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href and href.lower().endswith(".tgz"):
            self.links.append(href)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path) -> None:
    temporary = destination.with_suffix(destination.suffix + ".part")
    with urllib.request.urlopen(url) as response, temporary.open("wb") as output:
        shutil.copyfileobj(response, output)
    temporary.replace(destination)


def extract_wavs(archive: Path, speaker: str, output_root: Path) -> int:
    destination = output_root / speaker
    destination.mkdir(parents=True, exist_ok=True)
    session = archive.name.removesuffix(".tgz")
    count = 0
    with tarfile.open(archive, "r:gz") as bundle:
        for member in bundle.getmembers():
            if not member.isfile() or Path(member.name).suffix.lower() != ".wav":
                continue
            source = bundle.extractfile(member)
            if source is None:
                continue
            target = destination / f"{session}_{Path(member.name).name}"
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download and group the official VoxForge Turkish corpus by speaker"
    )
    parser.add_argument("--output", default="data/raw/voxforge-turkish")
    parser.add_argument("--include-anonymous", action="store_true")
    parser.add_argument("--keep-archives", action="store_true")
    args = parser.parse_args()

    root = Path(args.output)
    archives = root / "archives"
    speakers_root = root / "by-speaker"
    archives.mkdir(parents=True, exist_ok=True)
    speakers_root.mkdir(parents=True, exist_ok=True)

    with urllib.request.urlopen(BASE_URL) as response:
        page = response.read().decode("utf-8", errors="replace")
    link_parser = LinkParser()
    link_parser.feed(page)

    selected: list[tuple[str, str]] = []
    for name in sorted(set(link_parser.links)):
        match = SESSION_PATTERN.match(Path(name).name)
        if not match:
            continue
        speaker = match.group("speaker")
        if speaker.lower() == "anonymous" and not args.include_anonymous:
            continue
        selected.append((name, speaker))

    manifest_entries = []
    total_wavs = 0
    for index, (name, speaker) in enumerate(selected, start=1):
        archive = archives / Path(name).name
        url = urllib.parse.urljoin(BASE_URL, name)
        if not archive.exists():
            print(f"[{index}/{len(selected)}] Downloading {name}", flush=True)
            download(url, archive)
        checksum = sha256(archive)
        wav_count = extract_wavs(archive, speaker, speakers_root)
        total_wavs += wav_count
        manifest_entries.append(
            {
                "speaker": speaker,
                "archive": archive.name,
                "url": url,
                "sha256": checksum,
                "wavCount": wav_count,
            }
        )
        if not args.keep_archives:
            archive.unlink()

    speakers = sorted(path.name for path in speakers_root.iterdir() if path.is_dir())
    manifest = {
        "source": BASE_URL,
        "license": "GPL-3.0-or-later",
        "anonymousIncluded": args.include_anonymous,
        "speakerCount": len(speakers),
        "wavCount": total_wavs,
        "archives": manifest_entries,
    }
    manifest_path = root / "download-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"Prepared {len(speakers)} speakers and {total_wavs} WAV files under {speakers_root}"
    )
    print(f"Wrote source URLs and SHA-256 values to {manifest_path}")


if __name__ == "__main__":
    main()
