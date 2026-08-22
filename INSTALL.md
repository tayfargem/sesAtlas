# Quick install guide

Requires Git and Python 3.11 or 3.12.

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
