"""Read-only Windows activity evidence search.

This module only reads available Windows event logs. Event 4663 is useful for
file access only when Object Access auditing/SACLs were configured beforehand;
4688 records process creation, not proof that a document was opened.
"""
from __future__ import annotations
import json
import os
import subprocess
from datetime import datetime, timedelta

OFFICE_HINTS = ("winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe", "onenote.exe",
                "acrord32.exe", "acrobat.exe", "soffice.exe")


def search_windows_activity(query="", days=30, max_events=5000):
    if os.name != "nt":
        raise RuntimeError("Пошук у журналах Windows доступний лише у Windows 10/11.")
    # Fixed PowerShell script; user query is filtered in Python, never interpolated.
    script = r'''
$ErrorActionPreference = 'SilentlyContinue'
$since = (Get-Date).AddDays(-[int]$env:DCC_DAYS)
$ids = @(4663, 4688, 4656)
$events = Get-WinEvent -FilterHashtable @{LogName='Security'; Id=$ids; StartTime=$since} -MaxEvents ([int]$env:DCC_MAX)
$out = foreach ($e in $events) {
  [pscustomobject]@{ Time=$e.TimeCreated.ToString('o'); Id=$e.Id; Provider=$e.ProviderName; Machine=$e.MachineName; Message=$e.Message }
}
ConvertTo-Json -InputObject @($out) -Depth 3 -Compress
'''
    env = os.environ.copy()
    env["DCC_DAYS"] = str(max(1, min(int(days), 3650)))
    env["DCC_MAX"] = str(max(100, min(int(max_events), 20000)))
    encoded = __import__('base64').b64encode(script.encode('utf-16le')).decode('ascii')
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env
    )
    if proc.returncode and not proc.stdout.strip():
        detail = (proc.stderr or "Немає доступу до журналу Security.").strip()
        raise RuntimeError(detail[:1200])
    raw = json.loads(proc.stdout.strip() or "[]")
    if isinstance(raw, dict):
        raw = [raw]
    needle = (query or "").casefold().strip()
    rows = []
    for item in raw:
        msg = item.get("Message") or ""
        low = msg.casefold()
        if needle and needle not in low:
            continue
        # 4663 may contain Object Name and Process Name; 4688 is process start only.
        path = ""
        app = ""
        user = ""
        for line in msg.splitlines():
            label, sep, value = line.partition(":")
            if not sep:
                continue
            key = label.strip().casefold()
            value = value.strip()
            if key in ("object name", "ім'я об'єкта", "objectname"):
                path = value
            elif key in ("process name", "ім'я процесу", "processname", "new process name"):
                app = value
            elif key in ("subjectusername", "account name", "ім'я облікового запису") and not user:
                user = value
        eid = int(item.get("Id", 0))
        office = any(x in (app + " " + msg).casefold() for x in OFFICE_HINTS)
        rows.append({
            "time": item.get("Time", ""), "event_id": eid,
            "user": user, "application": app or ("Office/Adobe process" if office else "—"),
            "path": path, "provider": item.get("Provider", "Security"),
            "meaning": "Доступ до об'єкта (аудит)" if eid == 4663 else
                       "Відкриття/доступ до об'єкта (запит аудиту)" if eid == 4656 else
                       "Запуск процесу — не підтверджує відкриття документа",
            "confidence": "Подія доступу" if eid == 4663 else "Непрямий слід"
        })
    return rows
