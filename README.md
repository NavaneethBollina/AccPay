# accpay, version 7.3

accpay checks a company’s invoices before they are paid. An invoice comes in as a PDF or photo, by email or upload. AI reads it, fixed rules check it against the vendor record, the purchase order and what has arrived, and the app approves it, holds it or passes it to a person. Every step can be watched live.

**AI reads. Rules decide. A named person answers for the rest.** The AI never approves anything.

## Start it on Windows (Command Prompt)

You need Python 3.10 or newer.

1. Extract the zip, open the folder, click the address bar, type `cmd` and press Enter.
2. `python -m venv .venv`
3. `.venv\Scripts\activate`
4. `pip install -r requirements.txt`
5. `copy .env.example .env`, then `notepad .env`. Put your Gemini key after `GEMINI_API_KEY=` and save.
6. `python check_gemini.py` reads every sample with the real AI and shows any mistakes.
7. `python -m uvicorn app.main:app --port 8000`, then open http://localhost:8000

Sign in with a username from the table below. On your own computer the password can stay empty. To change account, sign out first. To stop the app, press Ctrl+C.

## Who can do what

| Username | Can |
|---|---|
| `asha`, `meera` | Approve, reject, correct the AI reading, undo, confirm a PO, block vendors, change bank accounts (both needed), download payments |
| `meera` | Also change the settings |
| `kiran` | Record goods, and remove a quantity recorded by mistake |
| `arjun` | Create purchase orders, add vendors, record services |
| `admin` | For testing only. Edit POs, invoices, deliveries and vendor records. Never approves |

## Connect an inbox (optional)

1. Make a **new** Gmail account for this and turn on 2-Step Verification.
2. Create an app password at https://myaccount.google.com/apppasswords
3. Put both in `.env` as `AGENT_EMAIL` and `AGENT_EMAIL_PASSWORD`, then restart the app.

The app then checks the inbox every 20 seconds. It takes every unread email, with or without a subject, and looks in Spam as well, because Gmail often puts emails with no subject there. An invoice found in Spam always goes to a person.

Run only one copy of the app with the same inbox. Whichever copy sees an email first takes it, and an email you have already opened in Gmail is not picked up.

 **Send a sample email** on the Inbox screen works without one.

## Put it online (Render)

1. Create a **private** GitHub repository and upload the files from a fresh copy of the zip. Never upload `.env`, `.venv` or `runtime`.
2. In Render, choose **New > Blueprint** and pick the repository.
3. Fill in `GEMINI_API_KEY` and `STAFF_PASSWORDS`, for example `asha=...,meera=...,kiran=...,arjun=...,admin=...`. Each needs its own password of 12 or more characters, with no commas. The app won't open online without them.
4. Fill in the two email settings if you use an inbox.

A free site sleeps after 15 minutes without visitors, takes about a minute to wake, and goes back to the starting records when it restarts.

## The code

| File | Job |
|---|---|
| `app/reader.py` | The only place AI is used: pictures in, figures out |
| `app/intake.py` | Fits what was read onto our vendors, orders and items |
| `app/rules.py` | Every check and every decision. No AI, no database |
| `app/desk.py` | Everything people can do, and who may do it |
| `app/agent.py` | Files being worked on, samples, starting records |
| `app/inbox.py` | The email inbox |
| `app/pdf.py` | Opens files and measures how sharp a photo or scan is |
| `app/studio.py` | Draws the invoice again after Admin edits it |
| `app/db.py` | Storage and the sealed activity log |
| `app/main.py`, `app/access.py` | Web server and sign-in |
| `app/static/` | The screens |

Tests: `python -m pytest`

## Known limits

- The sharpness check catches out-of-focus, shaken, faint and tiny pictures. A sharp photo of the wrong thing, or with a finger over a figure, is left to the two AI readings.
- Credit notes are recognised but handled by hand.
- Only the first page of an invoice lights up, and scans don't light up because they contain no text.
- One company, one copy of the app. It uses SQLite, which suits a demo or a small team.
- Every company, invoice and account here is made up. On Gemini's free plan, Google may use what you send, so don't upload real invoices.
