"""Compatibility entry point for the transparent Rama artwork. Node 18+ and ImageMagick 7."""
from pathlib import Path
import subprocess


def build():
    subprocess.run(["node", str(Path(__file__).with_name("animate-rama.cjs")), "--lighting"], check=True)


if __name__ == "__main__":
    build()
