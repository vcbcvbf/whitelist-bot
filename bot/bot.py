import os
import discord
from discord.ext import commands
import requests
import json
from datetime import datetime, timezone

# ── Configuration ─────────────────────────────────────────────────────────────

GUILD_ID        = 1525817725715218582
FIREBASE_URL    = os.environ["FIREBASE_URL"]
FIREBASE_SECRET = os.environ.get("FIREBASE_SECRET", "")
WEBHOOK_URL     = os.environ["WEBHOOK_URL"]
MAX_WHITELIST   = 6
AGENT_ROLE_NAME = "Agent"

# Embed colors
COLOR_ADD    = 0x57F287   # green
COLOR_REMOVE = 0xED4245   # red
COLOR_BAN    = 0xED4245   # red
COLOR_JOIN   = 0x5865F2   # blurple
COLOR_SYNC   = 0xFEE75C   # yellow
COLOR_INFO   = 0x2B2D31   # dark

# ── Firebase helpers ──────────────────────────────────────────────────────────

def _fb_params():
    if FIREBASE_SECRET:
        return {"auth": FIREBASE_SECRET}
    return {}

def fb_get(path: str):
    r = requests.get(
        f"{FIREBASE_URL}/{path}.json",
        params=_fb_params(),
        timeout=10
    )
    r.raise_for_status()
    return r.json()

def fb_set(path: str, data):
    r = requests.put(
        f"{FIREBASE_URL}/{path}.json",
        json=data,
        headers={"Content-Type": "application/json"},
        params=_fb_params(),
        timeout=10
    )
    r.raise_for_status()
    return r.json()

def fb_delete(path: str):
    r = requests.delete(
        f"{FIREBASE_URL}/{path}.json",
        params=_fb_params(),
        timeout=10
    )
    r.raise_for_status()

# ── Whitelist helpers ─────────────────────────────────────────────────────────

def get_whitelist() -> dict:
    data = fb_get("whitelist")
    if not data or not isinstance(data, dict):
        return {}
    return data

def set_whitelist(wl: dict):
    fb_set("whitelist", wl)

def whitelist_count() -> int:
    return len(get_whitelist())

def is_whitelisted(user_id: int) -> bool:
    return str(user_id) in get_whitelist()

# ── Webhook embed sender ──────────────────────────────────────────────────────

def _slot_bar(count: int, max_count: int) -> str:
    filled = "[=]" * count
    empty  = "[ ]" * (max_count - count)
    return filled + empty

def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def send_webhook_embed(
    *,
    title: str,
    color: int,
    member: discord.Member | discord.User | None = None,
    user_id: int | None = None,
    description: str | None = None,
    extra_fields: list[dict] | None = None,
    action_by: discord.Member | None = None,
    wl_count: int | None = None,
):
    """
    Posts a rich profile-style embed to the management webhook.
    member  — Discord member/user object (used for avatar, name, timestamps)
    user_id — fallback when member is not available
    """
    wl = wl_count if wl_count is not None else whitelist_count()

    # Build author line
    if member:
        display = f"{member.display_name}"
        tag     = f"@{member.name}"
        avatar  = str(member.display_avatar.url)
        uid     = member.id
        created = member.created_at.strftime("%B %d, %Y")
    else:
        display = "Unknown User"
        tag     = f"ID: {user_id}"
        avatar  = None
        uid     = user_id
        created = "Unknown"

    # Slot indicator
    slot_bar   = _slot_bar(wl, MAX_WHITELIST)
    slot_label = f"WHITELISTED {wl}/{MAX_WHITELIST}"

    # Core profile fields (mirroring the card layout in the reference image)
    fields = [
        {"name": "User", "value": f"**{display}** ({tag})", "inline": True},
        {"name": "User ID", "value": f"`{uid}`",             "inline": True},
        {"name": "Account Created", "value": created,        "inline": True},
        {"name": "Whitelist Slot",  "value": slot_bar,       "inline": False},
        {"name": "Status",          "value": slot_label,     "inline": True},
    ]

    if extra_fields:
        fields.extend(extra_fields)

    if action_by:
        fields.append({"name": "Action by", "value": f"{action_by.display_name} (`{action_by.id}`)", "inline": True})

    # Management commands footer section
    manage_text = (
        "`!whitelist add @user` — add to whitelist\n"
        "`!whitelist remove @user` — remove from whitelist\n"
        "`!whitelist list` — view all slots\n"
        "`!whitelist kick @user` — kick + remove\n"
        "`!wlsync` — sync roles to Firebase\n"
        "`!wlban <id>` / `!wlunban <id>` — ban/unban by ID"
    )
    fields.append({"name": "Manage Whitelist", "value": manage_text, "inline": False})

    embed = {
        "title": title,
        "color": color,
        "fields": fields,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "footer": {"text": f"Whitelist Bot  |  {_timestamp()}"},
    }

    if description:
        embed["description"] = description

    if avatar:
        embed["thumbnail"] = {"url": avatar}

    payload = {"embeds": [embed], "username": "Whitelist Bot"}

    try:
        r = requests.post(WEBHOOK_URL, json=payload, timeout=10)
        r.raise_for_status()
    except Exception as e:
        print(f"Webhook send failed: {e}")

# ── Bot setup ─────────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.members        = True
intents.guilds         = True
intents.messages       = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# ── Guards ────────────────────────────────────────────────────────────────────

def is_owner():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or ctx.guild.id != GUILD_ID:
            return False
        return ctx.author.id == ctx.guild.owner_id
    return commands.check(predicate)

# ── Helpers ───────────────────────────────────────────────────────────────────

async def update_whitelist_category(guild: discord.Guild):
    count = whitelist_count()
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
    guild = bot.get_guild(GUILD_ID)
    if guild is None:
        print(f"WARNING: Bot is not in guild {GUILD_ID}")

@bot.event
async def on_member_join(member: discord.Member):
    if member.guild.id != GUILD_ID:
        return
    if member.bot:
        return

    wl = get_whitelist()

    if str(member.id) in wl:
        # Whitelisted — assign role
        role = await get_or_create_agent_role(member.guild)
        try:
            await member.add_roles(role, reason="Whitelisted member joined")
        except discord.Forbidden:
            pass

        send_webhook_embed(
            title="Member Joined — Whitelisted",
            color=COLOR_JOIN,
            member=member,
            description="Member is on the whitelist. Agent role assigned.",
            wl_count=len(wl),
        )
        return

    # Not whitelisted
    if len(wl) >= MAX_WHITELIST:
        send_webhook_embed(
            title="Join Attempt — Server Full — Banned",
            color=COLOR_BAN,
            member=member,
            description=(
                f"Server is at capacity ({MAX_WHITELIST}/{MAX_WHITELIST}). "
                "Member was not whitelisted and has been banned."
            ),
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
        # Server has space but member is not whitelisted
        send_webhook_embed(
            title="Join Attempt — Not Whitelisted",
            color=COLOR_BAN,
            member=member,
            description="Member joined but is not on the whitelist. They were kicked.",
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
        del wl[str(member.id)]
        set_whitelist(wl)
        await update_whitelist_category(member.guild)
        send_webhook_embed(
            title="Member Left — Auto-Removed from Whitelist",
            color=COLOR_REMOVE,
            member=member,
            description="Member left the server. Their whitelist slot has been freed.",
            wl_count=len(wl),
        )

# ── Commands ──────────────────────────────────────────────────────────────────

@bot.command(name="whitelist")
@is_owner()
async def whitelist_cmd(ctx: commands.Context, action: str = None, member: discord.Member = None):
    if ctx.guild.id != GUILD_ID:
        return

    if action is None:
        await ctx.send(
            "Usage:\n"
            "  `!whitelist add @user`\n"
            "  `!whitelist remove @user`\n"
            "  `!whitelist list`\n"
            "  `!whitelist kick @user`"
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

        lines = [f"{i+1}. {name} (ID: {uid})" for i, (uid, name) in enumerate(wl.items())]
        reply = f"Whitelist [{len(wl)}/{MAX_WHITELIST}]:\n" + "\n".join(lines)
        await ctx.send(reply)

        member_lines = "\n".join(
            [f"`{uid}` — {name}" for uid, name in wl.items()]
        )
        send_webhook_embed(
            title="Whitelist — Current State",
            color=COLOR_INFO,
            description=member_lines or "Empty",
            wl_count=len(wl),
            extra_fields=[{"name": "Requested by", "value": ctx.author.display_name, "inline": True}],
        )
        return

    # ── REQUIRE MEMBER FOR OTHER ACTIONS ─────────────────────────────────────
    if member is None:
        await ctx.send("You must @mention a member. Example: `!whitelist add @User`")
        return

    if member.bot:
        await ctx.send("Cannot whitelist a bot.")
        return

    # ── ADD ──────────────────────────────────────────────────────────────────
    if action == "add":
        wl = get_whitelist()
        if str(member.id) in wl:
            await ctx.send(f"{member} is already whitelisted.")
            return
        if len(wl) >= MAX_WHITELIST:
            await ctx.send(f"Whitelist is full ({MAX_WHITELIST}/{MAX_WHITELIST}). Remove someone first.")
            return

        wl[str(member.id)] = str(member)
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
            member=member,
            description="Member has been added to the whitelist and given the Agent role.",
            action_by=ctx.author,
            wl_count=len(wl),
            extra_fields=[{"name": "Role Assigned", "value": AGENT_ROLE_NAME, "inline": True}],
        )
        await ctx.send(f"{member} added to the whitelist. [{len(wl)}/{MAX_WHITELIST}]")

    # ── REMOVE ───────────────────────────────────────────────────────────────
    elif action == "remove":
        wl = get_whitelist()
        if str(member.id) not in wl:
            await ctx.send(f"{member} is not in the whitelist.")
            return

        del wl[str(member.id)]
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
            member=member,
            description="Member has been removed from the whitelist. Agent role stripped.",
            action_by=ctx.author,
            wl_count=len(wl),
        )
        await ctx.send(f"{member} removed from the whitelist. [{len(wl)}/{MAX_WHITELIST}]")

    # ── KICK ─────────────────────────────────────────────────────────────────
    elif action == "kick":
        wl = get_whitelist()
        was_whitelisted = str(member.id) in wl
        if was_whitelisted:
            del wl[str(member.id)]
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
            member=member,
            description=(
                "Member has been kicked from the server"
                + (" and removed from the whitelist." if was_whitelisted else " (was not whitelisted).")
            ),
            action_by=ctx.author,
            wl_count=len(wl),
        )
        await ctx.send(f"{member} kicked. [{len(wl)}/{MAX_WHITELIST}]")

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
        description=(
            f"Role sync finished.\n"
            f"Agent role added to {added} member(s).\n"
            f"Agent role removed from {removed} member(s)."
        ),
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
        await ctx.send("Usage: `!wlban <user_id>`")
        return
    try:
        await ctx.guild.ban(
            discord.Object(id=user_id),
            reason=f"Banned by {ctx.author}",
            delete_message_days=0,
        )
        send_webhook_embed(
            title="Manual Ban",
            color=COLOR_BAN,
            user_id=user_id,
            description=f"User ID `{user_id}` has been manually banned.",
            action_by=ctx.author,
        )
        await ctx.send(f"User ID `{user_id}` banned.")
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
        await ctx.send("Usage: `!wlunban <user_id>`")
        return
    try:
        await ctx.guild.unban(
            discord.Object(id=user_id),
            reason=f"Unbanned by {ctx.author}",
        )
        send_webhook_embed(
            title="Manual Unban",
            color=COLOR_ADD,
            user_id=user_id,
            description=f"User ID `{user_id}` has been unbanned and can now rejoin.",
            action_by=ctx.author,
        )
        await ctx.send(f"User ID `{user_id}` unbanned.")
    except discord.Forbidden:
        await ctx.send("Missing permissions to unban.")
    except discord.NotFound:
        await ctx.send("That user is not banned.")


@bot.command(name="help")
@is_owner()
async def help_cmd(ctx: commands.Context):
    if ctx.guild.id != GUILD_ID:
        return
    await ctx.send(
        "Commands (owner only):\n\n"
        "  `!whitelist add @user`     — whitelist a member, give Agent role\n"
        "  `!whitelist remove @user`  — remove from whitelist, strip Agent role\n"
        "  `!whitelist list`          — show current whitelist and slot count\n"
        "  `!whitelist kick @user`    — kick + remove from whitelist\n"
        "  `!wlsync`                  — re-sync roles and category to Firebase\n"
        "  `!wlban <user_id>`         — ban a user by ID\n"
        "  `!wlunban <user_id>`       — unban a user by ID\n"
        "  `!help`                    — show this message\n\n"
        f"Max whitelist size: {MAX_WHITELIST}\n"
        "Non-whitelisted members who join when full are banned automatically.\n"
        "Members who leave are removed from the whitelist automatically."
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
