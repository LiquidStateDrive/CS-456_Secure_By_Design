# CS-456 Secure-by-Design — To-Do List App

## Usage

### Running the app

1. Activate Python venv using the instructions below
2. Run the app with `python3 todo.py` (replace `python3` with just `python` on windows)
3. Open in browser at `localhost:8000`

### Example Accounts [username password]

Admin:
- admin VerySecurePassword

Users:
- RockToucher ILoveRocks
- TeaLover wh1te$starwb3rry$basil$tea

### Admin notes

#### Admin capabilities
- Create and delete user accounts
- View private user profiles

#### Admin account creation
New admin accounts through the command line with
``` bash
python3 todo.py --create-admin
```
or 
``` bash
python3 todo.py --grant-admin <username>
```
or though the admin page for an existing admin account.
## Python & SQLite Setup

Because `.venv/` contains OS-specific binaries and symlinks, it is excluded in `.gitignore`. Each developer creates their own local `.venv/` using the setup script for their operating system.

---

### Windows

#### Option A: PowerShell (Recommended)

From the repository root:

```powershell
.\scripts\setup_venv.ps1
```

> If PowerShell blocks script execution, allow local scripts for the current session:
>
> ```powershell
> Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
> .\scripts\setup_venv.ps1
> ```

Activate the virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

#### Option B: Command Prompt (`cmd.exe`)

From the repository root:

```bat
scripts\setup_venv.bat
```

Activate the virtual environment:

```bat
.venv\Scripts\activate.bat
```

#### Manual Windows Setup (if not using a script)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

---

### macOS

From the repository root:

```bash
./scripts/setup_venv.sh
```

Activate the virtual environment:

```bash
source .venv/bin/activate
```

#### Manual macOS Setup (if not using the script)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

> If `python3` is missing or lacks `sqlite3`, install Python via Homebrew: `brew install python`.

---

### Linux

From the repository root:

```bash
./scripts/setup_venv.sh
```

Activate the virtual environment:

```bash
source .venv/bin/activate
```

#### Manual Linux Setup (if not using the script)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

> **Debian / Ubuntu note:** If `python3 -m venv .venv` reports that `ensurepip` is unavailable, install the distro `venv` package first:
>
> ```bash
> sudo apt update && sudo apt install -y python3-venv
> ```
>
> (If no third-party packages are listed in `requirements.txt` yet, `./scripts/setup_venv.sh` will automatically fall back to `--without-pip` so you can still create `.venv` and use `sqlite3`.)

### Verifying SQLite & Managing Dependencies

Once your `.venv` is activated, verify Python and `sqlite3`:

```bash
python -c "import sqlite3; print(sqlite3.sqlite_version)"
```

Deactivate the virtual environment when finished:

```bash
deactivate
```

When adding third-party packages later, list them in both `requirements.txt` and `pyproject.toml`, then re-run your platform's setup script (or `python -m pip install -r requirements.txt`).
