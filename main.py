import discord
from discord.ext import commands
import os
import json
from collections import defaultdict
import datetime
from keep_alive import keep_alive

keep_alive()

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.reactions = True

Cilent = commands.Bot(command_prefix='?',
                      description='A reaction to showcase deez nuts.',
                      intents=intents)

# Path to the JSON file for storing data
DATA_FILE_PATH = "reaction_data.json"

# Dictionary to store total 💀 reactions **received** by each user
user_received_skull_reactions = defaultdict(int)

# Dictionary to store the message IDs for Domain of Shame
domain_of_shame_messages = set()
domain_of_shame_messages_in_progress = set()
data_loaded = False

def load_data():
    """Loads the reaction data from a JSON file."""
    global user_received_skull_reactions, domain_of_shame_messages, data_loaded
    if os.path.exists(DATA_FILE_PATH):
        with open(DATA_FILE_PATH, 'r') as file:
            data = json.load(file)
            stored_reactions = data.get('user_received_skull_reactions', {})
            if not isinstance(stored_reactions, dict):
                stored_reactions = {}
            user_received_skull_reactions = defaultdict(
                int,
                {
                    int(user_id): max(0, int(count))
                    for user_id, count in stored_reactions.items()
                }
            )
            stored_messages = data.get(
                'domain_of_shame',
                data.get('domain_of_shame_messages', [])
            )
            domain_of_shame_messages = {int(message_id) for message_id in stored_messages}
    data_loaded = True

def save_data():
    """Saves the reaction data to a JSON file."""
    data = {
        'user_received_skull_reactions': dict(user_received_skull_reactions),
        'domain_of_shame': list(domain_of_shame_messages)
    }
    temporary_path = f'{DATA_FILE_PATH}.tmp'
    with open(temporary_path, 'w') as file:
        json.dump(data, file, indent=4)
    os.replace(temporary_path, DATA_FILE_PATH)

@Cilent.event
async def on_ready():
    print(f'Logged in as {Cilent.user} (ID: {Cilent.user.id})')
    print('--------')
    if not data_loaded:
        load_data()

    activity = discord.Activity(type=discord.ActivityType.watching, name="Skulls")
    await Cilent.change_presence(activity=activity, status=discord.Status.online)


@Cilent.event
async def on_reaction_add(reaction, user):
    if str(reaction.emoji) == '💀':
        # Update the user who received the 💀 reaction (not the one who added it)
        if (
            not user.bot
            and not reaction.message.author.bot
            and user.id != reaction.message.author.id
        ):
            user_received_skull_reactions[reaction.message.author.id] += 1
            save_data()

        if reaction.count >= 6:
            await send_domain_of_shame(reaction.message)

@Cilent.event
async def on_reaction_remove(reaction, user):
    if str(reaction.emoji) == '💀':
        # Update the user who received the 💀 reaction (not the one who added it)
        if (
            not user.bot
            and not reaction.message.author.bot
            and user.id != reaction.message.author.id
        ):
            author_id = reaction.message.author.id
            user_received_skull_reactions[author_id] = max(
                0,
                user_received_skull_reactions[author_id] - 1
            )
            save_data()

async def send_domain_of_shame(message):
    """Post a message once to the Domain of Shame channel."""
    message_id = message.id
    if (
        message_id in domain_of_shame_messages
        or message_id in domain_of_shame_messages_in_progress
    ):
        return False

    domain_of_shame_messages_in_progress.add(message_id)
    try:
        channel = Cilent.get_channel(1174819165987680256)
        if channel is None:
            channel = await Cilent.fetch_channel(1174819165987680256)

        embed = discord.Embed(color=14706066)
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url
        )
        embed.add_field(
            name="Message",
            value=message.content[:1024] or "*No text content*",
            inline=False
        )
        embed.add_field(name="Original message", value=message.jump_url, inline=False)
        embed.set_image(
            url='https://media1.tenor.com/m/hp1qKBQclPMAAAAC/jujutsu-kaisen-shibuya-arc-sukuna-domain-expansion.gif'
        )

        for attachment in message.attachments:
            if attachment.content_type and attachment.content_type.startswith('image/'):
                embed.set_image(url=attachment.url)
                break

        embed.timestamp = datetime.datetime.now(datetime.timezone.utc)
        await channel.send(embed=embed)
        domain_of_shame_messages.add(message_id)
        save_data()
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
    ranked_members = sorted(
        (
            (member, user_received_skull_reactions.get(member.id, 0))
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
    members.sort(key=lambda member: member.display_name.casefold())
    lines = [
        f"{discord.utils.escape_mentions(discord.utils.escape_markdown(member.display_name))}: "
        f"{user_received_skull_reactions.get(member.id, 0)} 💀"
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
@commands.has_guild_permissions(administrator=True)
async def post_skull_message(ctx, message: discord.Message):
    """Manually post a message to Domain of Shame (administrator only)."""
    posted = await send_domain_of_shame(message)
    if posted:
        await ctx.send("Posted that message to Domain of Shame.")
    else:
        await ctx.send("That message has already been posted to Domain of Shame.")

@Cilent.command()
async def kys(ctx):
    gif_url = 'https://media1.tenor.com/m/9TN8lW2ubmYAAAAd/jjk-mahoraga.gif'
    await ctx.send(gif_url)

Cilent.run(
  os.getenv('token'))
