/**
 * Tests légers (node --test) pour le match agenda sans suivi mail.
 *   node --test scripts/lib/calendar-interview.test.mjs
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  buildCandidateFromEvent,
  eventMatchesCandidate,
} from "./calendar-interview.mjs";

describe("buildCandidateFromEvent", () => {
  it("crée un stub calendar_only avec email et clé event:", () => {
    const event = {
      id: "EV123",
      subject: "Candidature Karbone - Aurelien CHAPON",
      start: "2026-10-05T10:00:00.000Z",
      start_boond: "2026-10-05T12:00:00+0200",
      attendee_emails: ["aurelien.chapon@free.fr"],
    };
    const c = buildCandidateFromEvent(event);
    assert.equal(c.calendar_only, true);
    assert.equal(c.source, "calendar");
    assert.equal(c.conversation_id, "event:EV123");
    assert.equal(c.outlook_event_id, "EV123");
    assert.equal(c.candidate_email, "aurelien.chapon@free.fr");
    assert.equal(c.subject, "Candidature Karbone - Aurelien CHAPON");
    assert.equal(c.interview_at, "2026-10-05T12:00:00+0200");
    assert.equal(c.message_id, null);
  });
});

describe("eventMatchesCandidate", () => {
  it("ne matche pas Diallo (lamine) avec Assab (amine)", () => {
    const ok = eventMatchesCandidate("Candidature Karbone - Mohamed Amine ASSAB", {
      filename: "Mohamed_Lamine_Diallo_SKEMA_Business_School.pdf",
      subject:
        'Vous avez une nouvelle candidature pour votre offre "CDI Paris" !',
    });
    assert.equal(ok, false);
  });

  it("matche Assab via filename CV_ASSAB_AMINE", () => {
    const ok = eventMatchesCandidate("Candidature Karbone - Mohamed Amine ASSAB", {
      filename: "CV_ASSAB_AMINE.pdf",
      subject: "Candidature CDI issu de Centrale Lyon",
      from: "alexandre.massies@karbone.eu",
    });
    assert.equal(ok, true);
  });

  it("matche Assab via email/from hint filename + last name", () => {
    const ok = eventMatchesCandidate("Candidature Karbone - Mohamed Amine ASSAB", {
      filename: "CV_ASSAB_AMINE_2_2_.pdf",
      subject: "Candidature spontanée – Consultant junior en CDI",
      from: "mohamed-amine.assab@etu.ec-lyon.fr",
    });
    assert.equal(ok, true);
  });
});
