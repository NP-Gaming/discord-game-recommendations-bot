# Game Recommendations Discord Bot v1

A self-hosted Discord bot for collecting and managing community game recommendations. Users submit store links, and the bot fetches metadata, cover art, and cross-store links from the IGDB API, posting rich embeds with interactive recommendation and admin controls.

## Features

* **IGDB Integration:** Automatically fetches game titles, summaries, high-res cover art, and store links across **Steam**, **Epic Games**, **Xbox (PC)**, **GOG**, and **Itch.io**.
* **Interactive Recommendations:** Users submit games via `/recommend` (or click the **`👍 Also Recommend`** button on any game post) with an optional description.
* **Duplicate Prevention:** Configurable per-user duplicate check so one user doesn't inflate a game's recommendation count.
* **Admin Controls (`⚙️` & `/manage`):**
  * View all user recommendations and notes for a game (automatically paginated for long lists).
  * Mark games as **New** or **Played** (updates the public embed to green with a `✅` badge).
  * **Ignore** games for 3, 6, or 12 months (removes the public post while preserving existing recommendations until the timer expires).
  * **Delete & Ban** games to remove the post/votes and block future submissions.
  * `/manage list` and `/manage game <id>` slash commands to manage all games in the database, including hidden or banned ones.
* **Multi-Language Support:** Built-in English (`en`) and Slovak (`sk`) language packs, configured via environment variables.
* **SQLite Database:** Lightweight local database with automatic table creation and schema migration.

## Commands

| Command (EN) | Command (SK) | Permission | Description |
| :--- | :--- | :--- | :--- |
| `/recommend` | `/odporucit` | Everyone | Submit a game recommendation by selecting a store and pasting its link. |
| `/manage list` | `/sprava zoznam` | Administrator | List all games in the database with their ID, status, and recommendation count. |
| `/manage game <id>` | `/sprava hra <id>` | Administrator | Open the admin menu for a specific game by its ID. |
| `/help` | `/help` | Everyone | Link to the bot's documentation on GitHub. |

## Environment Variables

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `DISCORD_BOT_TOKEN` | Yes | — | Your Discord bot token from the Discord Developer Portal. |
| `IGDB_CLIENT_ID` | Yes | — | Twitch/IGDB API Client ID. |
| `IGDB_CLIENT_SECRET` | Yes | — | Twitch/IGDB API Client Secret. |
| `RECOMMENDATIONS_CHANNEL_ID` | No | *(Current channel)* | Channel ID where game recommendation embeds will be posted. |
| `ALLOW_DUPLICATE_RECOMMENDATIONS` | No | `false` | Set to `true` to allow users to recommend the same game multiple times. |
| `LANGUAGE` | No | `en` | Bot interface language (`en` or `sk`). |
| `CREATOR_NAME` | No | `Gacek` | Name displayed in the `/recommend` command description. |
| `DB_PATH` | No | `data/recommendations.db` | Path to the SQLite database file. |

## Planned Features

* **User Vote Management:** Allow users to view, edit, or withdraw their own game recommendations and descriptions.
* **Statistics & Graphs:** Leaderboards for top recommended games, community stats, and generated visual charts directly in Discord.
* **And MORE!**

## Setup & Deployment

### Option 1: Docker / Portainer (Recommended)

1. **Build the image** in the project directory:
```bash
   docker build -t game-recommendations-bot:latest .
```
  
2. **Deploy using Docker Compose / Portainer Stacks:**
```yaml
services:
  discord-bot:
    image: game-recommendations-bot:latest
    container_name: game-recommendations-bot
    restart: unless-stopped
    environment:
      - DISCORD_BOT_TOKEN=\${DISCORD_BOT_TOKEN}
      - IGDB_CLIENT_ID=\${IGDB_CLIENT_ID}
      - IGDB_CLIENT_SECRET=\${IGDB_CLIENT_SECRET}
      - RECOMMENDATIONS_CHANNEL_ID=\${RECOMMENDATIONS_CHANNEL_ID:-}
      - ALLOW_DUPLICATE_RECOMMENDATIONS=\${ALLOW_DUPLICATE_RECOMMENDATIONS:-false}
      - LANGUAGE=\${LANGUAGE:-en}
      - CREATOR_NAME=\${CREATOR_NAME:-Gacek}
      - DB_PATH=/app/data/recommendations.db
    volumes:
      - ./data:/app/data
```

*(In Portainer, replace `./data` with an absolute host path or a named Docker volume, and set your secrets under **Environment variables**.)*

### Option 2: Run Locally

1. Install Python 3.13+ and dependencies:
```bash
pip install -r requirements.txt

```

2. Create a `.env` file in the root directory with the environment variables listed above.
3. Start the bot:
```bash
python bot.py

```

## Discord Bot Permissions

Ensure the bot has the following permissions in your recommendations channel:

* **View Channel**
* **Send Messages**
* **Embed Links**
* **Manage Messages** *(required to delete public posts when ignoring or banning games)*

---

## Credits & Acknowledgements

This bot—including was built with the help of **Gemini - Neon**. The Slovak localization was AI-translated and manually edited.
