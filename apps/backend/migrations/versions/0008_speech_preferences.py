"""Account-scoped speech preferences and encrypted BYOK credentials."""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = depends_on = None


def upgrade():
    op.execute('''CREATE TABLE homate.speech_preferences (
        user_id TEXT PRIMARY KEY REFERENCES homate.users(id) ON DELETE CASCADE,
        provider TEXT NOT NULL, voice TEXT NOT NULL, style TEXT NOT NULL,
        contextual BOOLEAN NOT NULL DEFAULT true,
        encrypted_key TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')


def downgrade():
    op.execute('DROP TABLE homate.speech_preferences')
