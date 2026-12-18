# Reaction-Bot
Discord bot

Skull reactions are counted for the message author when another human member
adds or removes a 💀 reaction. Skull counts and Domain of Shame post records
are stored in PostgreSQL, so they persist across Render restarts and deploys.

## Neon and Render setup

1. Create a Neon project and database.
2. In Neon, open **Connect**, select Python, and copy the connection string.
   Keep it secret; do not commit it to this repository.
3. In Render, open this service's **Environment** settings and add
   `DATABASE_URL` with the Neon connection string as its value.
4. Save the environment variable and deploy the latest code. The bot creates
   its tables on startup; no manual SQL setup is needed.
5. In the Render logs, confirm the bot logs in without a database connection
   error. Then add/remove skull reactions and restart the service to verify
   that the counts remain.

The connection uses SSL. Keep Neon’s connection string intact and do not add
quotes around it in Render. If Neon offers pooled and direct connection
strings, use the pooled connection string for the bot.

On startup, the bot imports counts and posted-message IDs from
`reaction_data.json` if present, without overwriting rows already in Neon.
That file is only a one-time migration source; PostgreSQL is the live store.
Counts that were already lost before migration cannot be recovered.

Commands:

- `?skull_tutorial` — show setup instructions in Discord.
- `?skull_setup #channel <count> <emoji>` — configure the current server's
  embed destination, reaction threshold, and Unicode or custom emoji. Requires
  Manage Server permission. Example: `?skull_setup #shame 6 💀`.
- `?skull_mimic on` / `?skull_mimic off` — enable or disable optional random
  style mimicry. Requires Manage Server permission and is off by default.
- `?skull_mimic_exclude #channel` — block mimic messages in sensitive channels
  such as vent or serious-topic channels. `?skull_mimic_include #channel`
  removes that exclusion. Both require Manage Server permission.
- `?skull_ranking` — show the top 10 current non-bot members with skulls.
- `?skull_members` — list all current non-bot members and their skull counts.
- `?post_skull_message <message link or ID>` — manually post a message to
  the configured channel. Requires Manage Server permission.

Each server configures its own channel, emoji, and threshold. The bot needs
View Channel, Send Messages, and Embed Links permissions in the configured
destination. Custom emoji must be supplied in Discord's emoji format, such as
`<:name:id>` or `<a:name:id>`.

The optional style feature only uses lightweight local style signals from
recent messages held in memory; it does not call an AI service or persist chat
history. It considers a channel active when 3 or more human members have
spoken in the last 10 minutes, has a 30-minute per-channel cooldown, and
generates generic phrases adjusted for capitalization and punctuation. Manage
Server users should exclude vent, support, and serious-topic channels before
enabling it.

The bot requires the Server Members and Message Content privileged intents to
be enabled in the Discord Developer Portal, in addition to the intents enabled
in `main.py`.
