import os
import sys

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# add model's parent directory to sys.path so we can import models
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.models import Base

# add metadata for 'autogenerate' support
target_metadata = Base.metadata
other_metadata = None

# Skip fileConfig to avoid logging config issues in sandboxed environment
# fileConfig(config.config_file_name)

# other configuration relationeds to here
