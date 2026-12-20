import unittest
import ticket_queue as queue


class AckTests(unittest.TestCase):

    def setUp(self):
        queue.tickets.clear()
        queue.request_index.clear()
        queue.pending.clear()
        queue.leases.clear()
        queue.completed_tokens.clear()
        queue.next_id = 1

        self.client = queue.app.test_client()

    def test_duplicate_ack(self):
        response = self.client.post("/tickets", json={
            "request_id": "ACK-TEST-001",
            "customer": "Alice",
            "subject": "Login problem",
            "message": "Cannot sign in"
        })

        self.assertEqual(response.status_code, 201)

        ticket_id = response.json["ticket"]["ticket_id"]

        claim = self.client.post("/claim", json={
            "worker": "worker-A"
        })

        self.assertEqual(claim.status_code, 200)
        self.assertEqual(
            claim.json["ticket"]["ticket_id"],
            ticket_id
        )

        ack_data = {
            "ticket_id": ticket_id,
            "worker": "worker-A",
            "lease_token": claim.json["lease_token"],
            "result": "Ticket processed successfully"
        }

        print("\nFIRST ACK:")

        first_ack = self.client.post("/ack", json=ack_data)

        print(first_ack.status_code, first_ack.json)

        self.assertEqual(first_ack.status_code, 200)
        self.assertFalse(first_ack.json["duplicate_ack"])

        print("\nREPEATED ACK:")

        second_ack = self.client.post("/ack", json=ack_data)

        print(second_ack.status_code, second_ack.json)

        self.assertEqual(second_ack.status_code, 200)
        self.assertTrue(second_ack.json["duplicate_ack"])

        ticket = self.client.get(
            f"/tickets/{ticket_id}"
        ).json

        self.assertEqual(ticket["status"], "COMPLETED")
        self.assertEqual(ticket["completion_count"], 1)

        print("\nFINAL TICKET:")
        print(ticket)

        print("\nPASS: Duplicate ACK does not complete ticket twice")


if __name__ == "__main__":
    unittest.main(verbosity=2)