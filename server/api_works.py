"""作業ごとの受け口。会話、許可、題名、添付、手順書など。"""
import base64
import os
import re
import secrets
import threading
import time

import archive
import rewind
import timeline
import works

WORK_API = re.compile(r"^/api/works/([^/]+)/(comments|interrupt|cancel|send-now|permission|rewind)$")
WORK_EXTRA = re.compile(r"^/api/works/([^/]+)/(model|title|reviewers|attach|timeline|archive)(?:/([A-Za-z0-9_-]{1,64}))?$")
MAX_ATTACH = 15 * 1024 * 1024
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp"}


class WorkRoutes:
    def work_api_post(self, m, folder, path, body):
        if m.group(2) == "comments":
            text = body.get("text")
            if not isinstance(text, str) or not text.strip():
                return self.send_json(400, {"error": "text required"})
            file = body.get("file") if isinstance(body.get("file"), str) and body.get("file") else "index.html"
            quote = body.get("quote") if isinstance(body.get("quote"), str) and body.get("quote") else "会話"
            entry = works.append_comment(folder, {"file": file, "quote": quote, "text": text, "status": "open"})
            self.audit("comment", work=m.group(1), chars=len(text))
            threading.Thread(target=self.manager.kick, args=(m.group(1),), daemon=True).start()
            return self.send_json(200, {"ok": True, "created": entry["created"]})
        if m.group(2) == "cancel":
            created = body.get("created")
            if not isinstance(created, str) or not created:
                return self.send_json(400, {"error": "created required"})
            result = self.manager.work(folder).cancel_comment(created)
            self.audit("cancel", work=m.group(1), result=result)
            return self.send_json(200, {"ok": True, "result": result})
        if m.group(2) == "send-now":
            created = body.get("created")
            if not isinstance(created, str) or not created:
                return self.send_json(400, {"error": "created required"})
            result = self.manager.work(folder).send_now(created)
            self.audit("send-now", work=m.group(1), result=result)
            return self.send_json(200 if result == "sent" else 409, {"ok": result == "sent", "result": result})
        if m.group(2) == "rewind":
            if self.scope != "app":
                self.audit("reject", why="scope", path=path)
                return self.send_json(403, {"error": "ui only"})
            created, files = body.get("created"), body.get("files")
            if not isinstance(created, str) or not created or not isinstance(files, bool):
                return self.send_json(400, {"error": "created and files required"})
            try:
                text = self.manager.rewind(folder, created, files)
            except rewind.RewindError as e:
                self.audit("rewind", work=m.group(1), files=files, error=e.message)
                return self.send_json(e.status, {"error": e.message})
            except (OSError, ValueError) as e:
                return self.send_json(500, {"error": f"戻せませんでした: {e}"})
            self.audit("rewind", work=m.group(1), files=files)
            return self.send_json(200, {"text": text})
        if m.group(2) == "permission":
            if self.scope != "app":
                self.audit("reject", why="scope", path=path)
                return self.send_json(403, {"error": "ui only"})
            rid, allow = body.get("id"), body.get("allow")
            if not isinstance(rid, str) or not isinstance(allow, bool):
                return self.send_json(400, {"error": "id and allow required"})
            ok = self.manager.work(folder).answer_permission(rid, allow)
            self.audit("permission", work=m.group(1), allow=allow, ok=ok)
            return self.send_json(200 if ok else 409, {"ok": ok})
        file = body.get("file") or "index.html"
        quote = body.get("quote") or "会話"
        result = self.manager.work(folder).request_interrupt((file, quote))
        self.audit("interrupt", work=m.group(1), result=result)
        return self.send_json(200, {"ok": True, "result": result})

    def work_extra(self, folder, name, kind, ident, body):
        if kind == "timeline":
            try:
                result = timeline.apply(folder, body.get("ops"), "human")
            except timeline.TimelineError as e:
                return self.send_json(e.status, {"error": e.message, **e.extra})
            self.audit("timeline", work=name, ops=len(body["ops"]), rev=result["rev"])
            return self.send_json(200, result)
        if kind == "reviewers":
            names = body.get("reviewers")
            if not isinstance(names, list):
                return self.send_json(400, {"error": "reviewers required"})
            saved = works.set_reviewers(folder, names)
            self.audit("reviewers", work=name, count=len(saved))
            return self.send_json(200, {"reviewers": saved})
        if kind == "archive":
            try:
                count = archive.move(folder, body.get("names"), bool(body.get("restore")))
            except archive.ArchiveError as e:
                return self.send_json(e.status, {"error": e.message})
            self.audit("archive", work=name, count=count, restore=bool(body.get("restore")))
            return self.send_json(200, {"ok": True, "count": count})
        if kind == "model":
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            model = body.get("model") if body.get("model") in works.MODELS else ""
            effort = body.get("effort") if body.get("effort") in works.EFFORTS else ""
            works.write_json_atomic(os.path.join(folder, works.MODEL_FILE), {"model": model, "effort": effort})
            self.audit("model", work=name, model=model, effort=effort)
            return self.send_json(200, {"model": model, "effort": effort})
        if kind == "title":
            if self.scope != "app":
                return self.send_json(403, {"error": "ui only"})
            title = body.get("title")
            if not isinstance(title, str) or not title.strip():
                return self.send_json(400, {"error": "title required"})
            title = works.set_title(folder, title)
            self.audit("title", work=name, title=title)
            return self.send_json(200, {"title": title})
        if kind == "attach":
            ext = str(body.get("ext", "")).lower()
            try:
                raw = base64.b64decode(body.get("data", ""), validate=True)
            except ValueError:
                return self.send_json(400, {"error": "bad data"})
            if ext not in IMAGE_EXT or not raw or len(raw) > MAX_ATTACH:
                return self.send_json(400, {"error": "bad image"})
            directory = os.path.join(folder, ".attach")
            os.makedirs(directory, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            filename = f"{stamp}-{secrets.token_hex(2)}.{'jpg' if ext == 'jpeg' else ext}"
            path = os.path.join(directory, filename)
            with open(path, "wb") as f:
                f.write(raw)
            self.audit("attach", work=name, bytes=len(raw))
            return self.send_json(200, {"path": path})
        return self.send_json(404, {"error": "not found"})
