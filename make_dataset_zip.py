from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

output_folder = Path("outputs")
csv_files = sorted(output_folder.glob("*.csv"))

print("CSV files found:", len(csv_files))

if len(csv_files) != 15:
    raise ValueError(
        f"Expected 15 CSV files, but found {len(csv_files)}. "
        "Check your outputs folder before creating the ZIP."
    )

with ZipFile("EcoEdge_15_simulation_CSVs.zip", "w", ZIP_DEFLATED) as zip_file:
    for file in csv_files:
        zip_file.write(file, arcname=file.name)
        print("Added:", file.name)

print("\nZIP created successfully!")