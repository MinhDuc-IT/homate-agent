"""Operational events, personal read receipts and first-home bootstrap."""
from alembic import op
revision = '0012'
down_revision = '0011'
branch_labels = depends_on = None

def upgrade():
    op.execute('ALTER TABLE homate.hub_state ALTER COLUMN active_home_id DROP NOT NULL')
    op.execute('''CREATE TABLE homate.activity_events (
        id UUID PRIMARY KEY, home_id TEXT NOT NULL REFERENCES homate.homes(id),
        actor_id TEXT REFERENCES homate.users(id), source TEXT NOT NULL,
        subject TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL,
        details JSONB NOT NULL DEFAULT '{}', notify BOOLEAN NOT NULL DEFAULT false,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
    op.execute('CREATE INDEX activity_home_time ON homate.activity_events(home_id,created_at DESC)')
    op.execute('''CREATE TABLE homate.notification_reads (
        event_id UUID REFERENCES homate.activity_events(id) ON DELETE CASCADE,
        user_id TEXT REFERENCES homate.users(id), read_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(event_id,user_id))''')
    op.execute('''CREATE TABLE homate.device_presence (
        device_id TEXT PRIMARY KEY REFERENCES homate.devices(id), status TEXT NOT NULL)''')

def downgrade():
    op.execute('DROP TABLE homate.device_presence,homate.notification_reads,homate.activity_events')
    op.execute('DELETE FROM homate.hub_state WHERE active_home_id IS NULL')
    op.execute('ALTER TABLE homate.hub_state ALTER COLUMN active_home_id SET NOT NULL')
