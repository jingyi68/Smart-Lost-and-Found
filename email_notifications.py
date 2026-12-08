import os
import smtplib

from email.message import EmailMessage
from dotenv import load_dotenv

from database import get_db_connection


load_dotenv()


EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")

print("Email loaded:", EMAIL_ADDRESS)
print("App password loaded:", EMAIL_APP_PASSWORD is not None)


# Send missing item email
def send_missing_item_email(
    recipient_email,
    item_name,
    location,
    item_date
):

    message = EmailMessage()

    message["Subject"] = (
        f"Missing Item Alert - {item_name}"
    )

    message["From"] = EMAIL_ADDRESS
    message["To"] = recipient_email

    message.set_content(
        f"""
A missing item has been reported on campus.

Item: {item_name}
Location: {location}
Date Lost: {item_date}

Please check the Smart Campus Lost & Found system
if you have seen or found this item.
        """
    )


    with smtplib.SMTP(
        "smtp.gmail.com",
        587,
        timeout=20
    ) as server:

        server.starttls()

        server.login(
            EMAIL_ADDRESS,
            EMAIL_APP_PASSWORD
        )

        server.send_message(message)
        

# Notify all users about a missing item
def email_users_about_missing_item(item_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    # Get the missing item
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


    # Get all users who have email notifications enabled and are not the one who reported the missing item
    cursor.execute(
        """
        SELECT email
        FROM users
        WHERE user_id != %s
        AND email_verified = TRUE
        AND email_notifications = TRUE
        """,
        (item["user_id"],)
    )

    users = cursor.fetchall()


    cursor.close()
    connection.close()


    for user in users:

        try:

            send_missing_item_email(
                user["email"],
                item["item_name"],
                item["location"],
                item["item_date"]
            )

            print(
                "Email sent to:",
                user["email"]
            )


        except Exception as error:

            print(
                "Email failed for",
                user["email"],
                ":",
                error
            )
            

# Verification email for new users         
def send_verification_email(
    recipient_email,
    verification_link
):

    message = EmailMessage()

    message["Subject"] = (
        "Verify Your Smart Campus Lost & Found Account"
    )

    message["From"] = EMAIL_ADDRESS
    message["To"] = recipient_email

    message.set_content(
        f"""
Welcome to Smart Campus Lost & Found.

Please verify your email address by opening the link below:

{verification_link}

If you did not create this account, you can ignore this email.
        """
    )

    with smtplib.SMTP(
        "smtp.gmail.com",
        587,
        timeout=20
    ) as server:

        server.starttls()

        server.login(
            EMAIL_ADDRESS,
            EMAIL_APP_PASSWORD
        )

        server.send_message(message)
        
# Send owner found item email notification for potential matches only 
def email_owner_about_new_found_matches(found_item_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Find matching LOST reports for this newly reported FOUND item
    cursor.execute(
        """
        SELECT
            m.match_id,
            m.overall_score,

            lost.item_name AS lost_item_name,
            found.item_name AS found_item_name,

            owner.email AS owner_email

        FROM matches AS m

        JOIN items AS lost
            ON m.lost_item_id = lost.item_id

        JOIN items AS found
            ON m.found_item_id = found.item_id

        JOIN users AS owner
            ON lost.user_id = owner.user_id

        WHERE m.found_item_id = %s

        AND m.overall_score > 60

        AND m.match_email_sent_at IS NULL

        AND owner.email_verified = TRUE

        AND owner.email_notifications = TRUE

        AND lost.user_id != found.user_id

        AND lost.status != 'RETURNED'

        AND found.status != 'RETURNED'
        """,
        (found_item_id,)
    )

    potential_matches = cursor.fetchall()

    # Send an individual email for each qualifying match
    for match in potential_matches:

        try:

            message = EmailMessage()

            message["Subject"] = (
                "Potential Match Found - Smart Campus Lost & Found"
            )

            message["From"] = EMAIL_ADDRESS
            message["To"] = match["owner_email"]

            message.set_content(
                f"""
Hello,

Good news! A newly reported found item may match
one of your missing-item reports.

YOUR MISSING ITEM:
{match['lost_item_name']}

POSSIBLE FOUND ITEM:
{match['found_item_name']}

Overall Similarity Score:
{match['overall_score']}/100

Please log in to Smart Campus Lost & Found
and visit the Potential Matches page to
view the report.

IMPORTANT:
This is only a potential match, not confirmation
that the item belongs to you.

Please wait until the found item has been confirmed
as received by Student Affairs before visiting
for physical ownership verification.

Smart Campus Lost & Found
                """
            )

            # Send the email using the configured Gmail account
            with smtplib.SMTP(
                "smtp.gmail.com",
                587,
                timeout=20
            ) as server:

                server.starttls()

                server.login(
                    EMAIL_ADDRESS,
                    EMAIL_APP_PASSWORD
                )

                server.send_message(message)

            # Record that the email was sent
            cursor.execute(
                """
                UPDATE matches
                SET match_email_sent_at = NOW()
                WHERE match_id = %s
                AND match_email_sent_at IS NULL
                """,
                (match["match_id"],)
            )

            connection.commit()

            print(
                "Potential match email sent to:",
                match["owner_email"]
            )

        except Exception as error:

            connection.rollback()

            print(
                "Potential match email failed:",
                error
            )

    cursor.close()
    connection.close()