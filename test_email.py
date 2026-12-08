from email_notifications import send_missing_item_email

if __name__ == "__main__":
    recipient = input("Enter your test recipient email address: ").strip()
    if not recipient:
        raise SystemExit("No recipient provided.")
    send_missing_item_email(recipient, "Black Sony Headphones", "Library", "2026-09-09")
    print("Test email sent.")
