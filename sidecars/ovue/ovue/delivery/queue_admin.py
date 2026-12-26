"""Inspect or resolve queue entries without displaying message content."""

import argparse
import json

from .queue_store import QueueError, QueueStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Absolute path to the private queue database")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    inspect = commands.add_parser("inspect")
    inspect.add_argument("id")
    resolve = commands.add_parser("resolve")
    resolve.add_argument("id")
    resolve.add_argument("--decision", choices=("delivered", "discard", "retry"), required=True)
    args = parser.parse_args()
    try:
        store = QueueStore(args.db, create=False)
        if args.command == "list":
            result = store.recent()
        elif args.command == "inspect":
            result = store.status(args.id)
            if result is None:
                parser.exit(1, "Message not found\n")
        else:
            if not store.resolve(args.id, args.decision):
                parser.exit(1, "Message cannot be resolved in its current state\n")
            result = store.status(args.id)
    except QueueError as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
