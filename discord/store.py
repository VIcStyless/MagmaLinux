"""Tiny SQLite store shared by both bots (Fly volume mounted at /data)."""
import os
import sqlite3
import time

PATH = os.path.join(os.environ.get("MAGMA_DATA", "/data" if os.path.isdir("/data") else "data"), "magma.db")
os.makedirs(os.path.dirname(PATH), exist_ok=True)
db = sqlite3.connect(PATH, isolation_level=None)
db.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS xp (guild INTEGER, user INTEGER, xp INTEGER DEFAULT 0, last REAL DEFAULT 0,
                               PRIMARY KEY (guild, user));
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS warns (id INTEGER PRIMARY KEY, guild INTEGER, user INTEGER, mod INTEGER,
                                  reason TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS starboard (msg INTEGER PRIMARY KEY, posted INTEGER);
CREATE TABLE IF NOT EXISTS rooms (channel INTEGER PRIMARY KEY, owner INTEGER);
""")


def get(key, default=None):
    row = db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def put(key, value):
    db.execute("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, str(value)))


# ---------------------------------------------------------------- Heat (XP)
def level_for(xp):
    """MEE6-style curve: level n -> n+1 needs 5n^2 + 50n + 100 XP."""
    level = 0
    while xp >= need(level):
        xp -= need(level)
        level += 1
    return level, xp, need(level)


def need(level):
    return 5 * level * level + 50 * level + 100


def add_xp(guild, user, amount, cooldown=60):
    """Returns (old_level, new_level) or None while on cooldown."""
    now = time.time()
    row = db.execute("SELECT xp, last FROM xp WHERE guild=? AND user=?", (guild, user)).fetchone()
    xp, last = row if row else (0, 0)
    if now - last < cooldown:
        return None
    db.execute("INSERT INTO xp(guild, user, xp, last) VALUES(?,?,?,?) "
               "ON CONFLICT(guild, user) DO UPDATE SET xp=excluded.xp, last=excluded.last",
               (guild, user, xp + amount, now))
    return level_for(xp)[0], level_for(xp + amount)[0]


def xp_of(guild, user):
    row = db.execute("SELECT xp FROM xp WHERE guild=? AND user=?", (guild, user)).fetchone()
    return row[0] if row else 0


def rank_of(guild, user):
    mine = xp_of(guild, user)
    return db.execute("SELECT COUNT(*) FROM xp WHERE guild=? AND xp>?", (guild, mine)).fetchone()[0] + 1


def top(guild, n=10):
    return db.execute("SELECT user, xp FROM xp WHERE guild=? ORDER BY xp DESC LIMIT ?", (guild, n)).fetchall()


# ---------------------------------------------------------------- warnings
def add_warn(guild, user, mod, reason):
    db.execute("INSERT INTO warns(guild, user, mod, reason, ts) VALUES(?,?,?,?,?)",
               (guild, user, mod, reason, time.time()))
    return db.execute("SELECT COUNT(*) FROM warns WHERE guild=? AND user=?", (guild, user)).fetchone()[0]


def warns(guild, user):
    return db.execute("SELECT mod, reason, ts FROM warns WHERE guild=? AND user=? ORDER BY ts", (guild, user)).fetchall()


def clear_warns(guild, user):
    db.execute("DELETE FROM warns WHERE guild=? AND user=?", (guild, user))


# ---------------------------------------------------------------- starboard / rooms
def starred(msg):
    return db.execute("SELECT 1 FROM starboard WHERE msg=?", (msg,)).fetchone() is not None


def star(msg, posted):
    db.execute("INSERT OR IGNORE INTO starboard(msg, posted) VALUES(?,?)", (msg, posted))


def add_room(channel, owner):
    db.execute("INSERT OR REPLACE INTO rooms(channel, owner) VALUES(?,?)", (channel, owner))


def is_room(channel):
    return db.execute("SELECT 1 FROM rooms WHERE channel=?", (channel,)).fetchone() is not None


def drop_room(channel):
    db.execute("DELETE FROM rooms WHERE channel=?", (channel,))


def rooms():
    return [r[0] for r in db.execute("SELECT channel FROM rooms")]


# ---------------------------------------------------------------- academy
db.execute("CREATE TABLE IF NOT EXISTS courses (guild INTEGER, user INTEGER, course TEXT, done INTEGER, "
           "PRIMARY KEY (guild, user, course))")


def course_progress(guild, user, course):
    row = db.execute("SELECT done FROM courses WHERE guild=? AND user=? AND course=?", (guild, user, course)).fetchone()
    return row[0] if row else 0


def set_course_progress(guild, user, course, done):
    db.execute("INSERT INTO courses(guild, user, course, done) VALUES(?,?,?,?) "
               "ON CONFLICT(guild, user, course) DO UPDATE SET done=excluded.done", (guild, user, course, done))


def count(key, day_limit=None):
    """Increment a per-day counter (rate limits); returns the new value."""
    import datetime
    k = f"count:{datetime.date.today().isoformat()}:{key}"
    n = int(get(k, 0)) + 1
    put(k, n)
    return n
