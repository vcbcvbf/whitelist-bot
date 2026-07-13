import os
import discord
from discord.ext import commands
import requests
import json

# ── Configuration ────────────────────────────────────────────────────────────

GUILD_ID        = 1525817725715218582
FIREBASE_URL    = os.environ["FIREBASE_URL"]          # full URL, no trailing slash
FIREBASE_SECRET = os.environ.get("FIREBASE_SECRET", "") # optional DB secret for auth
MAX_WHITELIST   = 6
AGENT_ROLE_NAME = "Agent"

# ── Firebase helpers ──────────────────────────────────────────────────────────

def _fb_headers():
    return {"Content-Type": "application/json"}

def _fb_params():
    if FIREBASE_SECRET:
        return {"auth": FIREBASE_SECRET}
    return {}

def fb_get(path: str):
    url = f"{FIREBASE_URL}/{path}.json"
    r = requests.get(url, params=_fb_params(), timeout=10)
    r.raise_for_status()
    return r.json()

def fb_set(path: str, data):
    url = f"{FIREBASE_URL}/{path}.json"
    r = requests.put(url, json=data, headers=_fb_headers(), params=_fb_params(), timeout=10)
    r.raise_for_status()
    return r.json()

def fb_patch(path: str, data):
    url = f"{FIREBASE_URL}/{path}.json"
    r = requests.patch(url, json=data, headers=_fb_headers(), params=_fb_params(), timeout=10)
    r.raise_for_status()
    return r.json()

def fb_delete(path: str):
    url = f"{FIREBASE_URL}/{path}.json"
    r = requests.delete(url, params=_fb_params(), timeout=10)
    r.raise_for_status()

# ── Whitelist helpers ─────────────────────────────────────────────────────────

def get_whitelist() -> dict:
    """Return whitelist dict keyed by Discord user ID (str) → username."""
    data = fb_get("whitelist")
    if not data or not isinstance(data, dict):
        return {}
    return data

def set_whitelist(wl: dict):
    fb_set("whitelist", wl)

def whitelist_count() -> int:
    return len(get_whitelist())

def is_whitelisted(user_id: int) -> bool:
    wl = get_whitelist()
    return str(user_id) in wl

# ── Bot setup ─────────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.members  = True
intents.guilds   = True
intents.messages = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# ── Guards ────────────────────────────────────────────────────────────────────

def is_owner():
    """Command check: only the guild owner may use the bot."""
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or ctx.guild.id != GUILD_ID:
            return False
        return ctx.author.id == ctx.guild.owner_id
    return commands.check(predicate)

# ── Category update ───────────────────────────────────────────────────────────

async def update_whitelist_category(guild: discord.Guild):
    count = whitelist_count()
    target_name = f"WHITELISTED {count}/{MAX_WHITELIST}"
    for category in guild.categories:
        if category.name.upper().startswith("WHITELISTED"):
            try:
                await category.edit(name=target_name)
            except discord.Forbidden:
                pass
            return
    # Category does not exist yet — create it
    try:
        await guild.create_category(target_name)
    except discord.Forbidden:
        pass

# ── Agent role helper ─────────────────────────────────────────────────────────

async def get_or_create_agent_role(guild: discord.Guild) -> discord.Role:
    role = discord.utils.get(guild.roles, name=AGENT_ROLE_NAME)
    if role is None:
        role = await guild.create_role(
            name=AGENT_ROLE_NAME,
            reason="Auto-created by whitelist bot",
        )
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
    count = len(wl)

    if str(member.id) in wl:
        # Whitelisted — assign role
        role = await get_or_create_agent_role(member.guild)
        try:
            await member.add_roles(role, reason="Whitelisted member joined")
        except discord.Forbidden:
            pass
        return

    # Not whitelisted
    if count >= MAX_WHITELIST:
        # Server is full — ban them so they cannot rejoin until invited
        try:
            await member.ban(
                reason=f"Server is full ({MAX_WHITELIST}/{MAX_WHITELIST} whitelisted). Rejoin when a slot opens.",
                delete_message_days=0,
            )
        except discord.Forbidden:
            try:
                await member.kick(reason="Server full. Not whitelisted.")
            except discord.Forbidden:
                pass

@bot.event
async def on_member_remove(member: discord.Member):
    if member.guild.id != GUILD_ID:
        return
    # If they leave on their own, remove from whitelist automatically
    # so a slot opens up (only if they were whitelisted)
    wl = get_whitelist()
    if str(member.id) in wl:
        del wl[str(member.id)]
        set_whitelist(wl)
        await update_whitelist_category(member.guild)
        print(f"Auto-removed {member} from whitelist after they left the server.")

# ── Commands ──────────────────────────────────────────────────────────────────

@bot.command(name="whitelist")
@is_owner()
async def whitelist_cmd(ctx: commands.Context, action: str = None, member: discord.Member = None):
    """
    !whitelist add @user     — add a member to the whitelist
    !whitelist remove @user  — remove a member from the whitelist
    !whitelist list          — show current whitelist
    !whitelist kick @user    — kick a member and remove from whitelist
    """
    if ctx.guild.id != GUILD_ID:
        return

    if action is None:
        await ctx.send(
            "Usage:\n"
            "  `!whitelist add @user` — whitelist a member\n"
            "  `!whitelist remove @user` — remove from whitelist\n"
            "  `!whitelist list` — show whitelist\n"
            "  `!whitelist kick @user` — kick and remove from whitelist"
        )
        return

    action = action.lower()

    # ── LIST ─────────────────────────────────────────────────────────────────
    if action == "list":
        wl = get_whitelist()
        if not wl:
            await ctx.send("Whitelist is empty.")
            return
        lines = [f"{i+1}. {name} (ID: {uid})" for i, (uid, name) in enumerate(wl.items())]
        await ctx.send(f"Whitelist [{len(wl)}/{MAX_WHITELIST}]:\n" + "\n".join(lines))
        return

    # ── ADD / REMOVE / KICK — require a member mention ────────────────────────
    if member is None:
        await ctx.send("You must mention a member. Example: `!whitelist add @User`")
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
            await ctx.send(
                f"Whitelist is full ({MAX_WHITELIST}/{MAX_WHITELIST}). "
                "Remove someone first."
            )
            return

        # Add to Firebase
        wl[str(member.id)] = str(member)
        set_whitelist(wl)

        # Give role
        role = await get_or_create_agent_role(ctx.guild)
        try:
            await member.add_roles(role, reason=f"Whitelisted by {ctx.author}")
        except discord.Forbidden:
            await ctx.send(f"Could not assign role to {member} (missing permissions).")

        await update_whitelist_category(ctx.guild)
        await ctx.send(f"{member} has been added to the whitelist and given the Agent role. [{len(wl)}/{MAX_WHITELIST}]")

    # ── REMOVE ───────────────────────────────────────────────────────────────
    elif action == "remove":
        wl = get_whitelist()
        if str(member.id) not in wl:
            await ctx.send(f"{member} is not in the whitelist.")
            return

        del wl[str(member.id)]
        set_whitelist(wl)

        # Remove role
        role = discord.utils.get(ctx.guild.roles, name=AGENT_ROLE_NAME)
        if role and role in member.roles:
            try:
                await member.remove_roles(role, reason=f"Removed from whitelist by {ctx.author}")
            except discord.Forbidden:
                await ctx.send(f"Could not remove role from {member} (missing permissions).")

        await update_whitelist_category(ctx.guild)
        await ctx.send(f"{member} has been removed from the whitelist. [{len(wl)}/{MAX_WHITELIST}]")

    # ── KICK ─────────────────────────────────────────────────────────────────
    elif action == "kick":
        wl = get_whitelist()
        if str(member.id) in wl:
            del wl[str(member.id)]
            set_whitelist(wl)

        role = discord.utils.get(ctx.guild.roles, name=AGENT_ROLE_NAME)
        if role and role in member.roles:
            try:
                await member.remove_roles(role, reason=f"Kicked and de-whitelisted by {ctx.author}")
            except discord.Forbidden:
                pass

        try:
            await member.kick(reason=f"Kicked by {ctx.author}")
        except discord.Forbidden:
            await ctx.send(f"Could not kick {member} (missing permissions).")
            return

        await update_whitelist_category(ctx.guild)
        await ctx.send(f"{member} has been kicked and removed from the whitelist. [{len(wl)}/{MAX_WHITELIST}]")

    else:
        await ctx.send(f"Unknown action `{action}`. Use: add / remove / list / kick")


@bot.command(name="wlsync")
@is_owner()
async def wlsync(ctx: commands.Context):
    """Re-sync roles and category to match Firebase whitelist."""
    if ctx.guild.id != GUILD_ID:
        return

    wl = get_whitelist()
    role = await get_or_create_agent_role(ctx.guild)

    added = 0
    removed = 0

    for guild_member in ctx.guild.members:
        if guild_member.bot:
            continue
        has_role   = role in guild_member.roles
        whitelisted = str(guild_member.id) in wl

        if whitelisted and not has_role:
            try:
                await guild_member.add_roles(role, reason="wlsync")
                added += 1
            except discord.Forbidden:
                pass
        elif not whitelisted and has_role:
            try:
                await guild_member.remove_roles(role, reason="wlsync")
                removed += 1
            except discord.Forbidden:
                pass

    await update_whitelist_category(ctx.guild)
    await ctx.send(
        f"Sync complete. Agent role added to {added} member(s), removed from {removed} member(s). "
        f"Whitelist: [{len(wl)}/{MAX_WHITELIST}]"
    )


@bot.command(name="wlban")
@is_owner()
async def wlban(ctx: commands.Context, user_id: int = None):
    """
    !wlban <user_id> — ban a user by ID (useful for users not currently in the server).
    """
    if ctx.guild.id != GUILD_ID:
        return
    if user_id is None:
        await ctx.send("Usage: `!wlban <user_id>`")
        return

    try:
        await ctx.guild.ban(discord.Object(id=user_id), reason=f"Banned by {ctx.author}", delete_message_days=0)
        await ctx.send(f"User ID {user_id} has been banned.")
    except discord.Forbidden:
        await ctx.send("Missing permissions to ban.")
    except discord.NotFound:
        await ctx.send("User not found.")


@bot.command(name="wlunban")
@is_owner()
async def wlunban(ctx: commands.Context, user_id: int = None):
    """
    !wlunban <user_id> — unban a user by ID so they can rejoin.
    """
    if ctx.guild.id != GUILD_ID:
        return
    if user_id is None:
        await ctx.send("Usage: `!wlunban <user_id>`")
        return

    try:
        await ctx.guild.unban(discord.Object(id=user_id), reason=f"Unbanned by {ctx.author}")
        await ctx.send(f"User ID {user_id} has been unbanned.")
    except discord.Forbidden:
        await ctx.send("Missing permissions to unban.")
    except discord.NotFound:
        await ctx.send("That user is not banned.")


@bot.command(name="help")
@is_owner()
async def help_cmd(ctx: commands.Context):
    if ctx.guild.id != GUILD_ID:
        return
    msg = (
        "Bot commands (owner only):\n\n"
        "  `!whitelist add @user`     — whitelist a member, give Agent role\n"
        "  `!whitelist remove @user`  — remove from whitelist, strip Agent role\n"
        "  `!whitelist list`          — show current whitelist and count\n"
        "  `!whitelist kick @user`    — kick + remove from whitelist\n"
        "  `!wlsync`                  — re-sync roles/category to match Firebase\n"
        "  `!wlban <user_id>`         — ban a user by ID\n"
        "  `!wlunban <user_id>`       — unban a user by ID\n"
        "  `!help`                    — show this message\n\n"
        f"Max whitelist size: {MAX_WHITELIST}\n"
        "Members who join when the whitelist is full are automatically banned.\n"
        "Members who leave are automatically removed from the whitelist."
    )
    await ctx.send(msg)


# ── Error handler ─────────────────────────────────────────────────────────────

@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CheckFailure):
        # Silently ignore — do not reveal the bot exists to non-owners
        return
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"Missing argument: `{error.param.name}`. Use `!help` for usage.")
        return
    if isinstance(error, commands.MemberNotFound):
        await ctx.send("Member not found. Make sure to @mention them or they are in the server.")
        return
    if isinstance(error, commands.BadArgument):
        await ctx.send(f"Bad argument: {error}. Use `!help` for usage.")
        return
    # Log unexpected errors
    print(f"Unhandled error in {ctx.command}: {error}")
    raise error


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    token = os.environ["DISCORD_TOKEN"]
    bot.run(token)
