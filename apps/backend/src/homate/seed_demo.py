"""Explicit opt-in demo seed: python -m homate.seed_demo."""
from homate.config import get_settings
from homate.infrastructure.postgres.household import init_and_seed, HOME_ID
from homate.infrastructure.postgres.connection import connect

def main():
    url = get_settings().database_url
    with connect(url) as conn:
        if conn.execute('SELECT 1 FROM homes LIMIT 1').fetchone() and not conn.execute('SELECT 1 FROM homes WHERE id=%s',(HOME_ID,)).fetchone():
            raise SystemExit('Hub already has a personal house; use an empty demo database.')
    init_and_seed(url,seed_demo=True)
    print('Demo data ready. Restart backend to load the hub runtime.')

if __name__ == '__main__': main()
