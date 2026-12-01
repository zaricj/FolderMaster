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

    # Remember the original dtypes: the number format depends on them (see below)
    original_dtypes = list(data.dtypes)

    # Nullable integer columns (Int64) with <NA> are converted to float/object for xlsxwriter
    frame = data.copy()
    for idx, dtype in enumerate(original_dtypes):
        if pd.api.types.is_extension_array_dtype(dtype) and pd.api.types.is_integer_dtype(dtype):
            frame.isetitem(idx, frame.iloc[:, idx].astype("float64"))

    # File names are data, never formulas or links: "=1+1.txt" must not become a formula and a
    # URL-like name must not become a hyperlink.
    engine_kwargs = {"options": {"strings_to_formulas": False, "strings_to_urls": False}}
    with pd.ExcelWriter(output_path, engine="xlsxwriter", datetime_format="yyyy-mm-dd hh:mm:ss",
                        engine_kwargs=engine_kwargs) as writer:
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
        float_fmt = workbook.add_format({"num_format": "#,##0.00"})
        for idx, col in enumerate(frame.columns):
            series = frame.iloc[:, idx]
            dtype = original_dtypes[idx]
            # pandas 3 keeps missing values as NaN even after astype(str): measure explicitly
            sample = [len(str(v)) for v in series.head(2000).tolist() if not pd.isna(v)]
            width = max([len(str(col))] + sample) + 2
            if pd.api.types.is_datetime64_any_dtype(dtype):
                width = max(width, 20)
            if pd.api.types.is_bool_dtype(dtype) or not pd.api.types.is_numeric_dtype(dtype):
                cell_format = None
            elif pd.api.types.is_integer_dtype(dtype):
                cell_format = int_fmt  # judged on the original dtype: Int64 was converted to float above
            else:
                cell_format = float_fmt  # e.g. "Share %" - an integer format would hide the decimals
            worksheet.set_column(idx, idx, min(max(width, 8), 80), cell_format)

    return str(output_path)
