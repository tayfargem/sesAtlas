# Quick install guide

Requires Git and Python 3.11 or 3.12.

## System requirements

The following Linux packages must be installed before setting up SesAtlas:

| Package | Purpose |
|---|---|
| `libsndfile1` | Audio file I/O for `.wav/.flac/.ogg/.aiff` (required by Python `soundfile`) |
| `ffmpeg` | Decode of `.mp3/.m4a/.opus` input files, which libsndfile cannot read |
| `git` | Model downloads and repository version management |

On Debian/Ubuntu install them with:

```bash
sudo xargs -a system-requirements.txt apt-get install -y
```

The installer automatically checks for these packages and prints a warning if any are
missing.

## Fresh install

```bash
git clone https://github.com/toptascagri/sesAtlas.git
cd sesAtlas
python -m venv .venv
```

Activate the environment:

```bash
# macOS / Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

Install dependencies and default models:

```bash
python scripts/install_project.py
```

Start the app:

```bash
python -m uvicorn speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
```

Open `http://localhost:8000`.

## Upgrade an existing repository

From the repository folder:

```bash
git pull --ff-only
```

Activate the existing environment:

```bash
# macOS / Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

Update dependencies and models:

```bash
python scripts/install_project.py
```

Restart the app with the start command above.

## Useful options

```bash
# Skip model downloads
python scripts/install_project.py --models none

# Install runtime dependencies only
python scripts/install_project.py --without-dev

# Download every supported model
python scripts/install_project.py --models all
```
