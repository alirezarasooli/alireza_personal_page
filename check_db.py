import sqlite3
from pathlib import Path

db_path = Path("football.db").resolve()

print("Database path:", db_path)
print("Database exists:", db_path.exists())

connection = sqlite3.connect(db_path)
cursor = connection.cursor()

cursor.execute("""
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
    AND name NOT LIKE 'sqlite_%'
""")

tables = cursor.fetchall()

print("\nTables in database:")

for table in tables:
    table_name = table[0]
    print("\nTable:", table_name)

    cursor.execute(f'PRAGMA table_info("{table_name}")')

    columns = cursor.fetchall()

    for column in columns:
        print("  Column:", column[1], "| Type:", column[2])

print("\nCompetition list:")

cursor.execute("""
    SELECT competition_id, name, name_fa, country
    FROM competition
""")

for row in cursor.fetchall():
    print(row)


print("\nSeason list:")

cursor.execute("""
    SELECT
        season.season_id,
        season.name,
        season.name_jalali,
        competition.name_fa
    FROM season
    JOIN competition
    ON season.competition_id = competition.competition_id
""")

for row in cursor.fetchall():
    print(row)


print("\nMatch statuses:")

cursor.execute("""
    SELECT status, COUNT(*)
    FROM "match"
    GROUP BY status
""")

for row in cursor.fetchall():
    print(row)


print("\nSample matches:")

cursor.execute("""
    SELECT
        match_id,
        season_id,
        status,
        home_team_id,
        away_team_id,
        home_goals,
        away_goals,
        result
    FROM "match"
    LIMIT 10
""")

for row in cursor.fetchall():
    print(row)

connection.close()