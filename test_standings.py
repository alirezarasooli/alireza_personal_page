
import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parent / "football.db"

connection = sqlite3.connect(db_path)
cursor = connection.cursor()

season_id = 903038

query = """
WITH team_matches AS (
    SELECT
        home_team_id AS team_id,

        CASE WHEN home_goals > away_goals
             THEN 1 ELSE 0 END AS wins,

        CASE WHEN home_goals = away_goals
             THEN 1 ELSE 0 END AS draws,

        CASE WHEN home_goals < away_goals
             THEN 1 ELSE 0 END AS losses,

        home_goals AS goals_for,
        away_goals AS goals_against,

        CASE
            WHEN home_goals > away_goals THEN 3
            WHEN home_goals = away_goals THEN 1
            ELSE 0
        END AS points

    FROM "match"
    WHERE season_id = ?
      AND status = 'finished'
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL

    UNION ALL

    SELECT
        away_team_id AS team_id,

        CASE WHEN away_goals > home_goals
             THEN 1 ELSE 0 END AS wins,

        CASE WHEN away_goals = home_goals
             THEN 1 ELSE 0 END AS draws,

        CASE WHEN away_goals < home_goals
             THEN 1 ELSE 0 END AS losses,

        away_goals AS goals_for,
        home_goals AS goals_against,

        CASE
            WHEN away_goals > home_goals THEN 3
            WHEN away_goals = home_goals THEN 1
            ELSE 0
        END AS points

    FROM "match"
    WHERE season_id = ?
      AND status = 'finished'
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL
),

standings AS (
    SELECT
        team_id,
        COUNT(*) AS played,
        SUM(wins) AS wins,
        SUM(draws) AS draws,
        SUM(losses) AS losses,
        SUM(goals_for) AS goals_for,
        SUM(goals_against) AS goals_against,
        SUM(points) AS points

    FROM team_matches
    GROUP BY team_id
)

SELECT
    team.name_fa,
    standings.played,
    standings.wins,
    standings.draws,
    standings.losses,
    standings.goals_for,
    standings.goals_against,
    standings.goals_for - standings.goals_against AS goal_difference,
    standings.points

FROM standings
JOIN team ON standings.team_id = team.team_id

ORDER BY
    standings.points DESC,
    goal_difference DESC,
    standings.goals_for DESC

"""

cursor.execute(query, (season_id, season_id))

print("\n===== IRAN PREMIER LEAGUE TABLE =====\n")

print("Team | Played | W | D | L | GF | GA | GD | Points")

for row in cursor.fetchall():
    print(row)

print("\n===== AWARDED MATCH =====")

cursor.execute("""
    SELECT match_id, home_goals, away_goals, result
    FROM "match"
    WHERE season_id = ? AND status = 'awarded'
""", (season_id,))

for row in cursor.fetchall():
    print(row)

connection.close()
