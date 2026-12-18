#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from typing import Protocol

from agentmail import AgentMail  # type: ignore[import-not-found]


class _Inbox(Protocol):
    inbox_id: str


class _InboxListResponse(Protocol):
    inboxes: list[_Inbox]


class _MessageSummary(Protocol):
    message_id: str
    thread_id: str
    from_: str
    subject: str
    created_at: object
    preview: str | None


class _MessageListResponse(Protocol):
    messages: list[_MessageSummary]


class _MessageDetail(Protocol):
    message_id: str
    thread_id: str
    from_: str
    subject: str
    created_at: object
    text: str | None


class _SendResponse(Protocol):
    message_id: str


class _MessagesAPI(Protocol):
    def list(self, inbox_id: str, *, limit: int = 10) -> _MessageListResponse: ...
    def get(self, inbox_id: str, message_id: str) -> _MessageDetail: ...
    def send(
        self,
        inbox_id: str,
        *,
        to: str,
        subject: str,
        text: str | None = None,
        html: str | None = None,
    ) -> _SendResponse: ...
    def delete(self, inbox_id: str, message_id: str) -> object: ...


class _ThreadsAPI(Protocol):
    def delete(self, inbox_id: str, thread_id: str, *, permanent: bool = False) -> object: ...


class _InboxesAPI(Protocol):
    messages: _MessagesAPI
    threads: _ThreadsAPI

    def list(self) -> _InboxListResponse: ...


class _AgentMailClient(Protocol):
    inboxes: _InboxesAPI


class MailArgs(argparse.Namespace):
    api_key: str
    command: str | None
    limit: int
    message_id: str
    to: str
    subject: str
    text: str | None
    html: str | None
    thread_id: str


def get_client(api_key: str) -> _AgentMailClient:
    if not api_key:
        print("Error: API Key not provided.")
        sys.exit(1)
    client: _AgentMailClient = AgentMail(api_key=api_key)
    return client


def list_messages(api_key: str, limit: int = 10) -> None:
    client = get_client(api_key)
    # Get the first inbox
    inboxes = client.inboxes.list().inboxes
    if not inboxes:
        print("No inboxes found.")
        return

    inbox_id = inboxes[0].inbox_id
    messages = client.inboxes.messages.list(inbox_id, limit=limit).messages

    output: list[dict[str, str | None]] = []
    for msg in messages:
        output.append(
            {
                "id": msg.message_id,
                "thread_id": msg.thread_id,
                "from": msg.from_,
                "subject": msg.subject,
                "date": str(msg.created_at),
                "text": msg.preview,
            }
        )
    print(json.dumps(output, indent=2))


def get_message(api_key: str, message_id: str) -> None:
    client = get_client(api_key)
    inboxes = client.inboxes.list().inboxes
    if not inboxes:
        print("No inboxes found.")
        return
    inbox_id = inboxes[0].inbox_id
    msg = client.inboxes.messages.get(inbox_id, message_id)
    output: dict[str, str | None] = {
        "id": msg.message_id,
        "thread_id": msg.thread_id,
        "from": msg.from_,
        "subject": msg.subject,
        "date": str(msg.created_at),
        "text": msg.text,
    }
    print(json.dumps(output, indent=2))


def send_message(
    api_key: str,
    to: str,
    subject: str,
    text: str | None = None,
    html: str | None = None,
) -> None:
    client = get_client(api_key)
    inboxes = client.inboxes.list().inboxes
    if not inboxes:
        print("No inboxes found.")
        return

    inbox_id = inboxes[0].inbox_id
    if text is not None and html is not None:
        res = client.inboxes.messages.send(inbox_id, to=to, subject=subject, text=text, html=html)
    elif text is not None:
        res = client.inboxes.messages.send(inbox_id, to=to, subject=subject, text=text)
    elif html is not None:
        res = client.inboxes.messages.send(inbox_id, to=to, subject=subject, html=html)
    else:
        res = client.inboxes.messages.send(inbox_id, to=to, subject=subject)
    print(f"Message sent. ID: {res.message_id}")


def delete_thread(api_key: str, thread_id: str) -> None:
    client = get_client(api_key)
    inboxes = client.inboxes.list().inboxes
    if not inboxes:
        return
    inbox_id = inboxes[0].inbox_id
    try:
        # Some versions might not support permanent=True
        try:
            client.inboxes.threads.delete(inbox_id, thread_id, permanent=True)
        except TypeError:
            client.inboxes.threads.delete(inbox_id, thread_id)
        print(f"Thread {thread_id} deleted.")
    except Exception as e:
        print(f"Delete failed: {e}")


def delete_message(api_key: str, message_id: str) -> None:
    client = get_client(api_key)
    inboxes = client.inboxes.list().inboxes
    if not inboxes:
        return
    inbox_id = inboxes[0].inbox_id
    try:
        client.inboxes.messages.delete(inbox_id, message_id)
        print(f"Message {message_id} deleted.")
    except Exception as e:
        print(f"Delete message failed: {e}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-key", required=True, help="AgentMail API Key")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("list").add_argument("--limit", type=int, default=10)

    get_m = subparsers.add_parser("get-message")
    get_m.add_argument("--message_id", required=True)

    send_p = subparsers.add_parser("send")
    send_p.add_argument("--to", required=True)
    send_p.add_argument("--subject", required=True)
    send_p.add_argument("--text", required=False, default=None)
    send_p.add_argument("--html", required=False, default=None)

    del_p = subparsers.add_parser("delete")
    del_p.add_argument("--thread_id", required=True)

    del_m = subparsers.add_parser("delete-message")
    del_m.add_argument("--message_id", required=True)

    args = parser.parse_args(namespace=MailArgs())

    if args.command == "list":
        list_messages(args.api_key, args.limit)
    elif args.command == "get-message":
        get_message(args.api_key, args.message_id)
    elif args.command == "send":
        send_message(args.api_key, args.to, args.subject, text=args.text, html=args.html)
    elif args.command == "delete":
        delete_thread(args.api_key, args.thread_id)
    elif args.command == "delete-message":
        delete_message(args.api_key, args.message_id)


if __name__ == "__main__":
    main()
