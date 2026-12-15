import hmac
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status

import config
from features.products.repository_reads import ReadProductOperation
from shared.deps import DbConn
from shared.notifications import notify_daily_inventory_digest
from shared.schemas import MessageResponse

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _verify_cron_secret(x_cron_secret: str | None) -> None:
    # Incoming X-Cron-Secret header ko constant-time compare_digest se config.CRON_SECRET ke against verify karta hai.
    if not config.CRON_SECRET:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="CRON_SECRET is not configured")
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, config.CRON_SECRET):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid cron secret")


@router.post("/daily-digest", response_model=MessageResponse)
def send_daily_inventory_digest(conn: DbConn, x_cron_secret: Annotated[str | None, Header(alias="X-Cron-Secret")] = None):
    # GitHub Actions cron se call hone par low-stock, expiring (<= 30d), aur expired batches ka digest email bhejta hai.
    # Output flow: secret verify -> DB se 3 alert lists fetch -> digest email send -> counts summary return.
    _verify_cron_secret(x_cron_secret)
    reads = ReadProductOperation(conn)
    low_stock = reads.list_stock_alerts()
    expiring = reads.list_expiry(expired=False, within_days=30, page=1, page_size=50)["items"]
    expired = reads.list_expiry(expired=True, page=1, page_size=50)["items"]

    sent = notify_daily_inventory_digest(low_stock, expiring, expired)
    if not low_stock and not expiring and not expired:
        return {"message": "No stock or expiry alerts today."}
    status_word = "sent" if sent else "skipped"
    return {"message": f"Daily digest {status_word} (low_stock={len(low_stock)}, expiring={len(expiring)}, expired={len(expired)})."}
