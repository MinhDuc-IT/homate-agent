"""Persist PIN attempt budgets across processes and restarts."""
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = depends_on = None


def upgrade():
    op.execute('''CREATE TABLE homate.pin_attempts (
        subject TEXT PRIMARY KEY, attempts INTEGER NOT NULL CHECK (attempts >= 0),
        window_start TIMESTAMPTZ NOT NULL DEFAULT now())''')
    op.execute('CREATE INDEX pin_attempts_window ON homate.pin_attempts(window_start)')


def downgrade():
    op.execute('DROP TABLE homate.pin_attempts')
