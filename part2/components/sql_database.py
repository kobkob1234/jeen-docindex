"""SQL Database tool: Langflow's built-in SQL Database component with three changes.

- The connection URL is a secret field, so it can hold a Credential global variable and never
  appears in outputs, logs or traces (the built-in field is plain text).
- The agent passes only the query; whether to include column names and errors is fixed here.
- Only a single plain SELECT on support_requests is run. The row policy filters on a session
  setting, and a query that calls set_config() could change it, so anything outside a short list
  of words is refused before it reaches the database.
"""

import re

from lfx.components.data_source.sql_executor import SQLComponent
from lfx.io import BoolInput, MultilineInput, Output, SecretStrInput
from lfx.schema.dataframe import DataFrame

ALLOWED_WORDS = frozenset("""
    select distinct from where and or not in is null like ilike between order by asc desc limit offset
    group having case when then else end any array true false
    lower upper count min max date cast text timestamp current_date now interval
    support_requests id customer_name email category priority status created_at
""".split())
HOW_TO = ("Use one SELECT on support_requests with its columns, comparisons, LIKE or ILIKE, lower(), "
          "ORDER BY and LIMIT, and no table alias.")


def statement_problem(query: str) -> str:
    """Why a query is refused; "" for a single plain SELECT on support_requests."""
    bare = re.sub(r"'(?:[^']|'')*'", "''", query)   # string literals can neither hide nor supply a keyword
    if '"' in bare or "--" in bare or "/*" in bare or ";" in bare.rstrip().rstrip(";"):
        return "comments, quoted identifiers and a second statement are not allowed"
    bare = re.sub(r"\bas\s+[a-z_][a-z0-9_]*", " ", bare.lower())   # "AS name" only names a column or a type
    words = re.findall(r"[a-z_][a-z0-9_]*", bare)
    if not words or words[0] != "select" or "support_requests" not in words:
        return "only a SELECT on support_requests is allowed"
    unknown = sorted(set(words) - ALLOWED_WORDS)
    return f"not allowed here: {', '.join(unknown)}" if unknown else ""


class SupportSQLDatabaseComponent(SQLComponent):
    display_name = "SQL Database"
    description = (
        "Run one read-only SELECT on support_requests(id, customer_name, email, category, priority, status, "
        "created_at). Only the signed-in customer's rows are visible. Returns the rows as a text table, "
        "'Empty Table' when nothing matches, or text starting with 'An error occurred' when the query is "
        "refused or the database cannot be reached."
    )
    icon = "database"
    name = "SupportSQLDatabase"

    inputs = [
        SecretStrInput(name="database_url", display_name="Database URL", value="SUPPORT_DB_URL", required=True),
        MultilineInput(name="query", display_name="SQL Query", tool_mode=True, required=True,
                       info="One SELECT statement on support_requests, filtered by the signed-in customer's "
                            "email. No other table, no function beyond lower() and count(), no table alias, "
                            "no comment and no second statement."),
        BoolInput(name="include_columns", display_name="Include Columns", value=True, advanced=True),
        BoolInput(name="add_error", display_name="Add Error", value=True, advanced=True),
    ]
    outputs = [Output(display_name="Result Table", name="run_sql_query", method="run_sql_query")]

    def run_sql_query(self) -> DataFrame:
        problem = statement_problem(self.query or "")
        if problem:
            # worded like the built-in component's own errors, which the Analysis prompt describes
            raise ValueError(f"An error occurred while running the SQL Query: {problem}. {HOW_TO}")
        return super().run_sql_query()
