"""
Standalone entry point for the copy toolkit.

The implementation lives in ``src/core/copy_toolkit.py`` (shared with the FolderMaster GUI's
"Copy Toolkit" page). This file keeps the old workflow working:

  python tools/copy_toolkit.py list Profiles_to_copy.txt --src E:\\Exports --dest E:\\Out --ext .xml
  python tools/copy_toolkit.py folder --src E:\\Logs --dest E:\\AllLogs --pattern *.log --dry-run

Run it without arguments to execute the jobs configured at the bottom of this file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make "src" importable

from src.core.copy_toolkit import *  # noqa: E402,F401,F403  (re-export the public API)
from src.core.copy_toolkit import copy_from_folder, copy_from_list, main  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main())

    # ---- No CLI arguments: edit and run the jobs below directly (e.g. from the IDE) ----

    # Copy the profiles named in a text file (one name per line)
    copy_from_list(
        r"E:\Downloads\Profiles_to_copy.txt",
        source_dir=r"E:\Downloads\ProfileExportEcht",
        dest_dir=r"E:\Downloads\CopyProfileExportEcht",
        extension=".xml",
    )

    # Lobster: keep only exported profiles that are listed in each system's CSV
    # downloads = Path(r"C:\Users\ZaricJ\Downloads")
    # export_test = downloads / "Lobster Profile Export" / "ProfileExportTest"
    # export_prod = downloads / "Lobster Profile Export" / "ProfileExportEcht"
    # for csv_name, src in [("FimoxTest", export_test), ("OSDBTest", export_test),
    #                       ("FimoxEcht", export_prod), ("OSDBEcht", export_prod)]:
    #     copy_from_list(downloads / f"{csv_name}.csv", source_dir=src,
    #                    dest_dir=downloads / csv_name, extension=".xml", column=0)

    # Pull all XML profile exports from the network share, keeping subfolders
    # copy_from_folder(r"\\nesist02\e$\ProfilileXMLExport", r"C:\Users\ZaricJ\Downloads\ProfileExportTest",
    #                  patterns=["*.xml"], layout="preserve", workers=16)

    # Collect all .log files from a folder tree into one folder
    # copy_from_folder(r"E:\Logs", r"E:\AllLogs", patterns=["*.log"], on_conflict="rename")
