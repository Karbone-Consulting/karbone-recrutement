"""Tests anti-doublon : sélection de la plus ancienne action."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from src.boond_client import BoondClient


class TestFindCandidateAction(unittest.TestCase):
    def test_picks_oldest_by_creation_then_id(self):
        client = BoondClient.__new__(BoondClient)
        client.list_candidate_actions = MagicMock(
            return_value=[
                {
                    "id": "3891",
                    "attributes": {
                        "typeOf": 4,
                        "title": "Échanges mail — X",
                        "creationDate": "2026-09-25T14:07:46Z",
                    },
                },
                {
                    "id": "3890",
                    "attributes": {
                        "typeOf": 4,
                        "title": "Échanges mail — X",
                        "creationDate": "2026-09-25T14:07:09Z",
                    },
                },
                {
                    "id": "3886",
                    "attributes": {
                        "typeOf": 12,
                        "title": "1er entretien",
                        "creationDate": "2026-09-25T13:57:16Z",
                    },
                },
            ]
        )
        note = client.find_candidate_action("876", type_of=4, title_contains="Échanges mail")
        self.assertEqual(str(note["id"]), "3890")
        interview = client.find_candidate_action("876", type_of=12)
        self.assertEqual(str(interview["id"]), "3886")

    def test_title_filter(self):
        client = BoondClient.__new__(BoondClient)
        client.list_candidate_actions = MagicMock(
            return_value=[
                {"id": "1", "attributes": {"typeOf": 4, "title": "Autre note", "creationDate": "2026-01-01"}},
                {
                    "id": "2",
                    "attributes": {
                        "typeOf": 4,
                        "title": "Échanges mail — A",
                        "creationDate": "2026-01-02",
                    },
                },
            ]
        )
        hit = client.find_candidate_action("1", type_of=4, title_contains="échanges mail")
        self.assertEqual(str(hit["id"]), "2")


if __name__ == "__main__":
    unittest.main()
