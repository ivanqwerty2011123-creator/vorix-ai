"""Read-only migration preflight. Never logs DSNs or database row contents."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

TABLES = ['veltrix_users','veltrix_workspaces','veltrix_limits','veltrix_subscriptions','veltrix_sandbox_orders','veltrix_sandbox_payments','veltrix_sandbox_confirmation','veltrix_subscription_audit','veltrix_vk_pilot_events','veltrix_vk_links','veltrix_vk_communities','veltrix_vk_inbox','veltrix_vk_drafts','veltrix_worker_health','veltrix_vk_flows','veltrix_sessions','veltrix_verified_emails','veltrix_email_codes','veltrix_oauth_identities','veltrix_yandex_flows','veltrix_recovery_codes']
COLUMNS = """SELECT table_name,column_name,data_type,is_nullable
FROM information_schema.columns WHERE table_schema='public'
AND table_name LIKE 'veltrix_%' ORDER BY table_name,ordinal_position"""
CONSTRAINTS = """SELECT c.relname, con.contype::text, pg_get_constraintdef(con.oid)
FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname LIKE 'veltrix_%'
AND con.contype IN ('p','u','f','c','x') ORDER BY 1,2,3"""
PRIVATE = """SELECT count(*), count(*) FILTER (WHERE c.relrowsecurity),
count(*) FILTER (WHERE has_table_privilege('anon', c.oid, 'SELECT,INSERT,UPDATE,DELETE')
 OR has_table_privilege('authenticated',c.oid,'SELECT,INSERT,UPDATE,DELETE')
 OR has_table_privilege('service_role',c.oid,'SELECT,INSERT,UPDATE,DELETE'))
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='r' AND c.relname LIKE 'veltrix_%'"""

# Every application table has a text primary key (some are composite).
# Explicit bytewise sorting is independent of database default collation.
PRIMARY_KEYS = {
    'veltrix_users':('id',), 'veltrix_workspaces':('account_id',),
    'veltrix_limits':('bucket',), 'veltrix_subscriptions':('account_id',),
    'veltrix_sandbox_orders':('order_id',), 'veltrix_sandbox_payments':('order_id',),
    'veltrix_sandbox_confirmation':('order_id',), 'veltrix_subscription_audit':('id',),
    'veltrix_vk_pilot_events':('event_key',), 'veltrix_vk_links':('account_id',),
    'veltrix_vk_communities':('group_id',), 'veltrix_vk_inbox':('event_key',),
    'veltrix_vk_drafts':('event_key',), 'veltrix_worker_health':('name',),
    'veltrix_vk_flows':('flow_hash',), 'veltrix_sessions':('sid_hash',),
    'veltrix_verified_emails':('account_id',), 'veltrix_email_codes':('purpose','email'),
    'veltrix_oauth_identities':('provider','subject'), 'veltrix_yandex_flows':('state_hash',),
    'veltrix_recovery_codes':('account_id','digest'),
}

def compare_rows(src,dst):
    """Compare complete rows without returning any row or identifying key."""
    from psycopg import sql
    if set(PRIMARY_KEYS)!=set(TABLES):
        return 'schema_mismatch'
    for table in TABLES:
        order=sql.SQL(', ').join(sql.SQL('{} COLLATE "C"').format(sql.Identifier(k)) for k in PRIMARY_KEYS[table])
        query=sql.SQL('SELECT * FROM public.{} ORDER BY {}').format(sql.Identifier(table),order)
        with src.cursor(name='veltrix_verify_source') as a, dst.cursor(name='veltrix_verify_target') as b:
            a.execute(query)
            b.execute(query)
            while True:
                left=a.fetchmany(100)
                right=b.fetchmany(100)
                if left!=right:
                    return 'row_mismatch'
                if not left:
                    break
    return 'rows_match'

def validate_target(dsn, source):
    if not dsn or dsn==source:
        raise ValueError('missing or identical target')
    u=urlsplit(dsn)
    if u.scheme not in ('postgresql','postgres') or not u.hostname or not u.username or not u.password:
        raise ValueError('invalid target URI')
    if not (u.hostname.endswith('.pooler.supabase.com') or
            (u.hostname.startswith('db.') and u.hostname.endswith('.supabase.co'))):
        raise ValueError('unexpected target host')
    if u.port!=5432 or u.path!='/postgres':
        raise ValueError('session or direct port required')
    if parse_qs(u.query).get('sslmode',['require'])[-1] not in ('require','verify-ca','verify-full'):
        raise ValueError('TLS required')
    # Other libpq connection parameters could override the trusted endpoint.
    if set(parse_qs(u.query))-{'sslmode','sslrootcert'}:
        raise ValueError('unexpected target options')

SUPABASE_CA_FILE = Path(__file__).resolve().parent / 'certs' / 'prod-ca-2021.crt'

def target_tls_options():
    # Trust the public CA downloaded from the project's Supabase dashboard.
    # This applies only to the validated target, never the existing source.
    if not SUPABASE_CA_FILE.is_file():
        raise ProbeFailure('target_connect_tls')
    return dict(sslmode='verify-full', sslrootcert=str(SUPABASE_CA_FILE))

class ProbeFailure(Exception):
    """Only predefined diagnostic codes may be logged."""

def connection_category(error):
    # Inspect locally, never return exception text (it may contain a DSN).
    message=str(error).lower()
    if any(x in message for x in ('certificate','sslrootcert','ssl error','tls')):
        return 'tls'
    if any(x in message for x in ('authentication','password','tenant or user not found','role does not exist','sasl')):
        return 'auth'
    if any(x in message for x in ('could not translate host','name resolution','getaddrinfo')):
        return 'dns'
    if any(x in message for x in ('timeout','timed out','connection refused','network is unreachable')):
        return 'network'
    return 'other'

def open_probe(connector, label, dsn, **kwargs):
    try:
        return connector(dsn, **kwargs)
    except Exception as error:
        raise ProbeFailure(label+'_connect_'+connection_category(error)) from None

def check(source, target, connector=None, compare=False):
    validate_target(target,source)
    if connector is None:
        import psycopg
        connector=psycopg.connect
    from psycopg import sql
    with open_probe(connector,'source',source,connect_timeout=8) as src, open_probe(connector,'target',target,connect_timeout=8,**target_tls_options()) as dst:
        src.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        dst.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        src_cols=src.execute(COLUMNS).fetchall()
        dst_cols=dst.execute(COLUMNS).fetchall()
        if set(r[0] for r in src_cols)!=set(TABLES) or src_cols!=dst_cols:
            return 'schema_mismatch'
        if src.execute(CONSTRAINTS).fetchall()!=dst.execute(CONSTRAINTS).fetchall():
            return 'constraint_mismatch'
        if tuple(dst.execute(PRIVATE).fetchone())!=(len(TABLES),len(TABLES),0):
            return 'permissions_mismatch'
        if compare:
            result=compare_rows(src,dst)
            if result!='rows_match':return result
        else:
            for table in TABLES:
                if dst.execute(sql.SQL('SELECT 1 FROM public.{} LIMIT 1').format(sql.Identifier(table))).fetchone():
                    return 'target_not_empty'
        # Prove a session advisory lock survives a transaction boundary.
        # Only a reserved preflight lock; no persistent changes.
        lock_id=748123091
        if not dst.execute('SELECT pg_try_advisory_lock(%s)',(lock_id,)).fetchone()[0]:
            return 'lock_unavailable'
        try:
            dst.commit()
            if not dst.execute('SELECT pg_advisory_unlock(%s)',(lock_id,)).fetchone()[0]:
                return 'session_lock_failed'
        finally:
            dst.rollback()
        return 'rows_match' if compare else 'ready'

def configured_check():
    target=os.getenv('VELTRIX_TARGET_DATABASE_URL','').strip()
    if not target:
        return 'not_configured'
    try:
        compare=os.getenv('VELTRIX_MIGRATION_COMPARE')=='1'
        if compare and os.getenv('VELTRIX_MAINTENANCE_MODE')!='1':
            return 'maintenance_required'
        return check(os.getenv('DATABASE_URL','').strip(),target,compare=compare)
    except ProbeFailure as error:
        code=str(error)
        allowed={label+'_connect_'+category for label in ('source','target') for category in ('tls','auth','dns','network','other')}
        return code if code in allowed else 'connection_or_validation_failed'
    except Exception:
        return 'connection_or_validation_failed'
