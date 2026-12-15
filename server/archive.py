import os

import timeline

DIR = ".archive"


class ArchiveError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def valid(name):
    return isinstance(name, str) and name.endswith(".html") and name != "index.html" and "/" not in name and not name.startswith(".") and len(name) < 200


def listing(folder):
    out = []
    try:
        for e in os.scandir(os.path.join(folder, DIR)):
            if e.is_file() and valid(e.name):
                out.append({"name": e.name, "mtime": int(e.stat().st_mtime * 1000)})
    except OSError:
        pass
    return sorted(out, key=lambda x: x["name"])


def move(folder, names, restore=False):
    if not isinstance(names, list) or not names or len(names) > 100 or not all(valid(n) for n in names):
        raise ArchiveError(400, "names は html のファイル名の配列です")
    src = os.path.join(folder, DIR) if restore else folder
    dst = folder if restore else os.path.join(folder, DIR)
    if not restore:
        linked = {f for i in timeline.load(folder)["items"] for f in [*i.get("files", []), *[n for names in (i.get("evidence") or {}).values() for n in names]]}
        busy = [n for n in names if n in linked]
        if busy:
            raise ArchiveError(409, f"手順に紐づいているため、アーカイブできません: {', '.join(busy)}")
    for n in names:
        if not os.path.isfile(os.path.join(src, n)):
            raise ArchiveError(404, f"{n} がありません")
        if os.path.exists(os.path.join(dst, n)):
            raise ArchiveError(409, f"{n} は移し先にすでにあります")
    os.makedirs(dst, exist_ok=True)
    for n in names:
        os.rename(os.path.join(src, n), os.path.join(dst, n))
    return len(names)
