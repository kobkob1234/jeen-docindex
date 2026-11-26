"""SQL Database tool: Langflow's built-in SQL Database component with two changes.

- The connection URL is a secret field, so it can hold a Credential global variable and never
  appears in outputs, logs or traces (the built-in field is plain text).
- The agent passes only the query; whether to include column names and errors is fixed here.
"""

from lfx.components.data_source.sql_executor import SQLComponent
from lfx.io import BoolInput, MultilineInput, Output, SecretStrInput


class SupportSQLDatabaseComponent(SQLComponent):
    display_name = "SQL Database"
    description = (
        "Run one read-only SELECT on the support_requests table and return the rows. "
        "Only the signed-in customer's rows are visible."
    )
    icon = "database"
    name = "SupportSQLDatabase"

    inputs = [
        SecretStrInput(name="database_url", display_name="Database URL", value="SUPPORT_DB_URL", required=True),
        MultilineInput(name="query", display_name="SQL Query", tool_mode=True, required=True,
                       info="A single SELECT statement."),
        BoolInput(name="include_columns", display_name="Include Columns", value=True, advanced=True),
        BoolInput(name="add_error", display_name="Add Error", value=True, advanced=True),
    ]
    outputs = [Output(display_name="Result Table", name="run_sql_query", method="run_sql_query")]
