"""Main entry point for the application."""

import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main() -> None:
    """Start the main application."""
    logger.debug("Starting the application...")


if __name__ == "__main__":
    main()
