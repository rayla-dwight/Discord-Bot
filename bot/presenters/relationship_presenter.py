# EevieTheFox
#
# Adoption Bot
# Relationship Presenter
# This module hosts user level presentation formatting for relationships

#********** TO DO **********#

#********** Imports **********#

#********** Class Definition **********#
class RelationshipPresenter:
    @staticmethod
    def format_timestamp(raw_timestamp: str | None) -> str:
        if raw_timestamp is None:
            return "—"
        try:
            parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
        except ValueError:
            return raw_timestamp
        return discord.utils.format_dt(parsed, style="f")

    @staticmethod
    def format_metadata(metadata: dict[str, object]) -> str:
        if not metadata:
            return "none"
        items = ", ".join(f"{key}={value}" for key, value in sorted(metadata.items()))
        return items

    @staticmethod
    def chunk_message_lines(lines: list[str], *, max_chars: int = 1800) -> list[str]:
        chunks: list[str] = []
        current = ""
        for line in lines:
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) <= max_chars:
                current = candidate
                continue
            if current:
                chunks.append(current)
            if len(line) > max_chars:
                chunks.append(line[: max_chars - 15] + "\n...truncated")
                current = ""
                continue
            current = line
        if current:
            chunks.append(current)
        return chunks

    @staticmethod
    def _slice_relationship_page(*, rows: list[object], page_index: int, page_size: int) -> list[object]:
        start = page_index * page_size
        end = start + page_size
        return rows[start:end]

    def format_relationship_summary_line(self, record: RelationshipRecordView) -> str:
        request_fragment = f" · request_id={record.request_id}" if record.request_id else ""
        metadata_fragment = self._format_metadata(record.metadata)
        created_at = self._format_timestamp(record.created_at)
        row_label = (
            ",".join(str(value) for value in record.row_ids)
            if isinstance(record.row_ids, tuple)
            else str(record.row_id or "n/a")
        )
        return (
            f"• **#{row_label}** `{record.status}` `{record.relationship_type}`\n"
            f"  {record.subject_id} → {record.object_id}{request_fragment}\n"
            f"  created: {created_at} · metadata: {metadata_fragment}"
        )

    def format_relationship_record_debug_lines(self, record: RelationshipRecordView) -> list[str]:
        metadata_fragment = self._format_metadata(record.metadata)
        created_at = self._format_timestamp(record.created_at)
        confirmed_at = self._format_timestamp(record.confirmed_at)

        lines = [
            f"- status: `{record.status or 'unknown'}`",
            f"  type: `{record.relationship_type or 'unknown'}`",
            f"  participants: <@{record.subject_id}> -> <@{record.object_id}>",
        ]
        if record.request_id:
            lines.append(f"  relationship_id: `{record.request_id}`")
        if isinstance(record.row_ids, tuple):
            lines.append(f"  backing_rows: `{','.join(str(value) for value in record.row_ids)}`")
            lines.append(f"  created: {created_at}")
            lines.append(f"  confirmed: {confirmed_at}")
            lines.append(f"  metadata: {metadata_fragment}")
        return lines

    def format_relationship_card_line(
            self,
            *,
            record: RelationshipRecordView,
            perspective_user_id: int,
            display_names: dict[int, str],
    ) -> str:
        if record.subject_id == perspective_user_id:
            partner_id = record.object_id
            relationship_label = self._relationship_display_name(record.relationship_type)
            direction_emoji = "➡️"
        else:
            partner_id = record.subject_id
            relationship_label = self._reverse_relationship_display_name(record.relationship_type)
            direction_emoji = "⬅️"

        created_at = self._format_timestamp(record.created_at)
        return (
            f"{direction_emoji} {display_names.get(partner_id, f'<@{partner_id}>')} · **{relationship_label}** · "
            f"`{record.status}` · {created_at}"
        )

    def build_relationship_view_entry_lines(
            self,
            *,
            records: list[RelationshipRecordView],
            perspective_user_id: int,
            start_index: int,
            display_names: dict[int, str],
    ) -> list[str]:
        lines: list[str] = []
        for index, record in enumerate(records, start=start_index):
            partner_id = record.object_id if record.subject_id == perspective_user_id else record.subject_id
            relationship_type = (
                self._relationship_display_name(record.relationship_type)
                if record.subject_id == perspective_user_id
                else self._reverse_relationship_display_name(record.relationship_type)
            )
            since = self._format_timestamp(record.created_at)
            status = record.status[:9]
            partner = display_names.get(partner_id, f"<@{partner_id}>")

            lines.append(f"**{index}.** {partner} — **{relationship_type}**")
            lines.append(f"Status: `{status}`")
            if record.request_id:
                lines.append(f"Relationship ID: `{record.request_id}`")
            lines.append(f"Since: {since}")
            if index < start_index + len(records) - 1:
                lines.append("")

        return lines

    def build_relationship_view_lines(
            self,
            *,
            records: list[RelationshipRecordView],
            perspective_user_id: int,
            title: str,
            max_rows: int = 20,
            display_names: dict[int, str],
    ) -> list[str]:
        preview_records = records[:max_rows]
        lines = [f"### {title}", f"Showing {len(preview_records)} of {len(records)} relationship records."]
        grouped_records = {
            "accepted": [record for record in preview_records if record.status == "accepted"],
            "pending": [record for record in preview_records if record.status == "pending"],
            "other": [record for record in preview_records if record.status not in {"accepted", "pending"}],
        }

        if grouped_records["accepted"]:
            lines.append("\n**Active relationships**")
            lines.extend(
                self._format_relationship_card_line(
                    record=record,
                    perspective_user_id=perspective_user_id,
                    display_names=display_names,
                )
                for record in grouped_records["accepted"]
            )
        if grouped_records["pending"]:
            lines.append("\n**Pending relationships**")
            lines.extend(
                self._format_relationship_card_line(
                    record=record,
                    perspective_user_id=perspective_user_id,
                    display_names=display_names,
                )
                for record in grouped_records["pending"]
            )
        if grouped_records["other"]:
            lines.append("\n**History**")
            lines.extend(
                self._format_relationship_card_line(
                    record=record,
                    perspective_user_id=perspective_user_id,
                    display_names=display_names,
                )
                for record in grouped_records["other"]
            )
        return lines

    def format_user_prompt_lines(
            self,
            *,
            title: str,
            records: list[RelationshipRecordView],
            partner_attr: str,
    ) -> list[str]:
        lines = [title]
        if not records:
            lines.append("No matching relationships found.")
            return lines

        for record in records[:20]:
            partner_id = getattr(record, partner_attr, None)
            display_name = self.relationship_service.get_relationship_display_name(record.relationship_type)
            request_id = record.request_id or "n/a"
            lines.append(
                f"- <@{partner_id}> · `{record.status or 'unknown'}` · `{display_name}` "
                f"(request_id={request_id})"
            )

        return lines

    def build_dashboard_embed(self) -> discord.Embed:
        custom_dashboard_text = self._get_custom_template("RELATIONSHIP_DASHBOARD_TEXT")
        default_dashboard_text = (
            f"{EMOJIS['sparkles']} Use the buttons below for quick relationship actions.\n"
            f"{EMOJIS['info']} The dashboard message is public, but every button reply is private (ephemeral)."
        )
        description = custom_dashboard_text or default_dashboard_text
        embed = discord.Embed(
            title=f"{EMOJIS['heart']} Relationship Dashboard",
            description=description,
            color=EMBED_COLORS["primary"],
        )
        embed.set_footer(text=DASHBOARD_MARKER_TEXT)
        return embed