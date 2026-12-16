"""Allow ``python -m storyreel plan ...`` / ``python -m storyreel validate ...``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
