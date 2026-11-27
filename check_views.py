
import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parent / "football.db"

connection = sqlite3.connect(db_path)
cursor = connection.cursor()

cursor.execute("""
    SELECT name, sql
    FROM sqlite_master
    WHERE type = 'view'
    ORDER BY name
""")

views = cursor.fetchall()

if not views:
    print("No views found in database.")

for view_name, view_sql in views:
    print("\n" + "=" * 60)
    print("VIEW:", view_name)
    print("=" * 60)

    cursor.execute(f'PRAGMA table_info("{view_name}")')

    for column in cursor.fetchall():
        print(f"{column[1]} ({column[2]})")

    print("\nDefinition:")
    print(view_sql)

connection.close()
