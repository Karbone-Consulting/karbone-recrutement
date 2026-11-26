"""Fusion multi-collègues de la Note Échanges mail."""

from __future__ import annotations

import unittest

from src.action_thread import (
    build_action_text_from_messages,
    extract_existing_messages,
    merge_mail_messages,
    messages_content_hash,
    parse_mail_payload,
    prepare_merged_messages,
    serialize_mail_payload,
)


def _msg(mid, when, direction, frm, subject="Candidature", body="ok"):
    return {
        "id": mid,
        "datetime": when,
        "direction": direction,
        "from": frm,
        "subject": subject,
        "body": body,
    }


class TestMergeMailMessages(unittest.TestCase):
    def test_union_chrono_no_duplicate_id(self):
        existing = [
            _msg("a1", "2026-10-01T09:00:00", "inbound", "candidat@x.fr", body="bonjour"),
            _msg("a2", "2026-10-01T10:00:00", "outbound", "alice@karbone.eu", body="merci"),
        ]
        incoming = [
            _msg("a2", "2026-10-01T10:00:00", "outbound", "alice@karbone.eu", body="merci"),
            _msg("b1", "2026-10-01T11:30:00", "outbound", "bob@karbone.eu", body="suite"),
        ]
        merged = merge_mail_messages(existing, incoming)
        ids = [m["id"] for m in merged]
        self.assertEqual(ids, ["a1", "a2", "b1"])
        self.assertEqual([m["from"] for m in merged], [
            "candidat@x.fr",
            "alice@karbone.eu",
            "bob@karbone.eu",
        ])

    def test_payload_roundtrip_and_hash_stable(self):
        msgs = [
            _msg("a1", "2026-10-01T09:00:00", "inbound", "candidat@x.fr"),
            _msg("b1", "2026-10-01T11:00:00", "outbound", "bob@karbone.eu"),
        ]
        html = serialize_mail_payload(msgs) + "\n" + "<p>visible</p>"
        parsed = parse_mail_payload(html)
        self.assertEqual([m["id"] for m in parsed], ["a1", "b1"])
        self.assertEqual(messages_content_hash(parsed), messages_content_hash(msgs))

    def test_prepare_keeps_colleague_outbound_when_inbound_already_in_payload(self):
        existing_html = serialize_mail_payload(
            [_msg("a1", "2026-10-01T09:00:00", "inbound", "candidat@x.fr", body="hello")]
        )
        local_only_outbound = [
            _msg("b1", "2026-10-01T12:00:00", "outbound", "bob@karbone.eu", body="relance"),
        ]
        relevant = prepare_merged_messages(local_only_outbound, existing_html)
        self.assertEqual([m["id"] for m in relevant], ["a1", "b1"])

    def test_build_embeds_payload_and_extracts_back(self):
        local = [
            _msg("a1", "2026-10-01T09:00:00", "inbound", "candidat@x.fr"),
            _msg("a2", "2026-10-01T10:00:00", "outbound", "alice@karbone.eu"),
        ]
        text, ids = build_action_text_from_messages(local)
        self.assertIn("karbone-mail-v1:", text)
        self.assertIn('data-msg-id="a1"', text)
        self.assertIn("data-datetime=", text)
        self.assertEqual(ids, ["a1", "a2"])
        restored = extract_existing_messages(text)
        self.assertEqual([m["id"] for m in restored], ["a1", "a2"])

        later = [_msg("b1", "2026-10-01T11:00:00", "outbound", "bob@karbone.eu")]
        text2, ids2 = build_action_text_from_messages(later, existing_html=text)
        self.assertEqual(ids2, ["a1", "a2", "b1"])
        h1 = messages_content_hash(extract_existing_messages(text))
        h2 = messages_content_hash(extract_existing_messages(text2))
        self.assertNotEqual(h1, h2)

    def test_idempotent_second_sync_same_hash(self):
        msgs = [
            _msg("a1", "2026-10-01T09:00:00", "inbound", "candidat@x.fr"),
            _msg("a2", "2026-10-01T10:00:00", "outbound", "alice@karbone.eu"),
        ]
        text, _ = build_action_text_from_messages(msgs)
        again, _ = build_action_text_from_messages(msgs, existing_html=text)
        self.assertEqual(
            messages_content_hash(extract_existing_messages(text)),
            messages_content_hash(extract_existing_messages(again)),
        )


if __name__ == "__main__":
    unittest.main()
