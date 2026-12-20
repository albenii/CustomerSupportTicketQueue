"""Worker service: polls queue, processes tickets, ACKs with current lease token."""
import argparse
import threading
import time

import requests
from flask import Flask, jsonify, request

app = Flask(__name__)
QUEUE_URL = "http://127.0.0.1:5002"
lock = threading.Lock()
state = {"worker": None, "current_ticket": None, "completed": 0, "delay": 1.0}


@app.get("/health")
def health():
    with lock:
        return jsonify(status="healthy", service="worker", **state)


@app.get("/state")
def get_state():
    with lock:
        return jsonify(state)


@app.put("/delay")
def set_delay():
    data = request.get_json(silent=True)
    delay = data.get("delay") if isinstance(data, dict) else None
    if type(delay) not in (int, float) or not 0 <= delay <= 60:
        return jsonify(error="delay must be between 0 and 60 seconds"), 400
    with lock:
        state["delay"] = delay
    print(f"[CONFIG] processing delay={delay}s", flush=True)
    return jsonify(delay=delay)


def run_worker(name):
    while True:
        try:
            response = requests.post(QUEUE_URL + "/claim", json={"worker": name}, timeout=2)
            response.raise_for_status()
            job = response.json()
            ticket = job["ticket"]
            if ticket is None:
                time.sleep(0.4)
                continue
            tid = ticket["ticket_id"]
            with lock:
                delay = state["delay"]
                state["current_ticket"] = tid
            print(f"[{name}] PROCESSING {tid}, attempt={ticket['attempts']}, delay={delay}s", flush=True)
            time.sleep(delay)
            # Demonstration result only; no external irreversible side effect.
            result = f"Support request classified and assigned: {ticket['subject']}"
            response = requests.post(QUEUE_URL + "/ack", json={
                "ticket_id": tid, "worker": name, "lease_token": job["lease_token"],
                "result": result
            }, timeout=2)
            if response.status_code == 200:
                with lock:
                    state["completed"] += 1
                print(f"[{name}] ACK accepted: {tid}", flush=True)
            else:
                print(f"[{name}] ACK rejected: {tid}, {response.status_code} {response.text}", flush=True)
        except (requests.RequestException, ValueError) as error:
            print(f"[{name}] Queue request failed: {error}", flush=True)
            time.sleep(1)
        finally:
            with lock:
                state["current_ticket"] = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--delay", type=float, default=1)
    args = parser.parse_args()
    if not 0 <= args.delay <= 60:
        parser.error("delay must be between 0 and 60")
    state.update(worker=args.name, delay=args.delay)
    threading.Thread(target=run_worker, args=(args.name,), daemon=True).start()
    app.run(host="127.0.0.1", port=args.port, threaded=True)
