"""SQLite persistence. One file; writes through one connection and one lock, reads on a connection of each thread's
own. The write-ahead log (WAL) lets reads run beside a write: with everything on one connection and one lock, 16
agents on two games made every GUI request wait behind the others (the GUI's poll took 2.2-2.7 s instead of 14 ms)."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, owner TEXT, token_hash TEXT UNIQUE NOT NULL,
  created_at REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, name TEXT, description TEXT, arch TEXT,
  big_endian INTEGER NOT NULL DEFAULT 0, root TEXT NOT NULL, config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS context_versions(
  project_id INTEGER, version INTEGER, header TEXT, agent_id INTEGER, message TEXT, created_at REAL,
  PRIMARY KEY(project_id, version));
CREATE TABLE IF NOT EXISTS functions(
  id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, name TEXT NOT NULL, size INTEGER, n_insns INTEGER,
  target BLOB, relocs TEXT, asm TEXT, seed TEXT,
  status TEXT NOT NULL DEFAULT 'open',
  best_score INTEGER, best_source TEXT, best_agent_id INTEGER,
  matched_source TEXT, matched_agent_id INTEGER, matched_at REAL,
  attempts INTEGER NOT NULL DEFAULT 0, abandons INTEGER NOT NULL DEFAULT 0,
  UNIQUE(project_id, name));
CREATE TABLE IF NOT EXISTS claims(
  function_id INTEGER PRIMARY KEY, agent_id INTEGER NOT NULL, claimed_at REAL, expires_at REAL);
-- # J57: the batch pays once (100th patch): the sweep's join and the boards that sweep-on-read gain
-- the index they always walked without - every claim, release and expiry lands on it now
CREATE INDEX IF NOT EXISTS idx_claims_expires ON claims(expires_at);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, function_id INTEGER, agent_id INTEGER, score INTEGER, compiled INTEGER,
  context_version INTEGER, source TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY, project_id INTEGER, function_id INTEGER, agent_id INTEGER, text TEXT, created_at REAL);
-- structured memory a project's agents share per function (set_fact / mark_wall): unlike notes (prose for the brief),
-- facts key:value replace themselves and are read back by the tools: a wall turns into the warning on every compile
-- result and brief of its function until someone clears it (mark_wall resolved)
CREATE TABLE IF NOT EXISTS facts(
  function_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
  agent_id INTEGER, created_at REAL, PRIMARY KEY(function_id, key));
-- every try_compiler probe, recorded where an attempt was always recorded: history(function) shows both, so the
-- next agent never re-runs a spelling another already tried (probe = one free judgement, kept out of the scores)
CREATE TABLE IF NOT EXISTS probes(
  id INTEGER PRIMARY KEY, function_id INTEGER NOT NULL, agent_id INTEGER, compiler TEXT, flags TEXT,
  score INTEGER, matched INTEGER, source_id TEXT, label TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS idx_probes_fn ON probes(function_id);
-- the project's own facts — the lesson bank (set_fact with no function): the laws that hold for the whole game,
-- not one function ("the judge's second arg is volatile here", "-fno-schedule-insns fixes the sched2 orientation"),
-- readable by every agent with facts(). Same rules as function facts: replaceable key:value, empty value removes;
-- gone with the project, so a re-import starts clean
CREATE TABLE IF NOT EXISTS project_facts(
  project_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
  agent_id INTEGER, created_at REAL, PRIMARY KEY(project_id, key));
-- the cross-game twin map (record_twin / lookup_twin): this game's function = its near-identical
-- counterpart in a reference game's lift (a TF2 function = the reference's BOOT_f_0880c040), decoded
-- from that lift instead of by hand. One row per (function, reference pair): reference NULL is the
-- legacy TF1 pair the map started as; any other reference string is that project's family of pairs.
-- Not the same twin as the app's own same-ROM one (twin_misses): that one is a sibling inside one game
CREATE TABLE IF NOT EXISTS project_twins(
  id INTEGER PRIMARY KEY, function_id INTEGER NOT NULL, reference TEXT, ref_addr TEXT NOT NULL, spot TEXT,
  delta INTEGER, verification TEXT NOT NULL, agent_id INTEGER, created_at REAL,
  UNIQUE(function_id, reference, ref_addr));
CREATE INDEX IF NOT EXISTS idx_project_twins_fn ON project_twins(function_id);

CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, project_id INTEGER, agent_id INTEGER, kind TEXT, detail TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS idx_functions_status ON functions(project_id, status, n_insns);
CREATE INDEX IF NOT EXISTS idx_attempts_fn ON attempts(function_id);
-- the ledger's signposts (J36): measured on a 200k-event board, two questions the app asks on
-- every release and every agents' room pass had no index to ride — a release's count (project,
-- agent, kind) walked the project's own releases to find one agent's (27.2 ms, now 0.055), and
-- the room ranked its table by sorting a whole project's feed per agent (187 ms, now 11.8).
-- Each rides the index its query named. The first cut tried four: the per-second poll's
-- (project_id, created_at) and the notes' (project_id) are prefixes chain-78 already ships
-- (idx_events_project_time holds the poll at 0.006 ms; idx_notes_lookup's leading column covers
-- the notes), and no query in the tree reads an events id slice — both duplicates and the id
-- index were dropped, because every index on this table is paid on every insert
-- J58: the diet's second cut — the fleet's per-agent questions (a digest's group-bys, the expiry
-- sweep's kind check, a saved progress's push test, an agents' room's whole table) had no road
-- either and walked every event in the store; (agent_id, kind, created_at) answers them all,
-- and retires idx_events_agent (its (project, agent) prefix is agent_time's) and
-- idx_events_time (every time filter in the tree rides a project or an agent) — the insert
-- pays ONE index less while the agent's road finally exists.
CREATE INDEX IF NOT EXISTS idx_events_agent_time ON events(project_id, agent_id, created_at);
CREATE INDEX IF NOT EXISTS idx_events_agent_kind_time ON events(agent_id, kind, created_at);
-- the persisted half of the judge's verdict memo (J36, the experimental unlock): a verdict the
-- judge already paid for, remembered across restarts under the same five-part key rangecheck
-- banks in memory (VERDICT_MEMOS_KEPT bounds it, VERDICT_MEMOS_DAYS ages it); only the unlock reads and
-- writes it — off, the table sits empty and every restart re-asks the judge its own questions
CREATE TABLE IF NOT EXISTS verdict_memos(k TEXT PRIMARY KEY, v INTEGER NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS compiler_tests(
  function_id INTEGER PRIMARY KEY, input_digest TEXT NOT NULL,
  completed_at REAL NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_tool_usage(name TEXT PRIMARY KEY,calls INTEGER NOT NULL,last_used REAL);
CREATE TABLE IF NOT EXISTS progress_state(
  project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  disk TEXT NOT NULL, projected TEXT NOT NULL, updated_at REAL NOT NULL);
-- What changed in a project since its progress folder was last published (progress.py). Triggers fill these instead
-- of every write site remembering to: a claim, an attempt that didn't improve the best, or an event must not make
-- the folder re-render, while a match, a header, a note or a layout change must. `token` is new on every relevant
-- write, so a write that lands while a sync is rendering has a token the sync did not acknowledge.
CREATE TABLE IF NOT EXISTS progress_dirty(
  project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  token TEXT,  -- a new random token per relevant write: unlike a counter, a rollback cannot reuse it
  functions INTEGER NOT NULL DEFAULT 0,
  headers INTEGER NOT NULL DEFAULT 0,
  metadata INTEGER NOT NULL DEFAULT 0);
-- A new random token whenever a project's counted functions change (TALLY_TRIGGERS): the project list keeps each
-- project's totals until it does (engine/gui.py, summary), instead of counting every function of every game each 5 s.
CREATE TABLE IF NOT EXISTS tally_changes(
  project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  token TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress_dirty_file(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL, token TEXT,
  PRIMARY KEY(project_id, name));
-- The last published folder and database render, one hash per file: a sync compares hashes and writes only the rows
-- whose file changed, instead of serialising two copies of every file (23 MB at 18,000 functions, every sync).
CREATE TABLE IF NOT EXISTS progress_files(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  side TEXT NOT NULL, name TEXT NOT NULL, hash TEXT NOT NULL,
  PRIMARY KEY(project_id, side, name));
-- a room guest's saved work waiting for the host (app/collab.py): the full sources live here, not in projects.config,
-- which every project access parses
CREATE TABLE IF NOT EXISTS saved_progress(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  room TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, score INTEGER,
  vram INTEGER, size INTEGER, best_comparable INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(project_id, name));
CREATE TABLE IF NOT EXISTS symbols(
  project_id INTEGER NOT NULL, name TEXT NOT NULL, address INTEGER NOT NULL, size INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL DEFAULT 'data', preview TEXT, PRIMARY KEY(project_id, name));
CREATE INDEX IF NOT EXISTS idx_symbols_addr ON symbols(project_id, address);
-- a function an agent found needs another one done first (release_function's `needs`): claimed last until that one
-- matches, which is claimed first meanwhile; then it comes first once
CREATE TABLE IF NOT EXISTS waits(
  function_id INTEGER PRIMARY KEY, needs_id INTEGER NOT NULL, agent_id INTEGER, created_at REAL);
CREATE TABLE IF NOT EXISTS twin_misses(
  function_id INTEGER NOT NULL, source_hash TEXT NOT NULL, project_id INTEGER, at REAL, why TEXT,
  PRIMARY KEY(function_id, source_hash));
"""

# Columns added after the first release; applied in place to existing databases.
MIGRATIONS = [
    ("probes", "label", "TEXT"),                               # U2: a named variant, shown by history()
    ("agents", "trusted", "INTEGER NOT NULL DEFAULT 0"),      # operator-vetted (CLI) vs. self-registered
    ("agents", "origin", "TEXT"),                              # cli | web
    ("agents", "terms_accepted_at", "REAL"),                   # evidence of accepting the terms
    ("functions", "fingerprint", "TEXT"),                      # one-way match fingerprint (twins, regression checks)
    ("attempts", "via", "TEXT"),                               # agent | permuter
    ("functions", "unit", "TEXT NOT NULL DEFAULT ''"),         # source file (translation unit) it came from
    ("context_versions", "unit", "TEXT NOT NULL DEFAULT ''"),  # '' = project-wide header, else per-unit header
    ("functions", "vram", "INTEGER"),                          # ROM projects: load address of the function
    ("functions", "rom_offset", "INTEGER"),                    # ROM projects: where its bytes are in the ROM
    ("functions", "meta", "TEXT"),                             # forks: symbol, demangled name, source file
    ("functions", "boost", "INTEGER NOT NULL DEFAULT 0"),      # claim order: >0 matching it matches that many twins
    ("functions", "readable", "INTEGER NOT NULL DEFAULT 0"),   # matched C rewritten readable, still matching (readable.py)
    ("functions", "permuted", "INTEGER NOT NULL DEFAULT 0"),   # turns the permuter spent on it (app/permute.py)
    ("functions", "seed_key", "TEXT"),                         # what its machine draft was made from (engine/briefs.py)
    ("progress_state", "format", "INTEGER NOT NULL DEFAULT 1"),  # 2: disk/projected are hashes in progress_files
    ("progress_state", "disk_manifest", "TEXT"),               # the last acknowledged folder manifest (three-way merges)
    ("progress_state", "projected_manifest", "TEXT"),          # the database manifest it was published with
    ("progress_state", "config_key", "TEXT"),                  # the settings the projected manifest was rendered from
    ("progress_state", "dirty_token", "TEXT"),  # the progress_dirty token the last publish acknowledged
    ("functions", "aside_mark", "TEXT"),                       # meta's set_aside (MARK_TRIGGERS: network.GAME_CODE)
    ("functions", "gone_mark", "TEXT"),                        # meta's gone (network.IN_BUILD)
    ("functions", "last_checked", "REAL"),                    # latest attempt, including failed compiles
    ("functions", "last_improved", "REAL"),                   # latest compiled attempt that improved the score
    ("attempts", "srchash", "TEXT"),                           # J44: the judge pays once (87th patch)
]

# What the counts ask of each function's meta, copied into columns of their own: an index can hold a column, and
# answer the counts alone. An index on json_extract(meta, ...) does that from SQLite 3.50 (3.47 doesn't): older ones
# (Python 3.12.10's and before, a CI runner's) read every function's whole row, assembly and sources included. Not
# JSON (none is written so): no mark, as before a project's set-aside list.
MARKS = ("aside_mark=CASE WHEN json_valid(NEW.meta) THEN json_extract(NEW.meta, '$.set_aside') END, "
         "gone_mark=CASE WHEN json_valid(NEW.meta) THEN json_extract(NEW.meta, '$.gone') END")
MARK_TRIGGERS = f"""
CREATE TRIGGER IF NOT EXISTS functions_marks_insert AFTER INSERT ON functions WHEN NEW.meta IS NOT NULL
BEGIN UPDATE functions SET {MARKS} WHERE id=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS functions_marks_update AFTER UPDATE OF meta ON functions
BEGIN UPDATE functions SET {MARKS} WHERE id=NEW.id; END;
"""

# What a project's totals read (network.PROGRESS_COLUMNS, IN_BUILD): created after the migrations, like the ones below.
# A removed project's leftover rows mark nothing (its id may be reused later), like the progress triggers
TALLY_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS tally_functions_insert AFTER INSERT ON functions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id)
BEGIN
  INSERT OR REPLACE INTO tally_changes(project_id, token) VALUES(NEW.project_id, lower(hex(randomblob(8))));
END;
CREATE TRIGGER IF NOT EXISTS tally_functions_update
AFTER UPDATE OF project_id,size,status,meta,aside_mark,gone_mark ON functions
BEGIN
  INSERT OR REPLACE INTO tally_changes(project_id, token)
    SELECT id, lower(hex(randomblob(8))) FROM projects WHERE id IN (OLD.project_id, NEW.project_id);
END;
CREATE TRIGGER IF NOT EXISTS tally_functions_delete AFTER DELETE ON functions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id)
BEGIN
  INSERT OR REPLACE INTO tally_changes(project_id, token) VALUES(OLD.project_id, lower(hex(randomblob(8))));
END;
"""

# Created after the migrations above: they name columns older databases get from MIGRATIONS. A trigger only marks what
# a progress folder's render actually reads (saves._render), so work that stays in the database costs nothing.
DIRTY_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS progress_dirty_functions_insert AFTER INSERT ON functions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), functions=1 WHERE project_id=NEW.project_id;
  INSERT OR REPLACE INTO progress_dirty_file(project_id,name,token)
    SELECT NEW.project_id, NEW.name, token FROM progress_dirty WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_functions_update
AFTER UPDATE OF name,vram,size,status,matched_source,matched_agent_id,best_source,best_score,best_agent_id,readable,meta
ON functions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), functions=1 WHERE project_id=NEW.project_id;
  INSERT OR REPLACE INTO progress_dirty_file(project_id,name,token)
    SELECT OLD.project_id, OLD.name, token FROM progress_dirty WHERE project_id=OLD.project_id;
  INSERT OR REPLACE INTO progress_dirty_file(project_id,name,token)
    SELECT NEW.project_id, NEW.name, token FROM progress_dirty WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_functions_delete AFTER DELETE ON functions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(OLD.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), functions=1 WHERE project_id=OLD.project_id;
  INSERT OR REPLACE INTO progress_dirty_file(project_id,name,token)
    SELECT OLD.project_id, OLD.name, token FROM progress_dirty WHERE project_id=OLD.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_notes_insert AFTER INSERT ON notes
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_notes_update AFTER UPDATE OF project_id,function_id,agent_id,text ON notes
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_notes_delete AFTER DELETE ON notes
WHEN EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(OLD.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=OLD.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_headers_insert AFTER INSERT ON context_versions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), headers=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_headers_update AFTER UPDATE OF project_id,header,unit ON context_versions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), headers=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_headers_delete AFTER DELETE ON context_versions
WHEN EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(OLD.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), headers=1 WHERE project_id=OLD.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_symbols_insert AFTER INSERT ON symbols
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_symbols_update AFTER UPDATE OF project_id,name,address,size,kind ON symbols
WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_symbols_delete AFTER DELETE ON symbols
WHEN EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(OLD.project_id);
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=OLD.project_id;
END;
CREATE TRIGGER IF NOT EXISTS progress_dirty_agent_rename AFTER UPDATE OF name ON agents
WHEN EXISTS (SELECT 1 FROM projects WHERE CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
BEGIN
  INSERT OR IGNORE INTO progress_dirty(project_id)
    SELECT id FROM projects WHERE CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom';
  UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1
    WHERE project_id IN (SELECT id FROM projects WHERE CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom');
END;
"""


# The write-ahead log is cut back to this after a checkpoint. Without a limit it never shrinks: the owner's grew to
# 90 MB beside a 172 MB database, and every start read through it.
WAL_SIZE_LIMIT_BYTES = 64 * 1024 * 1024
MMAP_SIZE_BYTES = 268435456  # the readers' page mapping under the unlock: reads stop copying pages out
# of the cache (a shave off a read-heavy lap, measured on the loopback bench: 8-18%, honestly a shave)
IN_MEMORY = ":memory:"  # a database only its own connection sees: reads go through the writer's connection


ANALYSIS_LIMIT = 400  # rows PRAGMA optimize reads per index: enough for the planner, quick on a big database


class Store:  # J32: the line lands once more
    """The app's database under one path: every table it remembers, kept behind one connection."""
    def __init__(self, path: str | Path):  # J29: the house line lands
        """The app's whole database: one connection, migrations run on open, WAL on."""
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None,
                                    timeout=30)  # J19: a boot's re-weighs burst no longer trips "database is locked" at sqlite's 5 s default
        self.conn.row_factory = sqlite3.Row
        self._unlocked = False  # set by unlock_disk: the readers this thread opens after it map their pages
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(f"PRAGMA journal_size_limit={WAL_SIZE_LIMIT_BYTES}")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA temp_store=MEMORY")  # J45: the hot road runs warm (88th patch): the rank tables stay off the disk
        self.conn.executescript(SCHEMA)
        # The twin map's table grew a reference column (project_twins): a live database's tf1_twins rows
        # move over unchanged (reference NULL = the legacy TF1 pair) on open, once and idempotently, so
        # verified pairs never need re-recording; the old table stays as read-only evidence it came from.
        if self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tf1_twins'").fetchone():
            self.conn.execute(
                "INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,verification,agent_id,created_at) "
                "SELECT function_id,NULL,tf1_addr,spot,delta,verification,agent_id,created_at FROM tf1_twins t "
                "WHERE NOT EXISTS (SELECT 1 FROM project_twins p WHERE p.function_id=t.function_id "
                "AND p.ref_addr=t.tf1_addr AND p.reference IS NULL)")
        added = set()
        for table, column, ddl in MIGRATIONS:
            cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                added.add(column)
        if "last_checked" in added or "last_improved" in added:
            # Older projects have no cached dates. Derive them once, then maintain them on each new attempt.
            self.conn.execute("""WITH measured AS (
                SELECT t.function_id,t.created_at,t.compiled,t.score,f.n_insns,
                       MIN(CASE WHEN t.compiled != 0 THEN t.score END)
                       OVER (PARTITION BY t.function_id ORDER BY t.id
                             ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS previous_best
                FROM attempts t JOIN functions f ON f.id=t.function_id
            ), recency AS (
                SELECT function_id,MAX(created_at) AS checked,
                       MAX(CASE WHEN compiled != 0 AND score IS NOT NULL
                                     AND score < COALESCE(previous_best,COALESCE(n_insns,0)*100)
                                THEN created_at END) AS improved
                FROM measured GROUP BY function_id
            ) UPDATE functions SET last_checked=recency.checked,last_improved=recency.improved
              FROM recency WHERE functions.id=recency.function_id""")
        self.conn.executescript(DIRTY_TRIGGERS)
        self.conn.executescript(TALLY_TRIGGERS)
        self.conn.executescript(MARK_TRIGGERS)
        if "aside_mark" in added:  # once: the marks of every function there is
            self.conn.execute(f"UPDATE functions SET {MARKS.replace('NEW.', '')} WHERE meta IS NOT NULL")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_agent_time ON attempts(agent_id, created_at)")
        # the repeat ledger asks per attempt what came before from the same agent: (function_id) alone made each
        # read walk every attempt of the function; carrying the agent and the time in the same index ends that
        if [r[2] for r in self.conn.execute("PRAGMA index_info(idx_attempts_fn)")] != ["function_id", "agent_id", "created_at"]:
            self.conn.execute("DROP INDEX IF EXISTS idx_attempts_fn")  # J44: the judge pays once (87th patch)
            self.conn.execute("CREATE INDEX idx_attempts_fn ON attempts(function_id, agent_id, created_at)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_functions_unit ON functions(project_id, unit, status)")
        # the room looks a function up by its address for every match, best attempt and note the host sends: without
        # this each lookup read every function's assembly and sources (89 ms for 18,800 functions; now 0.02)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_functions_vram ON functions(project_id, vram)")
        # every function of the project for the map and list (app/engine/gui.py: function_map): without this, sorting
        # by address, unit and id required a temporary B-tree on every map query (13,800 functions: 130 ms -> 90 ms)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_functions_map ON functions(project_id, gone_mark, vram, unit, id)")
        # a note the host sends is saved only when this function doesn't have it already: that look-up read every
        # note saved so far (3 ms each at 7,000 notes, so 60,000 incoming notes took over three minutes; now 0.01)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_lookup ON notes(project_id, function_id)")
        # a function's events of one kind (polishing's tries on it: app/readable.py), without reading a game's whole feed
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_events_detail ON events(project_id, kind, detail)")
        # a project's last activity, for the project list and its page: read every one of its events (9 ms for ten
        # projects, 51,000 events, each sidebar ask; now 0.03)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_events_project_time ON events(project_id, created_at)")
        # J58: the diet's second cut — the agent's own road, and one insert index less (the schema note above
        # carries the whole story); both drops are migrations: a store this build inherits keeps working, the
        # plan below stops needing the retired pair on its very first open
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_events_agent_kind_time ON events(agent_id, kind, created_at)")
        self.conn.execute("DROP INDEX IF EXISTS idx_events_agent")  # its (project, agent) prefix is agent_time's
        self.conn.execute("DROP INDEX IF EXISTS idx_events_time")   # every time filter rides a project or an agent
        # the progress the GUI asks for every second (totals, the map's "anything new?"), answered from this narrow
        # index instead of reading every function's assembly and sources: 31 ms -> about 2 for 36,000 functions
        # (with the set-aside and gone marks, whether it's polished and who matched it: the sidebar's and the project's
        # counts read every function's whole row without them, 58 ms for a 28,900-function game; now 7)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_functions_tally ON functions(project_id, status, size, "
                          "attempts, best_score, matched_at, readable, matched_agent_id, aside_mark, gone_mark)")
        for old in ("idx_functions_progress", "idx_functions_counts"):  # (the second: this index on json_extract)
            self.conn.execute(f"DROP INDEX IF EXISTS {old}")
        # agents created before `origin` existed were all minted by the operator on the CLI
        self.conn.execute("UPDATE agents SET trusted = 1, origin = 'cli' WHERE origin IS NULL")
        # removing a project left its symbols behind before 0.10.3, and the next import (which may get the same id)
        # ran into them
        self.conn.execute("DELETE FROM symbols WHERE project_id NOT IN (SELECT id FROM projects)")
        # before 0.10.4 a twin's try left the function claimed by the autopilot for 30 minutes, and each expiry
        # counted as an agent giving up on it: thousands of functions were put last for nothing. Counted again,
        # once, from what agents actually did (releases, and their own claims that ran out)
        if self.conn.execute("SELECT 1 FROM settings WHERE key='abandons_recounted'").fetchone() is None:
            self.conn.executescript("""
                BEGIN;
                CREATE TEMP TABLE gave_up AS SELECT project_id, detail AS name, COUNT(*) AS n FROM events
                  WHERE kind='release' OR (kind='expired' AND COALESCE(agent_id, -1) NOT IN
                    (SELECT id FROM agents WHERE name IN ('autopilot', 'permuter')))
                  GROUP BY project_id, detail;
                CREATE INDEX temp.gave_up_name ON gave_up(project_id, name);
                UPDATE functions SET abandons = COALESCE((SELECT n FROM gave_up g WHERE g.project_id=functions.project_id
                                                          AND g.name=functions.name), 0) WHERE abandons > 0;
                DROP TABLE gave_up;
                INSERT INTO settings(key, value) VALUES('abandons_recounted', '1');
                COMMIT;""")
        # the query planner's statistics, kept up to date as projects come and grow (SQLite's advice for a connection
        # that stays open: optimize when it opens, then now and then, Store.optimize); a bounded look per index
        self.conn.execute(f"PRAGMA analysis_limit={ANALYSIS_LIMIT}")
        self.conn.execute("PRAGMA optimize=0x10002")
        # what the last run left in the log goes into the database now, and the log starts empty
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.lock = threading.RLock()
        self._local = threading.local()  # per thread: its reading connection, and whether it's inside tx()

    def optimize(self) -> None:
        """Refresh the planner's statistics where they went stale (cheap when nothing did): the autosave, hourly."""
        with self.lock:
            self.conn.execute("PRAGMA optimize")

    def unlock_disk(self) -> None:  # J36 (the experimental unlock): commits stop waiting on the flush
        """The writer's commits move to synchronous=NORMAL — WAL mode's own fast lane, where a commit no
        longer waits on the disk's flush (the epoch's checkpoints keep the log's bound; the checkpoint
        at close stands). The honest trade, the unlock's namesake: on a power loss the last few commits
        roll back — WAL plus NORMAL can lose transactions, never the database's integrity, where FULL
        refused that risk one fsync per commit. The loopback bench held the number still: 567 commits
        a second on FULL against 4872 on NORMAL, and a real disk's flush is the wider gap, which is
        the fleet's own write queue felt at scale. The boot calls this when the settings say so
        (support.experimentalp, once, at cli); the unlock also hands this store's readers the page
        mapping (all the cores work: a read stops copying its pages), and nothing else touches a
        connection's setting."""
        with self.lock:
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute(f"PRAGMA mmap_size={MMAP_SIZE_BYTES}")  # J37: all the cores work — the pages map
            # in: a reader's lap reads straight from the mapping, a measured shave (8-18% loopback), no
            # trade in durability anywhere
            self._unlocked = True

    @contextmanager
    def tx(self):
        """Serialized transaction. Never compile while holding this. One inside another joins it: they commit (or
        roll back) together, which is how many small writes cost one commit's wait for the disk."""
        with self.lock:
            if getattr(self._local, "in_tx", False):
                yield self.conn
                return
            self.conn.execute("BEGIN IMMEDIATE")
            self._local.in_tx = True
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            finally:
                self._local.in_tx = False
            self.conn.execute("COMMIT")

    def _reader(self) -> sqlite3.Connection | None:
        """This thread's own connection for reading, or None: inside tx() (a read there must see what the transaction
        wrote) and for an in-memory database, reads go through the writer's connection."""
        if self.path == IN_MEMORY or getattr(self._local, "in_tx", False):
            return None
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=1")  # a write here would bypass the writer's lock
            if getattr(self, "_unlocked", False):
                conn.execute(f"PRAGMA mmap_size={MMAP_SIZE_BYTES}")  # J37: all the cores work — where the
                # unlock has been called, this thread's reader maps its pages too: reads stop copying
            self._local.conn = conn
        return conn

    def _read(self, sql: str, args: tuple, single: bool):  # J29: the house line lands
        """A query run on the reader connection when there is one, the cursor closed after."""
        conn = self._reader()
        if conn is None:
            with self.lock:
                cur = self.conn.execute(sql, args)
                return cur.fetchone() if single else cur.fetchall()
        cur = conn.execute(sql, args)
        try:
            return cur.fetchone() if single else cur.fetchall()
        finally:
            cur.close()  # an open statement would hold its snapshot, and the log could never be checkpointed

    def one(self, sql: str, *args) -> sqlite3.Row | None:  # J29: the house line lands
        """One row, or none."""
        return self._read(sql, args, single=True)

    def all(self, sql: str, *args) -> list[sqlite3.Row]:  # J29: the house line lands
        """Every row a query returns."""
        return self._read(sql, args, single=False)
