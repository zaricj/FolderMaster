<p align="center">
  <img src="src\assets\icons\sizes\icon_128.png" width="128" alt="FolderMaster icon">
</p>

<h1 align="center">Folder Master </h1>

<p align="center">A PySide6 desktop suite for everyday file operations: organize folders, copy files in bulk,
and produce file inventories that can be exported to CSV or Excel.</p>

---

## Features

### Organizer

- Sort the files of a folder into sub-folders by **custom rules** (extension lists, saved in
  `src/rules/rules.json`), by **file category** (Images, Documents, Archives, …) or by **modified date**.
- **Preview** shows every planned move before anything changes.
- Conflict policy: keep both (rename), skip, or overwrite. Overwritten files are kept in a hidden
  `.foldermaster-overwritten` folder until the run can no longer be undone (next run or closing the app).
- **Undo last run** moves the files back, restores overwritten files and removes the folders the run
  created (folders you already had are never removed). Files that could not be restored stay in the
  undo log, so the undo can be retried.
- Folder tree with back navigation and recent folders.

### Copy Toolkit

GUI for `src/core/copy_toolkit.py`, a fast multithreaded copier.

- Copy from a **folder** (include/exclude globs, optional recursion) or from a **list file**
  (txt, csv/tsv with column index or header name, json).
- Flat or structure-preserving layout; update/overwrite/skip/rename for existing files.
- Dry run, retries for transient errors, optional report file, per-file result table.
- Still usable from the command line: `python tools/copy_toolkit.py --help`.

### File Inventory

- Scan a folder (local or network share) into a sortable table: name, extension, size, line
  count, created/modified dates, plus optional folder rows with total size and file count.
- **Summary by type** tab and KPI tiles.

### Every table

- Light, dark or automatic (follows the OS) theme, switchable from the sidebar or with Ctrl+Shift+L.
- Instant search across all columns, click a header to sort, and copy rows with Ctrl+C (they paste cleanly into Excel).
- Right-click to open a file or show it in Explorer.
- **Export** to Excel (formatted table) or CSV (semicolon or comma, UTF-8 with BOM).

All long-running work (scanning, moving, copying, exporting) runs on background threads with
progress reporting and cancellation, so the window stays responsive.

## Installation

Requires Python 3.14+.

```shell
uv sync          # or: pip install -r requirements.txt
uv run main.py   # or: python main.py
```

## Project layout

```text
main.py                    entry point (theme, MVC wiring)
src/core/                  Qt-free logic: organizer, copy_toolkit, inventory, exporter
src/workers/task_worker.py QThread worker-object runner (progress, cancel, clean shutdown)
src/models/                OrganizerModel (state), DataFrameModel (table model)
src/controllers/           one controller per page + export controller
src/views/                 main window shell, pages and reusable widgets (no business logic)
src/views/theme.py         light/dark palettes and the ThemeManager
src/assets/styles/         default.qss – all visual styling (@token template filled per theme)
tools/                     standalone copy_toolkit CLI and the original fileinventory app
```

## Screenshots of the GUI

![FolderMaster Organizer Tab](docs/images/FolderMaster_organizer_tab.png)
![FolderMaster Copy Toolkit Tab](docs/images/FolderMaster_copy-toolkit_tab.png)
![FolderMaster File Inventory Tab](docs/images/FolderMaster_file-inventory_tab.png)
