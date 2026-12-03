import logging
from typing import Annotated
from fastapi import Depends


def _configure_app_logger() -> logging.Logger:
    """Return the shared application logger, attaching a default handler once."""
    app_logger = logging.getLogger("shama_medical")
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        app_logger.addHandler(handler)
        app_logger.setLevel(logging.INFO)
        app_logger.propagate = False
    return app_logger


_app_logger = _configure_app_logger()


def get_logger() -> logging.Logger:
    """FastAPI dependency returning the shared application logger."""
    return _app_logger


LoggerDep = Annotated[logging.Logger, Depends(get_logger)]
