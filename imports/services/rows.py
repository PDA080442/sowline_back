"""Turn a source snapshot into row dicts for dry-run."""
from sources.models import SourceSnapshot


def snapshot_rows(snapshot: SourceSnapshot) -> list[dict]:
    """Return rows as {sheet_name, row_index, values}."""
    parsed = []
    index = 0
    for sheet in (snapshot.data or {}).get("sheets") or []:
        columns = sheet.get("columns") or []
        names = []
        for column in columns:
            if isinstance(column, dict):
                names.append(str(column.get("name") or ""))
            else:
                names.append(str(column))
        sheet_name = str(sheet.get("name") or "")
        for raw in sheet.get("rows") or []:
            if isinstance(raw, dict):
                values = {str(key): raw[key] for key in raw}
            elif isinstance(raw, list):
                values = {
                    names[position]: raw[position] if position < len(raw) else ""
                    for position in range(len(names))
                }
            else:
                values = {}
            parsed.append({"sheet_name": sheet_name, "row_index": index, "values": values})
            index += 1
    return parsed
