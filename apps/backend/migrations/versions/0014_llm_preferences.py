"""Home-scoped language model configuration."""
from alembic import op

revision = '0014'
down_revision = '0013'
branch_labels = depends_on = None


def upgrade():
    op.execute('''CREATE TABLE homate.llm_preferences (
        home_id TEXT PRIMARY KEY REFERENCES homate.homes(id) ON DELETE CASCADE,
        source TEXT NOT NULL CHECK(source IN ('environment','home')),
        provider TEXT NOT NULL CHECK(provider IN ('openai','openrouter')),
        model TEXT NOT NULL, encrypted_key TEXT,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')


def downgrade():
    op.execute('DROP TABLE homate.llm_preferences')
