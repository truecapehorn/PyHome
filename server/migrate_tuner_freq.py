import sqlite3, os

db_path = os.path.join(os.path.dirname(__file__), "instance", "pyhome.db")
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cols = [row[1] for row in cur.execute("PRAGMA table_info(yamaha_amp)").fetchall()]
print("Columns:", cols)
if "last_tuner_freq" not in cols:
    cur.execute("ALTER TABLE yamaha_amp ADD COLUMN last_tuner_freq VARCHAR(10) NOT NULL DEFAULT '100.0'")
    conn.commit()
    print("Added last_tuner_freq to yamaha_amp")
else:
    print("last_tuner_freq already exists")
conn.close()
print("Done")
