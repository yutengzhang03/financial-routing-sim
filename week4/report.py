"""Keep the original stdin-to-ZIP worker entry point for existing scripts."""

from .simulation.report import compute, encode, main

__all__ = ["compute", "encode", "main"]

if __name__ == "__main__":
    main()
