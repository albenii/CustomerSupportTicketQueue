"""Queue service: owns tickets, deduplication index and delivery leases."""
from collections import deque
from threading import Lock
from time import monotonic
from uuid import uuid4

from flask import Flask, jsonify, request

app = Flask(__name__)
LEASE_SECONDS = 8
lock = Lock()
tickets = {}
request_index = {}
pending = deque()
leases = {}
next_id = 1


def expire_leases():
    # Called only while holding lock. Expired unacknowledged jobs are requeued.
    now = monotonic()
    for ticket_id, lease in list(leases.items()):
        if now >= lease["deadline"]:
            ticket = tickets[ticket_id]
            print(f"[LEASE EXPIRED] {ticket_id} worker={lease['worker']} -> QUEUED", flush=True)
            del leases[ticket_id]
            ticket.update(status="QUEUED", worker=None)
            pending.append(ticket_id)


@app.get("/health")
def health():
    return jsonify(service="queue", status="healthy", lease_seconds=LEASE_SECONDS)


@app.post("/tickets")
def submit():
    global next_id
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Invalid JSON"), 400
    fields = ("request_id", "customer", "subject", "message")
    if any(not isinstance(data.get(k), str) or not data[k].strip() for k in fields):
        return jsonify(error="request_id, customer, subject and message are required"), 400
    payload = {k: data[k].strip() for k in fields}
    rid = payload["request_id"]
    with lock:
        expire_leases()
        if rid in request_index:
            ticket = tickets[request_index[rid]]
            if any(ticket[k] != payload[k] for k in fields):
                return jsonify(error="request_id already used with different data"), 409
            print(f"[DEDUP] {rid} -> existing {ticket['ticket_id']}", flush=True)
            return jsonify(duplicate=True, ticket=ticket), 200
        tid = f"T-{next_id:03d}"
        next_id += 1
        ticket = dict(payload, ticket_id=tid, status="QUEUED", worker=None,
                      attempts=0, completion_count=0, result=None)
        tickets[tid] = ticket
        request_index[rid] = tid
        pending.append(tid)
        print(f"[ENQUEUE] {rid} -> {tid}", flush=True)
        return jsonify(duplicate=False, ticket=ticket), 201


@app.get("/tickets")
def list_tickets():
    with lock:
        expire_leases()
        return jsonify(count=len(tickets), tickets=list(tickets.values()))


@app.get("/tickets/<tid>")
def get_ticket(tid):
    with lock:
        expire_leases()
        if tid not in tickets:
            return jsonify(error="Ticket not found"), 404
        return jsonify(tickets[tid])


@app.get("/stats")
def stats():
    with lock:
        expire_leases()
        return jsonify(total=len(tickets),
                       queued=sum(t["status"] == "QUEUED" for t in tickets.values()),
                       processing=len(leases),
                       completed=sum(t["status"] == "COMPLETED" for t in tickets.values()),
                       lease_seconds=LEASE_SECONDS)


@app.post("/claim")
def claim():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("worker"), str) or not data["worker"].strip():
        return jsonify(error="worker is required"), 400
    worker = data["worker"].strip()
    with lock:
        expire_leases()
        if not pending:
            return jsonify(ticket=None), 200
        tid = pending.popleft()
        token = uuid4().hex
        leases[tid] = {"worker": worker, "token": token, "deadline": monotonic() + LEASE_SECONDS}
        ticket = tickets[tid]
        ticket.update(status="PROCESSING", worker=worker, attempts=ticket["attempts"] + 1)
        print(f"[CLAIM] {tid} worker={worker} attempt={ticket['attempts']} lease={LEASE_SECONDS}s", flush=True)
        return jsonify(ticket=ticket, lease_token=token, lease_seconds=LEASE_SECONDS)


@app.post("/ack")
def ack():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or any(not isinstance(data.get(k), str) or not data[k]
                                          for k in ("ticket_id", "worker", "lease_token", "result")):
        return jsonify(error="Invalid ACK"), 400
    tid, worker, token = data["ticket_id"], data["worker"], data["lease_token"]
    with lock:
        expire_leases()
        ticket = tickets.get(tid)
        if ticket is None:
            return jsonify(error="Ticket not found"), 404
        # Duplicate ACK from the same successful delivery is harmless.
        if ticket["status"] == "COMPLETED":
            if completed_tokens.get(tid) == (worker, token):
                return jsonify(status="COMPLETED", duplicate_ack=True, ticket=ticket)
            return jsonify(error="Stale ACK: ticket already completed"), 409
        lease = leases.get(tid)
        if not lease or lease["worker"] != worker or lease["token"] != token:
            print(f"[REJECT ACK] {tid} worker={worker}: invalid or expired lease", flush=True)
            return jsonify(error="Invalid or expired lease"), 409
        del leases[tid]
        completed_tokens[tid] = (worker, token)
        ticket.update(status="COMPLETED", result=data["result"], completion_count=1)
        print(f"[ACK] {tid} worker={worker} -> COMPLETED", flush=True)
        return jsonify(status="COMPLETED", duplicate_ack=False, ticket=ticket)


completed_tokens = {}

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5002, threaded=True)
