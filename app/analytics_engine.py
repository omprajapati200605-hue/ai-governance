import csv
import io
import json
import math
from collections import Counter, defaultdict
from statistics import mean, median


CHART_TYPES = {"bar", "line", "pie", "scatter", "histogram", "heatmap"}


def parse_csv(content: str) -> list[dict]:
    return [dict(row) for row in csv.DictReader(io.StringIO(content))]


def parse_json(content: str) -> list[dict]:
    value = json.loads(content)
    if isinstance(value, dict):
        if isinstance(value.get("rows"), list):
            value = value["rows"]
        elif isinstance(value.get("data"), list):
            value = value["data"]
        else:
            value = [value]
    if not isinstance(value, list):
        raise ValueError("JSON must contain a list or an object with a rows/data list")
    if not all(isinstance(row, dict) for row in value):
        raise ValueError("Every JSON row must be an object")
    return value


def numeric_value(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    try:
        result = float(str(value).strip().replace(",", ""))
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def clean_rows(rows: list[dict], drop_missing: bool = True) -> tuple[list[dict], dict]:
    if not rows:
        return [], {"original_rows": 0, "cleaned_rows": 0, "removed_rows": 0, "missing_filled": 0}

    columns = list(dict.fromkeys(key for row in rows for key in row))
    missing_filled = 0
    numeric_medians = {}
    for column in columns:
        values = [numeric_value(row.get(column)) for row in rows]
        present = [value for value in values if value is not None]
        if present:
            numeric_medians[column] = median(present)

    cleaned = []
    for row in rows:
        item = {column: row.get(column) for column in columns}
        if drop_missing and any(item[column] in (None, "") for column in columns):
            continue
        for column in columns:
            if item[column] in (None, ""):
                item[column] = numeric_medians[column] if column in numeric_medians else "Unknown"
                missing_filled += 1
        cleaned.append(item)

    return cleaned, {
        "original_rows": len(rows),
        "cleaned_rows": len(cleaned),
        "removed_rows": len(rows) - len(cleaned),
        "missing_filled": missing_filled,
    }


def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {"rows": 0, "columns": {}}

    columns = list(dict.fromkeys(key for row in rows for key in row))
    result = {}
    for column in columns:
        values = [row.get(column) for row in rows]
        numeric = [numeric_value(value) for value in values]
        present_numeric = [value for value in numeric if value is not None]
        missing = sum(value in (None, "") for value in values)
        if len(present_numeric) >= max(1, len(values) * 0.6):
            result[column] = {
                "type": "number",
                "count": len(present_numeric),
                "missing": missing,
                "min": round(min(present_numeric), 6),
                "max": round(max(present_numeric), 6),
                "mean": round(mean(present_numeric), 6),
                "median": round(median(present_numeric), 6),
                "sum": round(sum(present_numeric), 6),
            }
        else:
            counts = Counter(str(value) for value in values if value not in (None, ""))
            result[column] = {
                "type": "category",
                "count": sum(counts.values()),
                "missing": missing,
                "unique": len(counts),
                "top_values": [{"value": value, "count": count} for value, count in counts.most_common(10)],
            }
    return {"rows": len(rows), "columns": result}


def choose_columns(rows: list[dict], x: str | None, y: str | None) -> tuple[str, str]:
    columns = list(dict.fromkeys(key for row in rows for key in row))
    if not columns:
        raise ValueError("Dataset has no columns")
    numeric_columns = [
        column for column in columns
        if sum(numeric_value(row.get(column)) is not None for row in rows) >= max(1, len(rows) * 0.6)
    ]
    x_column = x if x in columns else (numeric_columns[-1] if len(numeric_columns) == 1 else columns[0])
    y_column = y if y in columns else (numeric_columns[0] if numeric_columns else columns[-1])
    return x_column, y_column


def trend_analysis(rows: list[dict], x: str, y: str) -> dict:
    points = []
    for index, row in enumerate(rows):
        x_value = numeric_value(row.get(x))
        y_value = numeric_value(row.get(y))
        if x_value is None:
            x_value = float(index)
        if y_value is not None:
            points.append((x_value, y_value))
    if len(points) < 2:
        return {"available": False, "direction": "insufficient_data", "slope": 0}

    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    x_mean = mean(xs)
    y_mean = mean(ys)
    denominator = sum((value - x_mean) ** 2 for value in xs)
    slope = sum((x - x_mean) * (y - y_mean) for x, y in points) / denominator if denominator else 0
    return {
        "available": True,
        "direction": "increasing" if slope > 0 else "decreasing" if slope < 0 else "flat",
        "slope": round(slope, 6),
        "start": round(ys[0], 6),
        "end": round(ys[-1], 6),
    }


def comparison_analysis(rows: list[dict], group_by: str | None, y: str) -> dict:
    if not group_by:
        return {"available": False}
    groups = defaultdict(list)
    for row in rows:
        value = numeric_value(row.get(y))
        if value is not None:
            groups[str(row.get(group_by, "Unknown"))].append(value)
    if not groups:
        return {"available": False}
    return {
        "available": True,
        "groups": [
            {"name": name, "count": len(values), "mean": round(mean(values), 6), "sum": round(sum(values), 6)}
            for name, values in sorted(groups.items())
        ],
    }


def build_chart(rows: list[dict], chart_type: str, x: str, y: str, group_by: str | None = None) -> dict:
    if chart_type not in CHART_TYPES:
        raise ValueError(f"chart_type must be one of: {', '.join(sorted(CHART_TYPES))}")

    if chart_type == "pie":
        counts = Counter(str(row.get(x, "Unknown")) for row in rows)
        labels = list(counts)
        values = [counts[label] for label in labels]
        return {"type": chart_type, "labels": labels, "datasets": [{"name": x, "values": values}]}
    elif chart_type == "histogram":
        values = [numeric_value(row.get(y)) for row in rows]
        values = [value for value in values if value is not None]
        if not values:
            labels, bars = [], []
        else:
            low, high = min(values), max(values)
            bucket_count = min(10, max(1, int(math.sqrt(len(values)))))
            width = (high - low) / bucket_count if high != low else 1
            buckets = [0] * bucket_count
            for value in values:
                index = min(bucket_count - 1, int((value - low) / width)) if width else 0
                buckets[index] += 1
            labels = [round(low + width * i, 3) for i in range(bucket_count)]
            bars = buckets
        return {"type": chart_type, "labels": labels, "datasets": [{"name": y, "values": bars}]}
    elif chart_type == "heatmap":
        labels = sorted({str(row.get(x, "Unknown")) for row in rows})
        series = sorted({str(row.get(group_by, "Value")) for row in rows}) if group_by else [y]
        matrix = []
        for label in labels:
            matrix.append([
                sum(numeric_value(row.get(y)) or 0 for row in rows if str(row.get(x, "Unknown")) == label and (not group_by or str(row.get(group_by, "Value")) == series_name))
                for series_name in series
            ])
        return {"type": chart_type, "labels": labels, "series": series, "matrix": matrix}
    else:
        labels = [str(row.get(x, index)) for index, row in enumerate(rows)]
        values = [numeric_value(row.get(y)) or 0 for row in rows]
        if chart_type == "scatter":
            labels = [str(row.get(x, index)) for index, row in enumerate(rows)]
            values = [
                [
                    numeric_value(row.get(x)) if numeric_value(row.get(x)) is not None else index,
                    numeric_value(row.get(y)),
                ]
                for index, row in enumerate(rows)
            ]
        return {"type": chart_type, "labels": labels, "datasets": [{"name": y, "values": values}]}
