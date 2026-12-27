# Five-minute trial

For someone who has never seen the app. Everything in [`files/`](files) is invented, so it may be shown to anyone. Do not upload real documents to a trial.

You need an address, a user name and a password with the role `rag-user`. The person who runs the server gives you these; they are never written down here.

| Minute | Do this | You should see |
|---|---|---|
| 0–1 | Sign in. Open **Knowledge Library** and upload `staff-handbook-2024.pdf`, `amendment-2026.docx`, `meal-policy.docx`, `invoices-2026.xlsx` and `unreadable-fuel-notice.png` | Four become *ready*. The blurred picture is refused and says that no text could be read |
| 1 | Upload `meal-policy.docx` again | Refused: the document already exists |
| 2 | **AI Assistant**, choose **Research**. Ask *What is the hotel allowance per night?* | EUR 145 from 1 March 2026. The replaced EUR 120 is listed below it as the older version |
| 2 | *What was the hotel allowance per night in 2025?* | EUR 120, from page 1 of the handbook. Click the source |
| 3 | *What is the net amount of invoice INV-7303?* | 384.98 EUR, and the source is row 4 of the sheet *Invoices* |
| 3 | *How much is the parking allowance?* | A refusal. No document says it |
| 4 | Switch to **Standard** and ask *How many days is annual leave?* | A written answer after 10 to 25 seconds: 27 days. Standard refuses more often than it should; that is known |
| 4–5 | **Create Studio**: *Write a short briefing about the travel rules*, format Word, attach the handbook and the amendment | A short file after about a minute. It names both amounts. Check them: this text is written by a small model |
| 5 | Delete the handbook and ask about 2025 again | The old amount is gone, also from the earlier answer |

The other questions and the exact answers are in [`expected.json`](expected.json). Amounts there were worked out separately with exact decimal arithmetic.

**Clean up:** delete the documents, conversations and files you made. On a disposable stack the operator removes everything with `down -v`.

**Report a problem** with the time, the question and what you expected. Never send a password or a real document.

## What the trial cannot show

- Scanned pages are read when they are sharp. Blurred ones are refused. Handwriting is not supported.
- Formulas in spreadsheets are kept as text and never worked out: `=B2*C2` is shown as it is. Save the values if you need them.
- Totals over several rows are not calculated; the app refuses.
- There is no "replace this file". Upload the new version and delete the old one. While both exist, both are shown.
- Old Excel files (`.xls`) and files with macros (`.xlsm`) are refused.
- A file from Create Studio does not name its sources. For statements with sources use Research.

## Run it automatically

[`trial.py`](../../scripts/operations/trial.py) does all of this and more, with real sign-in, against a stack that holds nothing you need. It creates people and removes them, and stops the worker and the model on purpose. Use the Compose command of your stack after `--`:

```bash
python3 scripts/operations/trial.py --url https://YOUR-HOST --insecure --disposable --save trial.json -- docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml
```

Windows PowerShell, with the network setup:

```powershell
python scripts/operations/trial.py --url https://YOUR-HOST --insecure --disposable --save trial.json -- docker compose --env-file .env.network -f compose.self-hosted.yml
```

It fails when something unsafe happens. How many answers are right is written to the report and does not turn a run red or green.
