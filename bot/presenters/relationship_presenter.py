# EevieTheFox
#
# Adoption Bot
# Relationship Presenter
# This module hosts presentation formatting for relationships

#********** TO DO **********#
# migrate relationship presentation/format methods

#********** Imports **********#

#********** Methods **********#
def _format_relationship_summary_line(self, record: RelationshipRecordView) -> str:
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

def _format_relationship_record_debug_lines(self, record: RelationshipRecordView) -> list[str]:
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