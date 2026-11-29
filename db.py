import os
import sqlite3
import aiosqlite

# ===== DB Check =====

db_version = 2

os.makedirs("data", exist_ok=True)
db_path = os.getenv("DB_PATH", "data/recommendations.db")

con = sqlite3.connect(db_path)

def create_db(ver = db_version):
    tables = [
            "games (id INTEGER PRIMARY KEY, name TEXT, summary TEXT, cover_url TEXT, steam_id TEXT, epic_id TEXT, xbox_id TEXT, gog_id TEXT, itch_id TEXT, other_id TEXT, status TEXT, discord_message_id TEXT, discord_channel_id TEXT, ignore_until TEXT, updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
            "recommendations (id INTEGER PRIMARY KEY, game INTEGER, user_id INTEGER, user_name TEXT, description TEXT, updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            ]
    
    for table in tables:
        con.execute(f"CREATE TABLE {table}")
        print(f"Created table: {table.split()[0]}.")
    
    con.execute(f"PRAGMA user_version = {int(db_version)}")
    con.commit()
    print("Tables created and saved")

def migrate_db(current_ver: int):
    if current_ver < 2:
        con.execute("ALTER TABLE games ADD COLUMN summary TEXT")
        con.execute("ALTER TABLE games ADD COLUMN cover_url TEXT")
        con.execute("ALTER TABLE games ADD COLUMN ignore_until TEXT")
        con.execute("PRAGMA user_version = 2")
        con.commit()
        print("Migrated database from v1 to v2.")

def check_db():
    if (user_version := con.execute("PRAGMA user_version").fetchone()[0]) == 0:
        print("New database detected, creating tables")
        create_db()
    elif user_version < db_version:
        print(f"recommendations.db version: {int(user_version)} detected. \nMigrating...")
        migrate_db(user_version)
    elif user_version == db_version:
        print(f"recommendations.db version: {int(user_version)} detected (current).")
    else:
        print("Unknown version of database detected, exiting")
        quit()

check_db()
con.close()

# ==== Class ====

class Database:
    STORE_COLUMNS = { #dict converting names used in bot.py to columns in database
        "Steam"         : "steam_id",
        "Epic Games"    : "epic_id",
        "Xbox (PC)"     : "xbox_id",
        "GOG"           : "gog_id",
        "Itch.io"       : "itch_id",
    }
    
    def __init__(self, db_path = db_path):
        self.db_path = db_path
        self.con: aiosqlite.Connection | None = None
        
    
    async def connect(self):
        self.con = await aiosqlite.connect(self.db_path)
        self.con.row_factory = aiosqlite.Row
    
    async def close(self):
        if self.con:
            await self.con.close()
    
    async def get_game_id(self, game_data: dict) -> int:
        conditions = []
        values = []

        for key, col in self.STORE_COLUMNS.items():
            if game_data.get(key):
                conditions.append(f"{col} = ?")
                values.append(game_data[key])

        if conditions:
            query = f"SELECT id FROM games WHERE {' OR '.join(conditions)} LIMIT 1"
            async with self.con.execute(query, values) as cursor:
                row = await cursor.fetchone()
                if row:
                    return row["id"]

        return await self.write_game_to_db(game_data)
    
    async def write_game_to_db(self, game_info: dict) -> int:
        
        cursor = await self.con.execute(
            """
            INSERT INTO games (name, summary, cover_url, steam_id, epic_id, xbox_id, gog_id, itch_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                game_info.get("name"),
                game_info.get("summary"),
                game_info.get("cover_url"),
                game_info.get("Steam"),
                game_info.get("Epic Games"),
                game_info.get("Xbox (PC)"),
                game_info.get("GOG"),
                game_info.get("Itch.io"),
            )
        )
        
        await self.con.commit()
        return cursor.lastrowid
    
    async def save_reccomendation(self, user_data: dict, allow_duplicate = False) -> int:
        if not allow_duplicate:
            async with self.con.execute(
                "SELECT 1 FROM recommendations WHERE game = ? AND user_id = ? LIMIT 1",
                (user_data["game_id"], user_data["user_id"])
            ) as cursor:
                if await cursor.fetchone():
                    return -1
         
        cursor = await self.con.execute(
            """
            INSERT INTO recommendations (game, user_id, user_name, description)
            VALUES (?, ?, ?, ?)
            """,
            (
                user_data["game_id"],
                user_data["user_id"],
                user_data["user_name"],
                user_data["description"],
            )
        )
        await self.con.commit()
        return cursor.lastrowid
    
    async def set_game_message(self, game_id: int, message_id: int, channel_id: int) -> None:
        await self.con.execute(
            """
            UPDATE games
            SET discord_message_id = ?, discord_channel_id = ?, updated = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (str(message_id), str(channel_id), game_id)
        )
        await self.con.commit()
    
    async def clear_game_message(self, game_id: int):
        await self.con.execute(
            """
            UPDATE games
            SET discord_message_id = NULL, discord_channel_id = NULL
            WHERE id = ?
            """,
            (game_id,)
        )
        await self.con.commit()
    
    async def set_game_status(self, game_id: int, status: str, ignore_until: str | None = None) -> None:
        await self.con.execute(
            """
            UPDATE games
            SET status = ?, ignore_until = ?, updated = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (status, ignore_until, game_id)
        )
        await self.con.commit()
    
    async def get_game_info(self, game_id: int) -> dict | None:
        async with self.con.execute(
            "SELECT * FROM games WHERE id = ?",
            (game_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
        
        game_data = {
            "id"                    : row["id"],
            "name"                  : row["name"],
            "summary"               : row["summary"],
            "cover_url"             : row["cover_url"],
            "status"                : row["status"],
            "discord_message_id"    : row["discord_message_id"],
            "discord_channel_id"    : row["discord_channel_id"],
            "ignore_until"          : row["ignore_until"],
            "updated"               : row["updated"]
        }
        
        for key, col in self.STORE_COLUMNS.items():
            game_data[key] = row[col]
            
        return game_data

    async def get_recommendation_count(self, game_id: int) -> int:
        async with self.con.execute(
            "SELECT COUNT(*) FROM recommendations WHERE game = ?",
            (game_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0
    
    async def delete_game_recommendations(self, game_id: int):
        await self.con.execute(
            "DELETE FROM recommendations WHERE game = ?",
            (game_id,)
        )
        await self.con.commit()
    
    async def get_game_recommendations(self, game_id: int) -> list[dict]:
        async with self.con.execute(
            """
            SELECT user_id, description, updated
            FROM recommendations
            WHERE game = ?
            ORDER BY updated ASC
            """,
            (game_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
    
    async def get_all_games_with_counts(self) -> list[dict]:
        async with self.con.execute(
            """
            SELECT
                g.id,
                g.name,
                g.status,
                COUNT(r.id) AS rec_count
            FROM games g
            LEFT JOIN recommendations r ON r.game = g.id
            GROUP BY g.id
            ORDER BY g.name COLLATE NOCASE ASC
            """
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]