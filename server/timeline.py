import datetime
import fcntl
import json
import os
import re

FILE = "timeline.jsonc"
LOCK = ".timeline.lock"
HEADER = "// この作業の手順書。画面と claude が、どちらも bdev-timeline か画面の操作で書き換える。直接は編集しない。\n"
STATUSES = ("todo", "doing", "done", "blocked")
KINDS = ("step", "note", "pr")
OWNERS = ("ai", "human")
EDITABLE = ("title", "body", "kind", "status", "owner", "pr", "result", "instruction", "group", "stages", "files", "watch", "evidence")
STAGE_KEYS = ("impl", "self", "rabbit", "qa", "ai", "fix")
STAGE_VALUES = ("todo", "doing", "done", "skip")
EVIDENCE_KEYS = ("impl", "rabbit", "self", "create", "ci", "ai", "fix", "ready", "approval", "merged")
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
LIMITS = {"title": 200, "body": 5000, "pr": 200, "result": 2000, "instruction": 3000, "group": 60}


class TimelineError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


def empty():
    return {"rev": 0, "seq": 0, "items": []}


def migrate(data):
    sections = data.pop("sections", None)
    items = data.get("items", [])
    if sections:
        rank = {sec["id"]: n for n, sec in enumerate(sections)}
        items = sorted(items, key=lambda i: rank.get(i.get("section"), len(rank)))
    dropped = {i["id"] for i in items if i.get("kind") == "heading"}
    items = [i for i in items if i["id"] not in dropped]
    for item in items:
        for key in ("section", "lane", "after"):
            item.pop(key, None)
    data["items"] = items
    return data


def load(folder):
    try:
        text = open(os.path.join(folder, FILE), encoding="utf-8").read()
    except FileNotFoundError:
        return empty()
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    try:
        data = json.loads(text)
    except ValueError:
        raise TimelineError(500, "timeline.jsonc を読めません")
    return migrate({**empty(), **data})


def save(folder, data):
    path = os.path.join(folder, FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(HEADER + json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def text_field(name, value):
    if not isinstance(value, str):
        raise TimelineError(400, f"{name} は文字列です")
    value = value.strip() if name in ("title", "pr", "group") else value
    if len(value) > LIMITS[name]:
        raise TimelineError(400, f"{name} が長すぎます")
    if name == "title" and not value:
        raise TimelineError(400, "title は空にできません")
    return value


def find(items, ident):
    for item in items:
        if item["id"] == ident:
            return item
    raise TimelineError(404, f"{ident} がありません")


def valid_file(name):
    return isinstance(name, str) and bool(name) and len(name) <= 200 and "/" not in name and not name.startswith(".")


def clean(data, fields):
    out = {}
    for key, value in fields.items():
        if key not in EDITABLE:
            raise TimelineError(400, f"{key} は変えられません")
        if key in LIMITS:
            out[key] = text_field(key, value)
            if key == "pr" and out[key] and not PR_URL.fullmatch(out[key]):
                raise TimelineError(400, "pr は GitHub の PR の URL です")
        elif key == "status":
            if value not in STATUSES:
                raise TimelineError(400, "status が不正です")
            out[key] = value
        elif key == "kind":
            if value not in KINDS:
                raise TimelineError(400, "kind が不正です")
            out[key] = value
        elif key == "owner":
            if value not in OWNERS:
                raise TimelineError(400, "owner が不正です")
            out[key] = value
        elif key == "stages":
            if not isinstance(value, dict) or not all(k in STAGE_KEYS and v in STAGE_VALUES for k, v in value.items()):
                raise TimelineError(400, "stages は impl self rabbit qa ai fix のキーと、todo doing done skip の値です")
            out[key] = dict(value)
        elif key == "evidence":
            if not isinstance(value, dict) or not all(k in EVIDENCE_KEYS and isinstance(v, list) and len(v) <= 10 and all(valid_file(n) for n in v) for k, v in value.items()):
                raise TimelineError(400, "evidence は、段階の名前から、作業フォルダ直下のファイル名の配列への対応です")
            out[key] = {k: list(dict.fromkeys(v)) for k, v in value.items() if v}
        elif key == "watch":
            if not isinstance(value, bool):
                raise TimelineError(400, "watch は true か false です")
            out[key] = value
        elif key == "files":
            if not isinstance(value, list) or len(value) > 20 or not all(valid_file(v) for v in value):
                raise TimelineError(400, "files は作業フォルダ直下のファイル名の配列です")
            out[key] = value
    return out


def next_id(data):
    data["seq"] += 1
    return f"i{data['seq']}"


def touch(item, by):
    item["rev"] = item.get("rev", 0) + 1
    item["by"] = by
    item["updated"] = now()


def insert_at(items, item, before):
    if before:
        items.insert(items.index(find(items, before)), item)
    else:
        items.append(item)


def apply_op(data, op, by):
    kind = op.get("op")
    items = data["items"]
    if kind == "add":
        fields = {"title": op.get("title")}
        for key in ("body", "kind", "status", "owner", "pr", "result", "instruction", "group", "stages", "files", "watch", "evidence"):
            if key in op:
                fields[key] = op[key]
        fields = clean(data, fields)
        if fields.get("kind") == "pr" and fields.get("pr"):
            same = next((i for i in items if i.get("kind") == "pr" and i.get("pr") == fields["pr"]), None)
            if same is not None:
                return same["id"]
        ident = next_id(data)
        item = {"id": ident, "kind": "step", "status": "todo", "body": "", "pr": "", "result": "", "instruction": "", "group": "", "stages": {}, "files": [], **fields}
        item.setdefault("owner", "ai")
        touch(item, by)
        insert_at(items, item, op.get("before"))
        return ident
    if kind == "set":
        item = find(items, op.get("id"))
        expect = op.get("item_rev")
        if expect is not None and expect != item.get("rev", 0):
            raise TimelineError(409, "他で更新されました", item=item)
        fields = clean(data, op.get("fields") or {})
        if fields:
            item.update(fields)
            touch(item, by)
        return item["id"]
    if kind == "place":
        item = find(items, op.get("id"))
        if op.get("item_rev") is not None and op["item_rev"] != item.get("rev", 0):
            raise TimelineError(409, "他で更新されました", item=item)
        before = op.get("before")
        if before != item["id"]:
            items.remove(item)
            insert_at(items, item, before)
        touch(item, by)
        return item["id"]
    if kind == "remove":
        item = find(items, op.get("id"))
        items.remove(item)
        return item["id"]
    raise TimelineError(400, "不明な操作です")


def apply(folder, ops, by="ai"):
    if not isinstance(ops, list) or not ops or len(ops) > 100:
        raise TimelineError(400, "ops は 1 件から 100 件の配列です")
    if by not in ("ai", "human"):
        raise TimelineError(400, "by が不正です")
    with open(os.path.join(folder, LOCK), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load(folder)
        results = [apply_op(data, op if isinstance(op, dict) else {}, by) for op in ops]
        data["rev"] += 1
        save(folder, data)
    return {"rev": data["rev"], "results": results}
