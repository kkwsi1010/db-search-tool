import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import threading
import json
import os
import re
import sys
import time
from cryptography.fernet import Fernet

VERSION = '1.2.2'
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _set_app_user_model_id():
    """작업 표시줄이 pythonw 아이콘 대신 창 아이콘을 쓰도록 App ID를 지정한다."""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('DogenSoft.DBSearch')
    except Exception:
        pass


def resource_path(name):
    if getattr(sys, 'frozen', False):
        bundled = os.path.join(getattr(sys, '_MEIPASS', BASE_DIR), name)
        if os.path.exists(bundled):
            return bundled
    return os.path.join(BASE_DIR, name)


def _resolve_config_dir():
    # 포터블: exe 옆에 portable.txt 또는 config.dat 가 있으면 그 폴더(USB 휴대/기존 폴더 하위호환)
    portable = os.path.join(BASE_DIR, 'portable.txt')
    legacy = os.path.join(BASE_DIR, 'config.dat')
    if os.path.exists(portable) or os.path.exists(legacy):
        return BASE_DIR
    # 분리: %APPDATA%\DBSearch (없으면 홈). exe만 배포 시 DB정보를 exe와 분리
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    target = os.path.join(base, 'DBSearch')
    try:
        os.makedirs(target, exist_ok=True)
    except Exception:
        return BASE_DIR
    return target


CONFIG_DIR = _resolve_config_dir()
KEY_FILE = os.path.join(CONFIG_DIR, '.secret.key')
CONFIG_FILE = os.path.join(CONFIG_DIR, 'config.dat')
OLD_CONFIG_FILE = os.path.join(CONFIG_DIR, 'config.json')


# ── 암호화 ──────────────────────────────────────────────

def _get_key():
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, 'rb') as f:
            return f.read()
    key = Fernet.generate_key()
    with open(KEY_FILE, 'wb') as f:
        f.write(key)
    return key


def _encrypt(data: dict) -> bytes:
    f = Fernet(_get_key())
    return f.encrypt(json.dumps(data, ensure_ascii=False).encode('utf-8'))


def _decrypt(token: bytes) -> dict:
    f = Fernet(_get_key())
    return json.loads(f.decrypt(token).decode('utf-8'))


# ── 설정 관리 ──────────────────────────────────────────────

DBLCLICK_ACTIONS = [
    ('select_query', 'SELECT 쿼리 복사'),
    ('count_query', 'COUNT 쿼리 복사'),
    ('table_name', '테이블명 복사'),
    ('column_name', '컬럼명 복사'),
    ('cell_value', '클릭한 셀 값 복사'),
]
DBLCLICK_LABELS = dict(DBLCLICK_ACTIONS)
DBLCLICK_KEYS = {label: key for key, label in DBLCLICK_ACTIONS}

TAB_KEY_SCHEMES = [
    ('ide', 'IDE 방식 (Ctrl+Tab)'),
    ('tmux', 'tmux 방식 (프리픽스 후 키)'),
]
TAB_KEY_LABELS = dict(TAB_KEY_SCHEMES)
TAB_KEY_KEYS = {label: key for key, label in TAB_KEY_SCHEMES}

TMUX_PREFIXES = [
    ('<Control-b>', 'Ctrl+B'),
    ('<Control-a>', 'Ctrl+A'),
    ('<Control-q>', 'Ctrl+Q'),
    ('<Control-space>', 'Ctrl+Space'),
]
TMUX_PREFIX_LABELS = dict(TMUX_PREFIXES)
TMUX_PREFIX_KEYS = {label: key for key, label in TMUX_PREFIXES}

SEARCH_KEYS = [
    ('<Return>', 'Enter'),
    ('<Control-Return>', 'Ctrl+Enter'),
    ('<F5>', 'F5'),
]
SEARCH_KEY_LABELS = dict(SEARCH_KEYS)
SEARCH_KEY_KEYS = {label: key for key, label in SEARCH_KEYS}

STOP_KEYS = [
    ('<Escape>', 'Esc'),
    ('<F6>', 'F6'),
    ('<Control-period>', 'Ctrl+.'),
]
STOP_KEY_LABELS = dict(STOP_KEYS)
STOP_KEY_KEYS = {label: key for key, label in STOP_KEYS}

TOAST_ALPHA = 0.9  # 복사 알림 팝업 불투명도 (1.0 = 완전 불투명)

DEFAULT_PREFERENCES = {
    'dblclick_action': 'select_query',
    'tab_keys': 'ide',
    'tmux_prefix': '<Control-b>',
    'search_key': '<Return>',
    'stop_key': '<Escape>',
}

DEFAULT_CONFIG = {
    'databases': [
        {
            'label': '[MSSQL] MyDatabase',
            'comment': '',
            'type': 'mssql',
            'host': 'localhost',
            'port': 1433,
            'database': 'MyDatabase',
            'auth': 'windows',
            'user': '',
            'password': '',
            'oracle_sid': False,
        },
        {
            'label': '[PG] MyDatabase',
            'comment': '',
            'type': 'postgresql',
            'host': 'localhost',
            'port': 5432,
            'database': 'mydb',
            'auth': 'userpass',
            'user': 'postgres',
            'password': '',
            'oracle_sid': False,
        },
    ],
    'preferences': dict(DEFAULT_PREFERENCES),
}


def normalize_config(cfg):
    defaults = {
        'label': '',
        'comment': '',
        'type': 'mssql',
        'host': '',
        'port': 1433,
        'database': '',
        'auth': 'userpass',
        'user': '',
        'password': '',
        'oracle_sid': False,
    }
    cfg.setdefault('databases', [])
    for db in cfg['databases']:
        old_has_auth = 'auth' in db
        for key, val in defaults.items():
            db.setdefault(key, val)
        try:
            db['port'] = int(db.get('port') or 0)
        except (TypeError, ValueError):
            db['port'] = 0
        db['oracle_sid'] = bool(db.get('oracle_sid'))
        # 고급 설정에서 고른 검색 테이블 [[스키마, 테이블], ...]. 비어 있으면 전체 테이블을 검색한다
        db['search_tables'] = [list(t) for t in db.get('search_tables') or []
                               if isinstance(t, (list, tuple)) and len(t) == 2]
        if not old_has_auth:
            if db.get('type') == 'mssql' and not db.get('user'):
                db['auth'] = 'windows'
            else:
                db['auth'] = 'userpass'
    prefs = cfg.setdefault('preferences', {})
    for key, val in DEFAULT_PREFERENCES.items():
        prefs.setdefault(key, val)
    if prefs['dblclick_action'] not in DBLCLICK_LABELS:
        prefs['dblclick_action'] = DEFAULT_PREFERENCES['dblclick_action']
    if prefs['tab_keys'] not in TAB_KEY_LABELS:
        prefs['tab_keys'] = DEFAULT_PREFERENCES['tab_keys']
    if prefs['tmux_prefix'] not in TMUX_PREFIX_LABELS:
        prefs['tmux_prefix'] = DEFAULT_PREFERENCES['tmux_prefix']
    if prefs['search_key'] not in SEARCH_KEY_LABELS:
        prefs['search_key'] = DEFAULT_PREFERENCES['search_key']
    if prefs['stop_key'] not in STOP_KEY_LABELS:
        prefs['stop_key'] = DEFAULT_PREFERENCES['stop_key']
    return cfg


def load_config():
    # 기존 config.json이 있으면 암호화로 마이그레이션
    if os.path.exists(OLD_CONFIG_FILE):
        with open(OLD_CONFIG_FILE, 'r', encoding='utf-8') as f:
            cfg = normalize_config(json.load(f))
        save_config(cfg)
        os.remove(OLD_CONFIG_FILE)
        return normalize_config(cfg)

    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'rb') as f:
            return normalize_config(_decrypt(f.read()))

    save_config(DEFAULT_CONFIG)
    return normalize_config(DEFAULT_CONFIG)


def save_config(cfg):
    with open(CONFIG_FILE, 'wb') as f:
        f.write(_encrypt(cfg))


# ── JDBC URL ──────────────────────────────────────────────

DEFAULT_PORTS = {
    'mssql': 1433,
    'postgresql': 5432,
    'oracle': 1521,
    'mysql': 3306,
}


def build_jdbc_url(db: dict) -> str:
    db_type = db.get('type', 'mssql')
    host = db.get('host', '')
    port = db.get('port') or DEFAULT_PORTS.get(db_type, 0)
    database = db.get('database', '')
    if db_type == 'mysql':
        return f'jdbc:mysql://{host}:{port}/{database}'
    if db_type == 'sqlite':
        return f'jdbc:sqlite:{database}'
    if db_type == 'postgresql':
        return f'jdbc:postgresql://{host}:{port}/{database}'
    if db_type == 'oracle':
        if db.get('oracle_sid'):
            return f'jdbc:oracle:thin:@{host}:{port}:{database}'
        return f'jdbc:oracle:thin:@//{host}:{port}/{database}'
    return f'jdbc:sqlserver://{host}:{port};databaseName={database}'


def parse_jdbc_url(url: str) -> dict | None:
    try:
        text = (url or '').strip()
        if not text:
            return None
        if text.lower().startswith('jdbc:'):
            text = text[5:]

        m = re.match(r'^sqlite:(.+)$', text, re.I)
        if m:
            return {
                'type': 'sqlite',
                'host': '',
                'port': 0,
                'database': m.group(1),
                'oracle_sid': False,
            }

        m = re.match(r'^sqlserver://([^;/:]+)(?::(\d+))?(.*)$', text, re.I)
        if m:
            host, port, props = m.group(1), m.group(2), m.group(3) or ''
            database = ''
            for part in props.split(';'):
                if '=' not in part:
                    continue
                key, val = part.split('=', 1)
                if key.strip().lower() in ('databasename', 'database'):
                    database = val
                    break
            return {
                'type': 'mssql',
                'host': host,
                'port': int(port) if port else 1433,
                'database': database,
                'oracle_sid': False,
            }

        m = re.match(r'^mysql://([^/:?]+)(?::(\d+))?(?:/([^?]*))?(?:\?.*)?$', text, re.I)
        if m:
            return {
                'type': 'mysql',
                'host': m.group(1),
                'port': int(m.group(2)) if m.group(2) else 3306,
                'database': m.group(3) or '',
                'oracle_sid': False,
            }

        m = re.match(r'^postgresql://([^/:?]+)(?::(\d+))?(?:/([^?]*))?(?:\?.*)?$', text, re.I)
        if m:
            return {
                'type': 'postgresql',
                'host': m.group(1),
                'port': int(m.group(2)) if m.group(2) else 5432,
                'database': m.group(3) or '',
                'oracle_sid': False,
            }

        m = re.match(r'^oracle:thin:@//([^/:]+)(?::(\d+))?/([^?]+)$', text, re.I)
        if m:
            return {
                'type': 'oracle',
                'host': m.group(1),
                'port': int(m.group(2)) if m.group(2) else 1521,
                'database': m.group(3),
                'oracle_sid': False,
            }

        m = re.match(r'^oracle:thin:@([^/:]+)(?::(\d+))?:([^/?]+)$', text, re.I)
        if m:
            return {
                'type': 'oracle',
                'host': m.group(1),
                'port': int(m.group(2)) if m.group(2) else 1521,
                'database': m.group(3),
                'oracle_sid': True,
            }

        m = re.match(r'^oracle:thin:@([^/:]+)(?::(\d+))?/([^?]+)$', text, re.I)
        if m:
            return {
                'type': 'oracle',
                'host': m.group(1),
                'port': int(m.group(2)) if m.group(2) else 1521,
                'database': m.group(3),
                'oracle_sid': False,
            }
    except Exception:
        return None
    return None


# ── DB 연결 ──────────────────────────────────────────────

def connect_mssql(cfg):
    use_windows = cfg.get('auth') == 'windows' or not cfg.get('user')
    server = f"{cfg['host']},{cfg['port']}"
    # 1) pyodbc 우선 (ODBC Driver 설치돼 있으면 Windows 인증까지)
    try:
        import pyodbc
        driver = '{ODBC Driver 18 for SQL Server}'
        conn_str = f"DRIVER={driver};SERVER={server};DATABASE={cfg['database']};TrustServerCertificate=yes;"
        if use_windows:
            conn_str += "Trusted_Connection=yes;"
        else:
            conn_str += f"UID={cfg['user']};PWD={cfg['password']};"
        conn = pyodbc.connect(conn_str, timeout=10)
        conn.timeout = 10
        return conn
    except Exception as e_odbc:
        # 2) pytds 폴백 (순수파이썬 내장, SQL 인증만)
        if use_windows:
            raise Exception('MSSQL Windows 통합인증은 ODBC Driver 18 설치가 필요합니다. '
                            'SQL 계정 인증으로 바꾸면 드라이버 없이 접속됩니다.\n(ODBC: %s)' % e_odbc)
        try:
            import pytds
        except ImportError:
            raise e_odbc
        return pytds.connect(server=cfg['host'], port=int(cfg['port']),
                             database=cfg['database'], user=cfg['user'], password=cfg['password'],
                             login_timeout=10, timeout=30, autocommit=True)


def connect_pg(cfg):
    import psycopg2
    return psycopg2.connect(
        host=cfg['host'], port=cfg['port'],
        dbname=cfg['database'],
        user=cfg['user'], password=cfg['password']
    )


def connect_oracle(cfg):
    import oracledb
    if cfg.get('oracle_sid'):
        dsn = oracledb.makedsn(cfg['host'], cfg['port'], sid=cfg['database'])
    else:
        dsn = f"{cfg['host']}:{cfg['port']}/{cfg['database']}"
    return oracledb.connect(user=cfg['user'], password=cfg['password'], dsn=dsn)


def connect_mysql(cfg):
    import pymysql
    return pymysql.connect(host=cfg['host'], port=int(cfg['port']),
                           user=cfg['user'], password=cfg['password'],
                           database=cfg['database'], connect_timeout=10, charset='utf8mb4')


def connect_sqlite(cfg):
    import sqlite3
    return sqlite3.connect(cfg['database'])


# ── 검색 로직 ──────────────────────────────────────────────

def escape_sql(value):
    return value.replace("'", "''")


# 검색 대상 컬럼 조회 [(스키마, 테이블, 컬럼), ...].
# 검색과 고급 설정(테이블 선택 창)이 같은 목록을 보도록 드라이버별 조회를 여기 한곳에 둔다.
# 창에서 따로 테이블 목록을 읽으면 시스템 스키마 제외 조건이 어긋나 고른 테이블이 검색에서 빠질 수 있다.

def columns_mssql(cursor, cfg):
    cursor.execute("""
        SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE DATA_TYPE IN (
            'char','nchar','varchar','nvarchar','text','ntext',
            'int','bigint','smallint','tinyint',
            'numeric','decimal','float','real'
        )
        AND TABLE_SCHEMA NOT IN ('sys','INFORMATION_SCHEMA')
        ORDER BY TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME
    """)
    return cursor.fetchall()


def columns_mysql(cursor, cfg):
    cursor.execute("""
        SELECT table_schema, table_name, column_name FROM information_schema.columns
        WHERE table_schema = %s
          AND data_type IN ('char','varchar','tinytext','text','mediumtext','longtext',
                            'int','bigint','smallint','mediumint','tinyint','decimal','numeric','float','double',
                            'date','datetime','timestamp','year')
        ORDER BY table_schema, table_name, column_name
    """, (cfg['database'],))
    return cursor.fetchall()


def columns_sqlite(cursor, cfg):
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [r[0] for r in cursor.fetchall()]
    columns = []
    for t in tables:
        cursor.execute(f'PRAGMA table_info("{t}")')
        for row in cursor.fetchall():
            columns.append(('main', t, row[1]))
    return columns


def columns_oracle(cursor, cfg):
    cursor.execute("""
        SELECT OWNER, TABLE_NAME, COLUMN_NAME
        FROM ALL_TAB_COLUMNS
        WHERE DATA_TYPE IN (
            'CHAR','VARCHAR2','NCHAR','NVARCHAR2','CLOB','NCLOB',
            'NUMBER','FLOAT','BINARY_FLOAT','BINARY_DOUBLE','INTEGER',
            'DATE','TIMESTAMP(6)','TIMESTAMP(0)','TIMESTAMP'
        )
        AND OWNER NOT IN (
            'SYS','SYSTEM','XDB','MDSYS','CTXSYS','OUTLN','APPQOSSYS',
            'DBSNMP','GSMADMIN_INTERNAL','OJVMSYS','OLAPSYS','ORDDATA',
            'ORDPLUGINS','ORDSYS','SI_INFORMTN_SCHEMA','WMSYS','LBACSYS',
            'AUDSYS','REMOTE_SCHEDULER_AGENT','GSMUSER','GSMCATUSER',
            'SYSBACKUP','SYSDG','SYSKM','SYSRAC','XS$NULL','DIP',
            'ANONYMOUS','ORACLE_OCM','PUBLIC','FLOWS_FILES',
            'APEX_PUBLIC_USER','APEX_REST_PUBLIC_USER','APEX_LISTENER',
            'HR','SCOTT','PDBADMIN','DVF','DVSYS','GGSYS','MDDATA',
            'CTXAPP','EXFSYS','OWBSYS'
        )
        AND OWNER NOT LIKE 'APEX_%'
        AND OWNER NOT LIKE 'GG_%'
        ORDER BY OWNER, TABLE_NAME, COLUMN_NAME
    """)
    return cursor.fetchall()


def columns_pg(cursor, cfg):
    cursor.execute("""
        SELECT table_schema, table_name, column_name
        FROM information_schema.columns
        WHERE table_schema NOT IN ('pg_catalog','information_schema')
          AND data_type IN (
              'character varying','text','character',
              'timestamp without time zone','timestamp with time zone',
              'date','integer','bigint','smallint','numeric','real','double precision'
          )
        ORDER BY table_schema, table_name, column_name
    """)
    return cursor.fetchall()


def filter_columns(cfg, columns):
    """고급 설정에서 고른 테이블이 있으면 그 테이블의 컬럼만 남긴다. 고른 것이 없으면 전체."""
    picked = {tuple(t) for t in cfg.get('search_tables') or []}
    if not picked:
        return columns
    kept = [c for c in columns if (c[0], c[1]) in picked]
    if not kept:
        # 그냥 돌리면 '검색 완료, 결과 0건' 으로 끝나 값이 없다고 오해하므로 오류로 알린다
        raise Exception('고급 설정에서 선택한 테이블이 이 DB에 없습니다. 고급 설정에서 테이블을 다시 선택하세요.')
    return kept


def list_search_tables(cfg):
    """검색 대상 테이블 [(스키마, 테이블, 검색 컬럼 수)]. 검색과 같은 컬럼 조회를 쓴다."""
    db_type = cfg.get('type')
    if db_type == 'sqlite' and not os.path.exists(cfg['database']):
        # sqlite3.connect 는 없는 파일을 빈 DB로 새로 만들어 버리므로 먼저 막는다
        raise Exception(f"DB 파일을 찾을 수 없습니다: {cfg['database']}")
    # 모르는 드라이버는 PostgreSQL 로 본다(SearchTab._start_search 의 마지막 else 와 같게)
    connect, columns_of = {
        'mssql': (connect_mssql, columns_mssql),
        'oracle': (connect_oracle, columns_oracle),
        'mysql': (connect_mysql, columns_mysql),
        'sqlite': (connect_sqlite, columns_sqlite),
    }.get(db_type, (connect_pg, columns_pg))
    conn = connect(cfg)
    try:
        columns = columns_of(conn.cursor(), cfg)
    finally:
        conn.close()
    counts = {}
    for schema, table, _ in columns:
        counts[(schema, table)] = counts.get((schema, table), 0) + 1
    return [(schema, table, n) for (schema, table), n in counts.items()]


def search_mssql(cfg, search_value, on_progress, on_found, on_done, on_error, stop_flag):
    try:
        conn = connect_mssql(cfg)
        cursor = conn.cursor()
        columns = filter_columns(cfg, columns_mssql(cursor, cfg))
        total = len(columns)
        start_time = time.time()
        safe = escape_sql(search_value)

        for i, (schema, table, column) in enumerate(columns):
            if stop_flag():
                on_done(cancelled=True)
                conn.close()
                return

            elapsed = time.time() - start_time
            eta = (elapsed / (i + 1)) * (total - i - 1) if i > 0 else 0
            on_progress(i + 1, total, f'{schema}.{table}.{column}', elapsed, eta)

            sql = f"SELECT COUNT(*) FROM [{schema}].[{table}] WHERE CAST([{column}] AS NVARCHAR(MAX)) LIKE N'%{safe}%'"
            try:
                cursor.execute(sql)
                count = cursor.fetchone()[0]
                if count > 0:
                    on_found(schema, table, column, count)
            except Exception:
                pass

        conn.close()
        elapsed = time.time() - start_time
        on_done(elapsed=elapsed)
    except Exception as e:
        on_error(str(e))


def search_mysql(cfg, search_value, on_progress, on_found, on_done, on_error, stop_flag):
    try:
        conn = connect_mysql(cfg)
        cursor = conn.cursor()
        columns = filter_columns(cfg, columns_mysql(cursor, cfg))
        total = len(columns)
        start_time = time.time()
        safe = escape_sql(search_value)

        for i, (schema, table, column) in enumerate(columns):
            if stop_flag():
                on_done(cancelled=True)
                conn.close()
                return

            elapsed = time.time() - start_time
            eta = (elapsed / (i + 1)) * (total - i - 1) if i > 0 else 0
            on_progress(i + 1, total, f'{schema}.{table}.{column}', elapsed, eta)

            sql = f"SELECT COUNT(*) FROM `{schema}`.`{table}` WHERE CAST(`{column}` AS CHAR) LIKE '%{safe}%'"
            try:
                cursor.execute(sql)
                count = cursor.fetchone()[0]
                if count > 0:
                    on_found(schema, table, column, count)
            except Exception:
                pass

        conn.close()
        elapsed = time.time() - start_time
        on_done(elapsed=elapsed)
    except Exception as e:
        on_error(str(e))


def search_sqlite(cfg, search_value, on_progress, on_found, on_done, on_error, stop_flag):
    try:
        conn = connect_sqlite(cfg)
        cur = conn.cursor()
        columns = filter_columns(cfg, columns_sqlite(cur, cfg))
        total = len(columns)
        start_time = time.time()

        for i, (schema, table, column) in enumerate(columns):
            if stop_flag():
                on_done(cancelled=True)
                conn.close()
                return

            elapsed = time.time() - start_time
            eta = (elapsed / (i + 1)) * (total - i - 1) if i > 0 else 0
            on_progress(i + 1, total, f'{schema}.{table}.{column}', elapsed, eta)

            sql = f'SELECT COUNT(*) FROM "{table}" WHERE CAST("{column}" AS TEXT) LIKE ?'
            try:
                cur.execute(sql, (f'%{search_value}%',))
                count = cur.fetchone()[0]
                if count > 0:
                    on_found(schema, table, column, count)
            except Exception:
                pass

        conn.close()
        elapsed = time.time() - start_time
        on_done(elapsed=elapsed)
    except Exception as e:
        on_error(str(e))


def search_oracle(cfg, search_value, on_progress, on_found, on_done, on_error, stop_flag):
    try:
        conn = connect_oracle(cfg)
        cursor = conn.cursor()
        columns = filter_columns(cfg, columns_oracle(cursor, cfg))
        total = len(columns)
        start_time = time.time()
        pattern = f'%{search_value}%'

        for i, (schema, table, column) in enumerate(columns):
            if stop_flag():
                on_done(cancelled=True)
                conn.close()
                return

            elapsed = time.time() - start_time
            eta = (elapsed / (i + 1)) * (total - i - 1) if i > 0 else 0
            on_progress(i + 1, total, f'{schema}.{table}.{column}', elapsed, eta)

            sql = f'SELECT COUNT(*) FROM "{schema}"."{table}" WHERE TO_CHAR("{column}") LIKE :q'
            try:
                cursor.execute(sql, q=pattern)
                count = cursor.fetchone()[0]
                if count > 0:
                    on_found(schema, table, column, count)
            except Exception:
                pass

        conn.close()
        elapsed = time.time() - start_time
        on_done(elapsed=elapsed)
    except Exception as e:
        on_error(str(e))


def search_pg(cfg, search_value, on_progress, on_found, on_done, on_error, stop_flag):
    try:
        conn = connect_pg(cfg)
        cursor = conn.cursor()
        columns = filter_columns(cfg, columns_pg(cursor, cfg))
        total = len(columns)
        start_time = time.time()
        safe_value = escape_sql(search_value)

        for i, (schema, table, column) in enumerate(columns):
            if stop_flag():
                on_done(cancelled=True)
                conn.close()
                return

            elapsed = time.time() - start_time
            eta = (elapsed / (i + 1)) * (total - i - 1) if i > 0 else 0
            on_progress(i + 1, total, f'{schema}.{table}.{column}', elapsed, eta)

            sql = f"""SELECT COUNT(*) FROM "{schema}"."{table}" WHERE ("{column}")::text LIKE '%{safe_value}%'"""
            try:
                cursor.execute(sql)
                count = cursor.fetchone()[0]
                if count > 0:
                    on_found(schema, table, column, count)
            except Exception:
                conn.rollback()

        conn.close()
        elapsed = time.time() - start_time
        on_done(elapsed=elapsed)
    except Exception as e:
        on_error(str(e))


# ── 테두리 버튼 헬퍼 ──────────────────────────────────────────

def bordered_button(parent, text, command, color, bg='#ffffff', font=('Segoe UI', 9), bold=False, state='normal'):
    border = tk.Frame(parent, bg=color, bd=0)
    f = (font[0], font[1], 'bold') if bold else font
    btn = tk.Button(border, text=text, command=command,
                    fg=color, bg=bg, relief='flat', font=f,
                    padx=10, pady=1, cursor='hand2', state=state,
                    activeforeground=color, activebackground=bg)
    btn.pack(padx=1, pady=1)
    return border, btn


def show_copyable_error(parent, title, msg):
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg='#f0f2f5')
    win.geometry('640x320')
    win.minsize(400, 200)

    text_frame = tk.Frame(win, bg='#f0f2f5')
    text_frame.pack(fill='both', expand=True, padx=10, pady=(10, 0))

    txt = tk.Text(text_frame, wrap='word', font=('Consolas', 10),
                  bg='white', fg='#b00020', borderwidth=1, relief='solid')
    yscroll = ttk.Scrollbar(text_frame, orient='vertical', command=txt.yview)
    txt.configure(yscrollcommand=yscroll.set)
    yscroll.pack(side='right', fill='y')
    txt.pack(side='left', fill='both', expand=True)
    txt.insert('1.0', msg)
    txt.config(state='disabled')
    # Text 위젯은 마우스 드래그로 선택 + Ctrl+C 기본 동작 가능

    btn_frame = tk.Frame(win, bg='#f0f2f5')
    btn_frame.pack(fill='x', padx=10, pady=10)

    def do_copy():
        parent.clipboard_clear()
        parent.clipboard_append(msg)
        copy_btn.config(text='복사됨!')
        win.after(1200, lambda: copy_btn.config(text='전체 복사'))

    copy_btn = tk.Button(btn_frame, text='전체 복사', command=do_copy, width=12)
    copy_btn.pack(side='left')
    tk.Button(btn_frame, text='닫기', command=win.destroy, width=12).pack(side='right')

    win.transient(parent)
    win.grab_set()
    win.focus_set()


# ── 설정 창 ──────────────────────────────────────────────

class SettingsDialog:
    def __init__(self, parent, config, on_save):
        self.config = config
        self.on_save = on_save
        self._current_idx = None
        self._syncing = False

        self.win = tk.Toplevel(parent)
        self.win.title('DB 연결 설정')
        self.win.geometry('880x680')
        self.win.configure(bg='#f0f2f5')
        self.win.transient(parent)
        self.win.grab_set()
        try:
            icon_path = resource_path('icon.ico')
            if os.path.exists(icon_path):
                self.win.iconbitmap(icon_path)
        except Exception:
            pass

        self._build_ui()

    def _build_ui(self):
        body = tk.Frame(self.win, bg='#f0f2f5')
        body.pack(fill='both', expand=True, padx=12, pady=(12, 0))

        left = tk.Frame(body, bg='#f0f2f5', width=240)
        left.pack(side='left', fill='y', padx=(0, 10))
        left.pack_propagate(False)

        tk.Label(left, text='데이터 소스', bg='#f0f2f5',
                 font=('Segoe UI', 10, 'bold'), fg='#374151').pack(anchor='w')

        btn_frame = tk.Frame(left, bg='#f0f2f5')
        btn_frame.pack(fill='x', pady=(6, 6))
        add_border, _ = bordered_button(btn_frame, '+ 추가', self._add_db, '#2563eb', bg='#f0f2f5')
        add_border.pack(side='left', padx=(0, 4))
        del_border, _ = bordered_button(btn_frame, '- 삭제', self._remove_db, '#dc2626', bg='#f0f2f5')
        del_border.pack(side='left', padx=(0, 4))
        copy_border, _ = bordered_button(btn_frame, '복제', self._duplicate_db, '#6b7280', bg='#f0f2f5')
        copy_border.pack(side='left')

        self.db_listbox = tk.Listbox(left, font=('Segoe UI', 10),
                                     selectmode='browse', activestyle='none')
        self.db_listbox.pack(fill='both', expand=True)
        self.db_listbox.bind('<<ListboxSelect>>', self._on_select)

        for db in self.config['databases']:
            self.db_listbox.insert('end', db['label'])

        self.edit_frame = tk.LabelFrame(body, text='연결 정보', bg='#ffffff',
                                        font=('Segoe UI', 9), fg='#6b7280',
                                        padx=14, pady=12)
        self.edit_frame.pack(side='left', fill='both', expand=True)

        self.field_vars = {
            'label': tk.StringVar(),
            'comment': tk.StringVar(),
            'type': tk.StringVar(),
            'host': tk.StringVar(),
            'port': tk.StringVar(),
            'database': tk.StringVar(),
            'oracle_sid': tk.StringVar(),
            'auth': tk.StringVar(),
            'user': tk.StringVar(),
            'password': tk.StringVar(),
            'url': tk.StringVar(),
        }
        self.driver_labels = {'mssql': 'MSSQL', 'postgresql': 'PostgreSQL', 'oracle': 'Oracle',
                              'mysql': 'MySQL / MariaDB', 'sqlite': 'SQLite'}
        self.driver_values = {'MSSQL': 'mssql', 'PostgreSQL': 'postgresql', 'Oracle': 'oracle',
                              'MySQL / MariaDB': 'mysql', 'SQLite': 'sqlite'}
        self.auth_labels = {'userpass': '사용자 및 비밀번호', 'windows': 'Windows 인증'}
        self.auth_values = {'사용자 및 비밀번호': 'userpass', 'Windows 인증': 'windows'}

        self.label_label = self._entry_row('label', '이름')
        self.comment_label = self._entry_row('comment', '주석')
        self.type_row = self._combo_row('type', '드라이버',
                                        ['MSSQL', 'PostgreSQL', 'Oracle', 'MySQL / MariaDB', 'SQLite'],
                                        self._on_type_changed)
        self._host_port_row()
        self.database_label = self._entry_row('database', '데이터베이스')
        self.sqlite_browse_border, _ = bordered_button(self.database_label.master, '찾기', self._browse_sqlite,
                                                       '#6b7280', bg='#ffffff')
        self.oracle_type_row = self._combo_row('oracle_sid', '연결 타입', ['Service Name', 'SID'], self._on_oracle_type_changed)
        self.auth_row = self._combo_row('auth', '인증', ['사용자 및 비밀번호', 'Windows 인증'], self._on_auth_changed)
        self.user_entry = self._entry_row('user', '사용자', return_entry=True)
        self.password_entry = self._entry_row('password', '비밀번호', show='*', return_entry=True)
        self._url_row()

        for key in ('host', 'port', 'database'):
            self.field_vars[key].trace_add('write', self._on_field_changed)
        self.field_vars['url'].trace_add('write', self._on_url_changed)

        pref_frame = tk.LabelFrame(self.win, text='동작', bg='#ffffff',
                                   font=('Segoe UI', 9), fg='#6b7280', padx=14, pady=8)
        pref_frame.pack(fill='x', padx=12, pady=(10, 0))

        prefs = self.config['preferences']

        row1 = tk.Frame(pref_frame, bg='#ffffff')
        row1.pack(fill='x', pady=2)
        tk.Label(row1, text='결과 행 더블클릭', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=16, anchor='w').pack(side='left')
        self.dblclick_var = tk.StringVar(value=DBLCLICK_LABELS[prefs['dblclick_action']])
        ttk.Combobox(row1, textvariable=self.dblclick_var, state='readonly',
                     values=[label for _, label in DBLCLICK_ACTIONS],
                     font=('Segoe UI', 9), width=26).pack(side='left')
        tk.Label(row1, text='우클릭 메뉴에는 모든 복사 항목이 그대로 표시됩니다',
                 bg='#ffffff', font=('Segoe UI', 8), fg='#9ca3af').pack(side='left', padx=(10, 0))

        row2 = tk.Frame(pref_frame, bg='#ffffff')
        row2.pack(fill='x', pady=2)
        tk.Label(row2, text='탭 이동 단축키', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=16, anchor='w').pack(side='left')
        self.tabkey_var = tk.StringVar(value=TAB_KEY_LABELS[prefs['tab_keys']])
        tabkey_combo = ttk.Combobox(row2, textvariable=self.tabkey_var, state='readonly',
                                    values=[label for _, label in TAB_KEY_SCHEMES],
                                    font=('Segoe UI', 9), width=26)
        tabkey_combo.pack(side='left')
        tabkey_combo.bind('<<ComboboxSelected>>', self._on_tabkey_changed)
        self.tabkey_hint = tk.Label(row2, text='', bg='#ffffff', font=('Segoe UI', 8), fg='#9ca3af')
        self.tabkey_hint.pack(side='left', padx=(10, 0))

        row3 = tk.Frame(pref_frame, bg='#ffffff')
        row3.pack(fill='x', pady=2)
        tk.Label(row3, text='tmux 프리픽스', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=16, anchor='w').pack(side='left')
        self.tmux_var = tk.StringVar(value=TMUX_PREFIX_LABELS[prefs['tmux_prefix']])
        self.tmux_combo = ttk.Combobox(row3, textvariable=self.tmux_var, state='readonly',
                                       values=[label for _, label in TMUX_PREFIXES],
                                       font=('Segoe UI', 9), width=26)
        self.tmux_combo.pack(side='left')
        tk.Label(row3, text='프리픽스 후 1~9 탭 이동, n 다음, p 이전, c 새 탭, x 닫기, 쉼표 이름 변경',
                 bg='#ffffff', font=('Segoe UI', 8), fg='#9ca3af').pack(side='left', padx=(10, 0))

        row4 = tk.Frame(pref_frame, bg='#ffffff')
        row4.pack(fill='x', pady=2)
        tk.Label(row4, text='검색 실행', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=16, anchor='w').pack(side='left')
        self.searchkey_var = tk.StringVar(value=SEARCH_KEY_LABELS[prefs['search_key']])
        ttk.Combobox(row4, textvariable=self.searchkey_var, state='readonly',
                     values=[label for _, label in SEARCH_KEYS],
                     font=('Segoe UI', 9), width=26).pack(side='left')

        row5 = tk.Frame(pref_frame, bg='#ffffff')
        row5.pack(fill='x', pady=2)
        tk.Label(row5, text='검색 중단', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=16, anchor='w').pack(side='left')
        self.stopkey_var = tk.StringVar(value=STOP_KEY_LABELS[prefs['stop_key']])
        ttk.Combobox(row5, textvariable=self.stopkey_var, state='readonly',
                     values=[label for _, label in STOP_KEYS],
                     font=('Segoe UI', 9), width=26).pack(side='left')

        self._on_tabkey_changed()

        bottom = tk.Frame(self.win, bg='#f0f2f5')
        bottom.pack(fill='x', padx=12, pady=12)

        test_border, self.test_btn = bordered_button(bottom, '연결 테스트', self._test_connection,
                                                     '#2563eb', bg='#f0f2f5', font=('Segoe UI', 10))
        test_border.pack(side='left', padx=(0, 8))
        self.test_status = tk.Label(bottom, text='', bg='#f0f2f5',
                                    font=('Segoe UI', 9), fg='#6b7280', anchor='w')
        self.test_status.pack(side='left', fill='x', expand=True)

        save_border, _ = bordered_button(bottom, '저장', self._save, '#2563eb', bg='#f0f2f5',
                                         font=('Segoe UI', 10), bold=True)
        save_border.pack(side='right', padx=(8, 0))
        cancel_border, _ = bordered_button(bottom, '취소', self.win.destroy, '#6b7280', bg='#f0f2f5',
                                            font=('Segoe UI', 10))
        cancel_border.pack(side='right')

        if self.config['databases']:
            self.db_listbox.selection_set(0)
            self._load_fields(0)

    def _entry_row(self, key, label, show='', return_entry=False):
        row = tk.Frame(self.edit_frame, bg='#ffffff')
        row.pack(fill='x', pady=4)
        lbl = tk.Label(row, text=label, bg='#ffffff', font=('Segoe UI', 9),
                       fg='#374151', width=18, anchor='w')
        lbl.pack(side='left')
        entry = tk.Entry(row, textvariable=self.field_vars[key], font=('Segoe UI', 9), show=show)
        entry.pack(side='left', fill='x', expand=True)
        return entry if return_entry else lbl

    def _combo_row(self, key, label, values, command):
        row = tk.Frame(self.edit_frame, bg='#ffffff')
        row.pack(fill='x', pady=4)
        tk.Label(row, text=label, bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=18, anchor='w').pack(side='left')
        combo = ttk.Combobox(row, textvariable=self.field_vars[key], state='readonly',
                             values=values, font=('Segoe UI', 9))
        combo.pack(side='left', fill='x', expand=True)
        combo.bind('<<ComboboxSelected>>', command)
        setattr(self, f'{key}_combo', combo)
        return row

    def _host_port_row(self):
        row = tk.Frame(self.edit_frame, bg='#ffffff')
        self.hostport_row = row
        row.pack(fill='x', pady=4)
        tk.Label(row, text='호스트', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=18, anchor='w').pack(side='left')
        tk.Entry(row, textvariable=self.field_vars['host'], font=('Segoe UI', 9)).pack(side='left', fill='x', expand=True)
        tk.Label(row, text='포트', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', padx=8).pack(side='left')
        tk.Entry(row, textvariable=self.field_vars['port'], font=('Segoe UI', 9), width=8).pack(side='left')

    def _url_row(self):
        row = tk.Frame(self.edit_frame, bg='#ffffff')
        self.url_row = row
        row.pack(fill='x', pady=(12, 2))
        tk.Label(row, text='URL', bg='#ffffff', font=('Segoe UI', 9),
                 fg='#374151', width=18, anchor='w').pack(side='left')
        self.url_entry = tk.Entry(row, textvariable=self.field_vars['url'], font=('Segoe UI', 9))
        self.url_entry.pack(side='left', fill='x', expand=True)
        tk.Label(self.edit_frame, text='URL을 수정하면 위 필드에 반영됩니다',
                 bg='#ffffff', font=('Segoe UI', 8), fg='#6b7280').pack(anchor='w', padx=(126, 0))
        tk.Label(self.edit_frame, text=f'설정 저장 위치: {CONFIG_FILE}',
                 bg='#ffffff', font=('Segoe UI', 8), fg='#9ca3af',
                 anchor='w', justify='left').pack(anchor='w', pady=(10, 0))

    def _on_select(self, event):
        sel = self.db_listbox.curselection()
        if sel:
            self._save_current_fields()
            self._load_fields(sel[0])

    def _load_fields(self, idx):
        self._current_idx = idx
        db = self.config['databases'][idx]
        self._syncing = True
        self.field_vars['label'].set(str(db.get('label', '')))
        self.field_vars['comment'].set(str(db.get('comment', '')))
        self.field_vars['type'].set(self.driver_labels.get(db.get('type', 'mssql'), 'MSSQL'))
        self.field_vars['host'].set(str(db.get('host', '')))
        self.field_vars['port'].set(str(db.get('port', '')))
        self.field_vars['database'].set(str(db.get('database', '')))
        self.field_vars['oracle_sid'].set('SID' if db.get('oracle_sid') else 'Service Name')
        self.field_vars['auth'].set(self.auth_labels.get(db.get('auth', 'userpass'), '사용자 및 비밀번호'))
        self.field_vars['user'].set(str(db.get('user', '')))
        self.field_vars['password'].set(str(db.get('password', '')))
        self.field_vars['url'].set(build_jdbc_url(db))
        self._syncing = False
        self._update_dynamic_fields()

    def _save_current_fields(self):
        if self._current_idx is None:
            return
        idx = self._current_idx
        if idx >= len(self.config['databases']):
            return
        db = self.config['databases'][idx]
        db.update(self._fields_to_db())
        self.db_listbox.delete(idx)
        self.db_listbox.insert(idx, db['label'])

    def _fields_to_db(self):
        db_type = self.driver_values.get(self.field_vars['type'].get(), 'mssql')
        try:
            port = int(self.field_vars['port'].get().strip())
        except (TypeError, ValueError):
            port = 0
        auth = self.auth_values.get(self.field_vars['auth'].get(), 'userpass')
        if db_type != 'mssql':
            auth = 'userpass'
        return {
            'label': self.field_vars['label'].get().strip(),
            'comment': self.field_vars['comment'].get().strip(),
            'type': db_type,
            'host': self.field_vars['host'].get().strip(),
            'port': port,
            'database': self.field_vars['database'].get().strip(),
            'auth': auth,
            'user': self.field_vars['user'].get().strip(),
            'password': self.field_vars['password'].get(),
            'oracle_sid': self.field_vars['oracle_sid'].get() == 'SID',
        }

    def _add_db(self):
        new_db = {
            'label': '[MSSQL] NewDB',
            'comment': '',
            'type': 'mssql',
            'host': 'localhost',
            'port': 1433,
            'database': '',
            'auth': 'windows',
            'user': '',
            'password': '',
            'oracle_sid': False,
        }
        self._save_current_fields()
        self.config['databases'].append(new_db)
        self.db_listbox.insert('end', new_db['label'])
        self.db_listbox.selection_clear(0, 'end')
        self.db_listbox.selection_set('end')
        self._load_fields(len(self.config['databases']) - 1)

    def _duplicate_db(self):
        import copy
        sel = self.db_listbox.curselection()
        if not sel:
            return
        self._save_current_fields()
        idx = sel[0]
        new_db = copy.deepcopy(self.config['databases'][idx])
        new_db['label'] = f"{new_db.get('label', '')} 복사본"
        self.config['databases'].append(new_db)
        self.db_listbox.insert('end', new_db['label'])
        self.db_listbox.selection_clear(0, 'end')
        self.db_listbox.selection_set('end')
        self._load_fields(len(self.config['databases']) - 1)

    def _remove_db(self):
        sel = self.db_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        self.config['databases'].pop(idx)
        self.db_listbox.delete(idx)
        if self.config['databases']:
            new_idx = min(idx, len(self.config['databases']) - 1)
            self.db_listbox.selection_set(new_idx)
            self._load_fields(new_idx)
        else:
            self._current_idx = None

    def _on_type_changed(self, event=None):
        old_port = self.field_vars['port'].get().strip()
        db_type = self.driver_values.get(self.field_vars['type'].get(), 'mssql')
        if old_port == '' or old_port in ('1433', '5432', '1521', '3306'):
            self.field_vars['port'].set(str(DEFAULT_PORTS.get(db_type, 0)))
        self._update_dynamic_fields()
        self._update_url_from_fields()

    def _on_oracle_type_changed(self, event=None):
        self._update_dynamic_fields()
        self._update_url_from_fields()

    def _on_auth_changed(self, event=None):
        self._update_dynamic_fields()

    def _on_field_changed(self, *args):
        self._update_url_from_fields()

    def _on_url_changed(self, *args):
        if self._syncing:
            return
        parsed = parse_jdbc_url(self.field_vars['url'].get())
        if not parsed:
            self.url_entry.config(bg='#fdecea')
            return
        self._syncing = True
        self.field_vars['type'].set(self.driver_labels.get(parsed['type'], 'MSSQL'))
        self.field_vars['host'].set(parsed['host'])
        self.field_vars['port'].set(str(parsed['port']))
        self.field_vars['database'].set(parsed['database'])
        self.field_vars['oracle_sid'].set('SID' if parsed['oracle_sid'] else 'Service Name')
        self._syncing = False
        self.url_entry.config(bg='white')
        self._update_dynamic_fields()

    def _update_url_from_fields(self):
        if self._syncing:
            return
        self._syncing = True
        self.field_vars['url'].set(build_jdbc_url(self._fields_to_db()))
        self.url_entry.config(bg='white')
        self._syncing = False

    def _browse_sqlite(self):
        path = filedialog.askopenfilename(
            parent=self.win,
            filetypes=[('SQLite DB', '*.db *.sqlite *.sqlite3'), ('모든 파일', '*.*')]
        )
        if path:
            self.field_vars['database'].set(path)

    def _update_dynamic_fields(self):
        db_type = self.driver_values.get(self.field_vars['type'].get(), 'mssql')
        is_oracle = db_type == 'oracle'
        is_sqlite = db_type == 'sqlite'
        self.hostport_row.pack_forget()
        self.oracle_type_row.pack_forget()
        self.auth_row.pack_forget()
        self.user_entry.master.pack_forget()
        self.password_entry.master.pack_forget()
        self.url_row.pack_forget()
        self.sqlite_browse_border.pack_forget()

        if not is_sqlite:
            self.hostport_row.pack(fill='x', pady=4, after=self.type_row)
        if is_oracle:
            self.oracle_type_row.pack(fill='x', pady=4, after=self.database_label.master)
            self.database_label.config(text='SID' if self.field_vars['oracle_sid'].get() == 'SID' else '서비스')
        elif is_sqlite:
            self.database_label.config(text='DB 파일 경로')
            self.sqlite_browse_border.pack(side='left', padx=(6, 0))
        else:
            self.database_label.config(text='데이터베이스')

        auth_values = ['사용자 및 비밀번호', 'Windows 인증'] if db_type == 'mssql' else ['사용자 및 비밀번호']
        self.auth_combo['values'] = auth_values
        if self.field_vars['auth'].get() not in auth_values:
            self.field_vars['auth'].set('사용자 및 비밀번호')
        state = 'disabled' if db_type == 'mssql' and self.field_vars['auth'].get() == 'Windows 인증' else 'normal'
        self.user_entry.config(state=state)
        self.password_entry.config(state=state)
        if not is_sqlite:
            auth_after = self.oracle_type_row if is_oracle else self.database_label.master
            self.auth_row.pack(fill='x', pady=4, after=auth_after)
            self.user_entry.master.pack(fill='x', pady=4, after=self.auth_row)
            self.password_entry.master.pack(fill='x', pady=4, after=self.user_entry.master)
            self.url_row.pack(fill='x', pady=(12, 2), after=self.password_entry.master)
        else:
            self.url_row.pack(fill='x', pady=(12, 2), after=self.database_label.master)

    def _test_connection(self):
        cfg = self._fields_to_db()
        self.test_btn.config(state='disabled')
        self.test_status.config(text='테스트 중...', fg='#6b7280')

        def worker():
            conn = None
            try:
                if cfg['type'] == 'mssql':
                    conn = connect_mssql(cfg)
                    version_sql = 'SELECT @@VERSION'
                elif cfg['type'] == 'oracle':
                    conn = connect_oracle(cfg)
                    version_sql = 'SELECT banner FROM v$version WHERE ROWNUM=1'
                elif cfg['type'] == 'mysql':
                    conn = connect_mysql(cfg)
                    version_sql = 'SELECT VERSION()'
                elif cfg['type'] == 'sqlite':
                    if not os.path.exists(cfg['database']):
                        raise Exception(f"DB 파일을 찾을 수 없습니다: {cfg['database']}")
                    conn = connect_sqlite(cfg)
                    version_sql = 'SELECT sqlite_version()'
                else:
                    conn = connect_pg(cfg)
                    version_sql = 'SELECT version()'
                version = ''
                try:
                    cur = conn.cursor()
                    cur.execute(version_sql)
                    row = cur.fetchone()
                    if row:
                        version = str(row[0]).splitlines()[0][:60]
                except Exception:
                    version = ''
                finally:
                    conn.close()
                self.win.after(0, self._test_success, version)
            except Exception as e:
                try:
                    if conn:
                        conn.close()
                except Exception:
                    pass
                self.win.after(0, self._test_failed, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _test_success(self, version):
        self.test_btn.config(state='normal')
        msg = f'성공: {version}' if version else '연결 성공'
        self.test_status.config(text=msg, fg='#15803d')

    def _test_failed(self, msg):
        self.test_btn.config(state='normal')
        self.test_status.config(text='연결 실패', fg='#dc2626')
        show_copyable_error(self.win, '연결 실패', msg)

    def _on_tabkey_changed(self, event=None):
        scheme = TAB_KEY_KEYS.get(self.tabkey_var.get(), 'ide')
        if scheme == 'tmux':
            self.tmux_combo.config(state='readonly')
            self.tabkey_hint.config(text='')
        else:
            self.tmux_combo.config(state='disabled')
            self.tabkey_hint.config(text='Ctrl+Tab 다음, Ctrl+Shift+Tab 이전, Ctrl+1~9 직접 이동')

    def _save(self):
        self._save_current_fields()
        prefs = self.config['preferences']
        prefs['dblclick_action'] = DBLCLICK_KEYS.get(
            self.dblclick_var.get(), DEFAULT_PREFERENCES['dblclick_action'])
        prefs['tab_keys'] = TAB_KEY_KEYS.get(
            self.tabkey_var.get(), DEFAULT_PREFERENCES['tab_keys'])
        prefs['tmux_prefix'] = TMUX_PREFIX_KEYS.get(
            self.tmux_var.get(), DEFAULT_PREFERENCES['tmux_prefix'])
        prefs['search_key'] = SEARCH_KEY_KEYS.get(
            self.searchkey_var.get(), DEFAULT_PREFERENCES['search_key'])
        prefs['stop_key'] = STOP_KEY_KEYS.get(
            self.stopkey_var.get(), DEFAULT_PREFERENCES['stop_key'])
        save_config(self.config)
        self.on_save(self.config)
        self.win.destroy()


# ── 고급 설정: 검색할 테이블 선택 ──────────────────────────────

def _checkbox_images(master):
    """트리 행의 체크 상자 그림 (해제, 선택). 글자 기호는 글꼴마다 모양이 달라 직접 그린다."""
    size = 13
    off = tk.PhotoImage(master=master, width=size, height=size)
    off.put('#9ca3af', to=(0, 0, size, size))
    off.put('#ffffff', to=(1, 1, size - 1, size - 1))
    on = tk.PhotoImage(master=master, width=size, height=size)
    on.put('#2563eb', to=(0, 0, size, size))
    for x, y in ((3, 6), (4, 7), (5, 8), (6, 7), (7, 6), (8, 5), (9, 4)):
        on.put('#ffffff', to=(x, y, x + 1, y + 2))
    return off, on


class TableSelectDialog:
    """고급 설정. 검색할 테이블을 고른다. 아무것도 고르지 않으면 전체 테이블을 검색한다."""

    def __init__(self, parent, db, on_save):
        self.db = db                # app.config 안의 DB 항목. 저장 시 search_tables 만 바꾼다
        self.on_save = on_save
        self.items = []             # [(스키마, 테이블, 검색 컬럼 수)] DB에서 읽은 순서
        self.checked = {tuple(t) for t in db.get('search_tables') or []}
        self.missing_note = ''
        self._refill_job = None

        self.win = tk.Toplevel(parent)
        self.win.title(f"고급 설정 ({db['label']})")
        self.win.geometry('680x560')
        self.win.minsize(520, 360)
        self.win.configure(bg='#f0f2f5')
        self.win.transient(parent)
        self.win.grab_set()

        self.img_off, self.img_on = _checkbox_images(self.win)
        self._build_ui()
        self._load()

    def _build_ui(self):
        head = tk.Frame(self.win, bg='#f0f2f5')
        head.pack(fill='x', padx=12, pady=(12, 0))
        tk.Label(head, text='검색할 테이블', bg='#f0f2f5',
                 font=('Segoe UI', 10, 'bold'), fg='#374151').pack(side='left')
        tk.Label(head, text='선택한 테이블만 검색합니다. 선택이 없으면 전체 테이블을 검색합니다.',
                 bg='#f0f2f5', font=('Segoe UI', 8), fg='#9ca3af').pack(side='left', padx=(10, 0))

        bar = tk.Frame(self.win, bg='#f0f2f5')
        bar.pack(fill='x', padx=12, pady=(8, 0))
        tk.Label(bar, text='찾기', bg='#f0f2f5', font=('Segoe UI', 9), fg='#374151').pack(side='left')
        self.find_var = tk.StringVar()
        self.find_var.trace_add('write', self._schedule_refill)
        find_entry = tk.Entry(bar, textvariable=self.find_var, font=('Segoe UI', 9), width=28)
        find_entry.pack(side='left', padx=(6, 10))
        self.only_checked_var = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text='선택한 항목만 표시', variable=self.only_checked_var, command=self._refill,
                       bg='#f0f2f5', activebackground='#f0f2f5', font=('Segoe UI', 9)).pack(side='left')
        # 전체 선택·해제는 지금 목록에 표시된 행에만 적용한다(찾기로 좁힌 뒤 한 번에 고르는 용도)
        none_border, _ = bordered_button(bar, '전체 해제', lambda: self._set_shown(False), '#6b7280', bg='#f0f2f5')
        none_border.pack(side='right')
        all_border, _ = bordered_button(bar, '전체 선택', lambda: self._set_shown(True), '#2563eb', bg='#f0f2f5')
        all_border.pack(side='right', padx=(0, 6))

        table_frame = tk.Frame(self.win, bg='#f0f2f5')
        table_frame.pack(fill='both', expand=True, padx=12, pady=(8, 0))
        self.tree = ttk.Treeview(table_frame, columns=('schema', 'table', 'cols'),
                                 show='tree headings', selectmode='browse')
        self.tree.heading('#0', text='선택')
        self.tree.heading('schema', text='Schema')
        self.tree.heading('table', text='Table')
        self.tree.heading('cols', text='Columns')
        self.tree.column('#0', width=48, stretch=False)
        self.tree.column('schema', width=140)
        self.tree.column('table', width=320)
        self.tree.column('cols', width=80, anchor='e', stretch=False)
        scrollbar = ttk.Scrollbar(table_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        self.tree.bind('<Button-1>', self._on_click)
        self.tree.bind('<space>', self._on_space)

        bottom = tk.Frame(self.win, bg='#f0f2f5')
        bottom.pack(fill='x', padx=12, pady=12)
        self.status = tk.Label(bottom, text='테이블 목록 조회 중...', bg='#f0f2f5',
                               font=('Segoe UI', 9), fg='#6b7280', anchor='w', justify='left')
        self.status.pack(side='left', fill='x', expand=True)
        # 저장은 목록을 읽은 뒤에만 켠다. 읽기 전이나 실패 후에 저장하면 선택이 비어 전체 검색으로 바뀐다
        save_border, self.save_btn = bordered_button(bottom, '저장', self._save, '#2563eb', bg='#f0f2f5',
                                                     font=('Segoe UI', 10), bold=True, state='disabled')
        save_border.pack(side='right', padx=(8, 0))
        cancel_border, _ = bordered_button(bottom, '취소', self.win.destroy, '#6b7280', bg='#f0f2f5',
                                            font=('Segoe UI', 10))
        cancel_border.pack(side='right')
        find_entry.focus_set()

    def _load(self):
        cfg = dict(self.db)

        def worker():
            try:
                result = ('ok', list_search_tables(cfg))
            except Exception as e:
                result = ('error', str(e))
            try:
                self.win.after(0, self._loaded, *result)
            except (tk.TclError, RuntimeError):
                pass  # 조회하는 사이 창이나 앱이 닫힘

        threading.Thread(target=worker, daemon=True).start()

    def _loaded(self, kind, payload):
        if not self.win.winfo_exists():
            return
        if kind == 'error':
            self.status.config(text='테이블 목록 조회에 실패했습니다.', fg='#dc2626')
            show_copyable_error(self.win, '테이블 목록 조회 실패', payload)
            return
        self.items = payload
        keys = {(schema, table) for schema, table, _ in self.items}
        # 저장해 둔 테이블이 지금 DB에 없으면(접속 DB 변경, 테이블 삭제) 선택에서 빼고 알린다
        missing = len(self.checked - keys)
        self.checked &= keys
        if missing:
            self.missing_note = f'  (저장된 선택 중 {missing}개는 이 DB에 없어 저장 시 제외됩니다)'
        self.save_btn.config(state='normal')
        self._refill()

    def _schedule_refill(self, *args):
        # 글자마다 목록을 다시 그리면 테이블이 많은 DB에서 입력이 끊기므로 잠깐 모아서 한 번 그린다
        if self._refill_job:
            self.win.after_cancel(self._refill_job)
        self._refill_job = self.win.after(150, self._refill)

    def _refill(self):
        self._refill_job = None
        self.tree.delete(*self.tree.get_children())
        word = self.find_var.get().strip().lower()
        only_checked = self.only_checked_var.get()
        for i, (schema, table, ncols) in enumerate(self.items):
            key = (schema, table)
            if only_checked and key not in self.checked:
                continue
            if word and word not in f'{schema}.{table}'.lower():
                continue
            self.tree.insert('', 'end', iid=str(i), values=(schema, table, ncols),
                             image=self.img_on if key in self.checked else self.img_off)
        self._update_status()

    def _toggle(self, iid):
        schema, table, _ = self.items[int(iid)]
        key = (schema, table)
        if key in self.checked:
            self.checked.discard(key)
        else:
            self.checked.add(key)
        self.tree.item(iid, image=self.img_on if key in self.checked else self.img_off)
        self._update_status()

    def _set_shown(self, flag):
        for iid in self.tree.get_children():
            schema, table, _ = self.items[int(iid)]
            if flag:
                self.checked.add((schema, table))
            else:
                self.checked.discard((schema, table))
            self.tree.item(iid, image=self.img_on if flag else self.img_off)
        self._update_status()

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) in ('tree', 'cell'):
            iid = self.tree.identify_row(event.y)
            if iid:
                self._toggle(iid)

    def _on_space(self, event):
        iid = self.tree.focus()
        if iid:
            self._toggle(iid)
        return 'break'  # Treeview 기본 동작(행 선택 토글)을 막는다

    def _update_status(self):
        if self.checked:
            text = f'선택 {len(self.checked)}개 / 전체 {len(self.items)}개'
            color = '#ea580c'
        else:
            text = f'선택 없음: 전체 {len(self.items)}개 테이블을 검색합니다'
            color = '#6b7280'
        self.status.config(text=text + self.missing_note, fg=color)

    def _save(self):
        self.db['search_tables'] = [[schema, table] for schema, table, _ in self.items
                                    if (schema, table) in self.checked]
        self.on_save()
        self.win.destroy()


# ── 메인 GUI ──────────────────────────────────────────────

class SearchTab:
    """검색 탭 하나. DB 선택, 검색어, 결과를 탭마다 따로 보관한다."""

    def __init__(self, app, parent):
        self.app = app
        self.root = app.root
        self.frame = tk.Frame(parent, bg='#f0f2f5')

        self.searching = False
        self._stop = False
        self.result_count = 0
        self._current_db_type = 'mssql'
        self._current_search_value = ''
        self.title_override = None
        self.title_locked = False

        self._build_ui()

    @property
    def config(self):
        return self.app.config

    def _build_ui(self):
        # ── 상단: 검색 영역 ──
        top = tk.Frame(self.frame, bg='#ffffff', padx=12, pady=10)
        top.pack(fill='x', padx=10, pady=(10, 0))

        tk.Label(top, text='DB:', bg='#ffffff', font=('Segoe UI', 10)).pack(side='left')
        self.db_var = tk.StringVar()
        self.db_combo = ttk.Combobox(top, textvariable=self.db_var, state='readonly', width=30)
        self.db_combo.pack(side='left', padx=(4, 12))
        self.db_combo.bind('<<ComboboxSelected>>', lambda e: self.update_scope_button())
        self.scope_border, self.scope_btn = bordered_button(top, '고급 설정', self._open_table_select, '#6b7280')
        self.scope_border.pack(side='left', padx=(0, 12))
        self.refresh_db_list()

        tk.Label(top, text='검색어:', bg='#ffffff', font=('Segoe UI', 10)).pack(side='left')
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(top, textvariable=self.search_var, width=30, font=('Segoe UI', 10))
        self.search_entry.pack(side='left', padx=(4, 12))

        search_border, self.search_btn = bordered_button(
            top, '검색', self._start_search, '#2563eb', bold=True)
        search_border.pack(side='left', padx=(0, 4))

        self.stop_border, self.stop_btn = bordered_button(
            top, '중단', self._stop_search, '#dc2626', bold=True, state='disabled')
        self.stop_border.pack(side='left')

        # ── 진행률 ──
        status_frame = tk.Frame(self.frame, bg='#f0f2f5')
        status_frame.pack(fill='x', padx=10, pady=(6, 0))

        status_top = tk.Frame(status_frame, bg='#f0f2f5')
        status_top.pack(fill='x')

        self.status_label = tk.Label(status_top, text='준비', bg='#f0f2f5',
                                     font=('Segoe UI', 9), fg='#6b7280', anchor='w')
        self.status_label.pack(side='left')

        self.time_label = tk.Label(status_top, text='', bg='#f0f2f5',
                                   font=('Segoe UI', 9), fg='#6b7280', anchor='e')
        self.time_label.pack(side='right')

        self.progress = ttk.Progressbar(status_frame, mode='determinate', length=400)
        self.progress.pack(fill='x', pady=(2, 0))

        # ── 결과 테이블 ──
        table_frame = tk.Frame(self.frame, bg='#f0f2f5')
        table_frame.pack(fill='both', expand=True, padx=10, pady=(8, 10))

        cols = ('no', 'schema', 'table', 'column', 'count')
        self.tree = ttk.Treeview(table_frame, columns=cols, show='headings', selectmode='browse')

        self.tree.heading('no', text='#')
        self.tree.heading('schema', text='Schema')
        self.tree.heading('table', text='Table')
        self.tree.heading('column', text='Column')
        self.tree.heading('count', text='Count')

        self.tree.column('no', width=40, anchor='center', stretch=False)
        self.tree.column('schema', width=120)
        self.tree.column('table', width=280)
        self.tree.column('column', width=280)
        self.tree.column('count', width=80, anchor='e')

        scrollbar = ttk.Scrollbar(table_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        self.tree.tag_configure('flash', background='#bbf7d0')
        self.tree.bind('<Double-1>', self._on_row_dblclick)
        self.tree.bind('<Button-3>', self._on_row_rightclick)

        # ── 하단 ──
        bottom = tk.Frame(self.frame, bg='#f0f2f5')
        bottom.pack(fill='x', padx=10, pady=(0, 8))

        self.count_label = tk.Label(bottom, text='결과: 0건', bg='#f0f2f5',
                                    font=('Segoe UI', 9, 'bold'), fg='#374151', anchor='e')
        self.count_label.pack(side='right')

    def focus(self):
        self.search_entry.focus_set()

    def tab_title(self, index):
        return self.title_override or f'검색 {index}'

    def refresh_db_list(self):
        labels = [db['label'] for db in self.config['databases']]
        current = self.db_var.get()
        self.db_combo['values'] = labels
        if current in labels:
            self.db_var.set(current)
        elif labels:
            self.db_combo.current(0)
        else:
            self.db_var.set('')
        self.update_scope_button()

    def _selected_db(self):
        label = self.db_var.get()
        return next((c for c in self.config['databases'] if c['label'] == label), None)

    def update_scope_button(self):
        """고급 설정 버튼에 검색 범위를 표시한다. 테이블을 골라 두었으면 주황색으로 개수를 보인다."""
        db = self._selected_db()
        count = len(db.get('search_tables') or []) if db else 0
        text, color = (f'고급 설정: 테이블 {count}개', '#ea580c') if count else ('고급 설정', '#6b7280')
        self.scope_btn.config(text=text, fg=color, activeforeground=color)
        self.scope_border.config(bg=color)

    def _open_table_select(self):
        db = self._selected_db()
        if not db:
            messagebox.showerror('오류', 'DB를 선택하세요')
            return
        TableSelectDialog(self.root, db, self.app.on_search_tables_saved)

    def _set_tab_title(self, db_label, search_value):
        if self.title_locked:
            return
        name = db_label.split(']')[-1].strip() or db_label
        title = f'{name}: {search_value}'
        self.title_override = title if len(title) <= 24 else title[:22] + '..'
        self.app.refresh_tab_titles()

    def _start_search(self):
        if self.searching:
            return

        search_value = self.search_var.get().strip()
        if not search_value:
            messagebox.showwarning('입력 필요', '검색어를 입력하세요')
            return

        db_label = self.db_var.get()
        cfg = next((c for c in self.config['databases'] if c['label'] == db_label), None)
        if not cfg:
            messagebox.showerror('오류', 'DB를 선택하세요')
            return

        self.tree.delete(*self.tree.get_children())
        self.result_count = 0
        self.count_label.config(text='결과: 0건')
        self.progress['value'] = 0
        self.searching = True
        self._stop = False
        self._current_db_type = cfg['type']
        self._current_search_value = search_value
        self.search_btn.config(state='disabled')
        self.stop_btn.config(state='normal')
        self._set_tab_title(db_label, search_value)

        if cfg['type'] == 'mssql':
            search_fn = search_mssql
        elif cfg['type'] == 'oracle':
            search_fn = search_oracle
        elif cfg['type'] == 'mysql':
            search_fn = search_mysql
        elif cfg['type'] == 'sqlite':
            search_fn = search_sqlite
        else:
            search_fn = search_pg
        t = threading.Thread(target=search_fn, args=(
            cfg, search_value,
            self._on_progress, self._on_found, self._on_done, self._on_error,
            lambda: self._stop
        ), daemon=True)
        t.start()

    def _stop_search(self):
        self._stop = True

    def _on_progress(self, current, total, target, elapsed, eta):
        self.root.after(0, self._update_progress, current, total, target, elapsed, eta)

    def _format_time(self, seconds):
        m, s = divmod(int(seconds), 60)
        if m > 0:
            return f'{m}분 {s}초'
        return f'{s}초'

    def _update_progress(self, current, total, target, elapsed, eta):
        if not self.frame.winfo_exists():
            return
        pct = (current / total) * 100
        self.progress['value'] = pct
        self.status_label.config(text=f'{current}/{total} ({pct:.0f}%) - {target}')
        self.time_label.config(text=f'경과: {self._format_time(elapsed)}  |  남은: ~{self._format_time(eta)}')

    def _on_found(self, schema, table, column, count):
        self.root.after(0, self._add_result, schema, table, column, count)

    def _add_result(self, schema, table, column, count):
        if not self.frame.winfo_exists():
            return
        self.result_count += 1
        self.tree.insert('', 'end', values=(self.result_count, schema, table, column, f'{count:,}'))
        self.count_label.config(text=f'결과: {self.result_count}건')

    def _on_done(self, cancelled=False, elapsed=0):
        if cancelled:
            msg = '검색 중단됨'
        else:
            msg = f'검색 완료 (총 {self._format_time(elapsed)})'
        self.root.after(0, self._finish, msg)

    def _on_error(self, msg):
        self.root.after(0, self._finish, f'오류: {msg}')
        self.root.after(0, self._show_copyable_error, '검색 오류', msg)

    def _show_copyable_error(self, title, msg):
        show_copyable_error(self.root, title, msg)

    def _finish(self, msg):
        self.searching = False
        if not self.frame.winfo_exists():
            return
        self.search_btn.config(state='normal')
        self.time_label.config(text='')
        self.stop_btn.config(state='disabled')
        self.status_label.config(text=msg)
        self.progress['value'] = 100

    # ── 행 더블클릭 / 우클릭 ──

    def _get_row_data(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return None
        vals = self.tree.item(item, 'values')
        # vals: (no, schema, table, column, count)
        return {'schema': vals[1], 'table': vals[2], 'column': vals[3], 'count': vals[4]}

    def _build_query(self, row):
        schema, table, column = row['schema'], row['table'], row['column']
        sv = self._current_search_value
        if self._current_db_type == 'mssql':
            return f"SELECT * FROM [{schema}].[{table}] WHERE [{column}] LIKE N'%{sv}%'"
        elif self._current_db_type == 'oracle':
            return f"""SELECT * FROM "{schema}"."{table}" WHERE TO_CHAR("{column}") LIKE '%{sv}%'"""
        elif self._current_db_type == 'mysql':
            return f"SELECT * FROM `{schema}`.`{table}` WHERE CAST(`{column}` AS CHAR) LIKE '%{sv}%'"
        elif self._current_db_type == 'sqlite':
            return f"""SELECT * FROM "{table}" WHERE CAST("{column}" AS TEXT) LIKE '%{sv}%'"""
        else:
            return f"""SELECT * FROM "{schema}"."{table}" WHERE "{column}"::text LIKE '%{sv}%'"""

    def _build_count_query(self, row):
        schema, table, column = row['schema'], row['table'], row['column']
        sv = self._current_search_value
        if self._current_db_type == 'mssql':
            return f"SELECT COUNT(*) FROM [{schema}].[{table}] WHERE [{column}] LIKE N'%{sv}%'"
        elif self._current_db_type == 'oracle':
            return f"""SELECT COUNT(*) FROM "{schema}"."{table}" WHERE TO_CHAR("{column}") LIKE '%{sv}%'"""
        elif self._current_db_type == 'mysql':
            return f"SELECT COUNT(*) FROM `{schema}`.`{table}` WHERE CAST(`{column}` AS CHAR) LIKE '%{sv}%'"
        elif self._current_db_type == 'sqlite':
            return f"""SELECT COUNT(*) FROM "{table}" WHERE CAST("{column}" AS TEXT) LIKE '%{sv}%'"""
        else:
            return f"""SELECT COUNT(*) FROM "{schema}"."{table}" WHERE "{column}"::text LIKE '%{sv}%'"""

    def _copy_to_clipboard(self, text, event=None, what='복사됨'):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        preview = text if len(text) <= 80 else text[:80] + '...'
        self.status_label.config(text=f'클립보드 복사됨: {preview}', fg='#059669')
        self.root.after(1600, self._reset_status_color)
        self.app.show_toast(what, preview, event)

    def _reset_status_color(self):
        if self.status_label.winfo_exists():
            self.status_label.config(fg='#6b7280')

    def _flash_row(self, item):
        if not item or not self.tree.exists(item):
            return
        self.tree.selection_remove(item)
        self.tree.item(item, tags=('flash',))
        self.root.after(170, lambda: self._flash_off(item))

    def _flash_off(self, item):
        if not self.tree.winfo_exists() or not self.tree.exists(item):
            return
        self.tree.item(item, tags=())
        self.tree.selection_set(item)

    def _on_row_dblclick(self, event):
        row = self._get_row_data(event)
        if not row:
            return
        item = self.tree.identify_row(event.y)
        action = self.config['preferences']['dblclick_action']

        if action == 'cell_value':
            col_id = self.tree.identify_column(event.x)
            vals = self.tree.item(item, 'values')
            col_idx = int(col_id.replace('#', '')) - 1 if col_id else -1
            if not (0 <= col_idx < len(vals)):
                return
            text = str(vals[col_idx])
        elif action == 'count_query':
            text = self._build_count_query(row)
        elif action == 'table_name':
            text = f"{row['schema']}.{row['table']}"
        elif action == 'column_name':
            text = row['column']
        else:
            text = self._build_query(row)

        self._flash_row(item)
        self._copy_to_clipboard(text, event, DBLCLICK_LABELS[action])

    def _on_row_rightclick(self, event):
        row = self._get_row_data(event)
        if not row:
            return

        # 해당 행 선택
        item = self.tree.identify_row(event.y)
        self.tree.selection_set(item)

        query = self._build_query(row)
        count_q = self._build_count_query(row)
        schema, table, column = row['schema'], row['table'], row['column']

        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label='SELECT 쿼리 복사',
                         command=lambda: self._copy_to_clipboard(query, event, 'SELECT 쿼리 복사'))
        menu.add_separator()
        menu.add_command(label=f'테이블명 복사: {schema}.{table}',
                         command=lambda: self._copy_to_clipboard(f'{schema}.{table}', event, '테이블명 복사'))
        menu.add_command(label=f'컬럼명 복사: {column}',
                         command=lambda: self._copy_to_clipboard(column, event, '컬럼명 복사'))
        menu.add_separator()
        menu.add_command(label='COUNT 쿼리 복사',
                         command=lambda: self._copy_to_clipboard(count_q, event, 'COUNT 쿼리 복사'))
        menu.post(event.x_root, event.y_root)


class DBSearchApp:
    """탭 컨테이너. 설정, 단축키, 토스트를 전역으로 관리한다."""

    def __init__(self, root):
        self.root = root
        self.root.title(f'DB 전체 데이터 검색  v{VERSION}')
        self.root.geometry('960x680')
        self.root.configure(bg='#f0f2f5')

        _set_app_user_model_id()

        self.config = load_config()
        self.tabs = []
        self._toast = None
        self._switching = False
        self._bound_keys = []
        self._tmux_pending = False
        self._tmux_focus = None

        try:
            icon_path = resource_path('icon.ico')
            if os.path.exists(icon_path):
                self.root.iconbitmap(default=icon_path)
        except Exception:
            pass

        self._build_ui()
        self.add_tab()

    def _build_ui(self):
        header = tk.Frame(self.root, bg='#f0f2f5')
        header.pack(fill='x', padx=12, pady=(8, 0))

        settings_border, _ = bordered_button(header, '설정', self._open_settings,
                                             '#6b7280', bg='#f0f2f5')
        settings_border.pack(side='right')
        newtab_border, _ = bordered_button(header, '+ 새 탭', self.add_tab,
                                           '#2563eb', bg='#f0f2f5')
        newtab_border.pack(side='right', padx=(0, 6))

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill='both', expand=True, padx=8, pady=(6, 0))
        self.plus_frame = tk.Frame(self.nb, bg='#f0f2f5')
        self.nb.add(self.plus_frame, text='   +   ')
        self.nb.bind('<<NotebookTabChanged>>', self._on_tab_changed)
        self.nb.bind('<Button-3>', self._on_tab_rightclick)
        self.root.bind_all('<Key>', self._on_tmux_key, add='+')
        self._apply_keybindings()

        bottom = tk.Frame(self.root, bg='#f0f2f5')
        bottom.pack(fill='x', padx=12, pady=(4, 8))
        self.hint_label = tk.Label(bottom, text='', bg='#f0f2f5',
                                   font=('Segoe UI', 8), fg='#9ca3af', anchor='w')
        self.hint_label.pack(side='left')
        self._update_hint()

    def _update_hint(self):
        prefs = self.config['preferences']
        dbl = DBLCLICK_LABELS[prefs['dblclick_action']]
        if prefs['tab_keys'] == 'tmux':
            keys = f"탭: {TMUX_PREFIX_LABELS[prefs['tmux_prefix']]} 후 1~9 / n / p / c / x / 쉼표"
        else:
            keys = '탭: Ctrl+Tab 이동, Ctrl+1~9 선택, Ctrl+T 새 탭, Ctrl+W 닫기, 우클릭 이름 변경'
        run = SEARCH_KEY_LABELS[prefs['search_key']]
        stop = STOP_KEY_LABELS[prefs['stop_key']]
        self.hint_label.config(
            text=f'v{VERSION}  |  검색: {run}, 중단: {stop}  |  더블클릭: {dbl}  |  '
                 f'우클릭: 복사 메뉴  |  {keys}')

    # ── 탭 관리 ──

    def current_tab(self):
        cur = self.nb.select()
        for tab in self.tabs:
            if str(tab.frame) == cur:
                return tab
        return None

    def add_tab(self, select=True):
        tab = SearchTab(self, self.nb)
        self._switching = True
        try:
            self.nb.insert(len(self.tabs), tab.frame, text='검색')
            self.tabs.append(tab)
            self.refresh_tab_titles()
        finally:
            self._switching = False
        if select:
            self.nb.select(tab.frame)
            tab.focus()
        return tab

    def close_tab(self, tab):
        if tab is None or len(self.tabs) <= 1:
            return
        tab._stop = True
        idx = self.tabs.index(tab)
        self._switching = True
        try:
            self.nb.forget(tab.frame)
            self.tabs.remove(tab)
            self.refresh_tab_titles()
        finally:
            self._switching = False
        nxt = self.tabs[min(idx, len(self.tabs) - 1)]
        self.nb.select(nxt.frame)
        nxt.focus()

    def refresh_tab_titles(self):
        for i, tab in enumerate(self.tabs, start=1):
            self.nb.tab(tab.frame, text=f'  {tab.tab_title(i)}  ')

    def _on_tab_changed(self, event=None):
        if self._switching:
            return
        if self.nb.select() == str(self.plus_frame):
            self.add_tab()
            return
        tab = self.current_tab()
        if tab:
            tab.focus()

    def _on_tab_rightclick(self, event):
        try:
            idx = self.nb.index(f'@{event.x},{event.y}')
        except tk.TclError:
            return
        if idx >= len(self.tabs):
            return
        tab = self.tabs[idx]
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label='새 탭', command=self.add_tab)
        menu.add_command(label='이름 변경', command=lambda: self.rename_tab(tab))
        menu.add_separator()
        menu.add_command(label='이 탭 닫기', command=lambda: self.close_tab(tab),
                         state='normal' if len(self.tabs) > 1 else 'disabled')
        menu.post(event.x_root, event.y_root)

    def rename_tab(self, tab):
        if tab is None:
            return
        index = self.tabs.index(tab) + 1
        name = simpledialog.askstring(
            '탭 이름 변경', '새 탭 이름 (비우면 자동 이름으로 되돌립니다)',
            initialvalue=tab.tab_title(index), parent=self.root)
        if name is None:
            return
        name = name.strip()
        if name:
            tab.title_override = name
            tab.title_locked = True
        else:
            tab.title_override = None
            tab.title_locked = False
        self.refresh_tab_titles()

    # ── 단축키 ──

    def _apply_keybindings(self):
        for widget, seq in self._bound_keys:
            try:
                widget.unbind(seq)
            except tk.TclError:
                pass
        self._bound_keys = []

        def bind(seq, fn, widget=None):
            target = widget or self.root
            try:
                target.bind(seq, fn)
            except tk.TclError:
                return
            self._bound_keys.append((target, seq))

        prefs = self.config['preferences']
        bind('<Control-t>', lambda e: self._key_add_tab())
        bind('<Control-w>', lambda e: self._key_close_tab())
        bind(prefs['search_key'], lambda e: self._key_search())
        bind(prefs['stop_key'], lambda e: self._key_stop())

        if prefs['tab_keys'] == 'tmux':
            bind(prefs['tmux_prefix'], self._on_tmux_prefix)
            # Notebook 기본 Ctrl+Tab 순회 차단
            bind('<Control-Tab>', lambda e: 'break', self.nb)
        else:
            for seq, delta in (('<Control-Tab>', 1),
                               ('<Control-Shift-Tab>', -1),
                               ('<Control-ISO_Left_Tab>', -1)):
                bind(seq, lambda e, d=delta: self._cycle_tab(d))
                bind(seq, lambda e, d=delta: self._cycle_tab(d), self.nb)
            for n in range(1, 10):
                bind(f'<Control-Key-{n}>', lambda e, num=n: self._goto_tab(num))

    def _key_search(self):
        tab = self.current_tab()
        if tab:
            tab._start_search()
        return 'break'

    def _key_stop(self):
        tab = self.current_tab()
        if tab and tab.searching:
            tab._stop_search()
            tab.status_label.config(text='중단 요청됨')
        return 'break'

    def _key_add_tab(self):
        self.add_tab()
        return 'break'

    def _key_close_tab(self):
        self.close_tab(self.current_tab())
        return 'break'

    def _cycle_tab(self, delta):
        if not self.tabs:
            return 'break'
        cur = self.current_tab()
        idx = self.tabs.index(cur) if cur in self.tabs else 0
        nxt = self.tabs[(idx + delta) % len(self.tabs)]
        self.nb.select(nxt.frame)
        nxt.focus()
        return 'break'

    def _goto_tab(self, number):
        if 1 <= number <= len(self.tabs):
            tab = self.tabs[number - 1]
            self.nb.select(tab.frame)
            tab.focus()
        return 'break'

    def _on_tmux_prefix(self, event):
        self._tmux_pending = True
        self._tmux_focus = self.root.focus_get()
        self.root.focus_set()
        label = TMUX_PREFIX_LABELS[self.config['preferences']['tmux_prefix']]
        self.show_toast(f'{label} 프리픽스 대기',
                        '1~9 탭 이동, n 다음, p 이전, c 새 탭, x 탭 닫기, 쉼표 이름 변경', timeout=1800)
        self.root.after(3000, self._clear_tmux_pending)
        return 'break'

    def _clear_tmux_pending(self):
        if self._tmux_pending:
            self._tmux_pending = False
            self._restore_tmux_focus()

    def _restore_tmux_focus(self):
        widget = self._tmux_focus
        self._tmux_focus = None
        try:
            if widget is not None and widget.winfo_exists():
                widget.focus_set()
        except Exception:
            pass

    def _on_tmux_key(self, event):
        if not self._tmux_pending:
            return
        if event.keysym in ('Control_L', 'Control_R', 'Shift_L', 'Shift_R', 'Alt_L', 'Alt_R'):
            return
        self._tmux_pending = False
        key = event.keysym
        handled = True
        if key.isdigit() and key != '0':
            self._goto_tab(int(key))
        elif key in ('n', 'Right'):
            self._cycle_tab(1)
        elif key in ('p', 'Left'):
            self._cycle_tab(-1)
        elif key == 'c':
            self.add_tab()
        elif key == 'x':
            self.close_tab(self.current_tab())
        elif key == 'comma':
            self.rename_tab(self.current_tab())
        else:
            handled = False
        if handled:
            self._tmux_focus = None
        else:
            self._restore_tmux_focus()
        return 'break'

    # ── 토스트 ──

    def show_toast(self, title, detail, event=None, timeout=1100):
        if self._toast is not None:
            try:
                self._toast.destroy()
            except tk.TclError:
                pass
            self._toast = None

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        try:
            win.attributes('-alpha', TOAST_ALPHA)
        except tk.TclError:
            pass

        border = tk.Frame(win, bg='#059669')
        border.pack(fill='both', expand=True)
        inner = tk.Frame(border, bg='#ecfdf5', padx=12, pady=8)
        inner.pack(padx=1, pady=1, fill='both', expand=True)
        tk.Label(inner, text=title, bg='#ecfdf5', fg='#047857',
                 font=('Segoe UI', 9, 'bold'), anchor='w').pack(anchor='w')
        tk.Label(inner, text=detail, bg='#ecfdf5', fg='#374151', font=('Segoe UI', 8),
                 justify='left', wraplength=380, anchor='w').pack(anchor='w')

        win.update_idletasks()
        w, h = win.winfo_width(), win.winfo_height()
        if event is not None:
            x, y = event.x_root + 16, event.y_root + 20
        else:
            x = self.root.winfo_rootx() + self.root.winfo_width() - w - 28
            y = self.root.winfo_rooty() + self.root.winfo_height() - h - 28
        x = max(0, min(x, win.winfo_screenwidth() - w - 8))
        y = max(0, min(y, win.winfo_screenheight() - h - 8))
        win.geometry(f'+{x}+{y}')

        self._toast = win
        self.root.after(timeout, lambda: self._fade_out(win))
        return win

    def _fade_out(self, win):
        if not win.winfo_exists():
            return
        try:
            alpha = float(win.attributes('-alpha')) - 0.07
        except tk.TclError:
            win.destroy()
            return
        if alpha <= 0.05:
            if self._toast is win:
                self._toast = None
            win.destroy()
            return
        win.attributes('-alpha', alpha)
        win.after(16, lambda: self._fade_out(win))

    # ── 설정 ──

    def _open_settings(self):
        import copy
        cfg_copy = copy.deepcopy(self.config)
        SettingsDialog(self.root, cfg_copy, self._on_settings_saved)

    def _on_settings_saved(self, new_config):
        self.config = normalize_config(new_config)
        for tab in self.tabs:
            tab.refresh_db_list()
        self._apply_keybindings()
        self._update_hint()

    def on_search_tables_saved(self):
        save_config(self.config)
        for tab in self.tabs:
            tab.update_scope_button()


if __name__ == '__main__':
    root = tk.Tk()
    app = DBSearchApp(root)
    root.mainloop()
