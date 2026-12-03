"""Rebuild the logo files: ``python -m pchealth.assets``."""

from pchealth.assets import logo

if __name__ == "__main__":
    for path in logo.write_all(logo.ASSET_DIR):
        print(path.name)
