import discord
from discord.ext import commands
import os
import json
import datetime
import unicodedata
import random
import time
from collections import defaultdict, deque
import psycopg
from keep_alive import keep_alive

keep_alive()

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.reactions = True

DATABASE_URL = os.getenv('DATABASE_URL')
DATA_FILE_PATH = "reaction_data.json"
LEGACY_GUILD_ID = 1129928861736509571
domain_of_shame_messages_in_progress = set()
guild_config_cache = {}
recent_channel_messages = defaultdict(lambda: deque(maxlen=500))
last_mimic_at = {}
MIMIC_ACTIVE_WINDOW_SECONDS = 10 * 60
MIMIC_COOLDOWN_SECONDS = 30 * 60
MIMIC_TRIGGER_CHANCE = 0.03

async def initialize_database():
    """Create persistent tables and import any legacy JSON data once."""
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is not set. Add your Neon connection string to the "
            "Render service environment."
        )

    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS skull_counts (
                guild_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                count BIGINT NOT NULL DEFAULT 0 CHECK (count >= 0),
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS domain_of_shame_messages (
                message_id BIGINT PRIMARY KEY,
                posted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS guild_skull_config (
                guild_id BIGINT PRIMARY KEY,
                channel_id BIGINT NOT NULL,
                emoji TEXT NOT NULL,
                threshold INTEGER NOT NULL CHECK (threshold > 0),
                mimic_enabled BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)
        await connection.execute("""
            ALTER TABLE guild_skull_config
            ADD COLUMN IF NOT EXISTS mimic_enabled BOOLEAN NOT NULL DEFAULT FALSE
        """)
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS guild_mimic_excluded_channels (
                guild_id BIGINT NOT NULL,
                channel_id BIGINT NOT NULL,
                PRIMARY KEY (guild_id, channel_id)
            )
        """)
        await connection.execute(
            """
            INSERT INTO guild_skull_config (guild_id, channel_id, emoji, threshold)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (guild_id) DO NOTHING
            """,
            (LEGACY_GUILD_ID, 1174819165987680256, '💀', 6)
        )

        if os.path.exists(DATA_FILE_PATH):
            with open(DATA_FILE_PATH, 'r') as data_file:
                data = json.load(data_file)
            if not isinstance(data, dict):
                raise ValueError(f"{DATA_FILE_PATH} must contain a JSON object")

            stored_counts = data.get('user_received_skull_reactions', {})
            if isinstance(stored_counts, dict):
                for user_id, count in stored_counts.items():
                    await connection.execute(
                        """
                        INSERT INTO skull_counts (guild_id, user_id, count)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (guild_id, user_id) DO NOTHING
                        """,
                        (LEGACY_GUILD_ID, int(user_id), max(0, int(count)))
                    )

            stored_messages = data.get(
                'domain_of_shame',
                data.get('domain_of_shame_messages', [])
            )
            for message_id in stored_messages:
                await connection.execute(
                    """
                    INSERT INTO domain_of_shame_messages (message_id)
                    VALUES (%s)
                    ON CONFLICT (message_id) DO NOTHING
                    """,
                    (int(message_id),)
                )
    print("Connected to Neon PostgreSQL database.")

async def get_guild_skull_config(guild_id):
    now = time.monotonic()
    cached = guild_config_cache.get(guild_id)
    if cached and cached[0] > now:
        return cached[1]

    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        cursor = await connection.execute(
            """
            SELECT channel_id, emoji, threshold, mimic_enabled
            FROM guild_skull_config
            WHERE guild_id = %s
            """,
            (guild_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            guild_config_cache[guild_id] = (now + 30, None)
            return None
        excluded_cursor = await connection.execute(
            """
            SELECT channel_id
            FROM guild_mimic_excluded_channels
            WHERE guild_id = %s
            """,
            (guild_id,)
        )
        config = {
            'channel_id': row[0],
            'emoji': row[1],
            'threshold': row[2],
            'mimic_enabled': row[3],
            'mimic_excluded_channels': {
                channel_id for (channel_id,) in await excluded_cursor.fetchall()
            },
        }
        guild_config_cache[guild_id] = (now + 30, config)
        return config

async def set_guild_skull_config(guild_id, channel_id, emoji, threshold):
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        await connection.execute(
            """
            INSERT INTO guild_skull_config (guild_id, channel_id, emoji, threshold)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (guild_id)
            DO UPDATE SET
                channel_id = EXCLUDED.channel_id,
                emoji = EXCLUDED.emoji,
                threshold = EXCLUDED.threshold
            """,
            (guild_id, channel_id, emoji, threshold)
        )
    guild_config_cache.pop(guild_id, None)
    recent_channel_messages.clear()

async def set_guild_mimic_enabled(guild_id, enabled):
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        await connection.execute(
            """
            UPDATE guild_skull_config
            SET mimic_enabled = %s
            WHERE guild_id = %s
            """,
            (enabled, guild_id)
        )
    guild_config_cache.pop(guild_id, None)
    recent_channel_messages.clear()

async def set_mimic_channel_excluded(guild_id, channel_id, excluded):
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        if excluded:
            await connection.execute(
                """
                INSERT INTO guild_mimic_excluded_channels (guild_id, channel_id)
                VALUES (%s, %s)
                ON CONFLICT (guild_id, channel_id) DO NOTHING
                """,
                (guild_id, channel_id)
            )
        else:
            await connection.execute(
                """
                DELETE FROM guild_mimic_excluded_channels
                WHERE guild_id = %s AND channel_id = %s
                """,
                (guild_id, channel_id)
            )
    guild_config_cache.pop(guild_id, None)
    recent_channel_messages.pop(channel_id, None)
    last_mimic_at.pop(channel_id, None)

def parse_configured_emoji(value):
    """Parse a Unicode or custom Discord emoji and reject ordinary text."""
    value = value.strip()
    parsed = discord.PartialEmoji.from_str(value)
    if parsed.id is not None:
        return parsed

    has_emoji_symbol = False
    for character in value:
        category = unicodedata.category(character)
        codepoint = ord(character)
        if category in {'So', 'Sk'} or codepoint == 0x20E3:
            has_emoji_symbol = True
        elif category not in {'Mn', 'Cf', 'Me'} and not 0xE0020 <= codepoint <= 0xE007F:
            raise ValueError("Expected a Unicode emoji or custom Discord emoji")

    if not value or not has_emoji_symbol:
        raise ValueError("Expected a Unicode emoji or custom Discord emoji")
    return parsed

async def update_skull_count(guild_id, user_id, amount):
    """Atomically update a member's skull count without allowing negatives."""
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        await connection.execute(
            """
            INSERT INTO skull_counts (guild_id, user_id, count)
            VALUES (%s, %s, GREATEST(0, %s))
            ON CONFLICT (guild_id, user_id)
            DO UPDATE SET count = GREATEST(0, skull_counts.count + %s)
            """,
            (guild_id, user_id, amount, amount)
        )

async def get_skull_counts(guild_id):
    """Return stored skull counts for one server."""
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        cursor = await connection.execute(
            "SELECT user_id, count FROM skull_counts WHERE guild_id = %s",
            (guild_id,)
        )
        return {user_id: count for user_id, count in await cursor.fetchall()}

async def was_posted_to_domain_of_shame(message_id):
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        cursor = await connection.execute(
            "SELECT 1 FROM domain_of_shame_messages WHERE message_id = %s",
            (message_id,)
        )
        return await cursor.fetchone() is not None

async def mark_posted_to_domain_of_shame(message_id):
    async with await psycopg.AsyncConnection.connect(
        DATABASE_URL,
        sslmode='require'
    ) as connection:
        await connection.execute(
            """
            INSERT INTO domain_of_shame_messages (message_id)
            VALUES (%s)
            ON CONFLICT (message_id) DO NOTHING
            """,
            (message_id,)
        )

class ReactionBot(commands.Bot):
    async def setup_hook(self):
        await initialize_database()

Cilent = ReactionBot(command_prefix='?',
                      description='A reaction to showcase deez nuts.',
                      intents=intents)

@Cilent.event
async def on_ready():
    print(f'Logged in as {Cilent.user} (ID: {Cilent.user.id})')
    print('--------')

    activity = discord.Activity(type=discord.ActivityType.watching, name="Skulls")
    await Cilent.change_presence(activity=activity, status=discord.Status.online)

def create_style_mimic(samples):
    """Create a short generic message using only surface style signals."""
    templates = (
        "not gonna lie, that is actually wild",
        "okay, that was unexpected",
        "honestly, I did not see that coming",
        "wait, that is kind of amazing",
        "I mean, fair enough",
    )
    sample = random.choice(samples)
    generated = random.choice(templates)
    letters = [character for character in sample if character.isalpha()]
    if letters:
        uppercase_ratio = sum(character.isupper() for character in letters) / len(letters)
        if uppercase_ratio > 0.8:
            generated = generated.upper()
        elif uppercase_ratio < 0.1:
            generated = generated.lower()

    ending = next(
        (character for character in reversed(sample.rstrip()) if character in "!?…"),
        None
    )
    if ending:
        generated = generated.rstrip(".!?…") + ending
    return generated

@Cilent.event
async def on_message(message):
    if message.guild is not None and not message.author.bot:
        content = message.content.strip()
        is_command = content.startswith(Cilent.command_prefix)
        has_sensitive_markup = (
            "http://" in content.lower()
            or "https://" in content.lower()
            or "<@" in content
        )
        if content and not is_command and not has_sensitive_markup and len(content) <= 500:
            config = await get_guild_skull_config(message.guild.id)
            if (
                config
                and config['mimic_enabled']
                and message.channel.id not in config['mimic_excluded_channels']
            ):
                now = time.monotonic()
                channel_messages = recent_channel_messages[message.channel.id]
                while (
                    channel_messages
                    and now - channel_messages[0][0] > MIMIC_ACTIVE_WINDOW_SECONDS
                ):
                    channel_messages.popleft()

                channel_messages.append((now, message.author.id, content))
                active_users = {user_id for _, user_id, _ in channel_messages}
                last_posted = last_mimic_at.get(
                    message.channel.id,
                    now - MIMIC_COOLDOWN_SECONDS
                )
                if (
                    len(active_users) >= 3
                    and now - last_posted >= MIMIC_COOLDOWN_SECONDS
                    and random.random() < MIMIC_TRIGGER_CHANCE
                ):
                    samples = [
                        text for _, user_id, text in channel_messages
                        if user_id == message.author.id
                    ]
                    if samples:
                        await message.channel.send(create_style_mimic(samples))
                        last_mimic_at[message.channel.id] = now

    await Cilent.process_commands(message)


@Cilent.event
async def on_reaction_add(reaction, user):
    guild = reaction.message.guild
    if guild is None:
        return

    config = await get_guild_skull_config(guild.id)
    if config is None or str(reaction.emoji) != config['emoji']:
        return

    if (
        not user.bot
        and not reaction.message.author.bot
        and user.id != reaction.message.author.id
    ):
        await update_skull_count(guild.id, reaction.message.author.id, 1)

    if reaction.count >= config['threshold']:
        await send_domain_of_shame(reaction.message, config['channel_id'])

@Cilent.event
async def on_reaction_remove(reaction, user):
    guild = reaction.message.guild
    if guild is None:
        return

    config = await get_guild_skull_config(guild.id)
    if (
        config is not None
        and str(reaction.emoji) == config['emoji']
        and not user.bot
        and not reaction.message.author.bot
        and user.id != reaction.message.author.id
    ):
        await update_skull_count(guild.id, reaction.message.author.id, -1)

async def send_domain_of_shame(message, destination_channel_id):
    """Post a message once to the Domain of Shame channel."""
    message_id = message.id
    if (
        message_id in domain_of_shame_messages_in_progress
        or await was_posted_to_domain_of_shame(message_id)
    ):
        return False

    domain_of_shame_messages_in_progress.add(message_id)
    try:
        channel = Cilent.get_channel(destination_channel_id)
        if channel is None:
            channel = await Cilent.fetch_channel(destination_channel_id)

        embed = discord.Embed(color=14706066)
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url
        )
        quoted_message = message.content or "No text content"
        embed.add_field(
            name=f'**"{quoted_message[:256]}"**',
            value='',
            inline=False
        )
        embed.add_field(name=message.jump_url, value='', inline=False)
        embed.set_image(
            url='https://media1.tenor.com/m/hp1qKBQclPMAAAAC/jujutsu-kaisen-shibuya-arc-sukuna-domain-expansion.gif'
        )

        for attachment in message.attachments:
            if attachment.content_type and attachment.content_type.startswith('image/'):
                embed.set_image(url=attachment.url)
                break

        embed.timestamp = datetime.datetime.now(datetime.timezone.utc)
        await channel.send(embed=embed)
        await mark_posted_to_domain_of_shame(message_id)
        return True
    finally:
        domain_of_shame_messages_in_progress.discard(message_id)

async def get_human_guild_members(guild):
    """Fetch all current human members so results exclude bots and departed users."""
    return [
        member async for member in guild.fetch_members(limit=None)
        if not member.bot
    ]

@Cilent.command()
@commands.guild_only()
async def skull_ranking(ctx):
    """Show the ten current members with the most skulls received."""
    members = await get_human_guild_members(ctx.guild)
    counts = await get_skull_counts(ctx.guild.id)
    ranked_members = sorted(
        (
            (member, counts.get(member.id, 0))
            for member in members
        ),
        key=lambda item: (-item[1], item[0].display_name.casefold())
    )
    ranked_members = [(member, count) for member, count in ranked_members if count > 0][:10]

    embed = discord.Embed(
        title="💀 Skull Reaction Leaderboard 💀",
        description="Top 10 members by skull reactions received.",
        color=discord.Color.dark_red()
    )
    if ranked_members:
        embed.description += "\n\n" + "\n".join(
            f"**{rank}.** {discord.utils.escape_markdown(member.display_name)} — {count} 💀"
            for rank, (member, count) in enumerate(ranked_members, start=1)
        )
    else:
        embed.description += "\n\nNo skull reactions have been recorded yet."
    await ctx.send(embed=embed)

@Cilent.command()
@commands.guild_only()
async def skull_members(ctx):
    """List every current non-bot member and their skull count."""
    members = await get_human_guild_members(ctx.guild)
    counts = await get_skull_counts(ctx.guild.id)
    members.sort(key=lambda member: member.display_name.casefold())
    lines = [
        f"{discord.utils.escape_mentions(discord.utils.escape_markdown(member.display_name))}: "
        f"{counts.get(member.id, 0)} 💀"
        for member in members
    ]

    if not lines:
        await ctx.send("There are no human members in this server.")
        return

    chunks = []
    current_chunk = "Skull counts for all non-bot members:\n"
    for line in lines:
        if len(current_chunk) + len(line) + 1 > 1900:
            chunks.append(current_chunk)
            current_chunk = ""
        current_chunk += f"{line}\n"
    if current_chunk:
        chunks.append(current_chunk)

    for chunk in chunks:
        await ctx.send(chunk)

@Cilent.command()
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def skull_setup(
    ctx,
    channel: discord.TextChannel,
    threshold: int,
    emoji: str
):
    """Configure this server's reaction destination, threshold, and emoji."""
    if channel.guild.id != ctx.guild.id:
        await ctx.send("Choose a text channel from this server.")
        return
    if threshold < 1:
        await ctx.send("The reaction threshold must be at least 1.")
        return

    try:
        parsed_emoji = parse_configured_emoji(emoji)
    except ValueError:
        await ctx.send("Use one Unicode emoji or a custom Discord emoji.")
        return

    bot_permissions = channel.permissions_for(ctx.guild.me)
    if not (
        bot_permissions.view_channel
        and bot_permissions.send_messages
        and bot_permissions.embed_links
    ):
        await ctx.send(
            "I need View Channel, Send Messages, and Embed Links permissions "
            "in that channel."
        )
        return

    await set_guild_skull_config(
        ctx.guild.id,
        channel.id,
        str(parsed_emoji),
        threshold
    )
    await ctx.send(
        f"Skull reactions are configured for {channel.mention}: "
        f"{parsed_emoji} × {threshold}."
    )

@skull_setup.error
async def skull_setup_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You need the Manage Server permission to configure this bot.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "Usage: `?skull_setup #channel <count> <emoji>` — "
            "run `?skull_tutorial` for examples."
        )
    elif isinstance(error, commands.BadArgument):
        await ctx.send(
            "I couldn't read the channel or reaction count. Use a channel "
            "mention, a positive number, and one emoji."
        )
    else:
        raise error

@Cilent.command()
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def skull_mimic(ctx, setting: str):
    """Enable or disable random local style mimicry for an active channel."""
    normalized_setting = setting.casefold()
    if normalized_setting not in {'on', 'off'}:
        await ctx.send("Choose `on` or `off`: `?skull_mimic on`")
        return

    config = await get_guild_skull_config(ctx.guild.id)
    if config is None:
        await ctx.send("Run `?skull_setup` first. Use `?skull_tutorial` for help.")
        return

    enabled = normalized_setting == 'on'
    await set_guild_mimic_enabled(ctx.guild.id, enabled)
    if enabled:
        await ctx.send(
            "Random style mimicry is on in active channels. It uses recent "
            "in-memory messages only, needs 3 active members, and has a "
            "30-minute cooldown per channel. Turn it off with `?skull_mimic off`."
        )
    else:
        await ctx.send("Random style mimicry is off for this server.")

@skull_mimic.error
async def skull_mimic_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You need the Manage Server permission to change this setting.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Usage: `?skull_mimic on` or `?skull_mimic off`.")
    else:
        raise error

@Cilent.command()
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def skull_mimic_exclude(ctx, channel: discord.TextChannel):
    """Prevent random style mimicry from posting in a channel."""
    if channel.guild.id != ctx.guild.id:
        await ctx.send("Choose a text channel from this server.")
        return

    await set_mimic_channel_excluded(ctx.guild.id, channel.id, True)
    await ctx.send(f"Random mimic messages are disabled in {channel.mention}.")

@Cilent.command()
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def skull_mimic_include(ctx, channel: discord.TextChannel):
    """Allow random style mimicry in a previously excluded channel."""
    if channel.guild.id != ctx.guild.id:
        await ctx.send("Choose a text channel from this server.")
        return

    await set_mimic_channel_excluded(ctx.guild.id, channel.id, False)
    await ctx.send(f"Random mimic messages are allowed in {channel.mention}.")

@Cilent.command()
@commands.guild_only()
async def skull_tutorial(ctx):
    """Explain how server admins can configure skull reaction embeds."""
    embed = discord.Embed(
        title="Skull reaction setup",
        description=(
            "A server owner or member with **Manage Server** can configure "
            "the reaction channel, threshold, and emoji."
        ),
        color=discord.Color.dark_red()
    )
    embed.add_field(
        name="Configure",
        value="`?skull_setup #channel <count> <emoji>`\n"
              "Example: `?skull_setup #domain-of-shame 6 💀`\n"
              "For a custom emoji, use its server emoji, such as "
              "`<:skull:123456789012345678>`.",
        inline=False
    )
    embed.add_field(
        name="What happens",
        value=(
            "The bot counts reactions from the configured emoji, posts the "
            "message embed when it reaches the threshold, and shows counts "
            "with `?skull_ranking` or `?skull_members`."
        ),
        inline=False
    )
    embed.add_field(
        name="Permissions",
        value=(
            "Give the bot View Channel, Send Messages, and Embed Links in "
            "the destination channel. Enable Server Members and Message "
            "Content intents in the Discord Developer Portal."
        ),
        inline=False
    )
    embed.add_field(
        name="Optional style mimic",
        value=(
            "A server manager can enable the local, randomized style feature "
            "with `?skull_mimic on` and disable it with `?skull_mimic off`. "
            "Exclude sensitive channels with `?skull_mimic_exclude #channel`; "
            "restore them with `?skull_mimic_include #channel`. "
            "It only considers channels with 3+ human members active in the "
            "last 10 minutes, uses recent messages in memory, and waits at "
            "least 30 minutes between posts in a channel."
        ),
        inline=False
    )
    await ctx.send(embed=embed)

@Cilent.command()
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def post_skull_message(ctx, message: discord.Message):
    """Manually post a message to this server's configured channel."""
    if message.guild is None or message.guild.id != ctx.guild.id:
        await ctx.send("The message link must point to a message in this server.")
        return

    config = await get_guild_skull_config(ctx.guild.id)
    if config is None:
        await ctx.send("Run `?skull_tutorial` to set up this server first.")
        return

    posted = await send_domain_of_shame(message, config['channel_id'])
    if posted:
        await ctx.send("Posted that message to Domain of Shame.")
    else:
        await ctx.send("That message has already been posted to Domain of Shame.")

@post_skull_message.error
async def post_skull_message_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You need the Manage Server permission to use this command.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "Usage: `?post_skull_message <message link>`"
        )
    elif isinstance(error, commands.BadArgument):
        await ctx.send(
            "I couldn't find that message. Use its full Discord message link, "
            "and make sure I can view the source channel."
        )
    elif isinstance(error, commands.NoPrivateMessage):
        await ctx.send("Use this command in the server containing the message.")
    elif isinstance(error, commands.CommandInvokeError):
        cause = error.original
        if isinstance(cause, discord.Forbidden):
            await ctx.send(
                "I couldn't access the source message or post the embed. "
                "Check that I can view the source channel and that the "
                "Domain of Shame channel allows me to view it, send messages, "
                "and embed links."
            )
        elif isinstance(cause, discord.NotFound):
            await ctx.send(
                "I couldn't find that message or the configured destination "
                "channel. Check the message link and channel configuration."
            )
        else:
            print(f"Manual skull post failed: {cause!r}")
            await ctx.send(
                "The post failed unexpectedly. Please check the bot's Render logs."
            )
    else:
        raise error

@Cilent.command()
async def kys(ctx):
    gif_url = 'https://media1.tenor.com/m/9TN8lW2ubmYAAAAd/jjk-mahoraga.gif'
    await ctx.send(gif_url)

Cilent.run(
  os.getenv('token'))
