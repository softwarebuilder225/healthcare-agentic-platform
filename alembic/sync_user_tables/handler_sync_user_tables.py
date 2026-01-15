import psycopg2
import secrets
import string
import os
from contextlib import contextmanager

# Import existing functions
from common.db.config import get_parameter_value, get_secret_value
from common.utils.config_settings import get_settings

# Track SSH tunnels for multiple databases
_db_tunnels = {}


def generate_password(length: int = 32) -> str:
    """Generate a secure random password"""
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def setup_tunnel_for_db(db_type: str):
    """
    Set up SSH tunnel for a specific database type.
    Returns tunnel object and local port.
    """
    settings = get_settings()
    
    if db_type in _db_tunnels:
        tunnel = _db_tunnels[db_type]
        if tunnel and tunnel.is_active:
            return tunnel
    
    from sshtunnel import SSHTunnelForwarder
    
    # Get SSH configuration
    ssh_key_id = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/cdk/kitsa_pre_cicd_infra/bastion_ec2_key_id'
    )
    ssh_key_contents = get_parameter_value(
        f'/ec2/keypair/{ssh_key_id}', 
        with_decryption=True
    )
    ssh_host = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/cdk/kitsa_pre_cicd_infra/bastion_ec2_public_dns_name'
    )
    ssh_username = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/cdk/kitsa_pre_cicd_infra/bastion_ec2_username'
    )
    
    # Get database proxy endpoint
    proxy_endpoint = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/{db_type}/cdk/rds_pgdb/proxy_endpoint'
    )
    
    # Write SSH key to temp file
    import tempfile
    import platform
    temp_key_file = tempfile.NamedTemporaryFile(mode='w', suffix='.pem', delete=False)
    temp_key_file.write(ssh_key_contents)
    temp_key_file.close()
    
    if platform.system() != 'Windows':
        os.chmod(temp_key_file.name, 0o600)
    
    print(f"  Setting up SSH tunnel for {db_type} database via {ssh_host}...")
    
    # Create SSH tunnel
    tunnel = SSHTunnelForwarder(
        (ssh_host, 22),
        ssh_username=ssh_username,
        ssh_pkey=temp_key_file.name,
        remote_bind_address=(proxy_endpoint, 5432),
        local_bind_address=('127.0.0.1', 0),
        set_keepalive=10
    )
    
    tunnel.start()
    _db_tunnels[db_type] = tunnel
    
    print(f"  ✓ SSH tunnel for {db_type} established on localhost:{tunnel.local_bind_port}")
    
    return tunnel


def cleanup_tunnels():
    """Close all SSH tunnels"""
    for db_type, tunnel in _db_tunnels.items():
        if tunnel and tunnel.is_active:
            print(f"  Closing SSH tunnel for {db_type}...")
            tunnel.stop()
    _db_tunnels.clear()


@contextmanager
def get_db_connection(db_type: str):
    """
    Get a psycopg2 connection for the specified database type.
    Automatically handles SSH tunneling when RUN_LOCAL=true.
    
    Args:
        db_type: 'website' or 'portal'
    """
    settings = get_settings()
    
    # Get database credentials
    secret_arn = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/{db_type}/cdk/rds_pgdb/secret_arn'
    )
    
    secret = get_secret_value(secret_arn)
    proxy_endpoint = get_parameter_value(
        f'/{settings.PROJECT_NAME}/{settings.STAGE}/{db_type}/cdk/rds_pgdb/proxy_endpoint'
    )
    
    # Determine host and port based on SSH tunnel
    if settings.USE_SSH_TUNNEL:
        tunnel = setup_tunnel_for_db(db_type)
        host = '127.0.0.1'
        port = tunnel.local_bind_port
    else:
        host = proxy_endpoint
        port = 5432
    
    # Connect to database
    conn = psycopg2.connect(
        host=host,
        port=port,
        database=secret['dbname'],
        user=secret['username'],
        password=secret['password']
    )
    conn.autocommit = True
    
    try:
        yield conn
    finally:
        conn.close()


def table_exists(conn, schema: str, table: str) -> bool:
    """Check if a table exists in the database"""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = %s 
                AND table_name = %s
            )
        """, (schema, table))
        return cur.fetchone()[0]


def get_table_ddl(conn, schema: str, table: str) -> str:
    """
    Generate CREATE TABLE statement by querying the table structure.
    Returns DDL that can recreate the table with same structure.
    """
    with conn.cursor() as cur:
        # Get table columns with their properties
        cur.execute("""
            SELECT 
                c.column_name,
                c.data_type,
                c.character_maximum_length,
                c.numeric_precision,
                c.numeric_scale,
                c.is_nullable,
                c.column_default,
                c.udt_name,
                c.is_identity,
                c.identity_generation
            FROM information_schema.columns c
            WHERE c.table_schema = %s 
            AND c.table_name = %s
            ORDER BY c.ordinal_position
        """, (schema, table))
        
        columns = cur.fetchall()
        if not columns:
            raise ValueError(f"Table {schema}.{table} not found or has no columns")
        
        # Build column definitions
        col_defs = []
        for col in columns:
            col_name, data_type, char_len, num_precision, num_scale, is_nullable, col_default, udt_name, is_identity, identity_gen = col
            
            # Build data type string
            if data_type == 'ARRAY':
                col_type = udt_name.upper().replace('_', '') + '[]'
            elif data_type == 'USER-DEFINED':
                col_type = f'"{schema}".{udt_name}'
            elif data_type == 'character varying':
                col_type = f'VARCHAR({char_len})' if char_len else 'VARCHAR'
            elif data_type == 'character':
                col_type = f'CHAR({char_len})' if char_len else 'CHAR'
            elif data_type == 'numeric' and num_precision:
                if num_scale:
                    col_type = f'NUMERIC({num_precision},{num_scale})'
                else:
                    col_type = f'NUMERIC({num_precision})'
            elif data_type == 'timestamp with time zone':
                col_type = 'TIMESTAMP WITH TIME ZONE'
            elif data_type == 'timestamp without time zone':
                col_type = 'TIMESTAMP'
            else:
                col_type = data_type.upper()
            
            # Build column definition
            col_def = f'"{col_name}" {col_type}'
            
            # Add identity if present
            if is_identity == 'YES':
                if identity_gen == 'ALWAYS':
                    col_def += ' GENERATED ALWAYS AS IDENTITY'
                else:
                    col_def += ' GENERATED BY DEFAULT AS IDENTITY'
            
            # Add NOT NULL constraint
            if is_nullable == 'NO' and is_identity != 'YES':
                col_def += ' NOT NULL'
            
            # Add default (skip for identity columns and nextval sequences)
            if col_default and is_identity != 'YES' and not col_default.startswith('nextval'):
                col_def += f' DEFAULT {col_default}'
            
            col_defs.append(col_def)
        
        # Get primary key
        cur.execute("""
            SELECT c.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.constraint_column_usage AS ccu USING (constraint_schema, constraint_name)
            JOIN information_schema.columns AS c ON c.table_schema = tc.constraint_schema
                AND tc.table_name = c.table_name AND ccu.column_name = c.column_name
            WHERE tc.constraint_type = 'PRIMARY KEY' 
            AND tc.table_schema = %s 
            AND tc.table_name = %s
            ORDER BY c.ordinal_position
        """, (schema, table))
        
        pk_columns = [row[0] for row in cur.fetchall()]
        if pk_columns:
            quoted_cols = [f'"{col}"' for col in pk_columns]
            pk_def = f"PRIMARY KEY ({', '.join(quoted_cols)})"
            col_defs.append(pk_def)
        
        # Get unique constraints
        cur.execute("""
            SELECT tc.constraint_name
            FROM information_schema.table_constraints tc
            WHERE tc.constraint_type = 'UNIQUE'
            AND tc.table_schema = %s 
            AND tc.table_name = %s
        """, (schema, table))
        
        unique_constraints = cur.fetchall()
        for (constraint_name,) in unique_constraints:
            # Get columns for this unique constraint
            cur.execute("""
                SELECT c.column_name
                FROM information_schema.constraint_column_usage AS ccu
                JOIN information_schema.columns AS c 
                    ON c.table_schema = ccu.table_schema
                    AND c.table_name = ccu.table_name 
                    AND c.column_name = ccu.column_name
                WHERE ccu.constraint_schema = %s
                AND ccu.table_name = %s
                AND ccu.constraint_name = %s
                ORDER BY c.ordinal_position
            """, (schema, table, constraint_name))
            
            unique_columns = [row[0] for row in cur.fetchall()]
            if unique_columns:
                quoted_cols = [f'"{col}"' for col in unique_columns]
                unique_def = f"CONSTRAINT {constraint_name} UNIQUE ({', '.join(quoted_cols)})"
                col_defs.append(unique_def)
        
        # Build CREATE TABLE statement
        ddl = f'CREATE TABLE "{schema}"."{table}" (\n  '
        ddl += ',\n  '.join(col_defs)
        ddl += '\n)'
        
        return ddl


def create_schema_if_not_exists(conn, schema: str):
    """Create schema if it doesn't exist"""
    with conn.cursor() as cur:
        cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        print(f"✓ Ensured schema '{schema}' exists")


def create_enum_types(source_conn, target_conn, schema: str, table: str):
    """
    Create enum types used by the table if they don't exist in target.
    """
    with source_conn.cursor() as cur:
        # Get all USER-DEFINED types used by this table
        cur.execute("""
            SELECT DISTINCT c.udt_name
            FROM information_schema.columns c
            WHERE c.table_schema = %s 
            AND c.table_name = %s
            AND c.data_type = 'USER-DEFINED'
        """, (schema, table))
        
        enum_types = [row[0] for row in cur.fetchall()]
        
        for enum_name in enum_types:
            # Get enum values from source
            cur.execute("""
                SELECT e.enumlabel
                FROM pg_type t
                JOIN pg_enum e ON t.oid = e.enumtypid
                JOIN pg_namespace n ON t.typnamespace = n.oid
                WHERE n.nspname = %s
                AND t.typname = %s
                ORDER BY e.enumsortorder
            """, (schema, enum_name))
            
            enum_values = [row[0] for row in cur.fetchall()]
            
            if enum_values:
                # Check if enum exists in target
                with target_conn.cursor() as target_cur:
                    target_cur.execute("""
                        SELECT EXISTS (
                            SELECT 1
                            FROM pg_type t
                            JOIN pg_namespace n ON t.typnamespace = n.oid
                            WHERE n.nspname = %s
                            AND t.typname = %s
                        )
                    """, (schema, enum_name))
                    
                    enum_exists = target_cur.fetchone()[0]
                    
                    if not enum_exists:
                        # Create enum type in target
                        values_str = ', '.join(f"'{val}'" for val in enum_values)
                        create_enum_sql = f'CREATE TYPE "{schema}".{enum_name} AS ENUM ({values_str})'
                        target_cur.execute(create_enum_sql)
                        print(f"  ✓ Created enum type {schema}.{enum_name}")


def replicate_table_structure(source_conn, target_conn, schema: str, table: str):
    """
    Check if table exists in target. If not, create it with same structure as source.
    """
    if table_exists(target_conn, schema, table):
        print(f"✓ Table {schema}.{table} already exists in target")
        return
    
    print(f"  Creating table {schema}.{table} in target...")
    
    # Ensure schema exists
    create_schema_if_not_exists(target_conn, schema)
    
    # Create enum types if needed
    create_enum_types(source_conn, target_conn, schema, table)
    
    # Get DDL from source
    ddl = get_table_ddl(source_conn, schema, table)
    
    # Create table in target
    with target_conn.cursor() as cur:
        cur.execute(ddl)
    
    print(f"✓ Created table {schema}.{table} in target")


def setup_replication():
    """
    Set up logical replication from website DB (source) to portal DB (target).
    Replicates users.users and users.organizations tables.
    - Checks if tables exist in target, creates them if needed
    - Sets up logical replication with publication and subscription
    Safe to rerun when credentials are rotated.
    """
    settings = get_settings()
    
    # Tables to replicate
    TABLES_TO_REPLICATE = [
        ("users", "users"),
        ("users", "organizations")
    ]
    
    # Configuration
    SOURCE_TYPE = "website"
    TARGET_TYPE = "portal"
    
    print(f"Setting up replication for {settings.PROJECT_NAME}/{settings.STAGE}...")
    
    try:
        # Generate password for replication user
        repl_password = generate_password()
        
        # --- Step 0: Connect to both databases and verify/create tables ---
        print("=" * 60)
        print("STEP 0: Verify and create table structures")
        print("=" * 60)
        
        with get_db_connection(SOURCE_TYPE) as source_conn:
            print("✓ Connected to source database (website)")
            
            with get_db_connection(TARGET_TYPE) as target_conn:
                print("✓ Connected to target database (portal)")
                
                # Verify source tables exist and replicate structure to target
                print("\nVerifying tables and replicating structure...")
                for schema, table in TABLES_TO_REPLICATE:
                    if not table_exists(source_conn, schema, table):
                        raise ValueError(f"Source table {schema}.{table} does not exist!")
                    print(f"✓ Source table {schema}.{table} exists")
                    
                    # Create in target if needed
                    replicate_table_structure(source_conn, target_conn, schema, table)
        
        # --- Step 1: Create replication user and publication on SOURCE ---
        print("\n" + "=" * 60)
        print("STEP 1: Create replication user and publication on SOURCE")
        print("=" * 60)
        
        # Connect with app credentials
        print("\nCreating replication user without REPLICATION attribute...")
        with get_db_connection(SOURCE_TYPE) as source_conn:
            with source_conn.cursor() as cur:
                # Get current user info
                cur.execute("SELECT current_user")
                current_user = cur.fetchone()[0]
                print(f"  Current user: {current_user}")
                
                # Check if rds_replication role exists (AWS RDS PostgreSQL specific)
                cur.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_roles WHERE rolname = 'rds_replication'
                    )
                """)
                has_rds_replication = cur.fetchone()[0]
                
                # Create replication user (drop first if exists for idempotency)
                # Note: We create without REPLICATION attribute but grant rds_replication role
                print("\n  Dropping existing replication user if any...")
                # First check if user exists and clean up dependencies
                cur.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portal_repl_user')")
                user_exists = cur.fetchone()[0]
                if user_exists:
                    print("    Revoking all privileges from existing user...")
                    cur.execute("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA users FROM portal_repl_user")
                    cur.execute("REVOKE ALL PRIVILEGES ON SCHEMA users FROM portal_repl_user")
                    cur.execute("DROP USER portal_repl_user")
                    print("    ✓ Dropped existing user")
                
                print("  Creating user...")
                cur.execute(f"CREATE USER portal_repl_user WITH PASSWORD '{repl_password}'")
                print("✓ Created user 'portal_repl_user'")
                
                # Try to grant rds_replication role (AWS RDS PostgreSQL specific)
                if has_rds_replication:
                    try:
                        print("  Attempting to grant rds_replication role...")
                        cur.execute("GRANT rds_replication TO portal_repl_user")
                        print("✓ Granted rds_replication role (enables logical replication)")
                    except Exception as e:
                        print(f"  ⚠ Could not grant rds_replication role: {e}")
                        print("  ⚠ Continuing without rds_replication - may fail if required")
                
                # Grant necessary permissions on users schema
                print("\n  Granting table permissions...")
                cur.execute("GRANT USAGE ON SCHEMA users TO portal_repl_user")
                cur.execute("GRANT SELECT ON users.users, users.organizations TO portal_repl_user")
                print("✓ Granted SELECT on users.users and users.organizations")
                
                # Clean up any old replication slots that may exist
                print("\n  Checking for old replication slots...")
                cur.execute("""
                    SELECT slot_name, active 
                    FROM pg_replication_slots 
                    WHERE slot_name = 'portal_users_orgs_sub'
                """)
                old_slot = cur.fetchone()
                if old_slot:
                    slot_name, is_active = old_slot
                    if is_active:
                        print(f"  ⚠ Replication slot '{slot_name}' is active, cannot drop")
                    else:
                        print(f"  Found inactive replication slot '{slot_name}', dropping it...")
                        cur.execute(f"SELECT pg_drop_replication_slot('{slot_name}')")
                        print(f"  ✓ Dropped old replication slot '{slot_name}'")
                else:
                    print("  No old replication slots found")
                
                # Drop and recreate publication (ensures fresh setup on credential rotation)
                print("\n  Creating publication...")
                cur.execute("DROP PUBLICATION IF EXISTS users_orgs_replication")
                cur.execute("""
                    CREATE PUBLICATION users_orgs_replication 
                    FOR TABLE users.users, users.organizations
                """)
                print("✓ Created publication 'users_orgs_replication'")
        
        # --- Step 2: Create subscription on TARGET (portal DB) ---
        print("\n" + "=" * 60)
        print("STEP 2: Create subscription on TARGET")
        print("=" * 60)
        
        # Get source DIRECT endpoint for subscription connection string
        # NOTE: RDS Proxy doesn't support logical replication, must use direct endpoint
        source_endpoint = get_parameter_value(
            f'/{settings.PROJECT_NAME}/{settings.STAGE}/{SOURCE_TYPE}/cdk/rds_pgdb/endpoint_address'
        )
        source_secret_arn = get_parameter_value(
            f'/{settings.PROJECT_NAME}/{settings.STAGE}/{SOURCE_TYPE}/cdk/rds_pgdb/secret_arn'
        )
        source_secret = get_secret_value(source_secret_arn)
        
        # Use direct endpoint, not proxy
        source_conn_str = (
            f"host={source_endpoint} "
            f"port=5432 "
            f"dbname={source_secret['dbname']} "
            f"user=portal_repl_user "
            f"password={repl_password} "
            f"sslmode=require"
        )
        
        print(f"\n  Subscription will connect to: {source_endpoint}")
        print("  (Using direct endpoint, not proxy - RDS Proxy doesn't support replication)")
        print("\n  📋 Prerequisites for logical replication:")
        print("    1. rds.logical_replication=1 in both database parameter groups")
        print("    2. Both databases must be rebooted after parameter group changes")
        
        # --- DIAGNOSTIC CHECK: Verify logical replication is enabled ---
        print("\n" + "=" * 60)
        print("CHECKING REPLICATION CONFIGURATION")
        print("=" * 60)
        
        print("\nVerifying wal_level on both databases...")
        
        website_ready = False
        portal_ready = False
        
        with get_db_connection(SOURCE_TYPE) as source_conn:
            with source_conn.cursor() as cur:
                cur.execute("SHOW wal_level")
                wal_level = cur.fetchone()[0]
                print(f"  Website DB wal_level: {wal_level}")
                if wal_level != 'logical':
                    print("  ❌ Website DB: wal_level must be 'logical'")
                    print("     → Apply parameter group with rds.logical_replication=1 and reboot")
                else:
                    print("  ✓ Website DB ready for logical replication")
                    website_ready = True
        
        with get_db_connection(TARGET_TYPE) as target_conn:
            with target_conn.cursor() as cur:
                cur.execute("SHOW wal_level")
                wal_level = cur.fetchone()[0]
                print(f"  Portal DB wal_level: {wal_level}")
                if wal_level != 'logical':
                    print("  ❌ Portal DB: wal_level must be 'logical'")
                    print("     → Apply parameter group with rds.logical_replication=1 and reboot")
                else:
                    print("  ✓ Portal DB ready for logical replication")
                    portal_ready = True
        
        if not (website_ready and portal_ready):
            print("\n" + "=" * 60)
            print("❌ REPLICATION SETUP BLOCKED")
            print("=" * 60)
            print("\nLogical replication is not enabled on one or both databases.")
            print("Please fix the configuration and run this script again.")
            return
        
        print("\n✓ Both databases are configured for logical replication")
        print("=" * 60)
        
        # --- Step 2.1: Truncate target tables (website is source of truth) ---
        print("\n" + "=" * 60)
        print("STEP 2.1: Truncating target tables (website is source of truth)")
        print("=" * 60)
        
        with get_db_connection(TARGET_TYPE) as target_conn:
            with target_conn.cursor() as cur:
                # Get row counts before truncate
                print("\nChecking current data in portal...")
                cur.execute("SELECT COUNT(*) FROM users.users")
                portal_users_before = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM users.organizations")
                portal_orgs_before = cur.fetchone()[0]
                
                print(f"  Portal currently has: {portal_users_before} users, {portal_orgs_before} organizations")
        
        with get_db_connection(SOURCE_TYPE) as source_conn:
            with source_conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM users.users")
                website_users = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM users.organizations")
                website_orgs = cur.fetchone()[0]
                
                print(f"  Website (source) has: {website_users} users, {website_orgs} organizations")
        
        # Truncate if there's existing data in portal
        if portal_users_before > 0 or portal_orgs_before > 0:
            print("\n  ⚠ Portal has existing data - truncating to sync from website...")
            with get_db_connection(TARGET_TYPE) as target_conn:
                with target_conn.cursor() as cur:
                    # Truncate in correct order (users depends on organizations via FK)
                    cur.execute("TRUNCATE TABLE users.users CASCADE")
                    cur.execute("TRUNCATE TABLE users.organizations CASCADE")
                    print("  ✓ Portal tables truncated - ready for fresh sync from website")
        else:
            print("  ✓ Portal tables are empty - ready for initial sync")
        
        # --- Step 2.2: Clean up replication slot on source if needed ---
        print("\n" + "=" * 60)
        print("STEP 2.2: Cleaning up old replication slot on source")
        print("=" * 60)
        
        with get_db_connection(SOURCE_TYPE) as source_conn:
            with source_conn.cursor() as cur:
                # Check for existing replication slot
                cur.execute("""
                    SELECT slot_name, active, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) as lag
                    FROM pg_replication_slots
                    WHERE slot_name = 'portal_users_orgs_sub'
                """)
                slot_info = cur.fetchone()
                
                if slot_info:
                    slot_name, is_active, lag = slot_info
                    print(f"  Found replication slot '{slot_name}'")
                    print(f"    Active: {is_active}, Lag: {lag}")
                    
                    if is_active:
                        print("  ⚠ Slot is active - terminating subscription worker first...")
                        # Find and terminate the subscription worker process
                        with get_db_connection(TARGET_TYPE) as target_conn:
                            with target_conn.cursor() as target_cur:
                                # Get the worker PID
                                target_cur.execute("""
                                    SELECT pid FROM pg_stat_subscription 
                                    WHERE subname = 'portal_users_orgs_sub'
                                """)
                                worker = target_cur.fetchone()
                                if worker and worker[0]:
                                    pid = worker[0]
                                    print(f"    Terminating worker process {pid}...")
                                    target_cur.execute(f"SELECT pg_terminate_backend({pid})")
                                    print("    ✓ Worker terminated")
                                    
                                    # Wait a moment for the slot to become inactive
                                    import time
                                    time.sleep(2)
                    
                    # Now drop the slot
                    print(f"  Dropping replication slot '{slot_name}'...")
                    cur.execute(f"SELECT pg_drop_replication_slot('{slot_name}')")
                    print("  ✓ Replication slot dropped")
                else:
                    print("  No old replication slot found - ready for fresh start")
        
        with get_db_connection(TARGET_TYPE) as target_conn:
            with target_conn.cursor() as cur:
                # Drop existing subscription if any (allows credential refresh)
                print("\n" + "=" * 60)
                print("STEP 2.3: Setting up fresh subscription")
                print("=" * 60)
                print("\nDropping existing subscription (if any)...")
                
                # First check if subscription exists
                cur.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_subscription WHERE subname = 'portal_users_orgs_sub'
                    )
                """)
                subscription_exists = cur.fetchone()[0]
                
                if subscription_exists:
                    print("  Found existing subscription, disabling it first...")
                    try:
                        # Try to drop normally first
                        cur.execute("DROP SUBSCRIPTION IF EXISTS portal_users_orgs_sub")
                        print("✓ Dropped existing subscription")
                    except Exception as e:
                        if "could not connect to publisher" in str(e) or "no pg_hba.conf entry" in str(e):
                            print("  ⚠ Cannot connect to publisher to drop slot, disabling subscription first...")
                            # Disable the subscription and disassociate from slot
                            cur.execute("ALTER SUBSCRIPTION portal_users_orgs_sub DISABLE")
                            cur.execute("ALTER SUBSCRIPTION portal_users_orgs_sub SET (slot_name = NONE)")
                            # Now drop without trying to connect to publisher
                            cur.execute("DROP SUBSCRIPTION portal_users_orgs_sub")
                            print("✓ Dropped existing subscription (without cleaning up replication slot)")
                            print("  ⚠ Note: Replication slot may still exist on publisher and should be cleaned manually")
                        else:
                            raise
                else:
                    print("  No existing subscription found")
                
                # Create subscription with copy_data=true to sync existing data
                print("\nCreating subscription...")
                cur.execute(f"""
                    CREATE SUBSCRIPTION portal_users_orgs_sub
                    CONNECTION '{source_conn_str}'
                    PUBLICATION users_orgs_replication
                    WITH (copy_data = true)
                """)
                print("✓ Created subscription 'portal_users_orgs_sub' with copy_data=true")
        
        # --- Step 2.4: Add read-only protections ---
        print("\n" + "=" * 60)
        print("STEP 2.4: Adding read-only protections to portal tables")
        print("=" * 60)
        
        with get_db_connection(TARGET_TYPE) as target_conn:
            with target_conn.cursor() as cur:
                # Create trigger function to prevent modifications
                print("\n  Creating trigger function to prevent modifications...")
                cur.execute("""
                    CREATE OR REPLACE FUNCTION users.prevent_replication_table_modify()
                    RETURNS TRIGGER AS $$
                    BEGIN
                        RAISE EXCEPTION 'Table %.% is replicated from website DB (read-only). All modifications must be made in website DB.', 
                            TG_TABLE_SCHEMA, TG_TABLE_NAME
                        USING HINT = 'This table is automatically synced from website database via logical replication.';
                    END;
                    $$ LANGUAGE plpgsql;
                """)
                print("  ✓ Created trigger function")
                
                # Add triggers to both tables
                for schema, table in TABLES_TO_REPLICATE:
                    trigger_name = f"prevent_{table}_modify"
                    
                    # Drop trigger if exists (for idempotency)
                    cur.execute(f'DROP TRIGGER IF EXISTS {trigger_name} ON "{schema}"."{table}"')
                    
                    # Create trigger
                    cur.execute(f"""
                        CREATE TRIGGER {trigger_name}
                        BEFORE INSERT OR UPDATE OR DELETE ON "{schema}"."{table}"
                        FOR EACH ROW 
                        EXECUTE FUNCTION users.prevent_replication_table_modify()
                    """)
                    print(f"  ✓ Protected {schema}.{table} with read-only trigger")
                
                print("\n  ⚠️  IMPORTANT: Replicated tables are now READ-ONLY in portal DB")
                print("     Any attempt to INSERT/UPDATE/DELETE will be blocked")
                print("     All changes must be made in website DB")
        
        print("\n" + "=" * 60)
        print("REPLICATION SETUP COMPLETE")
        print("=" * 60)
        print(f"""
Summary:
  Project/Stage:    {settings.PROJECT_NAME}/{settings.STAGE}
  Publication:      users_orgs_replication
  Subscription:     portal_users_orgs_sub
  Tables:           users.users, users.organizations
  Replication User: portal_repl_user
  
The portal_repl_user password is embedded in the subscription connection string
stored in PostgreSQL system catalogs. You can view it with:
  SELECT subname, subconninfo FROM pg_subscription;  (on portal DB)

When website-db admin credentials rotate, simply rerun this script to create
a fresh replication user with new credentials.
        """)
    
    finally:
        # Cleanup SSH tunnels
        if get_settings().USE_SSH_TUNNEL:
            print("\nClosing SSH tunnels...")
            cleanup_tunnels()


if __name__ == "__main__":
    # Set environment just like other handlers
    os.environ['STAGE'] = 'dev'
    
    setup_replication()
