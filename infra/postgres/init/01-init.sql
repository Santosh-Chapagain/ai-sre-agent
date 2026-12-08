-- Runs ONCE, when the Postgres container starts with an empty data volume.
-- To re-run: docker compose down -v (deletes the volume) and start again.

-- pg_stat_statements records timing for every query shape: the standard tool for
-- finding slow queries. The DB investigation tool will read it later.
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

CREATE TABLE products (
    id          SERIAL  PRIMARY KEY,
    name        TEXT    NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    stock       INTEGER NOT NULL CHECK (stock >= 0)
);

CREATE TABLE orders (
    id           BIGSERIAL   PRIMARY KEY,
    product_id   INTEGER     NOT NULL REFERENCES products (id),
    quantity     INTEGER     NOT NULL CHECK (quantity > 0),
    amount_cents INTEGER     NOT NULL,
    status       TEXT        NOT NULL,
    payment_id   BIGINT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_orders_created_at ON orders (created_at);
CREATE INDEX idx_orders_product_id ON orders (product_id);

CREATE TABLE payments (
    id           BIGSERIAL   PRIMARY KEY,
    order_id     BIGINT      NOT NULL REFERENCES orders (id),
    amount_cents INTEGER     NOT NULL,
    status       TEXT        NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_payments_order_id ON payments (order_id);

-- 50 products with large stock so the load generator never sells out.
INSERT INTO products (name, price_cents, stock)
SELECT
    (ARRAY['Desk Lamp', 'Coffee Mug', 'Notebook', 'Headphones', 'Backpack',
           'Water Bottle', 'Keyboard', 'Mouse Pad', 'Phone Stand', 'Sticker Pack'])[1 + (g % 10)]
        || ' #' || g,
    500 + (g * 137) % 9500,
    1000000
FROM generate_series(1, 50) AS g;

-- Separate database for the AI SRE platform itself (Day 3+):
-- vector store for RAG, LangGraph checkpoints, LLM cost log.
CREATE DATABASE sre;
\connect sre
CREATE EXTENSION IF NOT EXISTS vector;

-- Knowledge base for RAG (runbooks + past incidents), filled by LangChain PGVector (Day 4)
CREATE DATABASE knowledge;
\connect knowledge
CREATE EXTENSION IF NOT EXISTS vector;
