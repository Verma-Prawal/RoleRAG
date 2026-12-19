-- Synthetic HR / IT database for Lumora Systems (fictional). All people are invented.
CREATE TABLE employees (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL,
    department TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT NOT NULL,
    manager TEXT,
    annual_salary_inr INTEGER NOT NULL
);

INSERT INTO employees VALUES
 (1, 'Ananya Rao',   'ananya.rao@lumora.example',   '+91 99887 76655', 'Engineering', 'Senior Software Engineer', 'Hyderabad', 'Vikram Iyer', 3600000),
 (2, 'Vikram Iyer',  'vikram.iyer@lumora.example',  '+91 98123 45678', 'Engineering', 'Engineering Manager',      'Bengaluru', NULL,          5200000),
 (3, 'Sneha Kapoor', 'sneha.kapoor@lumora.example', '+91 97654 32109', 'Finance',     'Financial Analyst',        'Bengaluru', 'Arjun Nair',  1900000),
 (4, 'Arjun Nair',   'arjun.nair@lumora.example',   '+91 96543 21098', 'Finance',     'Head of Finance',          'Mumbai',    NULL,          6100000),
 (5, 'Priya Sharma', 'priya.sharma@lumora.example', '+91 95432 10987', 'HR',          'Compensation Lead',        'Hyderabad', NULL,          3100000),
 (6, 'Rahul Mehta',  'rahul.mehta@lumora.example',  '+91 91234 56789', 'Engineering', 'Platform Engineer',        'Hyderabad', 'Vikram Iyer', 2400000);

CREATE TABLE it_tickets (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    status TEXT NOT NULL,
    resolution TEXT
);

INSERT INTO it_tickets VALUES
 (101, 'VPN error 809 when working from home', 'Network', 'Resolved', 'Restart the GlobalConnect client and approve the MFA prompt; if it persists, re-install the client from the self-service portal.'),
 (102, 'Laptop does not lock automatically',    'Endpoint', 'Resolved', 'The screen-lock policy was re-applied through device management; laptops must lock after 5 minutes of inactivity.'),
 (103, 'Cannot access GitHub organisation',      'Access',   'Resolved', 'GitHub access requires MFA to be enabled; the user enrolled in MFA and was re-invited to the organisation.'),
 (104, 'Printer on 3rd floor jams often',        'Hardware', 'Open',     NULL);
