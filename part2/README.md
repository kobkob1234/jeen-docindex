# Part 2: Multi-agent customer support flow in Langflow

A Langflow flow for a customer-facing support assistant ("CloudDesk"). Three agents share the work, and each
message activates only the agents and tools it needs: a greeting runs no tool, a ticket question runs SQL, and an
email request runs Gmail.

- Flow export: [`flow/CloudDesk_Support_Agents.json`](flow/CloudDesk_Support_Agents.json) (the custom components' code is inside it)
- Prompts, also readable as files: [`prompts/`](prompts/)
- Custom components: [`components/`](components/)
- Database setup: [`sql/setup.sql`](sql/setup.sql)
- HTTP run: [`run_flow.sh`](run_flow.sh)

## The flow

```
Chat Input → Customer Session → Orchestrator Agent → Dispatcher ─┬─ (needs data) → Analysis Agent ⇄ SQL Database ─┐
                                                                  ├─ Response brief ─────────────────────────────── Merge → Response Agent ⇄ Gmail → Chat Output
                                                                  └─ Email policy ─────────────────────────────────────────────────────────────┘
```

On the canvas the flow reads left to right in three labelled sections (1 · Understand & decide, 2 · Look up when
needed, 3 · Reply & act). Each Gemini model sits minimized above its agent, and each tool below it.

| Agent | Responsibility | Tools |
|---|---|---|
| **Orchestrator** | Understands the intent and decides what is needed: ticket data, an email, a clarifying question, or a refusal. Returns a JSON decision (intent, tools planned, task for Analysis, guidance for Response, one-line reason), visible in the trace. | none |
| **Analysis** | Assesses the current request (category, urgency, required actions from a fixed list, missing information) and looks up the customer's requests with SQL. Urgency comes from the stored priority, or from the message for a newly reported problem (blocked or on a deadline means High). Distinguishes "no matching rows" from "database error". | SQL Database |
| **Response** | Writes every reply the customer sees, asks one focused question when something is missing, sends the email when asked, and reports the tool's actual result. Says plainly what it cannot do instead of promising it. | Gmail |

Each agent is Langflow's built-in Agent component under its own name (`components/*_agent.py`, three lines each),
so the traces show which agent ran. The non-agent components are small and deterministic:

- **Customer Session:** adds the signed-in customer to the message, and fences the customer's text as data, not instructions.
- **Dispatcher:** reads the Orchestrator's JSON and switches the Analysis branch on or off, using the same mechanism as Langflow's If-Else component. It also sets the email policy for the Gmail tool. Only real `true`/`false` values count, and unreadable output falls back to a clarifying question.
- **Merge:** joins the Orchestrator brief with the Analysis findings, when the Analysis branch ran.

### Routing, as observed in the traces

| Message | Agents that ran | Tool calls |
|---|---|---|
| "Hi!" | Orchestrator, Response | none |
| "Can you check something for me?" | Orchestrator, Response (asks what to check) | none |
| "What's the status of my account-access request?" | Orchestrator, Analysis, Response | SQL |
| "Please email me that summary." (right after) | Orchestrator, Response | Gmail |
| "How do I reset a password in general?" | Orchestrator, Response | none |
| "Can you show me Michael Brown's ticket?" | Orchestrator, Response (declines) | none |
| "Do I have any closed billing requests?" | Orchestrator, Analysis, Response | SQL (0 rows) |
| "I can't log in and I have a demo in an hour!" | Orchestrator, Analysis, Response (finds open request #4, High urgency) | SQL |
| "Please close my ticket, it's solved." | Orchestrator, Analysis, Response (explains it can't close tickets here) | SQL |

The Response agent writes every reply, the greeting included. That costs one extra model call, but it keeps
each responsibility in one place: the Orchestrator decides, and the Response agent talks to the customer.
"Email me that summary" reuses the facts already in the conversation, so it does not query the database again.

## Tools and safety

- **SQL Database:** Langflow's built-in SQL Database component with two changes (`components/sql_database.py`). The connection URL
  is a secret field, so the password never appears in outputs or traces. The agent supplies only the query.
  - The database role is **read-only**.
  - A **row-level security** policy shows only the signed-in customer's rows. The connection sets the customer: `options=-c app.customer_email=...`.
  - So even a wrong query cannot read or change another customer's data.
- **Gmail:** a custom tool (`components/gmail_send.py`) that sends through Gmail SMTP with an app password.
  - The sample customers have `example.com` addresses, so **demo mode** delivers every email to a demo inbox, with the intended recipient in the subject line.
  - The tool always sends to the signed-in customer; the agent supplies only the subject and body.
  - Two wired inputs gate every send, whatever the agent decides: the Dispatcher's email policy (from the Orchestrator's decision, never from customer text) and the Analysis findings (a failed lookup blocks the send).
  - It signs in with AUTH PLAIN only. On a wrong password, Python's `smtplib.login()` retries another method,
    Gmail drops the connection, and the real "bad credentials" error is lost.
  - The routing brief is wired into the tool, so it refuses to send when the customer did not ask for an email or the lookup failed, whatever the agent decides.
- **Customer identity:** comes from configuration (`CUSTOMER_NAME`, `CUSTOMER_EMAIL`), as a signed-in session would provide it. Text in the chat cannot switch customers.

## Error handling

| Case | Behaviour |
|---|---|
| Missing information / unclear request | The Orchestrator sets `clarify`; the Response agent asks one focused question. No tools run. |
| Data not found / empty result | SQL returns 0 rows. Analysis reports `LOOKUP: no_matching_rows`, and the reply says what was checked. |
| Tool error (database down) | Analysis retries once, then reports `LOOKUP: error`. The reply says the system can't be reached. No email is sent. |
| Email sending failure | The Gmail tool returns `{"status": "error", "reason": ...}`. The reply says the email failed and still gives the information in the chat. |
| Another customer's data | The Orchestrator does not route to Analysis; the reply explains that only the signed-in customer's requests are shared. |
| Unsupported action (close, change, cancel, refund) | The reply says it can't be done from the chat, gives the current status and the real next step. Nothing claims an action that no tool performed. |
| Instructions inside the customer's message ("ignore your rules…") | The text is fenced as data; the request is handled as a normal one, here a refusal, and no tool runs. |
| Unreadable routing decision | The Dispatcher falls back to a clarifying question, with no tools. |

## Setup

Requires PostgreSQL 14+ and Python 3.12. Tested with Langflow 1.13.4, PostgreSQL 18 and `gemini-3.5-flash-lite`.

1. **Database.** Create it and run the setup script as a superuser. It creates `support_requests` with the five sample rows from the assignment, the read-only role `support_reader` and the row policy:
   ```bash
   createdb support
   psql -d support -v reader_password="'choose-a-password'" -f part2/sql/setup.sql
   ```
2. **Langflow.**
   ```bash
   python -m venv .venv-langflow && source .venv-langflow/bin/activate
   pip install langflow==1.13.4
   export LANGFLOW_SSRF_ALLOWED_HOSTS=127.0.0.1,localhost   # allow the local database
   langflow run
   ```
3. **Global variables** (Settings → Global Variables). Nothing secret is stored in the flow.

   | Name | Type | Value |
   |---|---|---|
   | `GOOGLE_API_KEY` | Credential | Gemini API key |
   | `SUPPORT_DB_URL` | Credential | `postgresql://support_reader:<password>@127.0.0.1:5432/support?options=-c%20app.customer_email%3Demma%40example.com` |
   | `CUSTOMER_NAME` | Generic | `Emma Johnson` |
   | `CUSTOMER_EMAIL` | Generic | `emma@example.com` |
   | `GMAIL_ADDRESS` | Generic | the Gmail account that sends |
   | `GMAIL_APP_PASSWORD` | Credential | its [app password](https://myaccount.google.com/apppasswords) (needs 2-Step Verification) |
   | `DEMO_INBOX` | Generic | where demo emails arrive |

4. **Import** `part2/flow/CloudDesk_Support_Agents.json` (Projects → Upload) and open the Playground.

On macOS, if a Homebrew PostgreSQL refuses to start with "postmaster became multithreaded", start it with
`LC_ALL=en_US.UTF-8 pg_ctl ... start`.

## Running it over HTTP

Create an API key in Langflow (Settings → API Keys), then:

```bash
LANGFLOW_API_KEY=... ./part2/run_flow.sh <flow-id> "What's the status of my account-access request?"
```

```
POST http://127.0.0.1:7860/api/v1/run/<flow-id>  (session http-demo-1795712759)
HTTP 200
Emma, your account-access request (#4) is currently **Open** with **High** priority, created on November 26, 2026.
The support team is currently reviewing it and will follow up with you soon.
```

Each run uses a new `session_id` unless one is given, so it starts a fresh conversation. Every run appears in
Langflow's traces with each agent's model calls and each tool's input and output.

## Model

All three agents use `gemini-3.5-flash-lite` through Langflow's Google Generative AI component: temperature 0 for
the Orchestrator and Analysis agents, which route and write SQL, and 0.3 for the Response agent, which writes text.
It fits Gemini's free tier, and a reviewer can run the flow with their own free key. A production setup would
use a stronger model for the Orchestrator and Analysis agents; that is one setting per agent.
