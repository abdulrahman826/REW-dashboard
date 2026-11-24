"""What the owner must know to feel safe: is there a recent verified backup, is the second copy being made, is there room on
the disk, is the database in a risky place. Read-only; never touches the database."""
import shutil
from datetime import datetime, timezone
from pathlib import Path

from rinaaz import backup

STALE_HOURS, VERY_STALE_HOURS = 36, 72                     # a nightly backup is at most ~24 h old; allow a missed night
LOW_DISK_MB, VERY_LOW_DISK_MB = 1024, 200


def _hours(iso: str, now: datetime) -> float:
    return (now - datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600


def check(options: dict, auto_status: dict | None = None, now: datetime | None = None) -> dict:
    """`options` is app.state.options (db_path, backup_dir, backup_copy_dir). Returns the facts and a list of problems,
    each with a level ('warn' or 'danger') and a message in plain words."""
    now = now or datetime.now(timezone.utc)
    problems: list[dict] = []

    def problem(level: str, code: str, message: str) -> None:
        problems.append({"level": level, "code": code, "message": message})

    db_path = Path(options["db_path"]) if options.get("db_path") else None
    folder = Path(options["backup_dir"]) if options.get("backup_dir") else None
    copy_dir = Path(options["backup_copy_dir"]) if options.get("backup_copy_dir") else None

    newest = None
    count = 0
    if folder is None:
        problem("danger", "no_backup_folder", "Backups are not set up on this computer.")
    else:
        found = backup.list_backups(folder)
        count, newest = len(found), (found[0] if found else None)
        if newest is None:
            problem("danger", "no_backup", "There is no backup yet. Press 'Back up now' on the Backups page.")
        else:
            age = _hours(newest.created_at, now)
            if not newest.verified:
                problem("danger", "backup_unverified", "The newest backup did not pass its check. Make a new one now.")
            if age > VERY_STALE_HOURS:
                problem("danger", "backup_stale", f"The newest backup is {int(age // 24)} days old. Check that the nightly backup is installed.")
            elif age > STALE_HOURS:
                problem("warn", "backup_stale", f"The newest backup is {int(age)} hours old (a night may have been missed).")

    second = {"configured": copy_dir is not None, "folder": str(copy_dir) if copy_dir else None, "newest_present": None}
    if copy_dir is None:
        problem("warn", "no_second_copy", "No second copy of the backups is being made. A backup on the same disk does not survive a disk failure: "
                                          "add a USB drive or another disk (see the guide).")
    else:
        if not copy_dir.is_dir():
            problem("danger", "second_copy_missing", f"The second backup folder ({copy_dir}) cannot be found. Is the USB drive plugged in?")
            second["newest_present"] = False
        elif newest is not None:
            second["newest_present"] = (copy_dir / newest.name).is_file()
            if not second["newest_present"]:
                problem("warn", "second_copy_behind", "The newest backup has not been copied to the second folder yet.")

    disk = {"free_mb": None}
    where = db_path.parent if db_path and db_path.parent.exists() else None
    if where is not None:
        free_mb = shutil.disk_usage(where).free // (1024 * 1024)
        disk["free_mb"] = free_mb
        if free_mb < VERY_LOW_DISK_MB:
            problem("danger", "disk_full", f"Only {free_mb} MB are free on the disk. Free some space now, or saving will fail.")
        elif free_mb < LOW_DISK_MB:
            problem("warn", "disk_low", f"Only {free_mb} MB are free on the disk.")
    if db_path is not None and "onedrive" in str(db_path).lower():
        problem("danger", "database_in_onedrive", "The database is inside OneDrive, where syncing can corrupt it. Move it (see the guide).")

    size = db_path.stat().st_size if db_path is not None and db_path.is_file() else None
    auto = auto_status or {}
    if auto.get("error"):
        problem("warn", "auto_backup_failed", "The automatic backup after your changes failed the last time. Make a backup by hand and check the disk.")
    return {"ok": not problems, "problems": problems, "checked_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backup": {"count": count, "newest": newest.as_dict() if newest else None,
                       "newest_age_hours": None if newest is None else round(_hours(newest.created_at, now), 1)},
            "second_copy": second, "disk": disk, "database": {"size_bytes": size},
            "automatic_backup": {"enabled": bool(auto.get("enabled")), "last_at": auto.get("at"), "last_error": auto.get("error")}}
