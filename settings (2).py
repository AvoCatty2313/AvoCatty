from pathlib import Path
import os, sys

APP_NAME = "Document Control Center"
APP_DIR = Path(os.getenv("LOCALAPPDATA", Path.home())) / "DocumentControlCenter"
DB_PATH = APP_DIR / "dcc_index.sqlite3"
LOG_PATH = APP_DIR / "dcc.log"
MAX_ARCHIVE_MEMBER_MB = 250
MAX_ARCHIVE_TOTAL_MB = 2048
MAX_ARCHIVE_ENTRIES = 20000
SUPPORTED_FILES = {".pdf", ".docx", ".xlsx", ".txt", ".csv", ".rtf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
ARCHIVE_SUFFIXES = (".zip", ".rar", ".7z", ".tar", ".tar.gz", ".tgz", ".gz", ".bz2", ".xz")
APP_DIR.mkdir(parents=True, exist_ok=True)
