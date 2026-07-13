# Whitelist Bot

Discord bot for server `1525817725715218582`.  
Manages a 6-person whitelist backed by Firebase. Posts rich management embeds to a Discord webhook on every action.

---

## What it does

- Creates an **Agent** role and assigns it to whitelisted members on join.
- Keeps a **WHITELISTED X/6** category updated in real time.
- Automatically **bans** non-whitelisted members who join when the server is full (6/6).
- Kicks non-whitelisted members who join when slots are still open.
- Automatically **removes** members from the whitelist if they leave.
- Posts a **rich embed** to your management webhook on every action (add, remove, kick, ban, join, leave, sync).
- All commands respond only to the **server owner**. Everyone else gets total silence.

---

## Webhook embeds

Every action sends an embed containing:

- User avatar (top right thumbnail)
- Display name and Discord tag
- User ID
- Account creation date
- Whitelist slot bar  (e.g. `[=][=][=][ ][ ][ ]`)
- Slot status  (e.g. `WHITELISTED 3/6`)
- Who triggered the action
- Full management command reference at the bottom

---

## Commands

All commands use `!` prefix and only respond to the server owner.

| Command | What it does |
|---|---|
| `!whitelist add @user` | Whitelist a member, give Agent role |
| `!whitelist remove @user` | Remove from whitelist, strip Agent role |
| `!whitelist list` | Show all slots and current members |
| `!whitelist kick @user` | Kick + remove from whitelist |
| `!wlsync` | Re-sync Agent roles and category to match Firebase |
| `!wlban <user_id>` | Ban a user by ID |
| `!wlunban <user_id>` | Unban a user by ID so they can rejoin |
| `!help` | Show command list |

---

## Environment variables

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | Yes | Your bot token |
| `FIREBASE_URL` | Yes | Firebase base URL (no trailing slash) |
| `FIREBASE_SECRET` | No | Firebase DB secret for authenticated writes |
| `WEBHOOK_URL` | Yes | Discord webhook URL for management embeds |

---

## How to upload to GitHub and deploy on Railway

### Step 1 — Upload to GitHub

**Option A — GitHub web (no Git install needed)**

1. Go to https://github.com and log in.
2. Click the **+** icon (top right) → **New repository**.
3. Name it (e.g. `whitelist-bot`), set it to **Private**, click **Create repository**.
4. On the next page click **uploading an existing file**.
5. Drag and drop these three files from your `bot/` folder:
   - `bot.py`
   - `requirements.txt`
   - `README.md`
6. Click **Commit changes**.

**Option B — Git CLI**

```bash
cd bot
git init
git add bot.py requirements.txt README.md
git commit -m "initial commit"
git remote add origin https://github.com/YOUR_USERNAME/whitelist-bot.git
git push -u origin main
```

> Do NOT upload `.env.example` with your real secrets in it. The example file has placeholders so it is safe to upload.

---

### Step 2 — Deploy on Railway

1. Go to https://railway.app and log in with GitHub.
2. Click **New Project** → **Deploy from GitHub repo**.
3. Select your `whitelist-bot` repository.
4. Railway detects `requirements.txt` automatically and uses Python.
5. Set the **Start Command** to:
   ```
   python bot.py
   ```
6. Go to the **Variables** tab and add:

   | Key | Value |
   |---|---|
   | `DISCORD_TOKEN` | your bot token |
   | `FIREBASE_URL` | `https://sigmaalphajtm-default-rtdb.europe-west1.firebasedatabase.app` |
   | `FIREBASE_SECRET` | your Firebase DB secret |
   | `WEBHOOK_URL` | your Discord webhook URL |

7. Click **Deploy**. Railway builds and starts the bot. Check the logs tab to confirm it says `Logged in as ...`.

---

### Step 3 — Discord bot setup checklist

1. Discord Developer Portal → your app → **Bot** tab.
2. Enable these **Privileged Gateway Intents**:
   - Server Members Intent
   - Message Content Intent
3. Invite the bot with these permissions (or Administrator for simplicity):
   - Manage Roles
   - Manage Channels
   - Kick Members
   - Ban Members
   - View Channels
   - Send Messages
   - Read Message History

   Invite URL:
   ```
   https://discord.com/oauth2/authorize?client_id=YOUR_CLIENT_ID&permissions=1099511693318&scope=bot
   ```

4. In your server's role list, drag the bot's role **above** the Agent role — otherwise it cannot assign it.

---

### Step 4 — Firebase rules (recommended)

Lock your database so only the bot can write:

1. Firebase Console → Realtime Database → **Rules**.
2. Set:
   ```json
   {
     "rules": {
       ".read": "auth != null",
       ".write": "auth != null"
     }
   }
   ```
3. Get your secret: Firebase Console → Project Settings → Service Accounts → **Database Secrets** → Show → copy it.
4. Paste it as `FIREBASE_SECRET` in Railway.

---

## Files

```
bot/
  bot.py           — full bot code
  requirements.txt — discord.py + requests
  .env.example     — environment variable reference (safe to commit, no real secrets)
  README.md        — this file
```
