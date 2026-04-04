from __future__ import annotations

from uuid import uuid4

import discord


ADMIN_EMBED_COLORS: dict[str, discord.Color] = {
    "success": discord.Color.green(),
    "error": discord.Color.red(),
    "warning": discord.Color.orange(),
    "info": discord.Color.blue(),
}


def generate_admin_audit_id(*, prefix: str = "ADM") -> str:
    return f"{prefix}-{uuid4().hex[:8].upper()}"


def build_admin_embed(
    *,
    title: str,
    description: str,
    style: str = "info",
    action: str | None = None,
    reason_code: str | None = None,
    audit_id: str | None = None,
    next_step: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        description=description,
        color=ADMIN_EMBED_COLORS.get(style, discord.Color.blue()),
    )
    footer_parts: list[str] = []
    if reason_code:
        footer_parts.append(f"Reason Code: {reason_code}")
    if action:
        footer_parts.append(f"Action: {action}")
    if audit_id:
        footer_parts.append(f"Audit ID: {audit_id}")
    if footer_parts:
        embed.set_footer(text=" | ".join(footer_parts))
    if next_step:
        embed.add_field(name="Next Step", value=next_step[:1024], inline=False)
    return embed
