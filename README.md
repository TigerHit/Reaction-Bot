# Reaction-Bot
Discord bot

Skull reactions are counted for the message author when another human member
adds or removes a 💀 reaction. Counts are stored in `reaction_data.json`.

Commands:

- `?skull_ranking` — show the top 10 current non-bot members with skulls.
- `?skull_members` — list all current non-bot members and their skull counts.
- `?post_skull_message <message link or ID>` — manually post a message to
  Domain of Shame; administrators only. Message IDs work when the source
  message is in the command's channel; message links can target other channels.

The bot requires the Server Members and Message Content privileged intents to
be enabled in the Discord Developer Portal, in addition to the intents enabled
in `main.py`.
