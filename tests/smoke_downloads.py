"""Живой прогон: новый файл в Загрузках и поиск вне четырёх корней."""
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skills.downloads import downloads_dir, poll_once, snapshot
from skills.files import _is_allowed, search_files


def main() -> None:
    dl = downloads_dir()
    dl.mkdir(parents=True, exist_ok=True)
    snapshot(dl)
    dname = f"jarvis_dl_live_{uuid.uuid4().hex[:8]}.txt"
    dpath = dl / dname
    dpath.write_text("fake download", encoding="utf-8")
    fresh = poll_once(dl)
    print("DOWNLOADS dir", dl)
    print("NEW", [x["name"] for x in fresh])
    if not any(x["name"] == dname for x in fresh):
        raise SystemExit("новый файл в Загрузках не попал в вотчер")
    print("WATCH ok", dpath)

    sname = f"jarvis_find_live_{uuid.uuid4().hex[:8]}.txt"
    spath = Path.home() / sname
    spath.write_text("outside four roots", encoding="utf-8")
    try:
        if _is_allowed(spath):
            raise SystemExit(f"ожидал вне четырёх корней: {spath}")
        hits, notes, timed = search_files(sname, content=False)
        print("SEARCH hits", [str(p) for p in hits], "notes", notes, "timeout", timed)
        if not any(p.resolve() == spath.resolve() for p in hits):
            raise SystemExit("поиск по имени не нашёл файл в профиле")
        print("SEARCH ok", spath)
    finally:
        dpath.unlink(missing_ok=True)
        spath.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
