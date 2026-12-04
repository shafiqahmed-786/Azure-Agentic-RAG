"""Safe pandas aggregations over an uploaded CSV. Never eval()s user code."""
from __future__ import annotations

import io

import pandas as pd


def load_csv(data: bytes) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(data))


def describe_csv(df: pd.DataFrame) -> dict:
    return {
        "rows": int(len(df)),
        "columns": list(df.columns),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
        "null_counts": {c: int(df[c].isna().sum()) for c in df.columns},
    }


def aggregate(df: pd.DataFrame, operation: str, column: str | None = None,
              group_by: str | None = None) -> dict:
    """operation: describe|count|mean|sum|min|max|filter. Columns must exist (allowlist = df columns)."""
    if group_by and group_by not in df.columns:
        raise ValueError(f"Unknown column: {group_by}")
    if column and column not in df.columns:
        raise ValueError(f"Unknown column: {column}")
    if operation == "describe":
        return describe_csv(df)
    if operation == "count":
        if group_by:
            return df.groupby(group_by).size().to_dict()
        return {"count": int(len(df))}
    if operation in ("mean", "sum", "min", "max"):
        if not column:
            raise ValueError("column is required for numeric aggregation")
        series = pd.to_numeric(df[column], errors="coerce")
        fn = {"mean": series.mean, "sum": series.sum, "min": series.min, "max": series.max}[operation]
        if group_by:
            return df.assign(_v=series).groupby(group_by)["_v"].agg(operation).to_dict()
        return {operation: float(fn()) if pd.notna(fn()) else None}
    raise ValueError(f"Unsupported operation: {operation}")


def filter_csv(df: pd.DataFrame, column: str, value: str, limit: int = 10) -> list[dict]:
    if column not in df.columns:
        raise ValueError(f"Unknown column: {column}")
    out = df[df[column].astype(str) == str(value)].head(limit)
    return out.to_dict(orient="records")
