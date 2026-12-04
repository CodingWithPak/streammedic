"""Rebuild the logo files: ``python -m streammedic.assets``."""

from streammedic.assets import logo

if __name__ == "__main__":
    for path in logo.write_all(logo.ASSET_DIR):
        print(path.name)
