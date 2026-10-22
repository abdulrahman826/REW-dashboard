"""Owner-only backups: list, create (integrity-checked, then prune) and download. Restore is offline only (D-14)."""
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from rinaaz import backup
from rinaaz import services as svc
from rinaaz.api.deps import DB, Owner

router = APIRouter()
log = logging.getLogger("rinaaz.backups")


def _folder(request: Request) -> Path:
    folder = request.app.state.options.get("backup_dir")
    if folder is None:
        raise HTTPException(503, "backups not configured")
    return Path(folder)


@router.get("/backups")
def list_backups(request: Request, user: Owner):
    return [i.as_dict() for i in backup.list_backups(_folder(request))]


@router.post("/backups", status_code=201)
def create_backup(request: Request, user: Owner, s: DB):
    folder, opts = _folder(request), request.app.state.options
    if opts.get("db_path") is None:
        raise HTTPException(503, "backups not configured")
    copy_error = None
    try:
        info = backup.create_backup(opts["db_path"], folder, opts.get("backup_copy_dir"))
    except backup.BackupCopyError as e:
        info, copy_error = e.info, "the copy to the second folder failed"
        log.error("backup copy failed: %s", e)
    except backup.BackupError as e:
        log.error("backup failed: %s", e)                       # the reason stays in the log, not in the response
        raise HTTPException(500, "backup failed") from None
    try:
        backup.prune(folder)
    except OSError as e:
        log.error("backup prune failed: %s", e)
    svc.audit(s, user, "backup", 0, "create", after={"name": info.name, "size_bytes": info.size_bytes})
    return {**info.as_dict(), **({"copy_error": copy_error} if copy_error else {})}


@router.get("/backups/{backup_name}/download")
def download_backup(backup_name: str, request: Request, user: Owner, s: DB):
    folder = _folder(request)
    path = folder / backup_name
    if not backup.NAME_RE.fullmatch(backup_name) or not path.is_file():
        raise HTTPException(404, "backup not found")
    svc.audit(s, user, "backup", 0, "download", after={"name": backup_name})
    return FileResponse(path, media_type="application/octet-stream", filename=backup_name,
                        headers={"Cache-Control": "no-store"})
