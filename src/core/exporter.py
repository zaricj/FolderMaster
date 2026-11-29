"""
DataFrame export to CSV and Excel (ported from tools/fileinventory/core/exporter.py).

Both functions are pure (no Qt) and are executed on a worker thread by the GUI.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

EXCEL_MAX_ROWS = 1_048_575  # 1,048,576 minus the header row
_SHEET_NAME = "Result"


def export_to_csv(data: pd.DataFrame, save_as_path: str, delimiter: str = ";") -> str:
    """Write ``data`` as CSV. UTF-8 with BOM so Excel detects the encoding (umlauts etc.)."""
    output_path = Path(save_as_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(output_path, sep=delimiter, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S")
    return str(output_path)


def export_to_excel(data: pd.DataFrame, save_as_path: str, sheet_name: str = _SHEET_NAME) -> str:
    """Write ``data`` as a formatted Excel table (filter buttons, banded rows, fitted columns)."""
    if len(data.index) > EXCEL_MAX_ROWS:
        raise ValueError(
            f"Excel supports at most {EXCEL_MAX_ROWS:,} rows, but the data has {len(data.index):,}. "
            "Export to CSV instead, or filter the table first."
        )
    output_path = Path(save_as_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet_name = re.sub(r"[\[\]:*?/\\]", "_", sheet_name)[:31] or _SHEET_NAME

    # Nullable integer columns (Int64) with <NA> are converted to float/object for xlsxwriter
    frame = data.copy()
    for col in frame.columns:
        if pd.api.types.is_extension_array_dtype(frame[col].dtype) and pd.api.types.is_integer_dtype(frame[col].dtype):
            frame[col] = frame[col].astype("float64")

    with pd.ExcelWriter(output_path, engine="xlsxwriter", datetime_format="yyyy-mm-dd hh:mm:ss") as writer:
        frame.to_excel(writer, sheet_name=sheet_name, index=False)
        worksheet = writer.sheets[sheet_name]
        workbook = writer.book
        max_row, max_col = frame.shape
        if max_col == 0:
            return str(output_path)

        worksheet.add_table(
            0, 0, max(max_row, 1), max_col - 1,
            {
                "columns": [{"header": str(col)} for col in frame.columns],
                "style": "Table Style Medium 2",
                "name": "Table_" + re.sub(r"\W", "_", sheet_name),
                "autofilter": True,
            },
        )
        worksheet.freeze_panes(1, 0)

        int_fmt = workbook.add_format({"num_format": "#,##0"})
        for idx, col in enumerate(frame.columns):
            series = frame[col]
            # pandas 3 keeps missing values as NaN even after astype(str): measure explicitly
            sample = [len(str(v)) for v in series.head(2000).tolist() if not pd.isna(v)]
            width = max([len(str(col))] + sample) + 2
            if pd.api.types.is_datetime64_any_dtype(series.dtype):
                width = max(width, 20)
            cell_format = int_fmt if pd.api.types.is_numeric_dtype(series.dtype) and not pd.api.types.is_bool_dtype(series.dtype) else None
            worksheet.set_column(idx, idx, min(max(width, 8), 80), cell_format)

    return str(output_path)
