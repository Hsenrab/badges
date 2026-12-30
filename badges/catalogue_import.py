import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from shared.actions import action
from shared.import_export import Proposal, Row, apply_all_or_nothing
from shared.records import stamp

from .models import Item, Kind, Theme

FILES = (
    ("Export_Themes.csv", "theme_id", None),
    ("Export_UMA_Catalog.csv", "uma_id", "UMA"),
    ("Export_Skills_Builders.csv", "skill_builder_id", "SB"),
    ("Export_Interest_Badges.csv", "interest_badge_id", "IB"),
    ("Export_SkillsBuilder_Parts.csv", "activity_id", "SBP"),
    ("Export_InterestBadge_Parts.csv", "activity_id", "IBP"),
    ("Export_Awards.csv", "award_id", "AWARDS"),
)

THEME_COLOURS = {
    "KM": "#00b0f0",
    "HA": "#92d050",
    "BW": "#9966ff",
    "EM": "#ff66cc",
    "SF": "#ffb7ff",
    "TA": "#ff9933",
}

GUIDE_URL_PROBLEM = "Not a Google Drive or Girlguiding PDF link"
MAX_GUIDE_URL_LENGTH = 2048
_DRIVE_FILE_PATH = re.compile(r"/file/d/([A-Za-z0-9_-]+)(?:/.*)?\Z")
_DRIVE_FILE_ID = re.compile(r"[A-Za-z0-9_-]+\Z")
_GIRLGUIDING_PDF_HOSTS = {"www.girlguiding.org.uk", "assets.foleon.com"}


@dataclass
class CatalogueRow(Row):
    values: dict = field(default_factory=dict)
    is_theme: bool = False


def normalize_guide_url(value):
    """Validate a supported guide link and canonicalize Google Drive URLs."""
    if not isinstance(value, str):
        raise TypeError(GUIDE_URL_PROBLEM)
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise ValueError(GUIDE_URL_PROBLEM)
    value = value.strip()
    if not value:
        return ""
    if len(value) > MAX_GUIDE_URL_LENGTH or any(
        character.isspace() for character in value
    ):
        raise ValueError(GUIDE_URL_PROBLEM)
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError(GUIDE_URL_PROBLEM) from exc
    if (
        parsed.scheme.lower() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
    ):
        raise ValueError(GUIDE_URL_PROBLEM)
    if hostname == "drive.google.com":
        query = parse_qs(parsed.query, keep_blank_values=True)
        resource_keys = query.get("resourcekey", [])
        if resource_keys and (
            len(resource_keys) != 1 or not _DRIVE_FILE_ID.fullmatch(resource_keys[0])
        ):
            raise ValueError(GUIDE_URL_PROBLEM)
        match = _DRIVE_FILE_PATH.fullmatch(parsed.path)
        if match:
            file_id = match.group(1)
        elif parsed.path == "/open":
            ids = query.get("id", [])
            file_id = ids[0] if len(ids) == 1 else ""
            if not _DRIVE_FILE_ID.fullmatch(file_id):
                file_id = ""
        else:
            file_id = ""
        if file_id:
            canonical = f"https://drive.google.com/file/d/{file_id}/view"
            if resource_keys:
                canonical += f"?resourcekey={resource_keys[0]}"
            if len(canonical) <= MAX_GUIDE_URL_LENGTH:
                return canonical
    elif hostname in _GIRLGUIDING_PDF_HOSTS and parsed.path.lower().endswith(".pdf"):
        return value
    raise ValueError(GUIDE_URL_PROBLEM)


def _number(value, name, required=True):
    if not value and not required:
        return None
    if not value or not value.isascii() or not value.isdecimal():
        raise ValueError(f"Invalid {name}")
    number = int(value)
    if number > 2147483647:
        raise ValueError(f"Invalid {name}")
    return number


@action(kind="propose", level="owner")
def propose_catalogue_import(person, files, mode):
    """Preview catalogue rows without saving them."""
    if mode not in {"add", "update"}:
        raise ValueError("Choose add or update")

    proposal = Proposal("Import catalogue")
    themes = {theme.pk: theme for theme in Theme.objects.all()}
    items = {item.pk: item for item in Item.objects.all()}
    kinds = {kind.pk: kind for kind in Kind.objects.all()}
    seen = {}

    for filename in files.keys() - {name for name, _, _ in FILES}:
        proposal.problems.append(
            Row(filename, reason="Not used (unknown catalogue file)")
        )

    for filename, id_column, file_kind in FILES:
        rows = list(enumerate(files.get(filename, []), start=2))
        if file_kind == "AWARDS":
            rows.sort(
                key=lambda entry: (entry[1].get("award_id") or "").strip() == "GAC"
            )
        for number, row in rows:
            kind = file_kind
            where = f"{filename} row {number}"
            try:
                if kind == "AWARDS":
                    award_id = (row.get("award_id") or "").strip()
                    if award_id.startswith("TA_") and len(award_id) > 3:
                        kind = "TA"
                    elif award_id.startswith("AW_") and len(award_id) > 3:
                        kind = "AW"
                    elif award_id == "GAC":
                        kind = "GAC"
                    else:
                        raise ValueError("Invalid award ID")
                required = {id_column, "theme_name" if kind is None else "name"}
                if file_kind == "AWARDS":
                    required |= {"theme_id", "parent_id"}
                if kind in {"UMA", "SB", "IB"}:
                    required.add("theme_id")
                if kind in {"SBP", "IBP"}:
                    required.add("parent_id")
                if kind in {"UMA", "SB", "SBP"}:
                    required.add("stage" if kind == "SB" else "minutes")
                if not required <= row.keys() or any(
                    row[key] is None for key in required
                ):
                    raise ValueError("Missing columns or values")
                identifier = row[id_column].strip()
                name = row["theme_name" if kind is None else "name"].strip()
                if not identifier or len(identifier) > (2 if kind is None else 255):
                    raise ValueError("Invalid ID")
                if len(name) > (100 if kind is None else 255) or (
                    not name and kind not in {"SBP", "IBP"}
                ):
                    raise ValueError("Invalid name")
                if identifier in (items if kind is None else themes):
                    raise ValueError("ID already used by another row or kind")

                values = {"name": name}
                if kind is None:
                    values["sort_order"] = (
                        seen[identifier][1]["sort_order"]
                        if identifier in seen and seen[identifier][0] is None
                        else number - 1
                    )
                if kind is not None:
                    if kind not in kinds:
                        raise ValueError(f"Unknown kind {kind}")
                    values["kind_id"] = kind
                    if file_kind == "AWARDS":
                        theme_id = row["theme_id"].strip()
                        parent_id = row["parent_id"].strip()
                        if kind == "TA":
                            if theme_id not in themes:
                                raise ValueError(f"Unknown theme {theme_id}")
                            values["theme_id"] = theme_id
                        elif theme_id:
                            raise ValueError("Theme must be blank")
                        if kind == "GAC":
                            if parent_id != "AW_GOLD" or (
                                parent_id not in items
                                or items[parent_id].kind_id != "AW"
                            ):
                                raise ValueError(
                                    "Gold Award Challenge needs parent AW_GOLD"
                                )
                            values["parent_id"] = parent_id
                        elif parent_id:
                            raise ValueError("Parent must be blank")
                    if kind in {"UMA", "SB", "IB"} and "guide_url" in row:
                        values["guide_url"] = normalize_guide_url(row["guide_url"])
                    if kind in {"UMA", "SB", "IB"}:
                        theme_id = row["theme_id"].strip()
                        if theme_id not in themes:
                            raise ValueError(f"Unknown theme {theme_id}")
                        values["theme_id"] = theme_id
                    if kind in {"SBP", "IBP"}:
                        parent_id = row["parent_id"].strip()
                        parent = items.get(parent_id)
                        if parent is None or parent.kind_id != kind[:2]:
                            raise ValueError(f"Unknown {kind[:2]} parent {parent_id}")
                        values["parent_id"] = parent_id
                        values["sort_order"] = _number(
                            identifier.rsplit("_", 1)[-1], "part number"
                        )
                    if kind in {"UMA", "SBP"}:
                        values["minutes"] = _number(
                            row["minutes"].strip(), "minutes", required=kind == "UMA"
                        )
                    if kind == "SB":
                        values["stage"] = _number(row["stage"].strip(), "stage")

                if identifier in seen:
                    if seen[identifier] != (kind, values):
                        raise ValueError("ID already used by another row or kind")
                    proposal.skipped.append(
                        Row(identifier, detail=where, reason="Repeated row")
                    )
                    continue
                existing = (themes if kind is None else items).get(identifier)
                if existing and kind is not None and existing.kind_id != kind:
                    raise ValueError(f"ID belongs to kind {existing.kind_id}")
                seen[identifier] = (kind, values.copy())
                differences = [
                    f"{field}: {getattr(existing, field)} → {value}"
                    for field, value in values.items()
                    if existing and getattr(existing, field) != value
                ]
                if existing:
                    if differences and mode == "update":
                        proposal.changed.append(
                            CatalogueRow(
                                identifier,
                                detail="; ".join(differences),
                                values=values,
                                is_theme=kind is None,
                            )
                        )
                    else:
                        proposal.skipped.append(
                            Row(
                                identifier,
                                reason="; ".join(differences) or "Already there",
                            )
                        )
                else:
                    if kind is None:
                        values["colour"] = THEME_COLOURS.get(identifier, "")
                    if kind in {"SB", "IB"}:
                        values["parts_needed"] = kinds[kind].default_parts_needed
                    entry = CatalogueRow(
                        identifier,
                        detail=f"{where}; "
                        + "; ".join(f"{key}: {value}" for key, value in values.items()),
                        values=values,
                        is_theme=kind is None,
                    )
                    proposal.new.append(entry)
                    instance = (
                        Theme(code=identifier, **values)
                        if kind is None
                        else Item(id=identifier, **values)
                    )
                    (themes if kind is None else items)[identifier] = instance
            except (ValueError, TypeError) as exc:
                proposal.problems.append(Row(where, reason=str(exc)))
    return proposal


@action(kind="change", level="owner")
def apply_catalogue_import(person, files, mode):
    """Save the usable rows of a catalogue proposal together."""

    def apply():
        proposal = propose_catalogue_import(person, files, mode)
        return _save_catalogue(person, proposal)

    return apply_all_or_nothing(apply)


def _save_catalogue(person, proposal):
    for is_new, rows in ((True, proposal.new), (False, proposal.changed)):
        for row in rows:
            model = Theme if row.is_theme else Item
            record = model(pk=row.label) if is_new else model.objects.get(pk=row.label)
            for key, value in row.values.items():
                setattr(record, key, value)
            stamp(record, person)
            if is_new:
                record.created_by = record.changed_by
                record.created_at = record.changed_at
            record.save(force_insert=is_new)
    return {"new": len(proposal.new), "changed": len(proposal.changed)}
