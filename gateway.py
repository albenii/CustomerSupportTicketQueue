"""Public HTTP API. Forwards requests to the queue with a timeout."""
import time
from threading import Lock

import requests
from flask import Flask, jsonify, request

app = Flask(__name__)
QUEUE_URL = "http://127.0.0.1:5002"
TIMEOUT = 2
stats = {"submissions": 0, "duplicate_responses": 0, "upstream_errors": 0}
lock = Lock()


def forward(method, path, data=None):
    try:
        response = requests.request(method, QUEUE_URL + path, json=data, timeout=TIMEOUT)
        return response.json(), response.status_code
    except (requests.RequestException, ValueError) as error:
        with lock:
            stats["upstream_errors"] += 1
        print(f"[QUEUE ERROR] {error}", flush=True)
        return {"error": "Queue unavailable; retry using the same request_id"}, 503


@app.get("/health")
def health():
    with lock:
        return jsonify(service="gateway", status="healthy", timeout=TIMEOUT, stats=stats)


@app.post("/tickets")
def submit():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Invalid JSON"), 400
    with lock:
        stats["submissions"] += 1
    result, status = forward("POST", "/tickets", data)
    if status == 200 and result.get("duplicate"):
        with lock:
            stats["duplicate_responses"] += 1
    print(f"[SUBMIT] request_id={data.get('request_id')} status={status}", flush=True)
    # Educational fault injection: queue accepted the request, but client times out.
    if status == 201 and request.headers.get("X-Demo-Delay") == "yes":
        print("[DEMO] Ticket saved; delaying HTTP response for 3 seconds", flush=True)
        time.sleep(3)
    return jsonify(result), status


@app.get("/tickets")
def list_tickets():
    result, status = forward("GET", "/tickets")
    return jsonify(result), status


@app.get("/tickets/<tid>")
def get_ticket(tid):
    result, status = forward("GET", f"/tickets/{tid}")
    return jsonify(result), status


@app.get("/stats")
def queue_stats():
    result, status = forward("GET", "/stats")
    return jsonify(result), status


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, threaded=True)
