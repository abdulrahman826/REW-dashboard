"""A backup after the day's changes, without anyone having to remember.

After a successful write, if the newest backup is older than `min_age_hours`, a backup is made in the background (the
same verified, consistent copy as the Backups page, copied to the second folder too, then pruned: the retention rule keeps
only the newest backup of each day, so this adds no clutter). It never delays the request that triggered it and never raises:
a failure is logged and shown in the Health panel. Off unless the production wiring turns it on."""
import logging
import threading
import time
from datetime import datetime, timezone

from rinaaz import backup

log = logging.getLogger("rinaaz.autobackup")


class AutoBackup:
    def __init__(self, options: dict, min_age_hours: float = 4.0, check_every_seconds: float = 300.0, clock=time.monotonic):
        self.options, self.min_age, self.every, self.clock = options, min_age_hours, check_every_seconds, clock
        self.status: dict = {"enabled": True, "at": None, "error": None}
        self._last_check = -1e18
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def after_write(self) -> None:
        """Called after every successful write request: cheap unless a backup is due."""
        now = self.clock()
        if now - self._last_check < self.every or not self.options.get("db_path") or not self.options.get("backup_dir"):
            return
        self._last_check = now
        if self._lock.locked():
            return
        self._thread = threading.Thread(target=self.run, name="auto-backup", daemon=True)
        self._thread.start()

    def due(self) -> bool:
        found = backup.list_backups(self.options["backup_dir"])
        if not found:
            return True
        made = datetime.strptime(found[0].created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - made).total_seconds() >= self.min_age * 3600

    def run(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            if not self.due():
                return
            try:
                info = backup.create_backup(self.options["db_path"], self.options["backup_dir"], self.options.get("backup_copy_dir"))
                error = None
            except backup.BackupCopyError as e:                      # the primary backup exists; the second copy failed
                info, error = e.info, "the copy to the second folder failed"
                log.error("automatic backup copy failed: %s", e)
            except Exception as e:                                   # noqa: BLE001 - never let a backup problem reach the user's request
                log.error("automatic backup failed: %s", e)
                self.status = {**self.status, "error": "the backup failed"}
                return
            try:
                backup.prune(self.options["backup_dir"])
            except OSError as e:
                log.error("automatic backup prune failed: %s", e)
            self.status = {"enabled": True, "at": info.created_at, "error": error}
            log.info("automatic backup %s", info.name)
        finally:
            self._lock.release()
