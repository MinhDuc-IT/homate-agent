"""Existing regression fixtures explicitly opt into the demonstration seed."""
import os
os.environ.setdefault('DEMO_SEED_ON_START', 'true')
