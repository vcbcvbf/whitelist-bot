# Whitelist Bot

Discord bot for server `1525817725715218582`. Manages a 6-person whitelist backed by Firebase Realtime Database.

---

## What it does

- Creates an **Agent** role and assigns it to whitelisted members when they join.
- Keeps a **WHITELISTED X/6** category updated in real time.
- Automatically **bans** any non-whitelisted member who joins when the server is full (6/6).
- Automatically **removes** a member from the whitelist if they leave the server.
- All commands are restricted to the **server owner only**. Everyone else gets no response.
- Syncs whitelist state to Firebase so you can inspect it externally.

---

## Firebase structure

The bot reads and writes a `whitelist` node at your Firebase URL:

```
whitelist/
  "<discord_user_id>": "<discord_username>"
  "<discord_user_id>": "<discord_username>"
  ...
```

The existing `users` node is left untouched.

---

## Commands

All commands use the `!` prefix and only respond to the server owner.

| Command | Description |
|---|---|
| `!whitelist add @user` | Add a member to the whitelist and give them the Agent role |
| `!whitelist remove @user` | Remove a member from the whitelist and strip the Agent role |
| `!whitelist list` | Show current whitelist and slot count |
| `!whitelist kick @user` | Kick a member and remove them from the whitelist |
| `!wlsync` | Re-sync Agent roles and category to match Firebase |
| `!wlban <user_id>` | Ban a user by ID (useful when they are not in the server) |
| `!wlunban <user_id>` | Unban a user by ID so they can rejoin |
| `!help` | Show command list |

---

## Deploy on Railway

### 1. Create a Discord bot

1. Go to https://discord.com/developers/applications
2. New Application -> Bot -> Add Bot
3. Under **Privileged Gateway Intents**, enable:
   - **Server Members Intent**
   - **Message Content Intent**
4. Copy the bot token.
5. Invite the bot to your server with these permissions:
   - Manage Roles
   - Manage Channels
   - Kick Members
   - Ban Members
   - View Channels
   - Send Messages
   - Read Message History

   Invite URL format:
   ```
   https://discord.com/oauth2/authorize?client_id=YOUR_CLIENT_ID&permissions=1099511693318&scope=bot
   ```

6. Make sure the bot's role is **above** the Agent role in the role hierarchy, otherwise it cannot assign it.

### 2. Set up Railway

1. Push this `bot/` folder to a GitHub repo (or upload directly).
2. Create a new Railway project and connect the repo.
3. Set the following environment variables in Railway's Variables tab:

   | Variable | Value |
   |---|---|
   | `DISCORD_TOKEN` | Your bot token |
   | `FIREBASE_URL` | `https://sigmaalphajtm-default-rtdb.europe-west1.firebasedatabase.app` |
   | `FIREBASE_SECRET` | Your Firebase Database Secret (see below) |

4. Railway will detect `requirements.txt` and run `python bot.py` automatically.
   If it does not, set the start command to: `python bot.py`

### 3. Firebase Database Secret (recommended)

Without a secret, your Firebase rules must be open. To lock it down:

1. Firebase Console -> Project Settings -> Service Accounts -> Database Secrets
2. Click "Add secret" or copy the existing one.
3. Add it as `FIREBASE_SECRET` in Railway.
4. Set your Firebase rules to:
   ```json
   {
     "rules": {
       ".read": "auth != null",
       ".write": "auth != null"
     }
   }
   ```

---

## Files

```
bot/
  bot.py           — main bot code
  requirements.txt — Python dependencies
  .env.example     — environment variable reference
  README.md        — this file
```

---

## Notes

- The bot only responds to commands sent inside guild `1525817725715218582`. Messages in DMs or other servers are silently ignored.
- If the bot is missing the Manage Roles permission or its role is below Agent in the hierarchy, role assignment will fail silently with a logged error.
- Run `!wlsync` after any manual Firebase edits to re-align roles with the database state.
