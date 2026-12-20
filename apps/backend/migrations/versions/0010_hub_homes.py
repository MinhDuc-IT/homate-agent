"""Persistent local hub selection and explicit scene ownership."""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = depends_on = None


def upgrade():
    op.execute('ALTER TABLE homate.homes ADD COLUMN simulation_scene TEXT')
    op.execute("UPDATE homate.homes SET simulation_scene='casa' WHERE id='home-michelin-bois'")
    op.execute('''CREATE TABLE homate.hub_state (
        singleton BOOLEAN PRIMARY KEY DEFAULT true CHECK(singleton),
        active_home_id TEXT NOT NULL REFERENCES homate.homes(id),
        version BIGINT NOT NULL DEFAULT 0,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')


def downgrade():
    op.execute('DROP TABLE homate.hub_state')
    op.execute('ALTER TABLE homate.homes DROP COLUMN simulation_scene')
