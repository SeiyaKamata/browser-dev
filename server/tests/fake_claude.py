import json, os, sys, threading, time

interrupted = threading.Event()
out_lock = threading.Lock()


def emit(event):
    with out_lock:
        print(json.dumps(event, ensure_ascii=False), flush=True)


def answer(uuid, text):
    emit({"type": "user", "uuid": uuid, "message": {"role": "user", "content": [{"type": "text", "text": text}]}})
    interrupted.clear()
    if text.startswith("SLEEP"):
        for _ in range(300):
            if interrupted.is_set():
                emit({"type": "result", "user_message_uuids": [uuid], "is_error": True, "result": "interrupted"})
                return
            time.sleep(0.1)
    if text.startswith("CRASH"):
        os._exit(3)
    reply = "echo: " + text
    emit({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}], "usage": {"input_tokens": 10}}})
    emit({"type": "result", "user_message_uuids": [uuid], "is_error": False, "result": reply, "modelUsage": {"m": {"contextWindow": 1000}}})


emit({"type": "system", "subtype": "init", "skills": ["a", "b"]})
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("type") == "control_request":
        interrupted.set()
    elif msg.get("type") == "user":
        text = msg["message"]["content"][0]["text"]
        threading.Thread(target=answer, args=(msg["uuid"], text), daemon=True).start()
