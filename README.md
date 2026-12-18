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

- `?skull_ranking` — show the top 10 current non-bot members with skulls.
- `?skull_members` — list all current non-bot members and their skull counts.
- `?post_skull_message <message link or ID>` — manually post a message to
  Domain of Shame; administrators only. Message IDs work when the source
  message is in the command's channel; message links can target other channels.

The bot requires the Server Members and Message Content privileged intents to
be enabled in the Discord Developer Portal, in addition to the intents enabled
in `main.py`.
