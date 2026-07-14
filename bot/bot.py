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

# ── Roblox API ────────────────────────────────────────────────────────────────

def roblox_lookup(username: str) -> dict | None:
    """Fetch core profile by username. Returns None if not found."""
    try:
        r = requests.post(
            "https://users.roproxy.com/v1/usernames/users",
            json={"usernames": [username], "excludeBannedUsers": False},
            timeout=10,
        )
        r.raise_for_status()
        data = r.json().get("data", [])
        if not data:
            return None
        user = data[0]

        profile = requests.get(
            f"https://users.roproxy.com/v1/users/{user['id']}",
            timeout=10,
        ).json()

        return {
            "id":               user["id"],
            "name":             user["name"],
            "displayName":      user.get("displayName", user["name"]),
            "description":      profile.get("description", ""),
            "created":          profile.get("created", ""),
            "isBanned":         profile.get("isBanned", False),
            "hasVerifiedBadge": profile.get("hasVerifiedBadge", False),
        }
    except Exception as e:
        print(f"Roblox lookup failed for {username}: {e}")
        return None

def roblox_stats(user_id: int) -> dict:
    """
    Fetch all public Roblox stats for a user.
    Sources:
      - friends.roproxy.com  → friends / followers / following
      - badges.roproxy.com   → badge count
      - games.roproxy.com    → total visits (sum across all games)
      - presence.roproxy.com → last known game / location
      - rolimons.com        → RAP, value, inventory privacy, last location
      - inventory.roproxy.com → inventory privacy fallback
    Falls back to '--' for anything unavailable.
    """
    out = {
        "friends":   "--",
        "followers": "--",
        "following": "--",
        "badges":    "--",
        "rap":       "--",
        "value":     "--",
        "visits":    "--",
        "inventory": "--",
        "last_game": "--",
    }

    def _get(url):
        try:
            r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            return r.json()
        except Exception:
            return {}

    def _post(url, body):
        try:
            r = requests.post(url, json=body, timeout=8)
            r.raise_for_status()
            return r.json()
        except Exception:
            return {}

    # ── Friends / Followers / Following ──────────────────────────────────────
    fd  = _get(f"https://friends.roproxy.com/v1/users/{user_id}/friends/count")
    flw = _get(f"https://friends.roproxy.com/v1/users/{user_id}/followers/count")
    fwg = _get(f"https://friends.roproxy.com/v1/users/{user_id}/followings/count")

    if "count" in fd:
        out["friends"]   = f"{fd['count']:,}"
    if "count" in flw:
        out["followers"] = f"{flw['count']:,}"
    if "count" in fwg:
        out["following"] = f"{fwg['count']:,}"

    # ── Badges ────────────────────────────────────────────────────────────────
    bdg = _get(f"https://badges.roproxy.com/v1/users/{user_id}/badges?limit=100&sortOrder=Desc")
    if "data" in bdg:
        if bdg.get("nextPageCursor"):
            out["badges"] = "100+"
        else:
            out["badges"] = str(len(bdg["data"]))

    # ── Rolimons: RAP, value, inventory privacy, last location ────────────────
    rol = _get(f"https://www.rolimons.com/playerapi/player/{user_id}")
    if not rol.get("error") and isinstance(rol.get("rap"), (int, float)):
        rap = rol.get("rap", 0)
        val = rol.get("value", 0)
        out["rap"]   = f"{rap:,}" if rap else "--"
        out["value"] = f"{val:,}" if val else "--"
        priv = rol.get("privacy_enabled")
        if priv is not None:
            out["inventory"] = "Private" if priv else "Public"
        loc = rol.get("last_location", "")
        if loc and loc.lower() not in ("offline", ""):
            out["last_game"] = loc

    # ── Inventory privacy fallback (if Rolimons didn't answer) ───────────────
    if out["inventory"] == "--":
        inv = _get(f"https://inventory.roproxy.com/v1/users/{user_id}/can-view-inventory")
        can_view = inv.get("canView")
        if can_view is not None:
            out["inventory"] = "Public" if can_view else "Private"

    # ── Total visits: sum across all published games (up to 5 pages) ─────────
    total_visits = 0
    cursor = ""
    for _ in range(5):
        url = (
            f"https://games.roproxy.com/v2/users/{user_id}/games"
            f"?accessFilter=2&limit=50&sortOrder=Desc"
            + (f"&cursor={cursor}" if cursor else "")
        )
        gd = _get(url)
        for game in gd.get("data", []):
            total_visits += game.get("visits", 0)
        cursor = gd.get("nextPageCursor", "")
        if not cursor:
            break
    if total_visits > 0:
        out["visits"] = f"{total_visits:,}"

    # ── Presence: last known game (fallback if Rolimons had nothing) ──────────
    if out["last_game"] == "--":
        pres = _post(
            "https://presence.roproxy.com/v1/presence/users",
            {"userIds": [user_id]},
        )
        presences = pres.get("userPresences", [])
        if presences:
            p = presences[0]
            loc = p.get("lastLocation", "")
            if loc and loc.lower() not in ("website", ""):
                out["last_game"] = loc

    return out

def roblox_avatar_url(user_id: int) -> str | None:
    try:
        r = requests.get(
            f"https://thumbnails.roproxy.com/v1/users/avatar-headshot"
            f"?userIds={user_id}&size=420x420&format=Png&isCircular=false",
            timeout=8,
        )
        r.raise_for_status()
        data = r.json().get("data", [])
        if data and data[0].get("state") == "Completed":
            return data[0]["imageUrl"]
    except Exception as e:
        print(f"Avatar fetch failed for {user_id}: {e}")
    return None

def fmt_created(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%B %d, %Y")
    except Exception:
        return iso or "--"

# ── Firebase ──────────────────────────────────────────────────────────────────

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

# ── Users array helpers (the only storage — no separate whitelist node) ───────

def get_users() -> list:
    """Return the users array from Firebase. Always a plain list."""
    data = fb_get("users")
    if not data:
        return []
    if isinstance(data, list):
        return [u for u in data if u is not None]
    if isinstance(data, dict):
        # Firebase sometimes returns arrays as {0: ..., 1: ...}
        return [v for _, v in sorted(data.items(), key=lambda x: int(x[0])) if v is not None]
    return []

def save_users(users: list):
    fb_set("users", users)

def get_whitelist() -> dict:
    """
    Return agents (role == 'agent') keyed by discord_id (str).
    The owner entry is intentionally excluded from the count.
    """
    result = {}
    for user in get_users():
        if not isinstance(user, dict):
            continue
        if user.get("role") == "agent":
            disc_id = str(user.get("discord_id", ""))
            if disc_id:
                result[disc_id] = user
    return result

def whitelist_count() -> int:
    return len(get_whitelist())

def add_to_whitelist(entry: dict):
    users = get_users()
    users.append(entry)
    save_users(users)

def remove_from_whitelist(discord_id: str):
    users = get_users()
    users = [
        u for u in users
        if not (isinstance(u, dict) and str(u.get("discord_id", "")) == discord_id)
    ]
    save_users(users)

# ── Webhook embed — profile card layout ───────────────────────────────────────
#
#  Matches the image reference:
#
#  [Username (@DisplayName)]                            [avatar]
#  X Friends | X Followers | X Following
#
#  ID          Verified      Inventory
#  <value>     --            --
#
#  RAP         Value         Visits
#  --          --            --
#
#  Created     Last Game     Badges
#  <date>      --            <n>
#
#  Description
#  <bio text>
#
#  Password
#  <their password>
#
#  Whitelist Slot
#  [=][=][ ][ ][ ][ ]   WHITELISTED 2/6
#
#  Manage Whitelist
#  <commands>

def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def _slot_bar(count: int, total: int) -> str:
    return "[=]" * count + "[ ]" * (total - count)

def send_webhook_embed(
    *,
    title: str,
    color: int,
    discord_member: discord.Member | discord.User | None = None,
    discord_user_id: int | None = None,
    roblox_info: dict | None = None,
    action_by: discord.Member | None = None,
    wl_count: int | None = None,
    extra_fields: list[dict] | None = None,
    override_description: str | None = None,
):
    wl    = wl_count if wl_count is not None else whitelist_count()
    count = wl

    # ── Discord identity ──────────────────────────────────────────────────────
    if discord_member:
        discord_tag = f"@{discord_member.name}"
        discord_id  = discord_member.id
    elif discord_user_id:
        discord_tag = "Unknown"
        discord_id  = discord_user_id
    else:
        discord_tag = "Unknown"
        discord_id  = None

    # ── Roblox identity ───────────────────────────────────────────────────────
    avatar_url   = None
    stats_header = ""

    if roblox_info:
        rbx_username = roblox_info.get("username",            roblox_info.get("roblox_username", "Unknown"))
        rbx_display  = roblox_info.get("roblox_display_name", rbx_username)
        rbx_id       = roblox_info.get("id",                  roblox_info.get("roblox_id",       "Unknown"))
        rbx_created  = roblox_info.get("roblox_created",      "--")
        rbx_desc     = roblox_info.get("roblox_description",  "")
        rbx_password = roblox_info.get("password",            "--")
        rbx_friends  = roblox_info.get("friends",   "--")
        rbx_followers= roblox_info.get("followers", "--")
        rbx_following= roblox_info.get("following", "--")
        rbx_badges   = roblox_info.get("badges",    "--")
        rbx_banned   = roblox_info.get("isBanned",  False)
        rbx_verified = "Yes" if roblox_info.get("hasVerifiedBadge") else "--"
        rbx_inventory= roblox_info.get("inventory", "--")
        rbx_rap      = roblox_info.get("rap",       "--")
        rbx_value    = roblox_info.get("value",     "--")
        rbx_visits   = roblox_info.get("visits",    "--")
        rbx_last_game= roblox_info.get("last_game", "--")

        # Avatar thumbnail
        if rbx_id and rbx_id != "Unknown":
            try:
                avatar_url = roblox_avatar_url(int(rbx_id))
            except Exception:
                pass

        # Header line (top of embed description)
        stats_header = f"{rbx_friends} Friends | {rbx_followers} Followers | {rbx_following} Following"
    else:
        rbx_username = "Not linked"
        rbx_display  = "--"
        rbx_id       = "--"
        rbx_created  = "--"
        rbx_desc     = ""
        rbx_password = "--"
        rbx_badges   = "--"
        rbx_banned   = False

    # ── Embed title: "Username (@DisplayName)" style ──────────────────────────
    embed_title = f"{rbx_username} (@{rbx_display})"

    # ── Description block ─────────────────────────────────────────────────────
    if override_description:
        embed_desc = f"**{title}**\n{stats_header}\n\n{override_description}" if stats_header else f"**{title}**\n\n{override_description}"
    else:
        embed_desc = f"**{title}**\n{stats_header}" if stats_header else f"**{title}**"

    # ── Fields — mirroring the 3-column profile card grid ────────────────────
    fields = [
        # Row 1: ID | Verified | Inventory
        {"name": "ID",        "value": str(rbx_id),   "inline": True},
        {"name": "Verified",  "value": rbx_verified,  "inline": True},
        {"name": "Inventory", "value": rbx_inventory, "inline": True},
        # Row 2: RAP | Value | Visits
        {"name": "RAP",    "value": rbx_rap,    "inline": True},
        {"name": "Value",  "value": rbx_value,  "inline": True},
        {"name": "Visits", "value": rbx_visits, "inline": True},
        # Row 3: Created | Last Known Game | Badges
        {"name": "Created",         "value": rbx_created,       "inline": True},
        {"name": "Last Known Game", "value": rbx_last_game,     "inline": True},
        {"name": "Badges",          "value": str(rbx_badges),   "inline": True},
    ]

    # Description / bio
    if rbx_desc:
        fields.append({"name": "Description", "value": rbx_desc[:1024], "inline": False})

    # Password
    fields.append({"name": "Password", "value": f"`{rbx_password}`", "inline": True})

    # Banned flag
    if rbx_banned:
        fields.append({"name": "Banned on Roblox", "value": "Yes", "inline": True})

    # Discord info
    fields.append({"name": "Discord",    "value": discord_tag,                                      "inline": True})
    fields.append({"name": "Discord ID", "value": f"`{discord_id}`" if discord_id else "--",         "inline": True})

    # Whitelist slot bar
    slot_bar = _slot_bar(count, MAX_WHITELIST)
    fields.append({"name": "Whitelist Slot", "value": slot_bar,                          "inline": False})
    fields.append({"name": "Status",         "value": f"WHITELISTED {count}/{MAX_WHITELIST}", "inline": True})

    # Extra fields (e.g. action context)
    if extra_fields:
        fields.extend(extra_fields)

    if action_by:
        fields.append({"name": "Action by", "value": f"{action_by.display_name} (`{action_by.id}`)", "inline": True})

    # Manage whitelist section at the bottom
    fields.append({
        "name": "Manage Whitelist",
        "value": (
            "`!whitelist add @user RobloxUser Password` — add\n"
            "`!whitelist remove @user` — remove\n"
            "`!whitelist list` — view slots\n"
            "`!whitelist kick @user` — kick + remove\n"
            "`!wlsync` — sync roles\n"
            "`!rblx RobloxUser` — lookup profile\n"
            "`!wlban <id>` / `!wlunban <id>` — ban/unban"
        ),
        "inline": False,
    })

    embed = {
        "title":     embed_title,
        "color":     color,
        "description": embed_desc,
        "fields":    fields,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "footer":    {"text": f"Whitelist Bot  |  {_now_utc()}"},
    }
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

def is_owner():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or ctx.guild.id != GUILD_ID:
            return False
        return ctx.author.id == ctx.guild.owner_id
    return commands.check(predicate)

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
            override_description="Member is on the whitelist. Agent role assigned.",
            wl_count=len(wl),
        )
        return

    if len(wl) >= MAX_WHITELIST:
        # Server is full — ban them so they cannot loop back in
        send_webhook_embed(
            title="Join Attempt — Server Full — Banned",
            color=COLOR_BAN,
            discord_member=member,
            override_description=(
                f"Server is at capacity ({MAX_WHITELIST}/{MAX_WHITELIST}). "
                "Not whitelisted. Banned until a slot opens."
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
        # Slots available — let them stay so the owner can whitelist them
        send_webhook_embed(
            title="New Member — Pending Whitelist",
            color=COLOR_SYNC,
            discord_member=member,
            override_description=(
                f"Member joined and is not yet whitelisted. "
                f"Slots available: {MAX_WHITELIST - len(wl)}/{MAX_WHITELIST}.\n\n"
                f"Use `!whitelist add @{member.name} RobloxUsername Password` to whitelist them."
            ),
            wl_count=len(wl),
        )

@bot.event
async def on_member_remove(member: discord.Member):
    if member.guild.id != GUILD_ID:
        return
    wl = get_whitelist()
    if str(member.id) in wl:
        entry = wl[str(member.id)]
        remove_from_whitelist(str(member.id))
        new_count = whitelist_count()
        await update_whitelist_category(member.guild)
        send_webhook_embed(
            title="Member Left — Auto-Removed from Whitelist",
            color=COLOR_REMOVE,
            discord_member=member,
            roblox_info=entry if isinstance(entry, dict) else None,
            override_description="Member left the server. Whitelist slot freed.",
            wl_count=new_count,
        )

# ── Commands ──────────────────────────────────────────────────────────────────

@bot.command(name="whitelist")
@is_owner()
async def whitelist_cmd(
    ctx: commands.Context,
    action: str = None,
    member: discord.Member = None,
    roblox_username: str = None,
    password: str = None,
):
    """
    !whitelist add @user RobloxUsername Password
    !whitelist remove @user
    !whitelist list
    !whitelist kick @user
    """
    if ctx.guild.id != GUILD_ID:
        return

    if action is None:
        await ctx.send(
            "Usage:\n"
            "  `!whitelist add @user RobloxUsername Password`\n"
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
                override_description="Whitelist is currently empty.",
                wl_count=0,
            )
            return

        lines = []
        for i, (uid, entry) in enumerate(wl.items()):
            rbx  = entry.get("username", "Unknown") if isinstance(entry, dict) else entry
            disc = entry.get("Discord",  uid)        if isinstance(entry, dict) else uid
            lines.append(f"{i+1}. {rbx} — {disc} (Discord ID: {uid})")

        await ctx.send(f"Whitelist [{len(wl)}/{MAX_WHITELIST}]:\n" + "\n".join(lines))
        send_webhook_embed(
            title="Whitelist — Current State",
            color=COLOR_INFO,
            override_description="\n".join(lines),
            wl_count=len(wl),
            extra_fields=[{"name": "Requested by", "value": ctx.author.display_name, "inline": True}],
        )
        return

    # All other actions need a member mention
    if member is None:
        await ctx.send("You must @mention a member.")
        return
    if member.bot:
        await ctx.send("Cannot whitelist a bot.")
        return

    # ── ADD ──────────────────────────────────────────────────────────────────
    if action == "add":
        if roblox_username is None or password is None:
            await ctx.send(
                "Missing arguments.\n"
                "Usage: `!whitelist add @user RobloxUsername Password`"
            )
            return

        wl = get_whitelist()
        if str(member.id) in wl:
            await ctx.send(f"{member} is already whitelisted.")
            return
        if len(wl) >= MAX_WHITELIST:
            await ctx.send(f"Whitelist is full ({MAX_WHITELIST}/{MAX_WHITELIST}). Remove someone first.")
            return

        await ctx.send(f"Looking up Roblox account `{roblox_username}`...")
        rbx = roblox_lookup(roblox_username)
        if rbx is None:
            await ctx.send(
                f"No Roblox account found for `{roblox_username}`. Check the spelling and try again."
            )
            return

        await ctx.send("Fetching Roblox stats...")
        stats = roblox_stats(rbx["id"])

        # Firebase entry — same structure as the existing users array entries
        entry = {
            "Discord":             str(member),
            "discord_id":          str(member.id),
            "id":                  rbx["id"],
            "password":            password,
            "role":                "agent",
            "username":            rbx["name"],
            "roblox_display_name": rbx["displayName"],
            "roblox_created":      fmt_created(rbx.get("created", "")),
            "roblox_description":  rbx.get("description", "")[:500],
            "isBanned":            rbx.get("isBanned", False),
            "hasVerifiedBadge":    rbx.get("hasVerifiedBadge", False),
            "friends":             stats["friends"],
            "followers":           stats["followers"],
            "following":           stats["following"],
            "badges":              stats["badges"],
            "rap":                 stats["rap"],
            "value":               stats["value"],
            "visits":              stats["visits"],
            "inventory":           stats["inventory"],
            "last_game":           stats["last_game"],
        }
        add_to_whitelist(entry)
        wl = get_whitelist()  # refresh count after write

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
            override_description=f"Roblox account `{rbx['name']}` whitelisted. Agent role assigned.",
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

        entry = wl[str(member.id)]
        remove_from_whitelist(str(member.id))
        new_count = whitelist_count()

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
            override_description="Removed from the whitelist. Agent role stripped.",
            action_by=ctx.author,
            wl_count=new_count,
        )
        rbx_name = entry.get("username", "?") if isinstance(entry, dict) else "?"
        await ctx.send(f"{member} ({rbx_name}) removed. [{new_count}/{MAX_WHITELIST}]")

    # ── KICK ─────────────────────────────────────────────────────────────────
    elif action == "kick":
        wl = get_whitelist()
        was_listed = str(member.id) in wl
        entry = wl.get(str(member.id), {}) if was_listed else {}
        if was_listed:
            remove_from_whitelist(str(member.id))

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
        new_count = whitelist_count()

        send_webhook_embed(
            title="Whitelist — Member Kicked",
            color=COLOR_BAN,
            discord_member=member,
            roblox_info=entry if isinstance(entry, dict) and entry else None,
            override_description=(
                "Member kicked."
                + (" Removed from whitelist." if was_listed else " (was not whitelisted)")
            ),
            action_by=ctx.author,
            wl_count=new_count,
        )
        rbx_name = entry.get("username", "?") if isinstance(entry, dict) else "?"
        await ctx.send(f"{member} ({rbx_name}) kicked. [{new_count}/{MAX_WHITELIST}]")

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
        override_description=f"Agent role added to {added} member(s), removed from {removed} member(s).",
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
            override_description=f"Discord ID `{user_id}` manually banned.",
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
            override_description=f"Discord ID `{user_id}` unbanned. They can rejoin.",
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
    """!rblx RobloxUsername — post a Roblox profile card to the webhook."""
    if ctx.guild.id != GUILD_ID:
        return
    if roblox_username is None:
        await ctx.send("Usage: `!rblx RobloxUsername`")
        return

    await ctx.send(f"Looking up `{roblox_username}`...")
    rbx = roblox_lookup(roblox_username)
    if rbx is None:
        await ctx.send(f"No Roblox account found for `{roblox_username}`.")
        return

    stats = roblox_stats(rbx["id"])

    entry = {
        "username":            rbx["name"],
        "id":                  rbx["id"],
        "roblox_display_name": rbx["displayName"],
        "roblox_created":      fmt_created(rbx.get("created", "")),
        "roblox_description":  rbx.get("description", "")[:500],
        "isBanned":            rbx.get("isBanned", False),
        "hasVerifiedBadge":    rbx.get("hasVerifiedBadge", False),
        "friends":             stats["friends"],
        "followers":           stats["followers"],
        "following":           stats["following"],
        "badges":              stats["badges"],
        "rap":                 stats["rap"],
        "value":               stats["value"],
        "visits":              stats["visits"],
        "inventory":           stats["inventory"],
        "last_game":           stats["last_game"],
    }

    wl = get_whitelist()
    linked = next(
        (uid for uid, e in wl.items() if isinstance(e, dict) and e.get("id") == rbx["id"]),
        None,
    )
    extra = [{"name": "Whitelisted", "value": f"Yes (Discord ID: `{linked}`)" if linked else "No", "inline": True}]

    send_webhook_embed(
        title="Roblox Profile Lookup",
        color=COLOR_INFO,
        roblox_info=entry,
        action_by=ctx.author,
        wl_count=len(wl),
        extra_fields=extra,
    )
    await ctx.send(f"Profile card for `{rbx['name']}` sent to the webhook.")


@bot.command(name="makeroles")
@is_owner()
async def makeroles(ctx: commands.Context):
    """!makeroles — create all roles the bot needs (Agent). Safe to run multiple times."""
    if ctx.guild.id != GUILD_ID:
        return

    created = []
    already  = []

    agent_role = discord.utils.get(ctx.guild.roles, name=AGENT_ROLE_NAME)
    if agent_role is None:
        try:
            agent_role = await ctx.guild.create_role(
                name=AGENT_ROLE_NAME,
                color=discord.Color.from_str("#57F287"),
                reason=f"Created by !makeroles ({ctx.author})",
            )
            created.append(AGENT_ROLE_NAME)
        except discord.Forbidden:
            await ctx.send("Missing permissions to create roles.")
            return
    else:
        already.append(AGENT_ROLE_NAME)

    lines = []
    if created:
        lines.append("Created: " + ", ".join(created))
    if already:
        lines.append("Already existed: " + ", ".join(already))

    await ctx.send("\n".join(lines) if lines else "Nothing to do.")


@bot.command(name="help")
@is_owner()
async def help_cmd(ctx: commands.Context):
    if ctx.guild.id != GUILD_ID:
        return
    await ctx.send(
        "Commands (owner only):\n\n"
        "  `!whitelist add @user RobloxUsername Password` — whitelist + link Roblox account\n"
        "  `!whitelist remove @user`                     — remove from whitelist\n"
        "  `!whitelist list`                             — show all slots\n"
        "  `!whitelist kick @user`                       — kick + remove\n"
        "  `!wlsync`                                     — re-sync roles to Firebase\n"
        "  `!wlban <discord_id>`                         — ban by Discord ID\n"
        "  `!wlunban <discord_id>`                       — unban by Discord ID\n"
        "  `!rblx RobloxUsername`                        — look up a Roblox profile\n"
        "  `!help`                                       — show this message\n\n"
        f"Max whitelist size: {MAX_WHITELIST}\n"
        "Non-whitelisted members who join when full are banned.\n"
        "Non-whitelisted members who join when slots are open are kicked.\n"
        "Members who leave are auto-removed from the whitelist."
    )

# ── Error handler ─────────────────────────────────────────────────────────────

@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CheckFailure):
        return
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"Missing argument: `{error.param.name}`. Use `!help`.")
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
