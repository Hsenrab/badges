from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db.models import F

from shared.actions import action
from shared.import_export import Proposal, Row, apply_all_or_nothing
from shared.records import stamp

from .catalogue_import import (
    FILES,
    CatalogueRow,
    _save_catalogue,
    propose_catalogue_import,
)
from .models import Event, Item, Member
from .progress import member_progress

MEMBERS = "Export_Members.csv"
COMPLETIONS = "Export_Completions.csv"


@dataclass
class ImportRow(Row):
    values: dict = field(default_factory=dict)
    is_member: bool = False


@action(kind="propose", level="owner")
def propose_members_import(person, files, mode):
    """Preview members and completions without saving them."""
    if mode not in {"add", "update"}:
        raise ValueError("Choose add or update")

    catalogue_files = {name for name, _, _ in FILES}
    proposal = propose_catalogue_import(
        person,
        {name: rows for name, rows in files.items() if name in catalogue_files},
        mode,
    )
    proposal.title = "Import members and completions"
    members = set(Member.objects.values_list("pk", flat=True))
    items = dict(Item.objects.values_list("pk", "kind_id"))
    items.update(
        (row.label, row.values["kind_id"]) for row in proposal.new if not row.is_theme
    )
    active = {}
    withdrawn_dates = {}
    for event_type in ("COMPLETED", "PRESENTED"):
        withdrawn = Event.objects.filter(
            type_id="WITHDRAWN",
            withdraws__type_id=event_type,
            withdraws__member_id=F("member_id"),
            withdraws__item_id=F("item_id"),
        ).values("withdraws_id")
        events = Event.objects.filter(type_id=event_type)
        active[event_type] = set(
            events.exclude(pk__in=withdrawn).values_list("member_id", "item_id")
        )
        withdrawn_dates[event_type] = set(
            events.filter(pk__in=withdrawn).values_list("member_id", "item_id", "date")
        )

    achieved = set()
    if any(row.get("presented_date") for row in files.get(COMPLETIONS, [])):
        member_ids = {
            row.get("member_id", "").strip()
            for row in files[COMPLETIONS]
            if row.get("member_id")
        }
        for result in member_progress(person, Member.objects.filter(pk__in=member_ids)):
            for theme in result.themes:
                achieved.update(
                    (result.member.pk, badge.item.pk)
                    for badge in theme.skills_builders + theme.interest_badges
                    if badge.complete
                )

    for filename in files.keys() - catalogue_files - {MEMBERS, COMPLETIONS}:
        proposal.problems.append(Row(filename, reason="Not used (unknown file)"))

    for filename in (MEMBERS, COMPLETIONS):
        for number, row in enumerate(files.get(filename, []), start=2):
            where = f"{filename} row {number}"
            try:
                required = {"member_id"}
                if filename == COMPLETIONS:
                    required |= {"activity_id", "completion_date"}
                if not required <= row.keys() or any(
                    row[key] is None for key in required
                ):
                    raise ValueError("Missing columns or values")
                member_id = row["member_id"].strip()
                try:
                    Member._meta.get_field("id").clean(member_id, None)
                except ValidationError:
                    raise ValueError("Invalid member ID") from None

                if filename == COMPLETIONS:
                    item_id = row["activity_id"].strip()
                    if item_id not in items:
                        raise ValueError(f"Unknown activity {item_id}")
                    if items[item_id] in {"TA", "AW"}:
                        raise ValueError(
                            "Awards are calculated, not imported as completions"
                        )
                    badge = items[item_id] in {"IB", "SB"}
                    presented_text = (row.get("presented_date") or "").strip()
                    if badge and not presented_text:
                        raise ValueError("Badge row needs a presented date")
                    if not badge and presented_text:
                        raise ValueError("Presented date is only for badges")
                    event_type = "PRESENTED" if badge else "COMPLETED"
                    date_text = (
                        presented_text if badge else row["completion_date"].strip()
                    )
                    event_date = date.fromisoformat(date_text)
                    if event_date.isoformat() != date_text:
                        raise ValueError("Invalid date")
                    key = (member_id, item_id)
                    if (
                        key in active[event_type]
                        or (*key, event_date) in withdrawn_dates[event_type]
                    ):
                        proposal.skipped.append(Row(where, reason="Already there"))
                        continue

                if member_id not in members:
                    proposal.new.append(
                        ImportRow(
                            member_id,
                            detail=where,
                            values={"id": member_id},
                            is_member=True,
                        )
                    )
                    members.add(member_id)
                elif filename == MEMBERS:
                    proposal.skipped.append(
                        Row(member_id, detail=where, reason="Already there")
                    )

                if filename == COMPLETIONS:
                    values = {
                        "member_id": member_id,
                        "item_id": item_id,
                        "date": event_date,
                        "type_id": event_type,
                    }
                    detail = f"{where}; {'presented' if badge else 'completion'} date: {event_date}"
                    if badge and key not in achieved:
                        detail += "; not achieved yet"
                    proposal.new.append(
                        ImportRow(
                            f"{member_id}: {item_id}",
                            detail=detail,
                            values=values,
                        )
                    )
                    active[event_type].add(key)
            except (ValueError, TypeError) as exc:
                proposal.problems.append(Row(where, reason=str(exc)))
    return proposal


@action(kind="change", level="owner")
def apply_members_import(person, files, mode):
    """Save usable members and completions together."""

    def apply():
        proposal = propose_members_import(person, files, mode)
        catalogue = Proposal(
            proposal.title,
            new=[row for row in proposal.new if isinstance(row, CatalogueRow)],
            changed=proposal.changed,
        )
        _save_catalogue(person, catalogue)
        for row in proposal.new[len(catalogue.new) :]:
            record = Member(**row.values) if row.is_member else Event(**row.values)
            stamp(record, person)
            if row.is_member:
                record.created_by = record.changed_by
                record.created_at = record.changed_at
            record.save(force_insert=True)
        return {
            "new": len(catalogue.new),
            "changed": len(proposal.changed),
            "members": sum(
                isinstance(row, ImportRow) and row.is_member for row in proposal.new
            ),
            "completions": sum(
                isinstance(row, ImportRow) and row.values.get("type_id") == "COMPLETED"
                for row in proposal.new
            ),
            "presented": sum(
                isinstance(row, ImportRow) and row.values.get("type_id") == "PRESENTED"
                for row in proposal.new
            ),
        }

    return apply_all_or_nothing(apply)
