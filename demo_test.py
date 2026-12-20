"""Reproducible integration tests. Starts and stops ONLY its own processes."""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
G = "http://127.0.0.1:5001"
Q = "http://127.0.0.1:5002"
A = "http://127.0.0.1:5003"
B = "http://127.0.0.1:5004"
processes = []
lines = []


def log(text):
    print(text, flush=True)
    lines.append(str(text))


def call(method, url, data=None, expected=200, headers=None):
    r = requests.request(method, url, json=data, headers=headers, timeout=5)
    log(f"{method} {url} -> HTTP {r.status_code} {json.dumps(r.json(), ensure_ascii=False)}")
    assert r.status_code == expected, (r.status_code, r.text)
    return r.json()


def wait_for(check, timeout=15):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        try:
            value = check()
            if value:
                return value
        except requests.RequestException:
            pass
        time.sleep(0.15)
    raise AssertionError("Timed out waiting for expected state")


def start(label, script, url, *args):
    path = LOGS / (label + ".log")
    with path.open("w") as out:
        p = subprocess.Popen([sys.executable, "-u", script, *args], cwd=ROOT,
                             stdout=out, stderr=subprocess.STDOUT)
    processes.append(p)
    wait_for(lambda: requests.get(url + "/health", timeout=0.5).status_code == 200)
    log(f"START {label} PID={p.pid} {url}")
    return p


def stop(p, label):
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
    log(f"STOP {label} PID={p.pid}, exit={p.returncode}")


def payload(rid, subject):
    return {"request_id": rid, "customer": "Test Customer", "subject": subject,
            "message": f"Please help: {subject}"}


def submit(data, expected=201):
    return call("POST", G + "/tickets", data, expected)["ticket"]


def wait_ticket(tid, status):
    def check():
        r = requests.get(G + "/tickets/" + tid, timeout=2)
        r.raise_for_status()
        t = r.json()
        return t if t["status"] == status else None
    wait_for(check)
    return call("GET", G + "/tickets/" + tid)


def summary(label):
    log(f"PASS: {label}\n")


def main():
    # Refuse to interfere with any already running lab services.
    for port in range(5001, 5005):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Port {port} is occupied. Stop your lab services first.")
    LOGS.mkdir(exist_ok=True)
    start("queue", "ticket_queue.py", Q)
    start("gateway", "gateway.py", G)
    a = start("worker_a", "worker.py", A, "--name", "worker-A", "--port", "5003")
    call("GET", G + "/health")
    call("GET", Q + "/health")
    call("GET", A + "/health")

    log("\nTEST 1 - Normal ticket submission")
    first = submit(payload("REQ-001", "Login problem"))
    assert first["status"] == "QUEUED"
    done = wait_ticket(first["ticket_id"], "COMPLETED")
    assert done["completion_count"] == 1 and done["worker"] == "worker-A"
    summary("One ticket accepted and processed")

    log("TEST 2 - Independent request")
    second = submit(payload("REQ-002", "Password reset"))
    assert second["ticket_id"] != first["ticket_id"]
    wait_ticket(second["ticket_id"], "COMPLETED")
    assert call("GET", G + "/stats")["total"] == 2
    summary("Different request_id creates a second ticket")

    log("TEST 3 - Lost response and retry (idempotency)")
    data = payload("REQ-003", "Account blocked")
    try:
        requests.post(G + "/tickets", json=data, headers={"X-Demo-Delay": "yes"}, timeout=1)
        raise AssertionError("Expected client timeout")
    except requests.Timeout:
        log("Client timed out after 1 second; original submission may already exist")
    retry = call("POST", G + "/tickets", data, 200)
    assert retry["duplicate"] is True
    original_id = retry["ticket"]["ticket_id"]
    again = call("POST", G + "/tickets", data, 200)
    assert again["duplicate"] and again["ticket"]["ticket_id"] == original_id
    assert call("GET", G + "/stats")["total"] == 3
    done = wait_ticket(original_id, "COMPLETED")
    assert done["attempts"] == 1 and done["completion_count"] == 1
    summary("Repeated submission creates only one ticket")

    log("TEST 4 - Slow worker")
    call("PUT", A + "/delay", {"delay": 3})
    slow = submit(payload("REQ-004", "Slow processing"))
    t = wait_ticket(slow["ticket_id"], "PROCESSING")
    assert t["completion_count"] == 0
    call("GET", A + "/health")
    t = wait_ticket(slow["ticket_id"], "COMPLETED")
    assert t["attempts"] == 1 and t["completion_count"] == 1
    summary("Slow worker remains healthy and finishes without redelivery")

    log("TEST 5 - Worker failure before ACK")
    call("PUT", A + "/delay", {"delay": 30})
    failed = submit(payload("REQ-005", "Worker failure"))
    tid = failed["ticket_id"]
    t = wait_ticket(tid, "PROCESSING")
    assert t["worker"] == "worker-A" and t["attempts"] == 1
    stop(a, "worker-A")
    try:
        requests.get(A + "/health", timeout=1).raise_for_status()
        raise AssertionError("Worker still responds")
    except requests.ConnectionError:
        log("Worker A health check: connection refused")
    t = call("GET", G + "/tickets/" + tid)
    assert t["status"] == "PROCESSING" and t["completion_count"] == 0
    summary("Worker stopped; ticket still stored in queue, no ACK")

    log("TEST 6 - Failover after lease expiry")
    start("worker_b", "worker.py", B, "--name", "worker-B", "--port", "5004")
    t = wait_ticket(tid, "COMPLETED")
    assert t["worker"] == "worker-B" and t["attempts"] == 2 and t["completion_count"] == 1
    assert call("GET", G + "/stats")["total"] == 5
    summary("Same ticket redelivered to Worker B, exactly one recorded completion")

    log("TEST 7 - Return to normal")
    final = submit(payload("REQ-006", "Billing question"))
    t = wait_ticket(final["ticket_id"], "COMPLETED")
    assert t["worker"] == "worker-B" and t["attempts"] == 1
    s = call("GET", G + "/stats")
    assert s["total"] == s["completed"] == 6 and s["queued"] == s["processing"] == 0
    summary("New request processed after failover")

    log("TEST 8 - Conflicting duplicate key")
    call("POST", G + "/tickets", payload("REQ-001", "Different content"), 409)
    assert call("GET", G + "/stats")["total"] == 6
    summary("Same key with different content rejected")
    log("ALL 8 TESTS PASSED")


if __name__ == "__main__":
    try:
        main()
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)
        if processes:
            # Combine client output with original service logs.
            sections = ["\n".join(lines)]
            for path in sorted(LOGS.glob("*.log")):
                if path.name != "combined.log":
                    sections.append(f"\n=== {path.name} ===\n" + path.read_text())
            (LOGS / "combined.log").write_text("\n".join(sections), encoding="utf-8")
            print("Combined evidence:", LOGS / "combined.log")
