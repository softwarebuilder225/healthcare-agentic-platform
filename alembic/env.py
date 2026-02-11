import os
import warnings
from logging.config import fileConfig
from alembic import context
from sqlalchemy import create_engine

# Suppress deprecation warnings from paramiko/cryptography (SSH tunnel)
warnings.filterwarnings('ignore', category=DeprecationWarning, module='paramiko')

# =============================================================================
# ALEMBIC DATABASE CONFIGURATION
# Set environment variables before importing database configuration
# Override these by setting environment variables before running alembic:
# export TYPE=portal && alembic revision --autogenerate -m "message"
# =============================================================================
os.environ.setdefault('TYPE', 'portal')           # Database type: 'portal' or 'website'

# Import your standard synchronous database connection from session.py
from common.db.session import get_sync_connection_url, close_ssh_tunnel

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# Import your SQLAlchemy models here
# Example:
# from common.sqlalchemy_models import Base
# target_metadata = Base.metadata
target_metadata = None

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    try:
        # Use standard database configuration
        url = get_sync_connection_url()
    except Exception as e:
        # Fallback to config file URL if standard method fails
        url = config.get_main_option("sqlalchemy.url")
        if not url:
            raise Exception(f"Could not get database URL: {e}")
    
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    try:
        # Get connection URL using standard method
        connection_url = get_sync_connection_url()
        
        print("****Connecting to database using standard configuration****")
        
        # Create SQLAlchemy engine
        engine = create_engine(connection_url)
        
        # Configure Alembic context
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata
            )
            
            # Run migrations
            with context.begin_transaction():
                context.run_migrations()
                
    except Exception as e:
        print(f"Error in run_migrations_online: {e}")
        raise
    finally:
        # Always clean up resources
        close_ssh_tunnel()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
