import json, os, sys, threading, time

interrupted = threading.Event()
decisions = {}
joined = []
active = {"sleep": False}
out_lock = threading.Lock()


def emit(event):
    with out_lock:
        print(json.dumps(event, ensure_ascii=False), flush=True)


def answer(uuid, text):
    emit({"type": "user", "uuid": uuid, "message": {"role": "user", "content": [{"type": "text", "text": text}]}})
    interrupted.clear()
    if text.startswith("SLEEP"):
        joined.clear()
        active["sleep"] = True
        for _ in range(300):
            if interrupted.is_set():
                active["sleep"] = False
                emit({"type": "result", "user_message_uuids": [uuid], "is_error": True, "result": "interrupted"})
                return
            if joined:
                break
            time.sleep(0.1)
        active["sleep"] = False
        if joined:
            reply = "echo: " + text + " + " + " + ".join(t for _, t in joined)
            emit({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}], "usage": {"input_tokens": 10}}})
            emit({"type": "result", "user_message_uuids": [uuid] + [u for u, _ in joined], "is_error": False, "result": reply, "modelUsage": {"m": {"contextWindow": 1000}}})
            return
    if text.startswith("STEPS"):
        for step in ("/x/a.py", "/x/b.py", "/x/c.py"):
            emit({"type": "assistant", "message": {"content": [{"type": "text", "text": "設定を読みます"}, {"type": "tool_use", "name": "Read", "input": {"file_path": step, "description": "設定ファイルを読む " + step}}], "usage": {"input_tokens": 10}}})
            time.sleep(1.5)
    if text.startswith("CRASH"):
        os._exit(3)
    if text.startswith("PERM"):
        rid = "perm-" + uuid
        emit({"type": "control_request", "request_id": rid, "request": {"subtype": "can_use_tool", "tool_name": "Edit", "display_name": "Edit", "description": ".github/workflows/t.yml", "input": {"file_path": "/x/.github/workflows/t.yml", "old_string": "a: 1", "new_string": "a: 2"}, "decision_reason_type": "rule"}})
        decisions[rid] = threading.Event()
        decisions[rid].wait(10)
        text = "perm:" + str(decisions.get(rid + "-result"))
    reply = "echo: " + text
    emit({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}], "usage": {"input_tokens": 10}}})
    emit({"type": "result", "user_message_uuids": [uuid], "is_error": False, "result": reply, "modelUsage": {"m": {"contextWindow": 1000}}})
    if text.startswith("AUTOTURN"):
        time.sleep(1)
        emit({"type": "assistant", "message": {"content": [{"type": "text", "text": "続きを進めます"}], "usage": {"input_tokens": 10}}})
        time.sleep(2)
        emit({"type": "result", "is_error": False, "result": "続きが終わりました", "origin": {}})


emit({"type": "system", "subtype": "init", "skills": ["a", "b"]})
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("type") == "control_response":
        r = msg["response"]
        decisions[r["request_id"] + "-result"] = r["response"]["behavior"]
        decisions[r["request_id"]].set()
    elif msg.get("type") == "control_request":
        interrupted.set()
    elif msg.get("type") == "user":
        text = msg["message"]["content"][0]["text"]
        if active["sleep"]:
            emit({"type": "user", "uuid": msg["uuid"], "message": msg["message"]})
            joined.append((msg["uuid"], text))
            continue
        threading.Thread(target=answer, args=(msg["uuid"], text), daemon=True).start()
