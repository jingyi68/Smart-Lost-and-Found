from database import get_db_connection


def notify_users_about_missing_item(item_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Get information about the missing item
    cursor.execute(
        """
        SELECT *
        FROM items
        WHERE item_id = %s
        """,
        (item_id,)
    )

    item = cursor.fetchone()

    if not item:
        cursor.close()
        connection.close()
        return


    # Get every user except the person who created the report
    cursor.execute(
        """
        SELECT user_id
        FROM users
        WHERE user_id != %s
        """,
        (item["user_id"],)
    )

    users = cursor.fetchall()


    message = (
        f"{item['item_name']} was reported missing "
        f"at {item['location']}."
    )


    for user in users:

        cursor.execute(
            """
            INSERT INTO notifications
            (
                user_id,
                item_id,
                message
            )
            VALUES (%s, %s, %s)
            """,
            (
                user["user_id"],
                item_id,
                message
            )
        )


    connection.commit()

    cursor.close()
    connection.close()


def notify_owner_about_new_found_matches(found_item_id):
    """Create one in-app alert per matching owner for a new found report."""
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT
                lost.user_id AS owner_id,
                lost.item_name AS lost_item_name,
                m.overall_score
            FROM matches AS m
            JOIN items AS lost ON m.lost_item_id = lost.item_id
            JOIN items AS found ON m.found_item_id = found.item_id
            WHERE m.found_item_id = %s
                AND m.overall_score > 60
                AND lost.report_type = 'LOST'
                AND found.report_type = 'FOUND'
                AND lost.user_id != found.user_id
                AND lost.status != 'RETURNED'
                AND found.status != 'RETURNED'
                AND NOT EXISTS (
                    SELECT 1 FROM notifications AS n
                    WHERE n.user_id = lost.user_id
                        AND n.item_id = found.item_id
                )
            ORDER BY m.overall_score DESC, m.match_id ASC
            """,
            (found_item_id,)
        )
        matches = cursor.fetchall()
        notified_owners = set()

        for match in matches:
            owner_id = match["owner_id"]
            if owner_id in notified_owners:
                continue

            message = (
                f'A newly reported found item may match your missing item '
                f'"{match["lost_item_name"]}" '
                f'({match["overall_score"]:.2f}% similarity).'
            )

            cursor.execute(
                """
                INSERT INTO notifications (user_id, item_id, message)
                VALUES (%s, %s, %s)
                """,
                (owner_id, found_item_id, message)
            )
            notified_owners.add(owner_id)

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
