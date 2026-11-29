# PSSM Buddha Sangha — registry Google Form + import

Live form (responder):  
https://docs.google.com/forms/d/e/1FAIpQLScg5kj0REptkr8HoYxiXINYg7XRNX_BA5W0ahY5uC4yE2Weag/viewform

Edit form id: `1QzY61AUbQr15Au0YNKjEe7o_DoiPSW6uFBpHrJUfTCI`

## Form fields (as built)

| # | Question | Type | Required |
| --- | --- | --- | --- |
| 1 | **Filled by** (Volunteer’s name) | Short answer | Yes |
| 2 | **Full name** | Short answer | Yes |
| 3 | **Mobile number** | Short answer | Yes |
| 4 | **Relationship** (to a primary already captured) | Short answer | No |
| 5 | **Primary Mobile** (link to that primary) | Short answer | No |
| 6 | **Gender** | Male / Female | Yes |
| 7 | **Age group** | Child / Adult / Senior | Yes |
| 8 | **Birth date (day)** (1–31) | Short answer | Yes |
| 9 | **Birth month** (name or number) | Short answer | Yes |
| 10 | **Meditation** | Very new · Under 1 year · 1–2 years · 2–5 years · Over 5 years | Yes |
| 11 | **Place type** | Rural / Urban | Yes |
| 12 | **Place** (comma-separated; village/town/city …) | Short answer | Yes |
| 13 | **Passport-size Photo** | File upload (image, max 10 MB) | No |
| 14 | **ID Proof (Aadhaar or another ID)** | File upload (image, max 10 MB) | No |

No event / stay dates on this form — stay allotment is done later in the app.

## Import rules

Script: [`scripts/import_sangha_registry_form.py`](../../scripts/import_sangha_registry_form.py)

| Rule | Behaviour |
| --- | --- |
| Duplicates | Same **Mobile number** → keep **latest Timestamp** only |
| Family | If **Primary Mobile** is set (and ≠ own mobile) → attach under that primary’s `members` only (**no** own `people` row) |
| Filled by | Logged on import; not stored on the person |
| ID type | Left blank |
| Place | Comma-separated; parsed by Place type into village/city/district/state/country |
| Photos | Drive file links downloaded into `livePhoto` / `idProofPhoto` data URLs |
| Stay bookings | **Not** created |

### Meditation → app codes

| Form | Stored |
| --- | --- |
| Very new | `new` |
| Under 1 year | `1` |
| 1–2 years | `2` |
| 2–5 years | `4` |
| Over 5 years | `6` |

### Place examples

| Place type | Place text | Parsed |
| --- | --- | --- |
| Rural | `Ramapuram, Krishna, Andhra Pradesh` | village / district / state (+ India) |
| Urban | `Hyderabad, Telangana` | city / state (+ India) |
| Urban | `Vijayawada, NTR, Andhra Pradesh, India` | city / district / state / country |

## How to run

1. Form → **Responses** → link to Sheets (if not already).
2. Sheet → **File → Download → Comma Separated Values (.csv)**.
3. Ensure uploaded photos are reachable (form upload links / “Anyone with the link” as needed).
4. Import:

```bash
pip install -r scripts/requirements-db.txt
python scripts/import_sangha_registry_form.py --csv path/to/responses.csv --dry-run
python scripts/import_sangha_registry_form.py --csv path/to/responses.csv
```

Useful flags:

- `--skip-photos` — registry fields only, no Drive downloads  
- `--uri` / `--database` — Mongo target (defaults: local replica set `pssm_sangha`)

Existing people keep **password** and **roles**; profile fields and photos are updated from the latest form row. Members are matched by mobile (or name+relation if no mobile) and replaced/added under the primary.
