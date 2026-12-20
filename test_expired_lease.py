import unittest
import time
import ticket_queue as queue


class ExpiredLeaseTests(unittest.TestCase):

    def setUp(self):
        queue.tickets.clear()
        queue.request_index.clear()
        queue.pending.clear()
        queue.leases.clear()
        queue.completed_tokens.clear()
        queue.next_id = 1

        self.client = queue.app.test_client()

    def test_expired_lease(self):
        response = self.client.post("/tickets", json={
            "request_id": "LEASE-TEST-001",
            "customer": "Bob",
            "subject": "Payment problem",
            "message": "Payment failed"
        })

        self.assertEqual(response.status_code, 201)

        ticket_id = response.json["ticket"]["ticket_id"]

        claim_a = self.client.post("/claim", json={
            "worker": "worker-A"
        })

        self.assertEqual(claim_a.status_code, 200)
        token_a = claim_a.json["lease_token"]

        print("\nWORKER A CLAIMED TICKET")
        print("Waiting for lease expiration...")

        time.sleep(queue.LEASE_SECONDS + 1)

        claim_b = self.client.post("/claim", json={
            "worker": "worker-B"
        })

        self.assertEqual(claim_b.status_code, 200)
        self.assertEqual(
            claim_b.json["ticket"]["ticket_id"],
            ticket_id
        )

        token_b = claim_b.json["lease_token"]

        self.assertNotEqual(token_a, token_b)

        print("\nWORKER B CLAIMED SAME TICKET")

        print("\nSTALE ACK FROM WORKER A:")

        stale_ack = self.client.post("/ack", json={
            "ticket_id": ticket_id,
            "worker": "worker-A",
            "lease_token": token_a,
            "result": "Old result"
        })

        print(stale_ack.status_code, stale_ack.json)

        self.assertEqual(stale_ack.status_code, 409)

        print("\nVALID ACK FROM WORKER B:")

        valid_ack = self.client.post("/ack", json={
            "ticket_id": ticket_id,
            "worker": "worker-B",
            "lease_token": token_b,
            "result": "Ticket completed by Worker B"
        })

        print(valid_ack.status_code, valid_ack.json)

        self.assertEqual(valid_ack.status_code, 200)

        ticket = self.client.get(
            f"/tickets/{ticket_id}"
        ).json

        print("\nFINAL TICKET:")
        print(ticket)

        self.assertEqual(ticket["attempts"], 2)
        self.assertEqual(ticket["completion_count"], 1)
        self.assertEqual(ticket["worker"], "worker-B")
        self.assertEqual(ticket["status"], "COMPLETED")
        self.assertEqual(
            ticket["result"],
            "Ticket completed by Worker B"
        )

        print("\nPASS: Expired lease ACK rejected")


if __name__ == "__main__":
    unittest.main(verbosity=2)