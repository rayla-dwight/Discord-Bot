# EevieTheFox
#
# Adoption Bot
# UI constants
# This module hosts ui constants

#********** TO DO **********#

#********** Imports **********#
import discord

#********** UI CONSTANTS **********#
RELATIONSHIP_VIEW_PAGE_SIZE = 8

RELATIONSHIP_VIEW_FILTERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "active": ("Active relationships", ("accepted",)),
    "pending": ("Pending relationships", ("pending",)),
    "history": ("Previous / ended relationships", ("ended", "rejected", "cancelled", "expired")),
    "all": ("All relationships", ("accepted", "pending", "ended", "rejected", "cancelled", "expired")),
}

EMBED_COLORS = {
    "primary": discord.Color.blurple(),
    "success": discord.Color.green(),
    "error": discord.Color.red(),
    "warning": discord.Color.orange(),
    "info": discord.Color.blue(),
}

EMOJIS = {
    "heart": "❤️",
    "broken_heart": "💔",
    "checkmark": "✅",
    "cross": "❌",
    "warning": "⚠️",
    "info": "ℹ️",
    "arrow_right": "➡️",
    "arrow_left": "⬅️",
    "family": "👨‍👩‍👧‍👦",
    "paw": "🐾",
    "crown": "👑",
    "clock": "🕐",
    "sparkles": "✨",
}