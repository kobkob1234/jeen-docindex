-- Support database for the Langflow flow (Part 2). Run once as a superuser:
--   createdb support
--   psql -d support -v reader_password="'<choose one>'" -f part2/sql/setup.sql
-- Safe to run again: it recreates the table and its sample rows.

-- Table and sample data, exactly as given in the assignment
DROP TABLE IF EXISTS support_requests;

CREATE TABLE support_requests (
    id SERIAL PRIMARY KEY,
    customer_name VARCHAR(100),
    email VARCHAR(255),
    category VARCHAR(100),
    priority VARCHAR(50),
    status VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO support_requests
(customer_name, email, category, priority, status)
VALUES
('John Smith', 'john@example.com', 'Login Issue', 'High', 'Open'),
('Sarah Cohen', 'sarah@example.com', 'Billing', 'Medium', 'In Progress'),
('David Levi', 'david@example.com', 'Technical Support', 'Low', 'Closed'),
('Emma Johnson', 'emma@example.com', 'Account Access', 'High', 'Open'),
('Michael Brown', 'michael@example.com', 'Subscription', 'Medium', 'Open');

-- Read-only role used by the flow's SQL tool
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'support_reader') THEN
        CREATE ROLE support_reader LOGIN;
    END IF;
END $$;
ALTER ROLE support_reader PASSWORD :reader_password;
ALTER ROLE support_reader SET default_transaction_read_only = on;

REVOKE ALL ON SCHEMA public FROM support_reader;
GRANT USAGE ON SCHEMA public TO support_reader;
GRANT SELECT ON support_requests TO support_reader;

-- Each connection sees only the signed-in customer's rows. The customer is set per connection
-- (options=-c app.customer_email=...); with no customer set, no rows are visible.
ALTER TABLE support_requests ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_requests ON support_requests;
CREATE POLICY own_requests ON support_requests
    FOR SELECT TO support_reader
    USING (email = current_setting('app.customer_email', true));
