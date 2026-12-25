"""PR の受け口。"""
import os
import re

import prs
import works

WORK_PRS = re.compile(r"^/api/works/([^/]+)/prs$")
WORK_PRS_OP = re.compile(r"^/api/works/([^/]+)/prs/(watch|add|act)$")
WORK_PRS_CANDIDATES = re.compile(r"^/api/works/([^/]+)/prs/candidates$")


class PrRoutes:
    def prs_action(self, body):
        if self.scope != "app":
            return self.send_json(403, {"error": "ui only"})
        repo, number, action = body.get("repo"), body.get("number"), body.get("action")
        if not (isinstance(repo, str) and isinstance(number, int) and action in prs.ACTIONS):
            return self.send_json(400, {"error": "bad request"})
        status, message = self.prs.act(repo, number, action)
        self.audit("pr-action", repo=repo, number=number, action=action, status=status)
        return self.send_json(status, {"ok": status == 200, "error": message})

    def work_prs_post(self, m, body):
        folder = self.folder_of(m.group(1))
        if not folder:
            return
        task, op = os.path.basename(folder), m.group(2)
        repo, number = body.get("repo"), body.get("number")
        if op == "add":
            if not isinstance(body.get("url"), str):
                return self.send_json(400, {"error": "bad request"})
            status, message = self.prs.add_pr(task, body["url"].strip())
        elif not (isinstance(repo, str) and isinstance(number, int)):
            return self.send_json(400, {"error": "bad request"})
        elif op == "act":
            if body.get("action") not in ("ai_review", "ready", "merge"):
                return self.send_json(400, {"error": "bad request"})
            status, message = self.prs.act(repo, number, body["action"], works.read_reviewers(folder))
            self.audit("pr-action", repo=repo, number=number, action=body["action"], status=status)
        elif isinstance(body.get("on"), bool):
            status, message = self.prs.set_watch(task, repo, number, body["on"])
        else:
            return self.send_json(400, {"error": "bad request"})
        self.audit("pr-" + op, task=task, status=status)
        return self.send_json(status, {"ok": status == 200, "error": message})

    def work_prs_get(self, m):
        folder = self.folder_of(m.group(1))
        if not folder:
            return
        return self.send_json(200, prs.with_tasks(self.prs.snapshot(), self.work_root, m.group(1)))

    def work_prs_candidates(self, m):
        folder = self.folder_of(m.group(1))
        if not folder:
            return
        mine = {prs.lkey(p["repo"], p["number"]) for p in prs.with_tasks(self.prs.snapshot(), self.work_root, m.group(1))["prs"]}
        rest = [{"repo": p["repo"], "number": p["number"], "title": p["title"], "url": p["url"]} for p in self.prs.snapshot()["prs"] if prs.lkey(p["repo"], p["number"]) not in mine]
        return self.send_json(200, {"prs": rest})
