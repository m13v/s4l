"""Verify that queued DM instructions match a message in an operator's Sent folder."""
import re
from email.utils import getaddresses, parseaddr

from ingest_human_dm_replies import fetch_raw, pick_plain_body, strip_quoted_history
from ingest_web_chat_replies import MAILBOXES, fetch, gmail_for


def verify_dm_reply(body):
    inbox_id = body.get("resend_email_id", "")
    if not re.fullmatch(r"[0-9a-f]{8,32}", inbox_id):
        raise ValueError("DM reply requires a Gmail message ID")
    incoming, _ = fetch_raw(gmail_for("matt@s4l.ai").service, inbox_id)
    sender = parseaddr(str(incoming.get("From", "")))[1].lower()
    message_id = str(incoming.get("Message-ID", "")).strip("<>")
    if sender not in MAILBOXES or not re.fullmatch(r"[A-Za-z0-9._+=@%-]{1,254}", message_id):
        raise ValueError("DM reply requires an operator Sent copy")
    sent = gmail_for(sender).service
    matches = sent.users().messages().list(
        userId="me", labelIds=["SENT"], q=f"in:sent rfc822msgid:{message_id}", maxResults=2,
    ).execute().get("messages", [])
    if len(matches) != 1:
        raise ValueError("No unique operator Sent copy")
    msg = fetch(sent, matches[0]["id"], sender)
    if msg is None:
        raise ValueError("DM reply sender mismatch")
    recipients = {addr.lower() for _, addr in getaddresses(msg.get_all("To", []))}
    subject = str(msg.get("Subject", ""))
    thread = re.match(r"^\s*re\s*:\s*\[DM\s*#(\d+)\]", subject, re.I)
    text = strip_quoted_history(pick_plain_body(msg))
    if ("matt@s4l.ai" not in recipients or not thread or int(thread[1]) != body.get("dm_id")
            or text != body.get("instructions") or subject != body.get("email_subject")):
        raise ValueError("DM instructions do not match the operator's Sent message")
    # A duplicate inbound copy still refers to the same authorized command.
    return dict(body, resend_email_id="sent:" + sender + ":" + matches[0]["id"])
