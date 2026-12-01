# Riverside Gadgets Support Desk

An AI customer-support desk for a small online gadgets shop in Malaysia. Customers sign in, check their orders and ask
for help; a LangGraph agent answers small talk in the chat, e-mails formal replies, and holds risky cases (big refunds,
legal threats) for a staff member to approve. It was built for the SHRDC Generative AI Intermediate module.

| Document | Link |
|---|---|
| Design, architecture, agent workflow, security | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Evaluation report (real model, accuracy and cost) | [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md) |
| Evaluation questions and expected results | [evaluation/eval_questions.json](evaluation/eval_questions.json) |
| Screenshots | [docs/screenshots/](docs/screenshots/) |
| Licence | [LICENSE](LICENSE) (MIT) |

**Contents:** [Objective](#objective) · [Functions](#functions) · [Limits](#limits) · [Tech stack](#tech-stack) ·
[Setup](#setup) · [Seed users](#seed-users) · [Run](#run) · [Evaluation](#evaluation) ·
[Common errors](#common-errors) · [Model declaration](#model-declaration) · [Screenshots](#screenshots) ·
[Folder guide](#folder-guide) · [Licence and credits](#licence-and-credits)

## Objective

**Problem.** A small shop gets many repeated support messages ("where is my parcel?", "can I return this?"). Answering
each by hand is slow, but letting an AI answer everything is risky: it could promise refunds, reveal another customer's
order or argue with someone who threatens legal action.

**Users.** Customers of the shop, and the shop's support staff.

**A good result.** Routine questions are answered at once and correctly; anything that needs a decision with money or
legal risk waits for a person; no personal data is shown to the wrong person or sent to the model unmasked; and the
whole flow follows Malaysia's Personal Data Protection Act 2010 (PDPA).

## Functions

**Customers can:**
- create an account after reading a privacy notice in English and Bahasa Malaysia, confirm their e-mail with a 6-digit
  code, sign in, reset a forgotten password, and delete their account (password asked again);
- see their own orders (**My Orders**) and ask about one;
- chat with support (**Support**): small talk and general questions are answered in the chat; order questions,
  complaints and refunds get a formal e-mail;
- ask about products (**Product Enquiries**, AI);
- follow their requests and the replies (**My Requests**);
- turn the AI on or off, see their consent history and download all their data (**Privacy & Consent**).
  With the AI off, staff answer every message by hand.

**Staff can:**
- sign in on the same page and land on the **Staff desk**;
- approve, edit or reject AI drafts that are waiting for a person (**Pending approval**);
- answer by hand the requests from customers who turned the AI off;
- see a **Dashboard**: jobs completed today, yesterday and in the past 7 days, and what is still pending;
- search all reports by status, and test the agent with sample tickets.

## Limits

- No real payments or refunds are made: the agent only writes the e-mail; staff do the refund in the shop's own system.
- No live courier tracking: the order status comes from the shop's database.
- No file or photo uploads, no phone or WhatsApp channel, and no Bahasa Malaysia user interface beyond the privacy
  notice (the model replies in the customer's language when it can).
- One shop and one staff role (`emp`); there is no admin screen to manage staff. Staff are set with one SQL line.
- Built and tested for local use (`localhost`) with a self-signed certificate, not for public hosting.
- The model can still make mistakes; the evaluation report lists the ones found.

## Tech stack

| Tool | Exact version | Used for |
|---|---|---|
| Python | 3.14.10 | Language for the whole application |
| Streamlit | 1.67.0 | Web interface: sign-in, customer and staff pages |
| Altair | 6.3.0 | Dashboard chart |
| LangGraph | 1.2.20 | The agent workflow (state graph, pause for human review) |
| langgraph-checkpoint-postgres | 3.2.1 | Saves each case in PostgreSQL so a paused case survives a restart |
| LangChain | 1.3.18 (langchain-core 1.7.7) | Model calls, structured output |
| langchain-openai | 1.7.4 | Connects LangChain to the OpenAI API |
| openai (Python library) | 2.54.0 | OpenAI API client used by langchain-openai |
| Model | `gpt-6-luna` (OpenAI API) | Triage, chat or e-mail choice, replies, draft check, product answers |
| PostgreSQL | 18.6 | Accounts, orders, reports, consent records, logs |
| psycopg / psycopg-pool | 3.3.9 / 3.3.3 | PostgreSQL driver and connection pool |
| bcrypt | 5.0.0 | Password hashing |
| cryptography | 50.0.2 | Makes the HTTPS certificate for localhost |
| Pydantic | 2.13.5 | Schemas for the model's structured answers |
| python-dotenv | 1.2.4 | Reads settings from `.env` |
| Langfuse | 3.15.0 | Optional tracing, with personal data masked first |
| Gmail SMTP (Python standard library `smtplib`) | - | Sends e-mails through a Gmail app password |

Security libraries: `bcrypt` (passwords), Python's `hmac`/`hashlib` (hashing e-mails and tokens in logs),
`secrets` (codes and tokens) and `cryptography` (TLS certificate). The exact package list is in
[requirements.txt](requirements.txt).

## Setup

These steps start from a clean Windows computer. Commands are for the **Anaconda Prompt** (or any terminal), run from
the project folder unless said otherwise. Mac and Linux work the same way.

### 1. Install the tools

- **Python 3.14** (via [Anaconda](https://www.anaconda.com/download) or [python.org](https://www.python.org/downloads/))
- **PostgreSQL 18** with **pgAdmin 4** ([download](https://www.postgresql.org/download/)). Remember the password you
  give the `postgres` admin user.
- **Git** ([download](https://git-scm.com/downloads))

### 2. Get the code

```
git clone https://github.com/JohanIbrahim/supportdesk-langgraph.git
```

```
cd supportdesk-langgraph
```

### 3. Make a Python environment and install the packages

```
conda create -n genai python=3.14 -y
```

```
conda activate genai
```

```
python -m pip install -r requirements.txt
```

### 4. Settings (`.env`)

Copy the example file:

```
copy .env.example .env
```

(On Mac or Linux: `cp .env.example .env`.) Then open `.env` and fill in the values. Every variable is explained in
[.env.example](.env.example). How to make each secret:

| Secret | How to make it |
|---|---|
| `OPENAI_API_KEY` | [platform.openai.com](https://platform.openai.com/api-keys) → API keys → *Create new secret key* |
| `GMAIL_APP_PASSWORD` | Turn on 2-Step Verification for the Gmail account, then [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) → create an app password (16 letters) |
| `PII_HASH_KEY` | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DB_PASSWORD` | Any strong password you choose for the app's database role (used in step 5) |
| `LANGFUSE_*` | Optional. Leave empty to turn tracing off, or copy the keys from your Langfuse project settings |

Never commit `.env`. It is listed in `.gitignore`.

### 5. Database

1. In pgAdmin, right-click **Databases → Create → Database…** and name it `supportdesk`.
2. Open `backend/sql/schema.sql` in a text editor and replace `change-me` with the same password you put in
   `DB_PASSWORD`.
3. In pgAdmin, open the **Query Tool** on `supportdesk` and run these files from `backend/sql/`, one after the
   other, in this order:

| Order | File | Creates |
|---|---|---|
| 1 | `schema.sql` | App role `support_app`, customers, orders, identity-check log, consent log |
| 2 | `schema_accounts.sql` | Accounts, e-mail tokens, sign-in rate limits |
| 3 | `schema_reports.sql` | Customer reports, LangGraph schema |
| 4 | `schema_privacy.sql` | Privacy-notice versions, account activity log, data-retention clean-up |
| 5 | `schema_login_v2.sql` | Verification-code attempts and limits |
| 6 | `schema_customer_v2.sql` | Separate AI consent, reports answered by hand |
| 7 | `schema_staff.sql` | Account roles (`customer` / `emp`) |

If you prefer the command line, each file runs with
`psql -U postgres -d supportdesk -f backend/sql/<file>.sql`.

### 6. HTTPS certificate

```
python -m backend.make_cert
```

This makes `.streamlit/cert.pem` and `.streamlit/key.pem` for `localhost` (both are in `.gitignore`).

### 7. Seed users

```
python -m backend.seed
```

It asks for the PostgreSQL admin user (press Enter for `postgres`) and its password. See [Seed users](#seed-users).

## Seed users

`python -m backend.seed` creates two accounts you can sign in with at once:

| Role | E-mail | Password | Notes |
|---|---|---|---|
| Customer | `customer@example.test` | `Customer-Test-2026` | Verified, privacy notice and AI already accepted, 6 sample orders (RG-9001 to RG-9006) |
| Staff | `staff@example.test` | `Staff-Test-2026` | Role `emp`: opens the Staff desk |

Running it again does no harm: it resets the same two accounts and orders instead of adding copies (the order dates are
moved to stay relative to today).

> **Warning:** these accounts and passwords are public test values for local testing only. Delete them before any real
> use: `DELETE FROM account_table WHERE account_email LIKE '%@example.test';`

To make a real staff member: they create an account on the sign-in page, then run in pgAdmin
`UPDATE account_table SET account_role = 'emp' WHERE lower(account_email) = 'their.email@example.com';`

## Run

```
python -m streamlit run frontend/app.py
```

Open **https://localhost:8501**. The browser warns once about the self-signed certificate: choose
**Advanced → Continue to localhost**. Sign in with a seed user.

## Evaluation

```
python evaluation/eval.py
```

It sends the 20 questions in [evaluation/eval_questions.json](evaluation/eval_questions.json) (refunds, legal threats,
complaints, Bahasa Malaysia, prompt injection, personal data, HTML, nonsense) through the same input check, agent and
output check as the Support chat, with the real model from `.env`. No e-mail is sent, and the orders come from
`backend/data/orders.json`, so it needs no database. It writes [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md) and the raw
results to `evaluation/eval_results/`. A run takes a few minutes and costs well under USD 0.05 with `gpt-6-luna`.

**Latest result** (gpt-6-luna, 2026-12-01): **19 of 20 runs correct (95%)**, no reply sent that needed a person,
no personal data reached the model, about **USD 0.0003 per message** (USD 0.32 per 1,000) and 7.5 s on average.
The one failure and what I would change are in [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md).

Options: `--repeat 3` runs every question three times, `--only Q03` runs one question, and `--fake` uses a pretend
model to check the harness without a key (that report does not count). `python evaluation/report.py` rebuilds the
report from the newest run, for example after you change the prices in `.env`.

## Common errors

| Error | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'backend'` | Run commands from the project folder, with `python -m ...` |
| `ModuleNotFoundError: langgraph.checkpoint.postgres` | `python -m pip install -r requirements.txt` in the active environment |
| `Unable to create process ... python.exe streamlit-script.py` | The wrong environment is active: `conda activate genai`, then use `python -m streamlit` |
| `FileNotFoundError ... cert.pem` when starting | Run `python -m backend.make_cert` from the project folder |
| Browser says "Your connection is not private" | Expected for a self-signed certificate: **Advanced → Continue to localhost** |
| `KeyError: 'DB_HOST'` or `'PII_HASH_KEY'` | `.env` is missing or not in the project folder |
| `password authentication failed for user "support_app"` | `DB_PASSWORD` in `.env` differs from the password in `schema.sql`; set them the same and rerun `schema.sql` |
| `permission denied for table ...` | A schema file was skipped; run all seven in order |
| `relation "account_table" does not exist` | The schema files were run on a different database; run them on `supportdesk` |
| Verification e-mail never arrives | Check `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD` and the spam folder; the seed customer needs no code |
| `openai.AuthenticationError` or `model_not_found` | Check `OPENAI_API_KEY` and `LLM_MODEL` |
| Port 8501 already in use | Close the old Streamlit terminal, or add `--server.port 8502` |

## Model declaration

| Item | Answer |
|---|---|
| Provider and exact model name | OpenAI, `gpt-6-luna` |
| Cloud API or local model | Cloud API (OpenAI) |
| Where it is set | `.env`: `LLM_PROVIDER=openai`, `LLM_MODEL=gpt-6-luna`, `OPENAI_API_KEY` |
| What it is used for | 1. **Triage**: category, urgency, sentiment, order number, refund requested (structured output). 2. **Choose channel**: chat or e-mail (structured output). 3. **Chat reply** for small talk and general questions. 4. **Draft** the reply e-mail. 5. **Draft check**: is the e-mail only an acknowledgement? (structured output). 6. **Product answers** in Product Enquiries. A message uses 2 to 5 calls. |
| Settings changed from default | `max_retries=2` and `timeout=60` s per call (`LLM_MAX_RETRIES`, `LLM_TIMEOUT_SECONDS`), plus one more try of the whole case after a temporary API error (`backend/harness.py`). Temperature is left at the model default; set `LLM_TEMPERATURE` to change it. |
| Price per 1M tokens | USD 0.10 input, USD 0.50 output (OpenAI list price, checked 2026-12-01) |
| Why this model, and others tried | Cheap and fast for many short calls (2 to 5 per message), supports structured output, and follows the written policy rules well enough for this task. No other model was benchmarked with the evaluation; the next one to try would be `gpt-6-sol` (USD 2 / 10 per 1M), which may judge borderline cases better at about 20 times the cost. |
| What data is sent to it | The customer's message (masked), the triage summary, the facts of an order that belongs to the signed-in e-mail (item, amount, status, dates) and the shop policy text. |
| What is hidden first | Passwords typed in a message are hidden and HTML is removed (`backend/harness.py`); e-mail addresses, IC, card, phone, passport and long numbers, names and addresses are masked, and order and tracking numbers are replaced by ORDER_1 / TRACKING_1 and put back after the reply (`backend/redaction.py`). The customer's first name is added to the greeting only after the model has replied. Messages that look like prompt injection are not sent to the model at all. Order facts are only sent after the order is matched to the signed-in e-mail. Langfuse traces are masked the same way. |
| How to switch model | Change `LLM_PROVIDER` and `LLM_MODEL` in `.env` (any provider supported by LangChain's `init_chat_model`, for example `anthropic` with its package installed), restart, and rerun the evaluation. |

## Screenshots

Test data only (seed accounts).

| Sign-in page | Customer screen | Staff screen |
|---|---|---|
| ![Sign-in page](docs/screenshots/login.png) | ![Customer screen with a chat reply](docs/screenshots/customer.png) | ![Staff screen with a case waiting for approval](docs/screenshots/staff.png) |

## Folder guide

```
├── .streamlit/config.toml   Port 8501, HTTPS certificate paths, hides the Deploy button
├── backend/                 Everything without a screen
│   ├── graph.py             The LangGraph agent (see docs/ARCHITECTURE.md)
│   ├── harness.py           Input and output checks, retries, token use and cost
│   ├── redaction.py         Hides names, addresses, ID/phone numbers and order numbers from the model
│   ├── accounts.py          Sign up, e-mail code, sign in, reset password, delete account, staff role
│   ├── privacy.py           PDPA notice, consent, masking of personal data
│   ├── db.py                PostgreSQL helper and the identity check for orders
│   ├── reports.py           Customer reports and dashboard numbers
│   ├── products.py          Product enquiries
│   ├── tools.py             Order text, policy search, greeting
│   ├── gmail_tool.py        Sends e-mail
│   ├── seed.py              Seed users and orders
│   ├── make_cert.py         HTTPS certificate for localhost
│   ├── data/                Shop policy, product list, sample tickets
│   └── sql/                 Database scripts (run in order)
├── frontend/                Streamlit pages
│   ├── app.py               Entry point: shows sign-in, customer or staff page
│   ├── login_page.py, customer_page.py, staff_page.py
│   └── shared.py            Builds the agent once, with its PostgreSQL checkpointer
├── evaluation/              eval_questions.json (20 questions), eval.py (runs them), report.py (writes the report)
└── docs/                    ARCHITECTURE.md, EVAL_REPORT.md, screenshots/
```

More detail, diagrams and the design choices are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Licence and credits

Released under the [MIT Licence](LICENSE), © 2026 Johan Ibrahim.

All code, sample orders, products and policy text were written for this project. It uses the open-source libraries
listed in the tech stack under their own licences (Streamlit, LangChain and LangGraph: MIT / Apache-2.0; psycopg:
LGPL-3.0; bcrypt and cryptography: Apache-2.0 / BSD), which allow this use. Course material from SHRDC guided the
requirements. Parts of the code were written with help from Claude (Anthropic).
