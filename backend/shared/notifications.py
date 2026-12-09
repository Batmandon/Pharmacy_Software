from decimal import Decimal
import psycopg

import config
from features.auth.email_service import EmailDeliveryError, send_email
from shared.logger import get_logger

_logger = get_logger()


def notify_email_safe(recipient_email: str | None, subject: str, body: str) -> bool:
    # Email bhejta hai aur error aane par sirf log karta hai taaki main order/prescription flow fail na ho.
    # Output flow: recipient empty ho ya Gmail error aaye toh False return hota hai; successful send par True.
    if not recipient_email:
        return False
    try:
        send_email(recipient_email, subject, body)
        return True
    except EmailDeliveryError as exc:
        _logger.warning("Email notification skipped for %s (%s): %s", recipient_email, subject, exc)
        return False
    except Exception as exc:
        _logger.exception("Unexpected error sending email to %s: %s", recipient_email, exc)
        return False


def notify_admin_safe(subject: str, body: str) -> bool:
    # Configured ADMIN_ALERT_EMAIL (default GMAIL_SENDER_EMAIL) par admin alert email bhejta hai.
    return notify_email_safe(config.ADMIN_ALERT_EMAIL, subject, body)


def get_order_customer_email(conn: psycopg.Connection, order_id: int) -> str | None:
    # Order ID se customer ka email nikalta hai taaki status update notification bheja ja sake.
    with conn.cursor() as cur:
        cur.execute("SELECT u.email FROM orders o JOIN users u ON u.id = o.user_id WHERE o.id = %s", (order_id,))
        row = cur.fetchone()
    return row["email"] if row else None


def get_prescription_customer_email(conn: psycopg.Connection, prescription_id: int) -> str | None:
    # Prescription ID se customer ka email nikalta hai taaki review update notification bheja ja sake.
    with conn.cursor() as cur:
        cur.execute("SELECT u.email FROM prescriptions p JOIN users u ON u.id = p.user_id WHERE p.id = %s", (prescription_id,))
        row = cur.fetchone()
    return row["email"] if row else None


def notify_order_placed(customer_email: str | None, order_id: int, total: Decimal | float | str, payment_method: str) -> None:
    # Naya order place hone par customer ko confirmation email aur admin ko new-order alert bhejta hai.
    notify_email_safe(
        customer_email,
        f"Order #{order_id} Placed - Shama Medical",
        f"Thank you for your order #{order_id}.\nTotal: Rs. {total}\nPayment method: {payment_method}\n\nWe will notify you when your order status updates.",
    )
    notify_admin_safe(
        f"[Admin Alert] New Order #{order_id}",
        f"A new order #{order_id} has been placed.\nCustomer: {customer_email or '-'}\nTotal: Rs. {total}\nPayment: {payment_method}",
    )


def notify_order_status_changed(customer_email: str | None, order_id: int, new_status: str) -> None:
    # Admin jab order status badalta hai (confirmed/shipped/delivered/cancelled) tab customer ko email bhejta hai.
    notify_email_safe(
        customer_email,
        f"Order #{order_id} Update: {new_status.title()} - Shama Medical",
        f"Your order #{order_id} status is now: {new_status}.\n\nThank you for shopping with Shama Medical.",
    )


def notify_prescription_uploaded(customer_email: str | None, prescription_id: int, patient_name: str) -> None:
    # Customer jab prescription upload karta hai tab admin ko review alert email bhejta hai.
    notify_admin_safe(
        f"[Admin Alert] New Prescription #{prescription_id}",
        f"A new prescription #{prescription_id} was uploaded.\nPatient: {patient_name}\nCustomer: {customer_email or '-'}\n\nPlease review it in the Admin Dashboard.",
    )


def notify_prescription_reviewed(customer_email: str | None, prescription_id: int, status: str, reject_reason: str | None = None, pharmacist_note: str | None = None) -> None:
    # Admin review ke baad customer ko status (approved / awaiting_customer_confirmation / rejected) ka email bhejta hai.
    lines = [f"Your prescription #{prescription_id} has been reviewed.", f"Status: {status}"]
    if reject_reason:
        lines.append(f"Reason: {reject_reason}")
    if pharmacist_note:
        lines.append(f"Pharmacist note: {pharmacist_note}")
    if status in ("approved", "awaiting_customer_confirmation"):
        lines.append("\nPlease visit Upload Prescription on Shama Medical to review and confirm your order.")
    notify_email_safe(customer_email, f"Prescription #{prescription_id} Update - Shama Medical", "\n".join(lines))


def notify_prescription_confirmed(customer_email: str | None, prescription_id: int, order_id: int, total: Decimal | float | str) -> None:
    # Customer jab prescription quote confirm karke order banata hai tab customer aur admin dono ko email bhejta hai.
    notify_email_safe(
        customer_email,
        f"Order #{order_id} Confirmed from Prescription #{prescription_id} - Shama Medical",
        f"Your prescription #{prescription_id} has been converted into Order #{order_id}.\nTotal: Rs. {total}",
    )
    notify_admin_safe(
        f"[Admin Alert] Prescription #{prescription_id} Confirmed (Order #{order_id})",
        f"Customer {customer_email or '-'} confirmed prescription #{prescription_id}.\nCreated Order #{order_id} (Total: Rs. {total}).",
    )


def notify_daily_inventory_digest(low_stock_items: list[dict], expiring_items: list[dict], expired_items: list[dict]) -> bool:
    # Daily low-stock, expiring (<= 30 days), aur expired batches ka 1 summary email admin ko bhejta hai.
    # Output flow: agar teeno lists empty hon toh email skip karke False return karta hai; warna summary bhejta hai.
    if not low_stock_items and not expiring_items and not expired_items:
        return False

    sections: list[str] = ["Daily Inventory Alert Summary - Shama Medical\n"]
    if low_stock_items:
        sections.append(f"LOW STOCK ({len(low_stock_items)} products):")
        for item in low_stock_items:
            sections.append(f"- {item['name']} ({item['form']}): {item['current_stock']} left (alert <= {item['alert_threshold']})")
        sections.append("")

    if expiring_items:
        sections.append(f"EXPIRING WITHIN 30 DAYS ({len(expiring_items)} batches):")
        for item in expiring_items:
            sections.append(f"- {item['name']} [Batch {item['batch_no']}]: qty {item['quantity']}, expires {item['expiry_date']} ({item['days_left']}d left)")
        sections.append("")

    if expired_items:
        sections.append(f"EXPIRED IN STOCK ({len(expired_items)} batches):")
        for item in expired_items:
            sections.append(f"- {item['name']} [Batch {item['batch_no']}]: qty {item['quantity']}, expired {item['expiry_date']}")
        sections.append("")

    subject = f"[Admin Digest] Low Stock ({len(low_stock_items)}), Expiring ({len(expiring_items)}), Expired ({len(expired_items)})"
    return notify_admin_safe(subject, "\n".join(sections))


__all__ = [
    "get_order_customer_email",
    "get_prescription_customer_email",
    "notify_admin_safe",
    "notify_daily_inventory_digest",
    "notify_email_safe",
    "notify_order_placed",
    "notify_order_status_changed",
    "notify_prescription_confirmed",
    "notify_prescription_reviewed",
    "notify_prescription_uploaded",
]
