"""Model catalog, installed devices and durable knowledge ingestion jobs."""
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = depends_on = None


def upgrade():
    op.execute('''CREATE TABLE homate.device_models (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, brand TEXT NOT NULL, model TEXT NOT NULL,
        kind TEXT NOT NULL, controls JSONB NOT NULL, initial_state JSONB NOT NULL,
        document TEXT NOT NULL, document_version TEXT NOT NULL);
        CREATE TABLE homate.model_conflicts (
            model_id TEXT NOT NULL REFERENCES homate.device_models(id),
            conflicts_with TEXT NOT NULL REFERENCES homate.device_models(id),
            scope TEXT NOT NULL CHECK(scope IN ('same_room','same_home','explicit')),
            on_conflict TEXT NOT NULL CHECK(on_conflict IN ('reject','ask','auto_off_other')),
            PRIMARY KEY(model_id,conflicts_with));
        ALTER TABLE homate.devices ADD COLUMN model_id TEXT REFERENCES homate.device_models(id);
        ALTER TABLE homate.devices ADD COLUMN removed_at TIMESTAMPTZ;
        CREATE TABLE homate.device_knowledge_jobs (
            device_id TEXT PRIMARY KEY REFERENCES homate.devices(id) ON DELETE CASCADE,
            home_id TEXT NOT NULL REFERENCES homate.homes(id),
            requested_by TEXT NOT NULL REFERENCES homate.users(id),
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','processing','ready','error')),
            error TEXT, document_id TEXT, document_version TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now());''')


def downgrade():
    op.execute('DROP TABLE homate.device_knowledge_jobs')
    op.execute('ALTER TABLE homate.devices DROP COLUMN removed_at, DROP COLUMN model_id')
    op.execute('DROP TABLE homate.model_conflicts')
    op.execute('DROP TABLE homate.device_models')
