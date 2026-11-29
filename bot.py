import os
import re
import discord
import asyncio

from typing import Literal
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

load_dotenv()

from db import Database
from languages import LANGUAGES, lang_en
from apis import IGDBClient

# ===== Variables =====
# ===== Discord settings

lang_code = os.getenv("LANGUAGE", "en").strip().lower()
lang = LANGUAGES.get(lang_code, lang_en)

_ch_id = os.getenv("RECOMMENDATIONS_CHANNEL_ID", "").strip()
reccomendations_channel_id = int(_ch_id) if _ch_id else None

allow_duplicate_reccomendations = (
    os.getenv("ALLOW_DUPLICATE_RECOMMENDATIONS", "false").strip().lower() == "true"
)
# ===== APIs

discord_bot_token = os.getenv("DISCORD_BOT_TOKEN")
igdb_id = os.getenv("IGDB_CLIENT_ID")
igdb_secret = os.getenv("IGDB_CLIENT_SECRET")

# ===== Helper Functions =====
parse_patterns = {
    "Steam":      r"store\.steampowered\.com/app/(\d+)",
    "Epic Games": r'epicgames\.com/(?:[^/]+/)?p/([A-Za-z0-9._-]+)',
    "Xbox (PC)":  r"(?:xbox\.com/(?:[^/]+/)?games/store|microsoft\.com/(?:[^/]+/)?p)/[^/]+/([A-Za-z0-9]+)",
    "GOG":        r'gog\.com/(?:[^/]+/)?game/([A-Za-z0-9._-]+)',
    "Itch.io":    r'([a-zA-Z0-9-]+\.itch\.io/[A-Za-z0-9._-]+)',
}
search_patterns = {
    "Steam":      lambda x: f'external_game_source = 1 & uid = "{x}"',
    "Epic Games": lambda x: f'external_game_source = 26 & url ~ *"/p/{x}"*',
    "Xbox (PC)":  lambda x: f'external_game_source = (11, 31) & uid = "{x}"',
    "GOG":        lambda x: f'external_game_source = 5 & url ~ *"/game/{x}"*',
    "Itch.io":    lambda x: f'external_game_source = 30 & url ~ *"{x}"*'
}

def parse_game_link_for_search(provider, link) ->  str:
    match = re.search(parse_patterns[provider], link.strip(), re.IGNORECASE)
    
    if not match:
        return None
    return search_patterns[provider](match.group(1))

def parse_IGDB(data: list[dict], provider: str) -> dict[str : str | None]:
    if (not data) or ("game" not in data[0]):
        return None
    
    data = data[0]["game"]
    
    cover = data.get("cover")
    cover_url = (
        f"https://images.igdb.com/igdb/image/upload/t_cover_big_2x/{cover['image_id']}.jpg"
        if isinstance(cover, dict) and cover.get("image_id")
        else None
    )
    
    game_info = {
        "name"      : data.get("name"),
        "summary"   : data.get("summary"),
        "cover_url" : cover_url
    }
    
    for store in parse_patterns.keys():
        game_info[store] = None
    
    for game_store_dictionary in data.get("external_games"):
        link = game_store_dictionary.get("url")
        if not link:
            continue
            
        for store, re_pattern in parse_patterns.items():
            if game_info.get(store):
                continue
            if re.search(re_pattern, link.strip(), re.IGNORECASE):
                game_info[store] = link
    return game_info

def trunc_text(text: str | None, limit: int = 500) -> str:
    if not text:
        return ""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit - 3].rsplit(". ", 1)[0] + "..."

async def create_game_embed(
    game_data: dict,
    author_name: str | None = None
) -> discord.Embed:
    store_links = [
        f"[{source}]({game_data[source]})"
        for source in link_placeholders
        if game_data.get(source)
    ]

    summary = trunc_text(game_data.get("summary"), 500)
    links_line = " • ".join(store_links) if store_links else lang.get("no_store_links")
    description = f"{summary}\n\n{links_line}" if summary else links_line

    recommendation_count = await bot.db.get_recommendation_count(game_data["id"])

    is_played = game_data.get("status") == "Played"
    raw_title = game_data.get("name") or lang.get("unknown_game")
    title = lang.get("played_title").format(title=raw_title) if is_played else raw_title

    embed = discord.Embed(
        title=title,
        description=description,
        color=discord.Color.green() if is_played else discord.Color.blurple()
    )

    if game_data.get("cover_url"):
        embed.set_image(url=game_data["cover_url"])

    footer = (
        lang.get("recommended_1").format(author=author_name)
        if (recommendation_count == 1 and author_name)
        else lang.get("recommended_mult").format(count=recommendation_count)
    )

    embed.set_footer(text=footer)
    return embed


async def refresh_public_game_message(db_game: dict):
    if not (db_game.get("discord_message_id") and db_game.get("discord_channel_id")):
        return
    try:
        ch_id = int(db_game["discord_channel_id"])
        msg_id = int(db_game["discord_message_id"])
        channel = bot.get_channel(ch_id) or await bot.fetch_channel(ch_id)
        embed = await create_game_embed(game_data=db_game)
        await channel.get_partial_message(msg_id).edit(embed=embed)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        pass

async def delete_public_game_message(game_data: dict):
    if game_data.get("discord_message_id") and game_data.get("discord_channel_id"):
        try:
            cha_id = int(game_data["discord_channel_id"])
            msg_id = int(game_data["discord_message_id"])
            channel = bot.get_channel(cha_id) or await bot.fetch_channel(cha_id)
            await channel.get_partial_message(msg_id).delete()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass
        await bot.db.clear_game_message(game_data["id"])

def chop_up_lines(lines: list[str], limit: int = 3750) -> list[str]:
    chunks = []
    current = ""
    for line in lines:
        sep = "\n\n" if current else ""
        if len(current) + len(sep) + len(line) > limit:
            if current:
                chunks.append(current)
            current = line
        else:
            current += sep + line
    if current:
        chunks.append(current)
    return chunks

def format_status(status: str | None) -> str:
    key = f"status_{(status or 'New').lower()}"
    return lang.get(key, status or "New")

# ===== Class =====

class CustomBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(command_prefix = "&", intents = intents)
        self.db = Database()
        self.rec_channel = None
    
    async def setup_hook(self):
        await self.db.connect()
        self.add_dynamic_items(AlsoRecommendButton, AdminGearButton)
        if reccomendations_channel_id:
            self.rec_channel = await self.fetch_channel(reccomendations_channel_id)
        await self.tree.sync()
    
    async def close(self):
        await super().close()
        await self.db.close()

bot = CustomBot() 
igdb = IGDBClient(igdb_id, igdb_secret)
# ==== Discord commands =====

# Recommend a game:

link_placeholders = {
    "Steam"             : "https://store.steampowered.com/app/...",
    "Epic Games"        : "https://store.epicgames.com/p/...",
    "Xbox (PC)"         : "https://www.xbox.com/en-US/games/store/...",
    "GOG"               : "https://www.gog.com/en/game/...",
    "Itch.io"           : "https://creator.itch.io/...",
#    lang.get("other")   : "https://..."
}

class ReccomendPopUp(discord.ui.Modal, title=lang.get("func_recommend_description")):
    link_input      = discord.ui.TextInput(
        label       = lang.get("link") + ":",
        required    = True,
        max_length  = 300
    )

    desc_input      = discord.ui.TextInput(
        label       = lang.get("desc") + ":",
        style       = discord.TextStyle.paragraph,
        placeholder = lang.get("func_recommend_desc"),
        required    = False,
        max_length  = 1000
    )

    def __init__(self, source: str, *, default_link: str | None = None):
        super().__init__()
        self.source                 = source
        self.link_input.placeholder = link_placeholders.get(source)
        if default_link:
            self.link_input.default = default_link

    async def lookup_game(self) -> dict[str, str | None] | None:
        
        where = parse_game_link_for_search(self.source, self.link_input.value)
        if not where:
            return None
        
        response = await igdb.fetch(
            "external_games",
            f"fields game.name, game.summary, game.cover.image_id, game.external_games.url; where {where}; limit 1;"
        )
                
        return parse_IGDB(response, self.source) 

    #Temporary message send:
    async def on_submit(self, interaction: discord.Interaction):
        
        if self.source not in link_placeholders.keys():
            await interaction.response.send_message(lang.get("smth_went_wrong"), ephemeral=True)
            print(f"{interaction.user.display_name} requested a game with source not in link_placeholders.keys()")
            return
        
        await interaction.response.send_message(lang.get("processing"), ephemeral=True)
        
        game_data = await self.lookup_game()
        if game_data is None: # game not found
            await interaction.edit_original_response(content = lang.get("game_not_found"))
            return
        game_data["id"] = await bot.db.get_game_id(game_data)
        db_game = await bot.db.get_game_info(game_data["id"])
        
        # Check Banned / Ignored status
        status = db_game.get("status")
        if status == "Banned":
            await interaction.edit_original_response(content=lang.get("game_banned"))
            return
        elif status == "Ignored" and db_game.get("ignore_until"):
            until_dt = datetime.fromisoformat(db_game["ignore_until"])
            if datetime.now(timezone.utc) < until_dt:
                await interaction.edit_original_response(
                    content=lang.get("game_ignored_until").format(timestamp=int(until_dt.timestamp()))
                )
                return
            await bot.db.set_game_status(game_data["id"], "New", ignore_until=None)
        
        user_data = {
            "user_id"       : interaction.user.id,
            "user_name"     : interaction.user.display_name,
            "description"   : self.desc_input.value,
            "game_id"       : game_data["id"],
        }

        reccomendation_id = await bot.db.save_reccomendation(user_data, allow_duplicate_reccomendations)
        
        if (not allow_duplicate_reccomendations) and (reccomendation_id == -1):
            await interaction.edit_original_response(content=lang.get("already_submitted"))
            return
        
        embed = await create_game_embed(
                    game_data=game_data,
                    author_name=interaction.user.display_name,
        )
        view = discord.ui.View(timeout=None)
        view.add_item(AlsoRecommendButton(game_data["id"]))
        view.add_item(AdminGearButton(db_game["id"]))
        
        edited = False

        if db_game and db_game.get("discord_message_id") and db_game.get("discord_channel_id"):
            try:
                cha_id = int(db_game["discord_channel_id"])
                msg_id = int(db_game["discord_message_id"])

                channel = bot.get_channel(cha_id) or await bot.fetch_channel(cha_id)
                await channel.get_partial_message(msg_id).edit(embed=embed, view=view)
                edited = True
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                # Message or channel was deleted -> fall back to posting a new one
                edited = False

        if not edited:
            target_channel = bot.rec_channel or interaction.channel
            message = await target_channel.send(embed=embed, view=view)
            await bot.db.set_game_message(game_data["id"], message.id, target_channel.id)

        await interaction.edit_original_response(content=lang.get("done"))
    
class AlsoRecommendButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"recommend:game:(?P<game_id>\d+)"
    ):
    def __init__(self, game_id: int):
        super().__init__(
            discord.ui.Button(
                label=lang.get("also_recommend"),
                style=discord.ButtonStyle.primary,
                emoji="👍",
                custom_id=f"recommend:game:{game_id}"
            )
        )
        self.game_id = game_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ):
        game_id = int(match["game_id"])
        return cls(game_id)

    async def callback(self, interaction: discord.Interaction):
        game_data = await bot.db.get_game_info(self.game_id)
        if not game_data:
            await interaction.response.send_message(
                lang.get("game_not_found"), ephemeral=True
            )
            return

        source, link = next(
            ((src, game_data[src]) for src in link_placeholders if game_data.get(src)),
            (None, None)
        )
        if not source:
            await interaction.response.send_message(
                lang.get("smth_went_wrong"), ephemeral=True
            )
            return

        await interaction.response.send_modal(
            ReccomendPopUp(source, default_link=link)
        )

class AdminGameSelect(discord.ui.Select):
    def __init__(self, game_id: int):
        self.game_id = game_id
        options = [
            discord.SelectOption(label=lang.get("admin_opt_list_recs"), value="list_recs", emoji="📜"),
            discord.SelectOption(label=lang.get("admin_opt_status_new"), value="status:New", emoji="🆕"),
            discord.SelectOption(label=lang.get("admin_opt_status_played"), value="status:Played", emoji="✅"),
            discord.SelectOption(label=lang.get("admin_opt_ignore_3"), value="ignore:3", emoji="⏳"),
            discord.SelectOption(label=lang.get("admin_opt_ignore_6"), value="ignore:6", emoji="⏳"),
            discord.SelectOption(label=lang.get("admin_opt_ignore_12"), value="ignore:12", emoji="⏳"),
            discord.SelectOption(label=lang.get("admin_opt_delete_ban"), value="delete_ban", emoji="🗑️"),
        ]
        super().__init__(placeholder=lang.get("admin_placeholder"), options=options)

    async def callback(self, interaction: discord.Interaction):
        db_game = await bot.db.get_game_info(self.game_id)
        if not db_game:
            await interaction.response.edit_message(content=lang.get("game_not_found"), embed=None, view=None)
            return

        choice = self.values[0]

        if choice == "list_recs":
            recs = await bot.db.get_game_recommendations(self.game_id)
            if not recs:
                embed = discord.Embed(
                    title=lang.get("admin_recs_title").format(name=db_game["name"]),
                    description=lang.get("admin_no_recs"),
                    color=discord.Color.blurple()
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

            lines = [
                f"<@{r['user_id']}>: {r['description'].strip() if r['description'] else lang.get('func_recommend_no_desc')}"
                for r in recs
            ]
            chunks = chop_up_lines(lines, limit=3750)
            total = len(chunks)

            for i, chunk in enumerate(chunks, start=1):
                title = (
                    lang.get("admin_recs_title_page").format(name=db_game["name"], page=i, total=total)
                    if total > 1
                    else lang.get("admin_recs_title").format(name=db_game["name"])
                )
                embed = discord.Embed(title=title, description=chunk, color=discord.Color.blurple())
                if i == 1:
                    await interaction.response.send_message(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if choice.startswith("status:"):
            new_status = choice.split(":", 1)[1]
            await bot.db.set_game_status(self.game_id, new_status, ignore_until=None)

            updated_game = await bot.db.get_game_info(self.game_id)
            await refresh_public_game_message(updated_game)

            embed = discord.Embed(
                title=lang.get("admin_title").format(name=db_game["name"]),
                description=lang.get("admin_status_updated").format(status=format_status(new_status)),
                color=discord.Color.green() if new_status == "Played" else discord.Color.blurple()
            )
            await interaction.response.edit_message(embed=embed, view=self.view)
            return

        if choice.startswith("ignore:"):
            months = int(choice.split(":", 1)[1])
            until_dt = datetime.now(timezone.utc) + timedelta(days=30 * months)
            await bot.db.set_game_status(self.game_id, "Ignored", ignore_until=until_dt.isoformat())
            await delete_public_game_message(db_game)

            embed = discord.Embed(
                title=lang.get("admin_title").format(name=db_game["name"]),
                description=lang.get("admin_ignored_msg").format(months=months, timestamp=int(until_dt.timestamp())),
                color=discord.Color.blurple()
            )
            await interaction.response.edit_message(embed=embed, view=self.view)
            return

        if choice == "delete_ban":
            await delete_public_game_message(db_game)
            await bot.db.delete_game_recommendations(self.game_id)
            await bot.db.set_game_status(self.game_id, "Banned", ignore_until=None)

            embed = discord.Embed(
                title=lang.get("admin_title").format(name=db_game["name"]),
                description=lang.get("admin_banned_msg"),
                color=discord.Color.red()
            )
            await interaction.response.edit_message(embed=embed, view=None)


class AdminGameView(discord.ui.View):
    def __init__(self, game_id: int):
        super().__init__(timeout=300)
        self.add_item(AdminGameSelect(game_id))


class AdminGearButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"admin:game:(?P<game_id>\d+)"
    ):
    def __init__(self, game_id: int):
        super().__init__(
            discord.ui.Button(
                style=discord.ButtonStyle.secondary,
                emoji="⚙️",
                custom_id=f"admin:game:{game_id}"
            )
        )
        self.game_id = game_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ):
        return cls(int(match["game_id"]))

    async def callback(self, interaction: discord.Interaction):
        if not interaction.guild or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                lang.get("admin_only"), 
                ephemeral=True
                )
            return

        db_game = await bot.db.get_game_info(self.game_id)
        if not db_game:
            await interaction.response.send_message(lang.get("game_not_found"), ephemeral=True)
            return

        rec_count = await bot.db.get_recommendation_count(self.game_id)
        status = db_game.get("status") or "New"

        embed = discord.Embed(
            title=lang.get("admin_title").format(name=db_game["name"]),
            description=lang.get("admin_overview").format(status=format_status(status), count=rec_count),
            color=discord.Color.green() if status == "Played" else discord.Color.blurple()
        )
        await interaction.response.send_message(
            embed=embed, 
            view=AdminGameView(self.game_id), 
            ephemeral=True
            )
            
class ManageGroup(
    app_commands.Group,
    name=lang.get("func_manage_command"),
    description=lang.get("func_manage_description"),
    default_permissions=discord.Permissions(administrator=True)
    ):
    @app_commands.command(
        name=lang.get("func_manage_list_command"),
        description=lang.get("func_manage_list_description")
    )
    async def list_games(self, interaction: discord.Interaction):
        if not interaction.guild or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(lang.get("admin_only"), ephemeral=True)
            return

        games = await bot.db.get_all_games_with_counts()
        if not games:
            await interaction.response.send_message(lang.get("manage_no_games"), ephemeral=True)
            return

        lines = [
            lang.get("manage_list_entry").format(
                id=g["id"],
                name=g["name"],
                status=format_status(g["status"]),
                count=g["rec_count"]
            )
            for g in games
        ]
        chunks = chop_up_lines(lines, limit=3750)
        total = len(chunks)

        for i, chunk in enumerate(chunks, start=1):
            title = (
                lang.get("manage_list_title_page").format(page=i, total=total)
                if total > 1
                else lang.get("manage_list_title")
            )
            embed = discord.Embed(title=title, description=chunk, color=discord.Color.blurple())
            if i == 1:
                await interaction.response.send_message(embed=embed, ephemeral=True)
            else:
                await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(
        name=lang.get("func_manage_game_command"),
        description=lang.get("func_manage_game_description")
    )
    @app_commands.describe(game_id=lang.get("func_manage_game_id_desc"))
    async def open_game(self, interaction: discord.Interaction, game_id: int):
        if not interaction.guild or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(lang.get("admin_only"), ephemeral=True)
            return

        db_game = await bot.db.get_game_info(game_id)
        if not db_game:
            await interaction.response.send_message(lang.get("game_not_found"), ephemeral=True)
            return

        rec_count = await bot.db.get_recommendation_count(game_id)
        status = db_game.get("status") or "New"

        embed = discord.Embed(
            title=lang.get("admin_title").format(name=db_game["name"]),
            description=lang.get("admin_overview").format(status=format_status(status), count=rec_count),
            color=discord.Color.green() if status == "Played" else discord.Color.blurple()
        )
        await interaction.response.send_message(embed=embed, view=AdminGameView(game_id), ephemeral=True)

bot.tree.add_command(ManageGroup())

@bot.tree.command(
    name=lang.get("func_recommend_command"),
    description=lang.get("func_recommend_description")
)
@app_commands.describe(
    source=lang.get("func_recommend_source")
)
async def recommend(
    interaction: discord.Interaction,
    source: Literal[*link_placeholders.keys()]
):
    await interaction.response.send_modal(ReccomendPopUp(source))

@bot.tree.command(
    name=lang.get("func_help_command"),
    description=lang.get("func_help_description")
)
async def help_command(interaction: discord.Interaction):
    await interaction.response.send_message(lang.get("help_text"), ephemeral=True)

# ===== Run Bot =====

bot.run(discord_bot_token)

