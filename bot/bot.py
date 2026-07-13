import os
import discord
from discord.ext import commands
import requests
from datetime import datetime, timezone

# ── Configuration ─────────────────────────────────────────────────────────────

GUILD_ID        = 1525817725715218582
FIREBASE_URL    = os.environ["FIREBASE_URL"]
FIREBASE_SECRET = os.environ.get("FIREBASE_SECRET", "")
WEBHOOK_URL     = os.environ["WEBHOOK_URL"]
MAX_WHITELIST   = 6
AGENT_ROLE_NAME = "Agent"

COLOR_ADD    = 0x57F287
COLOR_REMOVE = 0xED4245
COLOR_BAN    = 0xED4245
COLOR_JOIN   = 0x5865F2
COLOR_SYNC   = 0xFEE75C
COLOR_INFO   = 0x2B2D31

# ── Roblox API helpers ────────────────────────────────────────────────────────

ROBLOX_USERS_URL      = "https://users.roblox.com/v1/usernames/users"
ROBLOX_USER_URL       = "https://users.roblox.com/v1/users/{}"
ROBLOX_THUMBNAIL_URL  = (
    "https://thumbnails.roblox.com/v1/users/avatar-headshot"
    "?userIds={}&size=420x420&format=Png&isCircular=false"
)

def roblox_lookup(username: str) -> dict | None:
    """
    Returns dict with keys: id, name, displayName — or None if not found.
    """
    try:
        r = requests.post(
            ROBLOX_USERS_URL,
            json={"usernames": [username], "excludeBannedUsers": False},
            timeout=10,
        )
        r.raise_for_status()
        data = r.json().get("data", [])
        if not data:
            return None
        user = data[0]

        # Fetch full profile for created date etc.
        profile_r = requests.get(ROBLOX_USER_URL.format(user["id"]), timeout=10)
        profile_r.raise_for_status()
        profile = profile_r.json()

        return {
            "id":           user["id"],
            "name":         user["name"],
            "displayName":  user.get("displayName", user["name"]),
            "description":  profile.get("description", ""),
            "created":      profile.get("created", ""),
            "isBanned":     profile.get("isBanned", False),
        }
    except Exception as e:
        print(f"Roblox lookup failed for {username}: {e}")
        return None

def roblox_avatar_url(roblox_id: int) -> str | None:
    try:
        r = requests.get(ROBLOX_THUMBNAIL_URL.format(roblox_id), timeout=10)
        r.raise_for_status()
        data = r.json().get("data", [])
        if data and data[0].get("state") == "Completed":
            return data[0]["imageUrl"]
    except Exception as e:
        print(f"Roblox thumbnail fetch failed for {roblox_id}: {e}")
    return None

def fmt_roblox_created(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%B %d, %Y")
    except Exception:
        return iso

# ── Firebase helpers ──────────────────────────────────────────────────────────

def _fb_params():
    return {"auth": FIREBASE_SECRET} if FIREBASE_SECRET else {}

def fb_get(path: str):
    r = requests.get(f"{FIREBASE_URL}/{path}.json", params=_fb_params(), timeout=10)
    r.raise_for_status()
    return r.json()

def fb_set(path: str, data):
    r = requests.put(
        f"{FIREBASE_URL}/{path}.json",
        json=data,
        headers={"Content-Type": "application/json"},
        params=_fb_params(),
        timeout=10,
    )
    r.raise_for_status()
    return r.json()

# ── Whitelist helpers ─────────────────────────────────────────────────────────

def get_whitelist() -> dict:
    """
    Returns dict keyed by Discord user ID (str).
    Each value is a dict:
      { discord_name, roblox_username, roblox_id, roblox_display_name }
    """
    data = fb_get("whitelist")
    if not data or not isinstance(data, dict):
        return {}
    return data

def set_whitelist(wl: dict):
    fb_set("whitelist", wl)

def whitelist_count() -> int:
    return len(get_whitelist())

# ── Webhook embed ─────────────────────────────────────────────────────────────

def _slot_bar(count: int, total: int) -> str:
    return "[=]" * count + "[ ]" * (total - count)

def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def send_webhook_embed(
    *,
    title: str,
    color: int,
    description: str | None = None,
    # Discord-side info
    discord_member: discord.Member | discord.User | None = None,
    discord_user_id: int | None = None,
    # Roblox-side info (from Firebase or fresh lookup)
    roblox_info: dict | None = None,
    # Extra
    action_by: discord.Member | None = None,
    wl_count: int | None = None,
    extra_fields: list[dict] | None = None,
):
    wl = wl_count if wl_count is not None else whitelist_count()
    slot_bar = _slot_bar(wl, MAX_WHITELIST)

    # Discord identity
    if discord_member:
        discord_tag = f"@{discord_member.name}"
        discord_id  = discord_member.id
    elif discord_user_id:
        discord_tag = "Unknown"
        discord_id  = discord_user_id
    else:
        discord_tag = "Unknown"
        discord_id  = None

    # Roblox identity
    avatar_url = None
    if roblox_info:
        rbx_username = roblox_info.get("roblox_username", "Unknown")
        rbx_id       = roblox_info.get("roblox_id", "Unknown")
        rbx_display  = roblox_info.get("roblox_display_name", rbx_username)
        rbx_created  = roblox_info.get("roblox_created", "Unknown")
        rbx_desc     = roblox_info.get("roblox_description", "")
        rbx_banned   = roblox_info.get("roblox_banned", False)

        # Fetch avatar
        if rbx_id and rbx_id != "Unknown":
            try:
                avatar_url = roblox_avatar_url(int(rbx_id))
            except Exception:
                pass
    else:
        rbx_username = "Not linked"
        rbx_id       = "Unknown"
        rbx_display  = "Unknown"
        rbx_created  = "Unknown"
        rbx_desc     = ""
        rbx_banned   = False

    fields = [
        # Row 1 — Roblox identity
        {"name": "Roblox Username", "value": rbx_username,              "inline": True},
        {"name": "Display Name",    "value": rbx_display,               "inline": True},
        {"name": "Roblox ID",       "value": f"`{rbx_id}`",             "inline": True},
        # Row 2 — account details
        {"name": "Account Created", "value": rbx_created,               "inline": True},
        {"name": "Banned",          "value": "Yes" if rbx_banned else "No", "inline": True},
        # Row 3 — Discord
        {"name": "Discord Tag",     "value": discord_tag,               "inline": True},
        {"name": "Discord ID",      "value": f"`{discord_id}`" if discord_id else "Unknown", "inline": True},
        # Row 4 — whitelist slot
        {"name": "Whitelist Slot",  "value": slot_bar,                  "inline": False},
        {"name": "Status",          "value": f"WHITELISTED {wl}/{MAX_WHITELIST}", "inline": True},
    ]

    if rbx_desc:
        fields.append({"name": "Roblox Description", "value": rbx_desc[:1024], "inline": False})

    if extra_fields:
        fields.extend(extra_fields)

    if action_by:
        fields.append({"name": "Action by", "value": f"{action_by.display_name} (`{action_by.id}`)", "inline": True})

    fields.append({
        "name": "Manage Whitelist",
        "value": (
            "`!whitelist add @user RobloxUsername` — add to whitelist\n"
            "`!whitelist remove @user` — remove from whitelist\n"
            "`!whitelist list` — view all slots\n"
            "`!whitelist kick @user` — kick + remove\n"
            "`!wlsync` — sync roles to Firebase\n"
            "`!wlban <id>` / `!wlunban <id>` — ban/unban by Discord ID"
        ),
        "inline": False,
    })

    embed = {
        "title": title,
        "color": color,
        "fields": fields,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "footer": {"text": f"Whitelist Bot  |  {_now_utc()}"},
    }
    if description:
        embed["description"] = description
    if avatar_url:
        embed["thumbnail"] = {"url": avatar_url}

    try:
        r = requests.post(
            WEBHOOK_URL,
            json={"embeds": [embed], "username": "Whitelist Bot"},
            timeout=10,
        )
        r.raise_for_status()
    except Exception as e:
        print(f"Webhook send failed: {e}")

# ── Bot setup ─────────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.members         = True
intents.guilds          = True
intents.messages        = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# ── Guards ────────────────────────────────────────────────────────────────────

def is_owner():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or ctx.guild.id != GUILD_ID:
            return False
        return ctx.author.id == ctx.guild.owner_id
    return commands.check(predicate)

# ── Server helpers ────────────────────────────────────────────────────────────

async def update_whitelist_category(guild: discord.Guild):
    count  = whitelist_count()
    target = f"WHITELISTED {count}/{MAX_WHITELIST}"
    for cat in guild.categories:
        if cat.name.upper().startswith("WHITELISTED"):
            try:
                await cat.edit(name=target)
            except discord.Forbidden:
                pass
            return
    try:
        await guild.create_category(target)
    except discord.Forbidden:
        pass

async def get_or_create_agent_role(guild: discord.Guild) -> discord.Role:
    role = discord.utils.get(guild.roles, name=AGENT_ROLE_NAME)
    if role is None:
        role = await guild.create_role(name=AGENT_ROLE_NAME, reason="Auto-created by whitelist bot")
    return role

# ── Events ────────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    if bot.get_guild(GUILD_ID) is None:
        print(f"WARNING: Bot is not in guild {GUILD_ID}")

@bot.event
async def on_member_join(member: discord.Member):
    if member.guild.id != GUILD_ID or member.bot:
        return

    wl = get_whitelist()

    if str(member.id) in wl:
        role = await get_or_create_agent_role(member.guild)
        try:
            await member.add_roles(role, reason="Whitelisted member joined")
        except discord.Forbidden:
            pass

        send_webhook_embed(
            title="Member Joined — Whitelisted",
            color=COLOR_JOIN,
            discord_member=member,
            roblox_info=wl[str(member.id)],
            description="Member is on the whitelist. Agent role assigned.",
            wl_count=len(wl),
        )
        return

    # Not whitelisted
    if len(wl) >= MAX_WHITELIST:
        send_webhook_embed(
            title="Join Attempt — Server Full — Banned",
            color=COLOR_BAN,
            discord_member=member,
            description=f"Server is at capacity ({MAX_WHITELIST}/{MAX_WHITELIST}). Not whitelisted. Banned.",
            wl_count=len(wl),
        )
        try:
            await member.ban(
                reason=f"Server full ({MAX_WHITELIST}/{MAX_WHITELIST}). Not whitelisted.",
                delete_message_days=0,
            )
        except discord.Forbidden:
            try:
                await member.kick(reason="Server full. Not whitelisted.")
            except discord.Forbidden:
                pass
    else:
        send_webhook_embed(
            title="Join Attempt — Not Whitelisted — Kicked",
            color=COLOR_BAN,
            discord_member=member,
            description="Member joined but is not on the whitelist. Kicked.",
            wl_count=len(wl),
        )
        try:
            await member.kick(reason="Not whitelisted.")
        except discord.Forbidden:
            pass

@bot.event
async def on_member_remove(member: discord.Member):
    if member.guild.id != GUILD_ID:
        return
    wl = get_whitelist()
    if str(member.id) in wl:
        entry = wl.pop(str(member.id))
        set_whitelist(wl)
        await update_whitelist_category(member.guild)
        send_webhook_embed(
            title="Member Left — Auto-Removed from Whitelist",
            color=COLOR_REMOVE,
            discord_member=member,
            roblox_info=entry,
            description="Member left the server. Whitelist slot freed.",
            wl_count=len(wl),
        )

# ── Commands ──────────────────────────────────────────────────────────────────

@bot.command(name="whitelist")
@is_owner()
async def whitelist_cmd(ctx: commands.Context, action: str = None, member: discord.Member = None, roblox_username: str = None):
    """
    !whitelist add @user RobloxUsername  — whitelist a member and link their Roblox account
    !whitelist remove @user             — remove from whitelist
    !whitelist list                     — show all slots
    !whitelist kick @user               — kick + remove
    """
    if ctx.guild.id != GUILD_ID:
        return

    if action is None:
        await ctx.send(
            "Usage:\n"
            "  `!whitelist add @user RobloxUsername` — whitelist a member\n"
            "  `!whitelist remove @user` — remove from whitelist\n"
            "  `!whitelist list` — view all slots\n"
            "  `!whitelist kick @user` — kick + remove"
        )
        return

    action = action.lower()

    # ── LIST ─────────────────────────────────────────────────────────────────
    if action == "list":
        wl = get_whitelist()
        if not wl:
            await ctx.send("Whitelist is empty.")
            send_webhook_embed(
                title="Whitelist — Current State",
                color=COLOR_INFO,
                description="Whitelist is currently empty.",
                wl_count=0,
            )
            return

        lines = []
        for i, (uid, entry) in enumerate(wl.items()):
            rbx  = entry.get("roblox_username", "Unknown") if isinstance(entry, dict) else entry
            disc = entry.get("discord_name", uid)           if isinstance(entry, dict) else uid
            lines.append(f"{i+1}. {rbx} — {disc} (ID: {uid})")

        await ctx.send(f"Whitelist [{len(wl)}/{MAX_WHITELIST}]:\n" + "\n".join(lines))

        send_webhook_embed(
            title="Whitelist — Current State",
            color=COLOR_INFO,
            description="\n".join(lines),
            wl_count=len(wl),
            extra_fields=[{"name": "Requested by", "value": ctx.author.display_name, "inline": True}],
        )
        return

    # ── ADD / REMOVE / KICK need a member mention ─────────────────────────────
    if member is None:
        await ctx.send("You must @mention a member. Example: `!whitelist add @User LordNimzis`")
        return

    if member.bot:
        await ctx.send("Cannot whitelist a bot.")
        return

    # ── ADD ──────────────────────────────────────────────────────────────────
    if action == "add":
        if roblox_username is None:
            await ctx.send(
                "You must provide their Roblox username.\n"
                "Example: `!whitelist add @User LordNimzis`"
            )
            return

        wl = get_whitelist()
        if str(member.id) in wl:
            await ctx.send(f"{member} is already whitelisted.")
            return
        if len(wl) >= MAX_WHITELIST:
            await ctx.send(f"Whitelist is full ({MAX_WHITELIST}/{MAX_WHITELIST}). Remove someone first.")
            return

        # Look up Roblox account
        await ctx.send(f"Looking up Roblox account `{roblox_username}`...")
        rbx = roblox_lookup(roblox_username)

        if rbx is None:
            await ctx.send(
                f"Could not find a Roblox account with the username `{roblox_username}`. "
                "Check the spelling and try again."
            )
            return

        # Build Firebase entry
        entry = {
            "discord_name":          str(member),
            "roblox_username":       rbx["name"],
            "roblox_id":             rbx["id"],
            "roblox_display_name":   rbx["displayName"],
            "roblox_created":        fmt_roblox_created(rbx.get("created", "")),
            "roblox_description":    rbx.get("description", "")[:500],
            "roblox_banned":         rbx.get("isBanned", False),
        }
        wl[str(member.id)] = entry
        set_whitelist(wl)

        role = await get_or_create_agent_role(ctx.guild)
        try:
            await member.add_roles(role, reason=f"Whitelisted by {ctx.author}")
        except discord.Forbidden:
            await ctx.send(f"Could not assign role to {member} — missing permissions.")

        await update_whitelist_category(ctx.guild)

        send_webhook_embed(
            title="Whitelist — Member Added",
            color=COLOR_ADD,
            discord_member=member,
            roblox_info=entry,
            description=f"Roblox account `{rbx['name']}` linked and whitelisted. Agent role assigned.",
            action_by=ctx.author,
            wl_count=len(wl),
        )
        await ctx.send(
            f"{member} added to the whitelist.\n"
            f"Roblox: {rbx['name']} (ID: {rbx['id']}) [{len(wl)}/{MAX_WHITELIST}]"
        )

    # ── REMOVE ───────────────────────────────────────────────────────────────
    elif action == "remove":
        wl = get_whitelist()
        if str(member.id) not in wl:
            await ctx.send(f"{member} is not in the whitelist.")
            return

        entry = wl.pop(str(member.id))
        set_whitelist(wl)

        role = discord.utils.get(ctx.guild.roles, name=AGENT_ROLE_NAME)
        if role and role in member.roles:
            try:
                await member.remove_roles(role, reason=f"Removed from whitelist by {ctx.author}")
            except discord.Forbidden:
                await ctx.send(f"Could not remove role from {member} — missing permissions.")

        await update_whitelist_category(ctx.guild)

        send_webhook_embed(
            title="Whitelist — Member Removed",
            color=COLOR_REMOVE,
            discord_member=member,
            roblox_info=entry if isinstance(entry, dict) else None,
            description="Member removed from the whitelist. Agent role stripped.",
            action_by=ctx.author,
            wl_count=len(wl),
        )
        rbx_name = entry.get("roblox_username", "?") if isinstance(entry, dict) else "?"
        await ctx.send(f"{member} ({rbx_name}) removed from the whitelist. [{len(wl)}/{MAX_WHITELIST}]")

    # ── KICK ─────────────────────────────────────────────────────────────────
    elif action == "kick":
        wl = get_whitelist()
        was_listed = str(member.id) in wl
        entry = wl.pop(str(member.id), {}) if was_listed else {}
        if was_listed:
            set_whitelist(wl)

        role = discord.utils.get(ctx.guild.roles, name=AGENT_ROLE_NAME)
        if role and role in member.roles:
            try:
                await member.remove_roles(role, reason=f"Kicked by {ctx.author}")
            except discord.Forbidden:
                pass

        try:
            await member.kick(reason=f"Kicked by {ctx.author}")
        except discord.Forbidden:
            await ctx.send(f"Could not kick {member} — missing permissions.")
            return

        await update_whitelist_category(ctx.guild)

        send_webhook_embed(
            title="Whitelist — Member Kicked",
            color=COLOR_BAN,
            discord_member=member,
            roblox_info=entry if isinstance(entry, dict) and entry else None,
            description=(
                "Member kicked."
                + (" Removed from whitelist." if was_listed else " (was not whitelisted)")
            ),
            action_by=ctx.author,
            wl_count=len(wl),
        )
        rbx_name = entry.get("roblox_username", "?") if isinstance(entry, dict) else "?"
        await ctx.send(f"{member} ({rbx_name}) kicked. [{len(wl)}/{MAX_WHITELIST}]")

    else:
        await ctx.send(f"Unknown action `{action}`. Use: add / remove / list / kick")


@bot.command(name="wlsync")
@is_owner()
async def wlsync(ctx: commands.Context):
    if ctx.guild.id != GUILD_ID:
        return

    wl   = get_whitelist()
    role = await get_or_create_agent_role(ctx.guild)
    added = removed = 0

    for m in ctx.guild.members:
        if m.bot:
            continue
        has_role    = role in m.roles
        whitelisted = str(m.id) in wl
        if whitelisted and not has_role:
            try:
                await m.add_roles(role, reason="wlsync")
                added += 1
            except discord.Forbidden:
                pass
        elif not whitelisted and has_role:
            try:
                await m.remove_roles(role, reason="wlsync")
                removed += 1
            except discord.Forbidden:
                pass

    await update_whitelist_category(ctx.guild)

    send_webhook_embed(
        title="Whitelist — Sync Complete",
        color=COLOR_SYNC,
        description=f"Role sync done. Agent role added to {added} member(s), removed from {removed} member(s).",
        action_by=ctx.author,
        wl_count=len(wl),
    )
    await ctx.send(f"Sync complete. +{added} / -{removed} role changes. [{len(wl)}/{MAX_WHITELIST}]")


@bot.command(name="wlban")
@is_owner()
async def wlban(ctx: commands.Context, user_id: int = None):
    if ctx.guild.id != GUILD_ID:
        return
    if user_id is None:
        await ctx.send("Usage: `!wlban <discord_user_id>`")
        return
    try:
        await ctx.guild.ban(discord.Object(id=user_id), reason=f"Banned by {ctx.author}", delete_message_days=0)
        send_webhook_embed(
            title="Manual Ban",
            color=COLOR_BAN,
            discord_user_id=user_id,
            description=f"Discord ID `{user_id}` manually banned.",
            action_by=ctx.author,
        )
        await ctx.send(f"Discord ID `{user_id}` banned.")
    except discord.Forbidden:
        await ctx.send("Missing permissions to ban.")
    except discord.NotFound:
        await ctx.send("User not found.")


@bot.command(name="wlunban")
@is_owner()
async def wlunban(ctx: commands.Context, user_id: int = None):
    if ctx.guild.id != GUILD_ID:
        return
    if user_id is None:
        await ctx.send("Usage: `!wlunban <discord_user_id>`")
        return
    try:
        await ctx.guild.unban(discord.Object(id=user_id), reason=f"Unbanned by {ctx.author}")
        send_webhook_embed(
            title="Manual Unban",
            color=COLOR_ADD,
            discord_user_id=user_id,
            description=f"Discord ID `{user_id}` unbanned. They can now rejoin.",
            action_by=ctx.author,
        )
        await ctx.send(f"Discord ID `{user_id}` unbanned.")
    except discord.Forbidden:
        await ctx.send("Missing permissions to unban.")
    except discord.NotFound:
        await ctx.send("That user is not banned.")


@bot.command(name="rblx")
@is_owner()
async def rblx_lookup_cmd(ctx: commands.Context, roblox_username: str = None):
    """
    !rblx RobloxUsername — look up a Roblox account and post their profile card to the webhook.
    """
    if ctx.guild.id != GUILD_ID:
        return
    if roblox_username is None:
        await ctx.send("Usage: `!rblx RobloxUsername`")
        return

    await ctx.send(f"Looking up `{roblox_username}`...")
    rbx = roblox_lookup(roblox_username)
    if rbx is None:
        await ctx.send(f"No Roblox account found with username `{roblox_username}`.")
        return

    entry = {
        "roblox_username":     rbx["name"],
        "roblox_id":           rbx["id"],
        "roblox_display_name": rbx["displayName"],
        "roblox_created":      fmt_roblox_created(rbx.get("created", "")),
        "roblox_description":  rbx.get("description", "")[:500],
        "roblox_banned":       rbx.get("isBanned", False),
    }

    wl  = get_whitelist()
    wl_count = len(wl)

    # Check if this Roblox account is already whitelisted
    linked_discord = None
    for uid, e in wl.items():
        if isinstance(e, dict) and e.get("roblox_id") == rbx["id"]:
            linked_discord = uid
            break

    extra = []
    if linked_discord:
        extra.append({"name": "Whitelisted", "value": f"Yes (Discord ID: `{linked_discord}`)", "inline": True})
    else:
        extra.append({"name": "Whitelisted", "value": "No", "inline": True})

    send_webhook_embed(
        title=f"Roblox Profile — {rbx['name']}",
        color=COLOR_INFO,
        roblox_info=entry,
        description=None,
        action_by=ctx.author,
        wl_count=wl_count,
        extra_fields=extra,
    )
    await ctx.send(f"Profile card for `{rbx['name']}` sent to the webhook.")


@bot.command(name="help")
@is_owner()
async def help_cmd(ctx: commands.Context):
    if ctx.guild.id != GUILD_ID:
        return
    await ctx.send(
        "Commands (owner only):\n\n"
        "  `!whitelist add @user RobloxUsername` — whitelist a member and link their Roblox account\n"
        "  `!whitelist remove @user`             — remove from whitelist, strip Agent role\n"
        "  `!whitelist list`                     — show all whitelist slots\n"
        "  `!whitelist kick @user`               — kick + remove from whitelist\n"
        "  `!wlsync`                             — re-sync roles and category to Firebase\n"
        "  `!wlban <discord_id>`                 — ban a user by Discord ID\n"
        "  `!wlunban <discord_id>`               — unban a user by Discord ID\n"
        "  `!rblx RobloxUsername`                — look up a Roblox account and post their profile card\n"
        "  `!help`                               — show this message\n\n"
        f"Max whitelist size: {MAX_WHITELIST}\n"
        "Non-whitelisted members who join when full are banned.\n"
        "Non-whitelisted members who join when slots are open are kicked.\n"
        "Members who leave are automatically removed from the whitelist."
    )

# ── Error handler ─────────────────────────────────────────────────────────────

@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CheckFailure):
        return
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"Missing argument: `{error.param.name}`. Use `!help` for usage.")
        return
    if isinstance(error, commands.MemberNotFound):
        await ctx.send("Member not found. Make sure they are in the server and you @mentioned them.")
        return
    if isinstance(error, commands.BadArgument):
        await ctx.send(f"Bad argument: {error}")
        return
    print(f"Unhandled error in {ctx.command}: {error}")
    raise error

# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    bot.run(os.environ["DISCORD_TOKEN"])
