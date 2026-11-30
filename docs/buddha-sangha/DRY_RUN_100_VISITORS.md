# Dry run — 3-day sample event · 3 hotels · 100 visitors

**Purpose:** Rehearse the full Accommodation path before a live event with a large visitor count.  
**Outcome:** A signed pass/fail list so go-live is a scaled repeat of this run, not a first discovery.

**Scope of this dry run**

| Piece | Dry-run size | Live target mindset |
| --- | --- | --- |
| Event | **3 days** | Multi-day event, same flows |
| Hotels | **3** | Many hotels, same desk + allotment rules |
| Visitors / parties | **~100 people** (mix of alone + families) | Hundreds–thousands of people |
| Registry | Form import + in-app register | Same import + volunteer booking |

Stay bookings are still edited in the app (Google Form today is **registry only**). Allotment and Hotel Desk are done in the app.

---

## 0. Pass / fail gate (read this first)

Do **not** go live until every gate below is **Pass** on this dry run.

| # | Gate | Pass means |
| --- | :---: | --- |
| G1 | Staff can log in with correct roles | Admin, Organizer, Volunteer, Acc. Admin, 3× Hotel Desk |
| G2 | Event exists; header picker selects it | All Stay screens use this event |
| G3 | 3 hotels + rooms + desks attached | Each desk sees only their hotel |
| G4 | ~100 people on registry (photos on a sample) | Search by mobile works |
| G5 | Stay interest registered for the event | Friends and Masters List ≈ expected party count |
| G6 | Suggest + confirm allotment works | Most parties allotted; wait list understood |
| G7 | Filters / capacity views usable under load | List + tiles remain usable with 100 people |
| G8 | Hotel Desk day ops | Check-in, check-out, Did not arrive, reclaim |
| G9 | Edge cases below marked Pass or Accepted risk | Documented, not surprises on live day |
| G10 | Rollback / support plan written | Who to call; how to re-allot; how to fix bad import |

---

## 1. Sample event (create once)

| Field | Dry-run value | Notes |
| --- | --- | --- |
| Name | e.g. `Dry Run Accommodation 2026` | Distinct from live event name |
| Start | Day **D** | Pick a near future window |
| End | Day **D+2** (3 calendar days) | Inclusive stay nights = plan carefully |
| Location | City/town string used for “same location” preference | Match some visitors’ Place |

**Staff logins (from seed / your Atlas data)** — adjust mobiles if your DB differs:

| Role | Typical mobile | Used for |
| --- | --- | --- |
| PSSM Admin (+ Organizer) | `9445560075` | People & roles, overview |
| Event Organizer | same or dedicated | Create event |
| Accommodation Volunteer | `9966362691` | Register visitors, Friends and Masters |
| Accommodation Admin | `7780254680` | Hotels & rooms, allotment |
| Hotel Desk ×3 | contacts on each hotel | Check-in / out / DNA |

Pick the dry-run event in the **header event picker** before every Stay action.

---

## 2. Three hotels — inventory recipe

Design beds so allotment is forced to make interesting choices (not one giant empty hotel).

### Suggested shape (edit names to yours)

| Hotel | Distance vibe | Rooms (example) | Desk |
| --- | --- | --- | --- |
| **H1 Near** | Walkable / &lt;1 km | 8×2 AC, 4×3 AC, 1× dorm gents 20, 1× dorm ladies 20 | Desk A |
| **H2 Mid** | 1–3 km | 10×2 mix AC/Non-AC, 2×4, 1× hall ladies 15 | Desk B |
| **H3 Far / overflow** | &gt;3 km | 6×2 Non-AC, 4×3, spare dorm gents 12 | Desk C |

**Checklist per hotel**

- [ ] Active (not Inactive)
- [ ] Not all marked Reserved (keep ≥1 Reserved room/hotel to test manual override)
- [ ] Room kinds: regular + dormitory/hall with **gender allowed**
- [ ] Capacities: 1, 2, 3, 4+ present
- [ ] Hotel Desk: up to 3 people; login + temp password works
- [ ] Desk user opens desk and sees **this hotel’s name** only

**Capacity sanity (before registering 100 people)**

- Sum of available beds across H1–H3 for the busiest night ≥ **expected peak overnight headcount**
- Leave ~10–15% spare beds for late arrivals / DNA reclaim / mistakes

---

## 3. One hundred visitors — mix recipe

Aim for **people**, not 100 singleton bookings. Example mix (~100 people):

| Cohort | Parties | People (approx) | Why |
| --- | ---: | ---: | --- |
| Alone — male | 15 | 15 | Same-gender share / dorm fill |
| Alone — female | 15 | 15 | Same-gender share / ladies dorm |
| Couple (spouse) | 12 | 24 | Capacity-2 / couple rules |
| Family 3 (e.g. couple + child) | 8 | 24 | Capacity-3 / split rooms |
| Family 4–5 | 4 | ~18 | Multi-room / tight fill |
| Senior + attendant | 2 | 4 | Priority / near hotel preference |
| Rural place match | subset of above | — | Event-location preference |
| Urban other city | subset | — | “Everyone else” after local |
| Staggered dates (arrive D+1 or leave early) | ≥8 parties | — | Nightly bed reuse |
| Full 3-day stay | majority | — | Baseline load |
| Duplicate mobile re-submit (form) | 2–3 | — | Latest-wins import |
| Member under Primary Mobile | ≥5 | — | Registry family link (1B) |

**Photos / ID**

- [ ] ≥10 parties with passport + ID images (public Drive links if using form import)
- [ ] ≥5 without photos (app must still allot / desk still works)

**Do not** invent 100 unique stories by hand if time-boxed: generate a spreadsheet, import registry via form/CSV, then book stay in batches as Volunteer.

---

## 4. Phase A — Registry (before / while booking)

### A1. Google Form → Mongo import

Doc: [`SANGHA_REGISTRY_GOOGLE_FORM.md`](./SANGHA_REGISTRY_GOOGLE_FORM.md)  
Script: `scripts/import_sangha_registry_form.py`

| # | Scenario | Steps | Expect |
| --- | --- | --- | --- |
| A1.1 | Primary alone | Submit form; import | One `people` row; login password from name+birth |
| A1.2 | Family via Primary Mobile | Member row: Relationship + Primary Mobile | Member under primary only (**no** own login row) |
| A1.3 | Self + Primary = own mobile | Relationship `Self` | Treated as primary |
| A1.4 | Duplicate mobile | Two submits; import | **Latest Timestamp** wins |
| A1.5 | Place CSV | `Village, District, State` rural / `City, State` urban | Correct `place` fields |
| A1.6 | Photos public | Share Drive “Anyone with link” | `livePhoto` / `idProofPhoto` are `data:image/…` |
| A1.7 | Photos private | Unshared Drive | WARN; empty photos; profile still imports |
| A1.8 | Invalid birth month | 31 etc. | Blank / reject month; fix and re-import |
| A1.9 | Bulk ~80–100 | Export sheet; import | Runtime OK; spot-check 10 mobiles in admin search |

### A2. In-app register (Volunteer)

| # | Scenario | Expect |
| --- | --- | --- |
| A2.1 | Volunteer books **New visitor** | Person lands on sangha + stay interest |
| A2.2 | Prefill by mobile | Existing registry loads into stay wizard |
| A2.3 | Member edits own profile | Photos/place update; password change works |

---

## 5. Phase B — Stay interest (Friends and Masters)

Event selected in header. Plan: Free Accommodation (Paid only if you will use paid path live).

| # | Scenario | Steps | Expect |
| --- | --- | --- | --- |
| B1 | Alone full event | Start D / end D+2 | One guest, primary |
| B2 | Family same dates | Spouse/child same start/end | Guests list complete |
| B3 | Staggered child | Child shorter window | Per-person stay dates correct on tiles |
| B4 | Edit registration | Change dates / add member | List + allotment inputs update |
| B5 | Remove registration | Delete party | Gone from list; no orphan allotment |
| B6 | Filters | Gender, age, meditation, location, stay range, family size, allotted/unallotted | Counts match spreadsheet |
| B7 | Volunteer vs member | Member books **self** only; volunteer books others | Forbidden paths blocked |
| B8 | Volume | ~40–60 parties covering 100 people | List pages; search by name/mobile snappy |

**Exit criteria:** Friends and Masters headcount ≈ planned people; every party has sane stay dates inside event window.

---

## 6. Phase C — Hotels & suggest allotment

Role: Accommodation Admin (and Volunteer for “Who is staying where” as needed).

| # | Scenario | Expect |
| --- | --- | --- |
| C1 | Suggest for unallotted | Proposals respect capacity, gender, distance |
| C2 | Exact capacity family | Family of 2 → empty capacity-2 preferred |
| C3 | Same-gender singles share | Multiple alone males/females pack a room/dorm |
| C4 | Dorm gender lock | Male not proposed into ladies-only dorm |
| C5 | Reserved hotel/room | Auto-suggest skips; manual assign still possible |
| C6 | Event-location first | Local place parties trend toward nearer hotels |
| C7 | Large family | Splits across rooms when one room cannot fit |
| C8 | Tight inventory | Some parties left uncovered → wait list clear |
| C9 | Confirm allotment | Appears on Who is staying where + desk lists |
| C10 | Move to Wait List | Clears room; party re-allotable |
| C11 | Re-allot after DNA | Bed freed for another party same night |
| C12 | Override | Admin places a party manually into chosen room |
| C13 | Nightly capacity view | Peak night beds needed ≤ available (or documented shortfall) |

**Exit criteria:** ≥90% of people allotted for night D; shortfalls listed by name; no mixed-gender dorm mistakes.

---

## 7. Phase D — Hotel Desk (each of 3 hotels)

Run on **day D**, then spot-check D+1 / D+2.

| # | Scenario | Hotel | Expect |
| --- | --- | --- | --- |
| D1 | Desk login | Each | Lands on own hotel; no full Stay menu |
| D2 | Date filter | Each | Sees guests for selected date only |
| D3 | Check-in by name/room | H1 | Status checked in; photo/ID visible when present |
| D4 | Check-out | H1 | Bed free for later same-day logic / next night |
| D5 | Did not arrive | H2 | Marked DNA; reclaim → Wait List works |
| D6 | Partial family arrival | H1 | Person-level actions; rest still expected |
| D7 | Wrong hotel | Desk A | Cannot act on H2’s allotments |
| D8 | Busy morning | Each | 20+ check-ins without UI freeze / double-submit chaos |
| D9 | Early leave | H3 | Early check-out allowed; admin notified path if built |
| D10 | ID missing | Any | Desk can still check in (photos optional) |

---

## 8. Phase E — Multi-day bed reuse (must pass for live)

Event nights: **N0** (D→D+1), **N1** (D+1→D+2), optional late checkout morning D+2.

| # | Scenario | Expect |
| --- | --- | --- |
| E1 | Party leaves morning D+1 | Same room reusable for new party night N1 |
| E2 | Late arrival D+1 only | Allotted into freed / remaining beds |
| E3 | Overlap conflict | System or admin process prevents double-booking same bed same night |
| E4 | Staggered family | Child leaves early; adults stay — room occupancy updates sensibly |

---

## 9. Stress & go-live scale scenarios (with only 100 people)

These are **behaviours** to prove now so a huge live event is not the first time you see them.

| # | Scenario | How to simulate with 100 | Live risk if fail |
| --- | --- | --- | --- |
| S1 | Import spikes | Import CSV twice; latest-wins | Duplicate people / wrong photos |
| S2 | Search under load | Search common name substring | Desk/volunteer cannot find guest |
| S3 | Filter combinations | Allotted + DNA + gender + date | Wrong reclaim set |
| S4 | Suggest on dense hotel | Fill H1 first, then H2/H3 | Bad packing → need more hotels live |
| S5 | Wait list discipline | Leave 5–10 unallotted on purpose | Chaos on gate day |
| S6 | Desk concurrency | Two browsers as same desk (or two desks) | Double check-in / lost clicks |
| S7 | Photo payload size | Large JPEGs on 10 people | Slow profile / allot tiles |
| S8 | Role mistakes | Login as Volunteer vs Acc Admin | Accidental hotel edits |
| S9 | Wrong event in header | Switch event mid-flow | Booking/allot on wrong event |
| S10 | Network blip | Throttle / retry confirm allotment | Partial confirm; need idempotent re-run |
| S11 | Data fix drill | Wrong mobile on one party — edit path timed | Live support playbook |
| S12 | End-of-day report | Who is in which hotel tonight | Organizer communication |

---

## 10. Suggested calendar for the dry run

| When | Focus | Owner |
| --- | --- | --- |
| T−7 | Create event; build 3 hotels; attach desks; smoke logins | Acc Admin + Admin |
| T−6 | Registry: form + import ~100; spot-check photos | Volunteer |
| T−5 | Stay interest for all parties; staggered subset | Volunteer |
| T−4 | First suggest allotment; fix inventory gaps | Acc Admin |
| T−3 | Re-allot after edits; wait list clean | Acc Admin |
| T−2 | Desk rehearsal (empty or sample check-ins) | 3× Desk |
| **D** | Full desk ops + DNA reclaim | All |
| D+1 | Bed reuse + late arrivals | Desk + Acc Admin |
| D+2 | Checkout close-out; write go-live notes | Organizer |

---

## 11. Go-live scaling checklist (after dry run Pass)

Copy this into the live event runbook; replace numbers.

- [ ] Live event created; booking cutoff understood (start − 2 days if enforced)
- [ ] Hotel list sized for peak night + **≥15% spare**
- [ ] Desk contacts trained on DNA + reclaim
- [ ] Registry import path rehearsed (public Drive photos policy)
- [ ] Volunteer staffing for Friends and Masters edits
- [ ] Acc Admin owns suggest/confirm windows (when booking closes)
- [ ] Communication: room lists to desks each evening
- [ ] Support channel for wrong room / missing name
- [ ] Backup: paper room sheet for one hotel if app/network fails
- [ ] Post-event: export / archive allotments if needed

---

## 12. Scenario scorecard (fill during dry run)

| ID | Result (Pass / Fail / Skip) | Notes |
| --- | --- | --- |
| G1–G10 | | |
| A1.1–A1.9 | | |
| A2.1–A2.3 | | |
| B1–B8 | | |
| C1–C13 | | |
| D1–D10 | | |
| E1–E4 | | |
| S1–S12 | | |

**Dry-run verdict:** ☐ Ready for live · ☐ Ready with accepted risks · ☐ Not ready  

**Accepted risks (if any):**

1. …
2. …

**Blockers to fix before live:**

1. …
2. …

---

## 13. Related docs / tools

| Doc / tool | Use |
| --- | --- |
| [`ROLES.md`](./ROLES.md) | Who can do what |
| [`SANGHA_REGISTRY_GOOGLE_FORM.md`](./SANGHA_REGISTRY_GOOGLE_FORM.md) | Form fields + import rules |
| `scripts/import_sangha_registry_form.py` | CSV/XLSX → `people` |
| `scripts/seed_sangha_samples.py` | Optional demo seed (not a substitute for this dry run) |
| Friends and Masters List | Stay interest |
| Who is staying where | Allotments / wait list / DNA reclaim |
| Hotels & rooms | Inventory + Hotel Desk people |
| Hotel Desk | Day-of check-in / out / DNA |

---

*Keep this file updated when allotment rules or desk flows change. A live event with huge visitor counts should only add volume and hotel count — not new untested behaviours.*
