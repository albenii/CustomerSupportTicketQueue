# Test Report — Customer Support Ticket Queue

## Testing Environment

- Operating system: Windows
- Python: 3.14.3
- IDE: PyCharm
- Technologies: Flask, Requests, HTTP, JSON
- Gateway port: 5001
- Queue port: 5002
- Worker A port: 5003
- Worker B port: 5004
- Lease duration: 8 seconds

## Results of Manual Testing

| Test | Expected result | Actual result | Evidence |
|---|---|---|---|
| Normal submission | Ticket created and processed once | T-001, HTTP 201, COMPLETED | Screenshot 2 |
| Independent submissions | Different ticket IDs | T-006 and T-007 created successfully | Screenshot 7 |
| Request retry | No duplicate ticket | HTTP 200, duplicate=true, total increased from 2 to 3 | Screenshot 3 |
| Slow worker | Ticket completes despite delay | T-004 completed after a 3-second delay | Screenshot 4 |
| Worker failure | Ticket remains in the queue | T-005 remained in PROCESSING state after Worker A stopped | Screenshot 5 |
| Failover | Another worker completes the ticket | Worker B completed T-005, attempts=2, completion_count=1 | Screenshot 5 |
| Recovery | New tickets are processed successfully | T-006 and T-007 completed by Worker B | Screenshot 7 |
| Conflicting request ID | HTTP 409, no duplicate | Manual response pending verification | Screenshot 6 |

## Idempotency

The first request returned a timeout. The repeated request returned HTTP 200 with duplicate=true and the existing ticket ID T-003. The total number of tickets increased from 2 to 3, showing that the repeated submission did not create another ticket.

## Failover

Worker A stopped before completing ticket T-005. After the lease expired, Worker B received the same ticket and completed it.

- attempts: 2
- completion_count: 1
- status: COMPLETED
- worker: worker-B

The ticket was not lost during the worker failure.

## Final Statistics

- Total tickets: 7
- Completed tickets: 7
- Queued tickets: 0
- Processing tickets: 0

## Automated Testing

The automated integration tests were executed on Windows
using Python 3.14.3.

All 8 tests passed successfully.

Final automated test statistics:
- Total tickets: 6
- Completed tickets: 6
- Queued tickets: 0
- Processing tickets: 0

The conflicting request ID test returned HTTP 409.
The total number of tickets remained unchanged.

Raw evidence: logs/combined.log

## Conclusion

The experiments demonstrate that idempotency prevents duplicate ticket creation and lease-based failover allows another worker to process an unfinished request.

The main limitation is that ticket data is stored in memory. If the Queue service stops, its data is lost.

## Additional ACK and Lease Protection Tests
These tests were executed by Ilya Yefanov using
Python unittest and the Flask test client.

Run commands:

```bash
python test_ack.py
python test_expired_lease.py
python -m unittest test_ack test_expired_lease -v
```

| Test | Expected result | Actual result | Status |
|---|---|---|---|
| Duplicate ACK | Ticket completed only once | HTTP 200, duplicate_ack=true, completion_count=1 | PASS |
| Expired lease | Old ACK rejected and new worker completes ticket | Worker A HTTP 409, Worker B HTTP 200, attempts=2, completion_count=1 | PASS |

### Conclusion
Repeated acknowledgements do not create additional
recorded completions. An expired lease token cannot
be used to complete a ticket assigned to another worker.

All eight integration tests and both additional Queue
tests passed successfully.