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

def load_data():
    """Loads the reaction data from a JSON file."""
    global user_received_skull_reactions, domain_of_shame_messages
    if os.path.exists(DATA_FILE_PATH):
        with open(DATA_FILE_PATH, 'r') as file:
            data = json.load(file)
            user_received_skull_reactions = defaultdict(int, data.get('user_received_skull_reactions', {}))
            domain_of_shame_messages = set(data.get('domain_of_shame', []))

def save_data():
    """Saves the reaction data to a JSON file."""
    data = {
        'user_received_skull_reactions': dict(user_received_skull_reactions),
        'domain_of_shame': list(domain_of_shame_messages)
    }
    with open(DATA_FILE_PATH, 'w') as file:
        json.dump(data, file, indent=4)

@Cilent.event
async def on_ready():
    print(f'Logged in as {Cilent.user} (ID: {Cilent.user.id})')
    print('--------')
    load_data()  # Load the data when the bot starts

    activity = discord.Activity(type=discord.ActivityType.watching, name="Observing the peasants")
    await Cilent.change_presence(activity=activity, status=discord.Status.online)


@Cilent.event
async def on_reaction_add(reaction, user):
    if reaction.emoji == '💀':
        # Update the user who received the 💀 reaction (not the one who added it)
        if user != reaction.message.author:  # Don't count reactions by the author
            user_received_skull_reactions[reaction.message.author.id] += 1
            print(f"Updated {reaction.message.author.id} with {user_received_skull_reactions[reaction.message.author.id]} reactions")  # Debugging

        # If the message reaches 6 reactions, send it to Domain of Shame
        if reaction.count == 6 and reaction.message.id not in domain_of_shame_messages:
            domain_of_shame_messages.add(reaction.message.id)
            save_data()  # Save data after adding to Domain of Shame
            await send_domain_of_shame(reaction)

@Cilent.event
async def on_reaction_remove(reaction, user):
    if reaction.emoji == '💀':
        # Update the user who received the 💀 reaction (not the one who added it)
        if user != reaction.message.author:  # Don't count reactions by the author
            user_received_skull_reactions[reaction.message.author.id] -= 1
            print(f"Updated {reaction.message.author.id} with {user_received_skull_reactions[reaction.message.author.id]} reactions (removed)")  # Debugging

        save_data()  # Save data after removing the reaction

async def send_domain_of_shame(reaction):
    """Send the message to the Domain of Shame channel."""
    guild = Cilent.get_guild(1129928861736509571)
    schannel = guild.get_channel(1174819165987680256)  # Domain of Shame channel ID
    message = reaction.message

    embed = discord.Embed(color=14706066)  # Color for the embed
    embed.set_author(name=message.author.name, icon_url=message.author.avatar)
    embed.add_field(name=f'"{message.content}"', value='')
    embed.add_field(name=message.jump_url, value='')
    embed.set_image(url='https://media1.tenor.com/m/hp1qKBQclPMAAAAC/jujutsu-kaisen-shibuya-arc-sukuna-domain-expansion.gif')

    if len(message.attachments) > 0:
        embed.set_image(url=message.attachments[0].url)

    embed.timestamp = datetime.datetime.now()
    await schannel.send(embed=embed)

async def generate_user_leaderboard_embed(top=5):
    """Generates an embed for the top users with the most 💀 reactions received."""
    # Debugging: Check the contents of the dictionary
    print(f"Current user_received_skull_reactions: {dict(user_received_skull_reactions)}")

    # Sort users by the number of reactions
    sorted_users = sorted(user_received_skull_reactions.items(), key=lambda item: item[1], reverse=True)
    
    embed = discord.Embed(title="💀 Skull Reaction Leaderboard 💀", color=discord.Color.dark_red())
    embed.description = f"Top {top} users with the most 💀 reactions received."

    # Debugging: Check how many users are in the leaderboard
    print(f"Top {top} users sorted: {sorted_users[:top]}")

    for i, (user_id, count) in enumerate(sorted_users[:top], start=1):
        try:
            # Try to fetch the user by ID from the API (even if not cached)
            user = await Cilent.fetch_user(user_id)
            embed.add_field(
                name=f"{i}. {user.display_name}",
                value=f"{count} 💀 reactions received",
                inline=False
            )
        except discord.NotFound:
            embed.add_field(
                name=f"{i}. User not found",
                value="Could not fetch the user.",
                inline=False
            )
        except discord.Forbidden:
            embed.add_field(
                name=f"{i}. No permission to access user",
                value="The bot cannot access this user's data.",
                inline=False
            )

    return embed

@Cilent.command()
async def skull_ranking(ctx, top: int = 5):
    embed = await generate_user_leaderboard_embed(top)
    await ctx.send(embed=embed)

@Cilent.command()
async def kys(ctx):
    gif_url = 'https://media1.tenor.com/m/9TN8lW2ubmYAAAAd/jjk-mahoraga.gif'
    await ctx.send(gif_url)

Cilent.run(
  os.getenv('token'))
