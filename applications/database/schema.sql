-- Reference schema automatically initialized by applications/backend/app.py.
-- Do not run against an unrelated database.
CREATE TABLE IF NOT EXISTS tasks (
    id BIGSERIAL PRIMARY KEY,
    title VARCHAR(160) NOT NULL,
    done BOOLEAN NOT NULL DEFAULT FALSE
);
