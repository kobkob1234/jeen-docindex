# Part 2: Multi-agent customer support flow in Langflow

A support assistant for a product called CloudDesk. Three agents share the work, and each message runs only the
agents and tools it needs: a greeting runs no tool, a question about a ticket runs SQL, an email request runs Gmail.

**Demo video (4:53):** https://youtu.be/Qsr0xyvw_Q4 (also as a [download](https://github.com/kobkob1234/jeen-docindex/releases/download/demo-video/jeen_ai_demo_kobi_amit.mp4))

- Flow export: [`flow/CloudDesk_Support_Agents.json`](flow/CloudDesk_Support_Agents.json)
- Prompts: [`prompts/`](prompts/) · custom components: [`components/`](components/) · database: [`sql/setup.sql`](sql/setup.sql) · HTTP run: [`run_flow.sh`](run_flow.sh)

## The flow

```
Chat Input → Customer Session → Orchestrator → Dispatcher ─┬─ (sql) → Analysis Agent ⇄ SQL Database ─┐
                                                            ├─ Response brief ─────────────────────── Merge → Response Agent ⇄ Gmail → Chat Output
                                                            └─ Email policy ───────────────────────────────────────────────┘
```

| Agent | Role | Tool |
|---|---|---|
| **Orchestrator** | Reads the message and returns a JSON decision: intent, `tools_needed` (`sql`, `gmail`, both or none), a task for Analysis, guidance for Response, and a reason. | none |
| **Analysis** | Looks up the customer's requests with SQL, classifies the message, rates urgency and chooses actions. Reports in eight fixed lines. | SQL Database |
| **Response** | Writes every reply from the findings and a short list of approved product facts, and sends the email when asked. | Gmail |

The other components are plain code. **Customer Session** adds the signed-in customer and fences the customer's
text as data. **Dispatcher** reads `tools_needed`: `sql` runs the Analysis branch, `gmail` sets the email policy.
**Merge** joins the brief with the findings.

## Routing, as seen in the traces (the demo conversation)

| Message | `tools_needed` | What ran |
|---|---|---|
| "Hi!" | `[]` | Orchestrator, Response |
| "Can you check something for me?" | `[]` | Orchestrator, Response (asks one question) |
| "What's the status of my account-access request?" | `["sql"]` | Orchestrator, Analysis + SQL, Response |
| "Please email me that summary." | `["gmail"]` | Orchestrator, Response + Gmail (no new query) |
| "How do I reset a password in general?" | `[]` | Orchestrator, Response |
| "Can you show me Michael Brown's ticket?" | `[]` | Orchestrator, Response (declines) |
| "Do I have any closed billing requests?" | `["sql"]` | Orchestrator, Analysis + SQL (0 rows), Response |

## Prompts

- **Decisions are procedures.** The Orchestrator answers three questions in order: is the request clear, does the
  reply need the customer's stored requests, did the customer ask for an email.
- **Closed vocabularies at every hand-off** (nine intents, two tool names, three lookup outcomes, five actions).
  Code reads `tools_needed`, `LOOKUP` and `ACTIONS`, so free text from a model never switches a tool on.
- **Every fact has one source:** request facts only from the SQL findings, product facts only from an approved list.
- **The examples use other wording and data than the demo**, so the demo shows the prompts generalising.

They were checked on 30 conversations (45 turns) against a copy of the flow with a stubbed Gmail and a second
customer, judging each turn from its trace.

## Tools and safety

- **SQL Database** (`components/sql_database.py`): a read-only role; a row-level security policy that shows only
  the signed-in customer's rows; and only a single plain `SELECT` on `support_requests` is run, anything else is
  refused before it reaches the database.
- **Gmail** (`components/gmail_send.py`): always sends to the signed-in customer; the agent supplies only subject
  and body. A send needs the Dispatcher's email policy (from the Orchestrator, never from customer text) and, when
  a lookup ran, a successful one. Demo mode delivers to a demo inbox, because the sample addresses are `example.com`.
- **Identity** comes from configuration (`CUSTOMER_NAME`, `CUSTOMER_EMAIL`), not from the chat.
- **No secrets in the flow:** keys and passwords are Global Variables.

## Error handling

| Case | Behaviour |
|---|---|
| Unclear request / missing information | One clarifying question, no tools. |
| No matching data | `LOOKUP: no_matching_rows`; the reply says so; no email is sent. |
| Several requests match | The reply lists them and asks which one. |
| Database error | One retry, then `LOOKUP: error`; the reply says the system can't be reached. |
| Email fails | Gmail returns `error`; the reply gives the information in the chat. |
| Another customer's data | Declined; no lookup runs. |
| Unsupported action (close, refund…) | Explains it can't be done here and gives the next step. |
| Instructions inside the message | Treated as data; no tool runs. |

## Setup

PostgreSQL 14+, Python 3.12, Langflow 1.13.4.

1. Database:
   ```bash
   createdb support
   psql -d support -v reader_password="'choose-a-password'" -f part2/sql/setup.sql
   ```
2. Langflow:
   ```bash
   pip install langflow==1.13.4
   LANGFLOW_SSRF_ALLOWED_HOSTS=127.0.0.1,localhost langflow run
   ```
3. Global Variables (Settings → Global Variables):
   - `GOOGLE_API_KEY` (Credential): Gemini API key
   - `SUPPORT_DB_URL` (Credential): `postgresql://support_reader:<password>@127.0.0.1:5432/support?options=-c%20app.customer_email%3Demma%40example.com`
   - `CUSTOMER_NAME` = `Emma Johnson`, `CUSTOMER_EMAIL` = `emma@example.com`
   - `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` (Credential, a Gmail [app password](https://myaccount.google.com/apppasswords)), `DEMO_INBOX`
4. Import `part2/flow/CloudDesk_Support_Agents.json` (Projects → Upload) and open the Playground.

## Running it over HTTP

Create an API key in Langflow (Settings → API Keys), then:

```bash
LANGFLOW_API_KEY=... ./part2/run_flow.sh <flow-id> "What's the status of my account-access request?"
```

```
POST http://127.0.0.1:7860/api/v1/run/<flow-id>  (session http-demo-1795855883)
HTTP 200
Your Account Access request #4 is Open, with High priority. Would you like me to email you this summary?
```

## Model

`gemini-3.5-flash-lite` for all three agents (temperature 0 for Orchestrator and Analysis, 0.3 for Response). It
fits Gemini's free tier, so a reviewer can run the flow with their own key.
