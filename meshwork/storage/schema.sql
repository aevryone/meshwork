CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    type TEXT NOT NULL,
    sender TEXT NOT NULL,
    recipient TEXT DEFAULT '',
    content TEXT DEFAULT '',
    context TEXT DEFAULT '{}',
    timestamp REAL NOT NULL,
    reply_to TEXT DEFAULT '',
    require_ack INTEGER DEFAULT 0,
    ack_deadline REAL DEFAULT 0.0
);

CREATE INDEX IF NOT EXISTS idx_messages_channel ON messages(channel, timestamp);

CREATE TABLE IF NOT EXISTS context_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    version INTEGER NOT NULL,
    updated_by TEXT DEFAULT '',
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_context_key ON context_history(key, version);

CREATE TABLE IF NOT EXISTS workflow_state (
    workflow_id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS dead_letters (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    type TEXT NOT NULL,
    sender TEXT NOT NULL,
    recipient TEXT DEFAULT '',
    content TEXT DEFAULT '',
    context TEXT DEFAULT '{}',
    timestamp REAL NOT NULL,
    reply_to TEXT DEFAULT '',
    dead_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dead_letters_channel ON dead_letters(channel, dead_at);

CREATE TABLE IF NOT EXISTS agents (
    name TEXT PRIMARY KEY,
    capabilities TEXT DEFAULT '[]',
    provider TEXT DEFAULT '',
    model TEXT DEFAULT '',
    status TEXT DEFAULT 'idle',
    metadata TEXT DEFAULT '{}',
    id TEXT NOT NULL,
    registered_at REAL NOT NULL
);
