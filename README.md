# Customer Support Ticket Queue

**Course:** CSS4004 — Distributed Systems  
**Topic 10:** Customer Support Ticket Queue  
**Team:** Yefanov Ilya, Trunilina Albina

## Architecture

A customer submits a support request to Gateway. Gateway forwards it to Queue, which owns the tickets and their delivery state. Workers poll the queue, process tickets, and acknowledge successful processing. Worker A and Worker B are two instances of the same worker service.

```text
Customer (curl)
      |
      | HTTP POST /tickets, GET /tickets
      v
Gateway :5001 ---- HTTP ----> Queue :5002
                               ^     ^
                           claim/ACK claim/ACK
                               |     |
                     Worker A :5003  Worker B :5004
```

|Service|Port|Own state and role|
|-|-:|-|
|Gateway|5001|HTTP entry point, request statistics and 2-second upstream timeout|
|Queue|5002|Tickets, request IDs, pending queue, leases and accepted results|
|Worker A|5003|Current ticket, processing delay and completion counter|
|Worker B|5004|Independent worker instance; same code, separate state|

**Initial data:** empty queue, no tickets, no reservations (leases), no results. IDs start at T-001. All services use local memory.

## Mechanisms

1. **Idempotency:** client supplies a unique `request\_id`. Queue atomically checks the index and creates a ticket under a Python Lock. A retry with identical data returns HTTP 200 and the original ticket ID; a new submission returns HTTP 201. Reusing a key with different data returns 409.
2. **Worker failover:** a claim creates an 8-second lease with a unique token. The ticket remains in Queue. Until a valid ACK arrives, it is not marked COMPLETED. When a lease expires, the ticket becomes QUEUED again and can be claimed by another worker. An expired or incorrect token cannot complete a ticket; a repeated valid ACK does not create another result.

Delivery is at least once when a functioning worker is available; Queue stores only one completion per ticket. There is no general exactly-once guarantee for external side effects. The worker only produces a demonstration classification/result.

## Functional requirements

* Submit a support ticket with request ID, customer, subject and message.
* View an individual ticket, list all tickets and inspect queue statistics.
* Claim and process tickets asynchronously; store a result after ACK.
* Automatically retry unacknowledged work through another worker.

**Testable system properties:** one ticket per request ID under repeated identical submission; a ticket remains recoverable after a worker fails before ACK; the queue records at most one completion per ticket.

## Installation

Python 3.10+; install the two dependencies:

```bash
python -m pip install -r requirements.txt
```

Stop previous lab services occupying ports 5001–5004.

## Run manually

Open separate terminals in this project folder:

```bash
python ticket\_queue.py
```

```bash
python gateway.py
```

```bash
python worker.py --name worker-A --port 5003
```

For normal operation, keep Worker A running. Start the backup in a separate terminal when demonstrating failover (or run both from the beginning in ordinary use):

```bash
python worker.py --name worker-B --port 5004
```

Each normal worker processes a ticket in about one second; the queue lease is eight seconds. A worker polls every 0.4 seconds when idle.

## HTTP API

All request/response bodies are JSON. Base URLs are http://127.0.0.1 with the ports above.

|Service|Method/path|Request|Success|Errors|
|-|-|-|-|-|
|Gateway, Queue|POST /tickets|request\_id, customer, subject, message|201 new; 200 duplicate, ticket object|400 invalid data; 409 conflicting key; Gateway 503 queue unavailable|
|Gateway, Queue|GET /tickets|—|200 count and tickets|Gateway 503|
|Gateway, Queue|GET /tickets/{ticket\_id}|—|200 ticket|404 not found; Gateway 503|
|Gateway, Queue|GET /stats|—|200 total, queued, processing, completed, lease\_seconds|Gateway 503|
|All services|GET /health|—|200 service health and local state|network error if stopped|
|Queue|POST /claim|worker|200 ticket + lease\_token + lease\_seconds, or ticket:null|400 invalid worker|
|Queue|POST /ack|ticket\_id, worker, lease\_token, result|200 COMPLETED or duplicate\_ack|400 invalid input; 404 missing ticket; 409 stale token|
|Worker|GET /state|—|200 worker, current\_ticket, completed, delay|—|
|Worker|PUT /delay|delay in seconds (0–60)|200 delay|400 invalid delay|

Example:

```bash
curl -i -X POST http://127.0.0.1:5001/tickets -H "Content-Type: application/json" -d '{"request\_id":"REQ-001","customer":"Alice","subject":"Login problem","message":"Cannot sign in"}'
curl http://127.0.0.1:5001/tickets/T-001
curl http://127.0.0.1:5001/stats
```

Ticket states: QUEUED → PROCESSING → COMPLETED; after lease expiry PROCESSING → QUEUED. The fields attempts and completion\_count show delivery attempts and recorded completions.

## Automated tests

Stop manually started project services first. Run:

```bash
python demo\_test.py
```

The script starts its own processes and runs eight tests, including two normal requests, a real client timeout after queue acceptance, retry, slow processing, stopping Worker A before ACK, failover to Worker B, normal processing after failover, and conflicting request ID. The script checks expected values with assertions and stops only the processes it started. It creates a combined log in logs/combined.log and individual service logs. See test\_report.md.

For manual demonstration and screenshots, see DEMO\_RU.md.

## Limitations

Educational localhost prototype. All processes run on one computer; tickets and deduplication/ACK state are in memory. Worker failure is handled, but restarting Queue loses all tickets. A fixed lease is used without renewals: a very slow worker can cause another delivery, and a stale ACK is rejected. Gateway and Queue are single points of failure. No authentication, database, durable broker, automatic service restart or production monitoring. The demo delay controls are local test-only endpoints. Flask development server is not for production.

## 



\## Windows PowerShell Demonstration



The project was successfully tested on Windows using

Python 3.14.3 and PyCharm.



Install dependencies:



```powershell

py -m pip install -r requirements.txt

```



Start each service in a separate terminal:



```powershell

py ticket\_queue.py

py gateway.py

py worker.py --name worker-A --port 5003

py worker.py --name worker-B --port 5004

```



Check service availability:



```powershell

curl.exe http://127.0.0.1:5001/health

curl.exe http://127.0.0.1:5002/health

curl.exe http://127.0.0.1:5003/health

curl.exe http://127.0.0.1:5004/health

```



To demonstrate failover, start Worker B only after

stopping Worker A during ticket processing.



Before automated testing, stop all manually started services.



```powershell

py demo\_test.py

```



\## Verified Test Results



All eight automated integration tests passed on Windows.



| Experiment | Result |

|---|---|

| Normal submission | PASS |

| Independent request | PASS |

| Idempotency and retry | PASS |

| Slow worker | PASS |

| Worker failure | PASS |

| Failover | PASS |

| Return to normal | PASS |

| Conflicting request ID | PASS |



Manual testing: 7 submitted and completed tickets.



Automated testing: 6 submitted and completed tickets.



Both experiments finished with no queued or processing tickets.



The conflicting request ID test returned HTTP 409.



\## Project Evidence



\- `test\_report.md` — expected and actual test results

\- `logs/combined.log` — combined integration test log

\- `logs/gateway.log` — Gateway events

\- `logs/queue.log` — Queue events

\- `logs/worker\_a.log` — Worker A events

\- `logs/worker\_b.log` — Worker B events

\- `team\_tasks.md` — individual responsibilities

\- `DEMO\_RU.md` — live demonstration instructions

