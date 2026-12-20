import argparse
import json

from rackledger.client import Client


def main():
    parser = argparse.ArgumentParser(description="Emit an idempotent deployment event")
    parser.add_argument("deployment")
    parser.add_argument("event_id")
    parser.add_argument("kind", choices=["state", "step"])
    parser.add_argument("payload", help="JSON object")
    args = parser.parse_args()
    result = Client().emit(
        args.deployment,
        {"id": args.event_id, "kind": args.kind, "payload": json.loads(args.payload)},
    )
    print(json.dumps(result))
