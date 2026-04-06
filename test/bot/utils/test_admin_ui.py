from __future__ import annotations

from bot.utils.admin_ui import build_admin_embed, generate_admin_audit_id


def test_generate_admin_audit_id_uses_prefix_and_unique_suffix() -> None:
    first = generate_admin_audit_id(prefix="RST")
    second = generate_admin_audit_id(prefix="RST")

    assert first.startswith("RST-")
    assert second.startswith("RST-")
    assert first != second


def test_build_admin_embed_includes_standard_footer_fields() -> None:
    embed = build_admin_embed(
        title="Denied",
        description="Nope",
        style="error",
        action="restart",
        reason_code="NOT_AUTHORIZED",
        audit_id="ADM-12345678",
        next_step="Ask another admin to verify your role access.",
    )

    assert embed.title == "Denied"
    assert embed.description == "Nope"
    assert embed.footer.text == "Reason Code: NOT_AUTHORIZED | Action: restart | Audit ID: ADM-12345678"
    assert embed.fields[0].name == "Next Step"
