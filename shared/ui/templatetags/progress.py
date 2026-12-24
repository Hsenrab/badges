from uuid import uuid4

from django import template

register = template.Library()


@register.simple_tag
def progress_data(done, needed, flags, unit, size, show_percent, labels, label):
    if flags is not None and flags != "":
        flags = list(flags)
        parts_count = len(flags)
        needed = parts_count if needed is None or needed == "" else max(0, int(needed))
        done = sum(bool(flag) for flag in flags)
    else:
        done = max(0, int(done or 0))
        needed = max(0, int(needed or 0))
        parts_count = needed
        flags = [index < done for index in range(min(needed, 12))]

    parts = [str(index) for index, flag in enumerate(flags, 1) if flag]
    description = f"{done} of {needed}"
    if unit:
        description += f" {unit}"
    description += " done"
    if parts and parts_count <= 12 and not unit:
        description += ": parts " + ", ".join(parts[:-1])
        if len(parts) > 1:
            description += " and "
        description += parts[-1]

    size = size if size in ("full", "compact", "mini") else "auto"
    smooth = bool(unit) or parts_count > 12
    labels = list(labels or []) if not smooth and size != "mini" else []
    labelled = any(item and item.get("title") for item in labels[: len(flags)])
    prefix = f"bar-{uuid4().hex}" if labelled else ""
    segments = [
        {
            "done": flag,
            "label": labels[index] if index < len(labels) else None,
            "id": f"{prefix}-{index + 1}",
        }
        for index, flag in enumerate(flags)
    ]

    return {
        "done": done,
        "needed": needed,
        "flags": flags,
        "unit": unit,
        "size": size,
        "show_percent": show_percent is not False,
        "smooth": smooth,
        "percent": round(done * 100 / needed) if needed else 0,
        "value": min(done, needed),
        "max": needed or 1,
        "extra": max(done - needed, 0),
        "description": description,
        "group_description": f"{label + ': ' if label else ''}{done} of {needed} done",
        "labelled": labelled,
        "segments": segments,
        "element": "div" if labelled else "span",
    }
