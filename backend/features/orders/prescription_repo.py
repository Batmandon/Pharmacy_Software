from features.auth.auth_repo import get_user
from features.orders.order_repo import OrderRepository
from features.orders.prescription_model import AdminPrescriptionReview,ConfirmPrescriptionOrder
from shared.pricing import selling_price


class PrescriptionRepository:
    def __init__(self, conn):
        self.conn = conn

    def get_user_identity(self, email: str) -> tuple[int | None, str | None]:
        """Return (user_id, role) for the given email, or (None, None) if not found."""
        with self.conn.cursor() as cur:
            user = get_user(cur, email, ("id", "role"))
            if user is None:
                return None, None
            return user["id"], user["role"]

    def create_prescription(
        self,
        user_id: int,
        file_path: str,
        patient_name: str,
        contact_number: str,
        notes: str | None,
    ):
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO prescriptions (
                    user_id, file_path, patient_name, contact_number, notes
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, status, patient_name, contact_number, notes, created_at
                """,
                (user_id, file_path, patient_name, contact_number, notes),
            )
            return cur.fetchone()

    def _attach_items(self, cur, prescriptions: list[dict]) -> list[dict]:
        if not prescriptions:
            return prescriptions

        by_id = {}
        for prescription in prescriptions:
            prescription["items"] = []
            by_id[prescription["id"]] = prescription

        cur.execute(
            """
            SELECT pi.prescription_id,
                   pi.product_id,
                   pi.quantity,
                   p.name,
                   COALESCE((
                       SELECT SUM(b.quantity)
                       FROM batches b
                       WHERE b.product_id = p.id
                         AND b.quantity > 0
                         AND b.expiry_date >= CURRENT_DATE
                   ), 0) AS available_stock,
                   fb.mrp,
                   fb.discount_percent
            FROM prescription_items pi
            JOIN products p ON p.id = pi.product_id
            LEFT JOIN LATERAL (
                SELECT b.mrp, b.discount_percent
                FROM batches b
                WHERE b.product_id = p.id
                  AND b.quantity > 0
                  AND b.expiry_date >= CURRENT_DATE
                ORDER BY b.expiry_date, b.id
                LIMIT 1
            ) fb ON TRUE
            WHERE pi.prescription_id = ANY(%s)
            ORDER BY pi.prescription_id, pi.id
            """,
            (list(by_id.keys()),),
        )
        for row in cur.fetchall():
            price = (
                selling_price(row["mrp"], row["discount_percent"])
                if row["mrp"] is not None
                else None
            )
            by_id[row["prescription_id"]]["items"].append(
                {
                    "product_id": row["product_id"],
                    "name": row["name"],
                    "quantity": row["quantity"],
                    "price": price,
                    "available_stock": row["available_stock"],
                }
            )
        return prescriptions

    def list_customer_prescriptions(self, user_id: int) -> list[dict]:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, status, patient_name, contact_number, notes,
                       pharmacist_note, reject_reason, created_at
                FROM prescriptions
                WHERE user_id = %s
                ORDER BY created_at DESC, id DESC
                """,
                (user_id,),
            )
            prescriptions = cur.fetchall()
            return self._attach_items(cur, prescriptions)

    def get_prescription_file_info(self, prescription_id: int):
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, user_id, file_path
                FROM prescriptions
                WHERE id = %s
                """,
                (prescription_id,),
            )
            return cur.fetchone()

    def list_admin_prescriptions(
        self,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict:
        offset = (page - 1) * page_size
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.id,
                       u.email AS customer_email,
                       p.patient_name,
                       p.contact_number,
                       p.notes,
                       p.status,
                       p.pharmacist_note,
                       p.reject_reason,
                       p.reviewed_by,
                       p.reviewed_at,
                       p.created_at
                FROM prescriptions p
                JOIN users u ON u.id = p.user_id
                WHERE (%s::text IS NULL OR p.status = %s::text)
                ORDER BY p.created_at DESC, p.id DESC
                LIMIT %s OFFSET %s
                """,
                (status_filter, status_filter, page_size, offset),
            )
            items = self._attach_items(cur, cur.fetchall())

            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM prescriptions
                WHERE (%s::text IS NULL OR status = %s::text)
                """,
                (status_filter, status_filter),
            )
            total = cur.fetchone()["total"]

        return {"items": items, "page": page, "page_size": page_size, "total": total}

    def review_prescription(
        self,
        prescription_id: int,
        reviewer_email: str,
        review: AdminPrescriptionReview,
    ):
        with self.conn.transaction():
            with self.conn.cursor() as cur:
                reviewer = get_user(cur, reviewer_email, ("id",))
                if reviewer is None:
                    return {
                        "error": "Authenticated admin no longer exists.",
                        "status_code": 401,
                    }

                cur.execute(
                    "SELECT id FROM prescriptions WHERE id = %s FOR UPDATE",
                    (prescription_id,),
                )
                if cur.fetchone() is None:
                    return {
                        "error": f"Prescription with ID {prescription_id} does not exist.",
                        "status_code": 404,
                    }

                if review.items:
                    product_ids = [item.product_id for item in review.items]
                    cur.execute(
                        "SELECT id FROM products WHERE id = ANY(%s)",
                        (product_ids,),
                    )
                    found_ids = {row["id"] for row in cur.fetchall()}
                    missing_ids = [pid for pid in product_ids if pid not in found_ids]
                    if missing_ids:
                        return {
                            "error": f"Product with ID {missing_ids[0]} does not exist.",
                            "status_code": 404,
                        }

                cur.execute(
                    "DELETE FROM prescription_items WHERE prescription_id = %s",
                    (prescription_id,),
                )
                if review.items:
                    cur.executemany(
                        """
                        INSERT INTO prescription_items (prescription_id, product_id, quantity)
                        VALUES (%s, %s, %s)
                        """,
                        [
                            (prescription_id, item.product_id, item.quantity)
                            for item in review.items
                        ],
                    )

                cur.execute(
                    """
                    UPDATE prescriptions
                    SET status = %s,
                        reviewed_by = %s,
                        reviewed_at = now(),
                        reject_reason = %s,
                        pharmacist_note = %s
                    WHERE id = %s
                    RETURNING id, status, reviewed_by, reviewed_at,
                              reject_reason, pharmacist_note
                    """,
                    (
                        review.status,
                        reviewer["id"],
                        review.reject_reason,
                        review.pharmacist_note,
                        prescription_id,
                    ),
                )
                result = cur.fetchone()
                result["items"] = [
                    {"product_id": item.product_id, "quantity": item.quantity}
                    for item in review.items
                ]
                return result

    def confirm_prescription_order(
        self,
        prescription_id: int,
        user_id: int,
        payload: ConfirmPrescriptionOrder,
    ) -> dict:
        with self.conn.transaction():
            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, status
                    FROM prescriptions
                    WHERE id = %s AND user_id = %s
                    FOR UPDATE
                    """,
                    (prescription_id, user_id),
                )
                prescription = cur.fetchone()
                if prescription is None:
                    return {
                        "error": f"Prescription with ID {prescription_id} does not exist.",
                        "status_code": 404,
                    }

                if prescription["status"] not in (
                    "approved",
                    "awaiting_customer_confirmation",
                ):
                    return {
                        "error": (
                            "Prescription cannot be ordered while status is "
                            f"'{prescription['status']}'."
                        ),
                        "status_code": 409,
                    }

                cur.execute(
                    """
                    SELECT pi.product_id, pi.quantity, p.name, p.schedule, p.is_active
                    FROM prescription_items pi
                    JOIN products p ON p.id = pi.product_id
                    WHERE pi.prescription_id = %s
                    ORDER BY pi.product_id
                    """,
                    (prescription_id,),
                )
                items = cur.fetchall()
                if not items:
                    return {
                        "error": "No medicines have been assigned to this prescription.",
                        "status_code": 400,
                    }

                order_result = OrderRepository(self.conn).create_order_from_items(
                    cur,
                    user_id=user_id,
                    items=items,
                    address_id=payload.address_id,
                    payment_method=payload.payment_method,
                    delivery_preference=payload.delivery_preference,
                    prescription_id=prescription_id,
                    allow_rx=True,
                )
                return {"message": "Order placed successfully", **order_result}
