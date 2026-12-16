"""Share speech preferences per home, retaining only an active admin's config."""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = depends_on = None


def upgrade():
    op.execute('''CREATE TABLE homate.home_speech_preferences (
        home_id TEXT PRIMARY KEY REFERENCES homate.homes(id) ON DELETE CASCADE,
        provider TEXT NOT NULL, voice TEXT NOT NULL, style TEXT NOT NULL,
        contextual BOOLEAN NOT NULL DEFAULT true,
        encrypted_key TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
    # Never promote a member's personal credential into a shared house key.
    # For multiple admins choose the latest saved configuration deterministically.
    op.execute('''INSERT INTO homate.home_speech_preferences
        SELECT DISTINCT ON (u.home_id) u.home_id, p.provider, p.voice, p.style,
            p.contextual, p.encrypted_key, p.updated_at
        FROM homate.speech_preferences p JOIN homate.users u ON u.id=p.user_id
        WHERE u.role='admin' AND u.is_active=1
        ORDER BY u.home_id, p.updated_at DESC, u.id''')
    op.execute('DROP TABLE homate.speech_preferences')
    op.execute('ALTER TABLE homate.home_speech_preferences RENAME TO speech_preferences')


def downgrade():
    op.execute('''CREATE TABLE homate.user_speech_preferences (
        user_id TEXT PRIMARY KEY REFERENCES homate.users(id) ON DELETE CASCADE,
        provider TEXT NOT NULL, voice TEXT NOT NULL, style TEXT NOT NULL,
        contextual BOOLEAN NOT NULL DEFAULT true,
        encrypted_key TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
    op.execute('''INSERT INTO homate.user_speech_preferences
        SELECT u.id, p.provider, p.voice, p.style, p.contextual, p.encrypted_key, p.updated_at
        FROM homate.speech_preferences p JOIN homate.users u ON u.home_id=p.home_id
        WHERE u.role='admin' AND u.is_active=1''')
    op.execute('DROP TABLE homate.speech_preferences')
    op.execute('ALTER TABLE homate.user_speech_preferences RENAME TO speech_preferences')
