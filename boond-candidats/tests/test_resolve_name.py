"""Tests résolution Nom / Prénom multi-signaux."""

from __future__ import annotations

import unittest

from src.boond_mapper import (
    _fold_name,
    parse_name_from_filename,
    parse_name_from_subject,
    resolve_candidate_name,
)


class TestResolveCandidateName(unittest.TestCase):
    def test_filename_jean_marie_ensta(self):
        g = resolve_candidate_name(
            filename="Jean-marie_MICHEL-SCHOLLER_ENSTA_Paris-Saclay.pdf",
            subject="Vous avez une nouvelle candidature pour votre offre !",
        )
        self.assertEqual(g.first, "Jean-Marie")
        self.assertIn("MICHEL", g.last)
        self.assertIn("SCHOLLER", g.last)
        self.assertEqual(g.source, "filename")

    def test_filename_cv_fr_gatien(self):
        g = resolve_candidate_name(filename="CV_FR_Gatien_Guichard.pdf")
        self.assertEqual(g.first, "Gatien")
        self.assertEqual(g.last, "GUICHARD")

    def test_filename_prenom_nom_ecole(self):
        first, last = parse_name_from_filename("Sarra_OUERZLI_EDHEC.pdf")
        self.assertEqual(first, "Sarra")
        self.assertEqual(last, "OUERZLI")

    def test_filename_nom_prenom(self):
        first, last = parse_name_from_filename("OUERZLI_Sarra_EDHEC.pdf")
        self.assertEqual(first, "Sarra")
        self.assertEqual(last, "OUERZLI")

    def test_jobteaser_subject_ignored(self):
        g = resolve_candidate_name(
            filename="Sarra_OUERZLI_EDHEC.pdf",
            subject='Vous avez une nouvelle candidature pour votre offre "SFE Paris" !',
        )
        self.assertEqual(g.first, "Sarra")
        self.assertEqual(g.last, "OUERZLI")
        self.assertEqual(g.source, "filename")

    def test_subject_candidature_karbone(self):
        g = resolve_candidate_name(
            filename="cv.pdf",
            subject="Candidature Karbone - Alexandre Meurin",
        )
        self.assertEqual(g.first, "Alexandre")
        self.assertEqual(g.last, "MEURIN")
        self.assertEqual(g.source, "subject")

    def test_subject_cv_prefix(self):
        parsed = parse_name_from_subject("CV Gatien Guichard")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], "Gatien")
        self.assertEqual(parsed[1], "GUICHARD")

    def test_email_prenom_nom(self):
        g = resolve_candidate_name(
            filename="document.pdf",
            email="alexandre.meurin@ensam.eu",
        )
        self.assertEqual(g.first, "Alexandre")
        self.assertEqual(g.last, "MEURIN")
        self.assertEqual(g.source, "email")

    def test_cv_header_wins_over_filename(self):
        cv = "\n".join(
            [
                "Alexandre MEURIN",
                "alexandre.meurin@ensam.eu",
                "06 12 34 56 78",
                "Formation",
                "Arts et Métiers",
            ]
        )
        g = resolve_candidate_name(
            filename="CV_ENSAM_final.pdf",
            subject="Vous avez une nouvelle candidature pour votre offre !",
            email="alexandre.meurin@ensam.eu",
            cv_text=cv,
        )
        self.assertEqual(g.first, "Alexandre")
        self.assertEqual(g.last, "MEURIN")
        self.assertEqual(g.source, "cv")
        self.assertGreaterEqual(g.confidence, 0.8)

    def test_internal_email_ignored(self):
        g = resolve_candidate_name(
            filename="Sarra_OUERZLI_EDHEC.pdf",
            email="mathieu.chardon@karbone.eu",
        )
        self.assertEqual(g.first, "Sarra")
        self.assertEqual(g.last, "OUERZLI")
        self.assertEqual(g.source, "filename")

    def test_exchange_dn_ignored(self):
        g = resolve_candidate_name(
            filename="Gatien_Guichard.pdf",
            email="/o=exchangelabs/ou=exchange administrative group/cn=recipients/cn=abc",
        )
        self.assertEqual(g.first, "Gatien")
        self.assertEqual(g.last, "GUICHARD")

    def test_fold_name_accents(self):
        self.assertEqual(_fold_name("Aurélien"), "aurelien")
        self.assertEqual(_fold_name("Aurelien"), "aurelien")
        self.assertEqual(_fold_name("CHAPON"), "chapon")

    def test_cv_job_title_does_not_beat_filename(self):
        cv = "\n".join(
            [
                "EXPÉRIENCES PROFESSIONNELLES",
                "26 ans · dmohamedlamine49@gmail.com",
                "Contrôleur de gestion",
                "Compagnie des Bauxites de Guinée",
            ]
        )
        g = resolve_candidate_name(
            filename="Mohamed_Lamine_Diallo_SKEMA_Business_School.pdf",
            cv_text=cv,
        )
        self.assertEqual(g.first, "Mohamed")
        self.assertIn("DIALLO", g.last.upper())
        self.assertNotEqual(g.first, "Contrôleur")

    def test_cv_allcaps_name_line(self):
        cv = "\n".join(
            [
                "LAMIS BOU ANTOUN",
                "Senior Product Owner | Product Manager",
                "bouantounlamis@gmail.com",
                "SDLC • Mise en production",
            ]
        )
        g = resolve_candidate_name(
            filename="Lamis_Bou_Antoun_CV_FR.pdf",
            email="bouantounlamis@gmail.com",
            cv_text=cv,
        )
        self.assertEqual(g.first, "Lamis")
        self.assertIn("ANTOUN", g.last.upper())

    def test_cv_specialisation_ignored(self):
        cv = "\n".join(
            [
                "Formation",
                "Spécialisation de Master: Entrepreneuriat & Innovation",
                "Stage de Fin d’Études (6 mois)",
                "Pilotage d’un projet transverse",
            ]
        )
        g = resolve_candidate_name(
            filename="CV_Guilhem_JAGER_-_Consultant.pdf",
            cv_text=cv,
        )
        self.assertEqual(g.first, "Guilhem")
        self.assertEqual(g.last, "JAGER")
        self.assertNotEqual(g.first, "Spécialisation")


if __name__ == "__main__":
    unittest.main()
