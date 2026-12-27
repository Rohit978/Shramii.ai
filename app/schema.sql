CREATE TABLE IF NOT EXISTS runs (
    id uuid PRIMARY KEY,
    service_day date NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    run_id uuid REFERENCES runs,
    id int,
    name text NOT NULL,
    opt_out boolean NOT NULL DEFAULT false,
    PRIMARY KEY (run_id,id)
);
CREATE TABLE IF NOT EXISTS technicians (
    run_id uuid REFERENCES runs,
    id int,
    name text NOT NULL,
    PRIMARY KEY (run_id,id)
);
CREATE TABLE IF NOT EXISTS visits (
    run_id uuid,
    id int,
    status text NOT NULL DEFAULT 'pending',
    reason text NOT NULL DEFAULT 'Awaiting a reply',
    PRIMARY KEY (run_id,id),
    FOREIGN KEY (run_id,id) REFERENCES customers
);
CREATE TABLE IF NOT EXISTS schedule (
    run_id uuid,
    tech int,
    slot text CHECK (slot IN ('09:00','11:00','14:00','16:00')),
    visit int NOT NULL,
    PRIMARY KEY (run_id,tech,slot),
    UNIQUE (run_id,visit),
    FOREIGN KEY (run_id,visit) REFERENCES visits,
    FOREIGN KEY (run_id,tech) REFERENCES technicians
);
CREATE TABLE IF NOT EXISTS waiting (
    run_id uuid,
    customer int,
    priority int NOT NULL,
    PRIMARY KEY (run_id,customer),
    FOREIGN KEY (run_id,customer) REFERENCES customers
);
CREATE TABLE IF NOT EXISTS responses (
    run_id uuid,
    event_id uuid,
    visit int NOT NULL,
    choice text NOT NULL,
    reply text NOT NULL,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id,event_id),
    FOREIGN KEY (run_id,visit) REFERENCES visits
);
CREATE TABLE IF NOT EXISTS outbox (
    run_id uuid,
    event_id uuid,
    document jsonb NOT NULL,
    PRIMARY KEY (run_id,event_id),
    FOREIGN KEY (run_id,event_id) REFERENCES responses
);
