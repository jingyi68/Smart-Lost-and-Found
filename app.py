from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from database import get_db_connection

from matching import generate_matches_for_item

from notifications import (
    notify_users_about_missing_item,
    notify_owner_about_new_found_matches
)

from email_notifications import (email_users_about_missing_item, send_verification_email, email_owner_about_new_found_matches)

from itsdangerous import URLSafeTimedSerializer

from datetime import date
from dotenv import load_dotenv
from PIL import Image, UnidentifiedImageError

import os
from uuid import uuid4


app = Flask(__name__)

# Used by Flask to securely store login sessions
load_dotenv()
app.secret_key = os.getenv("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set FLASK_SECRET_KEY in your .env file before starting Flask.")

serializer = URLSafeTimedSerializer(
    app.secret_key
)


# Upload configuration
UPLOAD_FOLDER = os.path.join("static", "uploads")

ALLOWED_EXTENSIONS = {
    "png",
    "jpg",
    "jpeg",
    "webp"
}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# Maximum upload size = 5 MB
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

# Create the uploads folder if it does not exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# Check image types
def allowed_file(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# Category and Location Options
CATEGORIES = [
    "Electronics",
    "Wallets & Purses",
    "Keys",
    "Bags",
    "Clothing",
    "Accessories",
    "Books & Stationery",
    "Bottles & Containers",
    "Cards & Documents",
    "Other"
]


LOCATIONS = [
    "Library",
    "Cafeteria",
    "Computer Lab",
    "Lecture Hall",
    "Student Lounge",
    "Parking Area",
    "Sports Area",
    "Other"
]


# Index
@app.route("/")
def index():
    return render_template("index.html")

# Register
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        
        email_notifications = (
            "email_notifications" in request.form
        )

        # Convert the password into a secure hash
        password_hash = generate_password_hash(password)

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Check whether email already exists
        cursor.execute(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        )

        existing_user = cursor.fetchone()

        if existing_user:

            cursor.close()
            connection.close()

            flash("An account with this email already exists.")

            return redirect(url_for("register"))

        # Insert new user
        cursor.execute(
            """
            INSERT INTO users
            (
                name,
                email,
                password_hash,
                email_notifications
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                name,
                email,
                password_hash,
                email_notifications
            )
        )

        connection.commit()

        cursor.close()
        connection.close()
        
        # Generate a token for email verification
        token = serializer.dumps(
            email,
            salt="email-verification"
        )
        
        # Generate the verification URL
        verification_link = url_for(
            "verify_email",
            token=token,
            _external=True
        )

        try:
            send_verification_email(email, verification_link)
        except Exception:
            app.logger.exception("Verification email could not be sent")
            flash("Your account was created, but the verification email could not be sent. Please use Resend Verification Email.")
            return redirect(url_for("login"))

        flash(
            "Registration successful! Please check your email and click the verification link before logging in."
        )

        return redirect(url_for("login"))

    return render_template("register.html")

# Login
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form["email"]
        password = request.form["password"]

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        )

        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if user and check_password_hash(
            user["password_hash"],
            password
        ):

            if not user["email_verified"]:

                flash(
                    "Please verify your email before logging in."
                )

                return redirect(
                    url_for("login")
                )

            # Store user information in the session
            session["user_id"] = user["user_id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]

            if user["role"] == "ADMIN":
                return redirect(
                    url_for("admin_dashboard")
                )

            return redirect(
                url_for("dashboard")
            )

        flash("Incorrect email or password.")

    return render_template("login.html")


# Dashboard
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    # Admins should use the Student Affairs dashboard
    if session.get("role") == "ADMIN":
        return redirect(url_for("admin_dashboard"))


    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    # Get user information
    cursor.execute(
        """
        SELECT
            user_id,
            name,
            email,
            reward_points,
            email_notifications
        FROM users
        WHERE user_id = %s
        """,
        (session["user_id"],)
    )

    user = cursor.fetchone()


    # Get user's lost reports
    cursor.execute(
        """
        SELECT *
        FROM items
        WHERE user_id = %s
        AND report_type = 'LOST'
        ORDER BY created_at DESC
        """,
        (session["user_id"],)
    )

    lost_reports = cursor.fetchall()


    # Get user's found reports
    cursor.execute(
        """
        SELECT *
        FROM items
        WHERE user_id = %s
        AND report_type = 'FOUND'
        ORDER BY created_at DESC
        """,
        (session["user_id"],)
    )

    found_reports = cursor.fetchall()


    # Count successful returned found items
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE user_id = %s
        AND report_type = 'FOUND'
        AND status = 'RETURNED'
        """,
        (session["user_id"],)
    )

    successful_returns = cursor.fetchone()["total"]


    cursor.close()
    connection.close()


    return render_template(
        "dashboard.html",
        user=user,
        lost_reports=lost_reports,
        found_reports=found_reports,
        successful_returns=successful_returns
    )


# Logout
@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("index"))

# Lost Item
@app.route("/report/lost", methods=["GET", "POST"])
def report_lost():

    # User must be logged in
    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":

        item_name = request.form.get("item_name", "").strip()
        category = request.form.get("category", "")
        brand = request.form.get("brand", "").strip()
        colour = request.form.get("colour", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "")
        item_date = request.form.get("item_date", "")
        
        # Validate submitted fields on the server, not just in HTML.
        if not item_name or category not in CATEGORIES or location not in LOCATIONS:
            flash("Please enter an item name and select a valid category and location.")
            return redirect(url_for("report_lost"))

        if len(item_name) > 150 or len(brand) > 100 or len(colour) > 100:
            flash("Item name must be at most 150 characters; brand and colour at most 100.")
            return redirect(url_for("report_lost"))

        # Check that the date is valid and is not in the future
        try:
            selected_date = date.fromisoformat(item_date)

        except ValueError:
            flash("Please enter a valid date.")
            return redirect(url_for("report_lost"))

        if selected_date > date.today():
            flash("The date cannot be in the future.")
            return redirect(url_for("report_lost"))

        is_anonymous = "is_anonymous" in request.form

        image = request.files.get("image")

        image_path = None

        # Save the image only if the user uploaded one
        if image and image.filename:

            if not allowed_file(image.filename):
                flash("Please upload a PNG, JPG, JPEG or WEBP image.")

                return redirect(url_for("report_lost"))

            # Verify the contents, not just the filename extension.
            try:
                with Image.open(image.stream) as uploaded_image:
                    if uploaded_image.format not in {"PNG", "JPEG", "WEBP"}:
                        raise ValueError("Unsupported image format")
                    uploaded_image.verify()
                image.stream.seek(0)
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, SyntaxError):
                flash("Please upload a valid, readable PNG, JPG, JPEG or WEBP image.")
                return redirect(url_for("report_lost"))

            original_filename = secure_filename(image.filename)

            # Give the image a unique filename
            unique_filename = (
                f"{uuid4().hex}_{original_filename}"
            )

            save_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                unique_filename
            )

            image.save(save_path)

            # This is what gets stored in MySQL
            image_path = f"uploads/{unique_filename}"

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            INSERT INTO items
            (
                user_id,
                report_type,
                item_name,
                category,
                brand,
                colour,
                description,
                location,
                item_date,
                image_path,
                is_anonymous
            )
            VALUES
            (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                session["user_id"],
                "LOST",
                item_name,
                category,
                brand if brand else None,
                colour if colour else None,
                description if description else None,
                location,
                selected_date,
                image_path,
                is_anonymous
            )
        )
        
        # Get the ID of the newly inserted item
        new_item_id = cursor.lastrowid

        connection.commit()

        cursor.close()
        connection.close()
        
        # Generate matches for the newly submitted lost item
        generate_matches_for_item(new_item_id)
        
        # Notify other campus users
        notify_users_about_missing_item(new_item_id)
        
        # Send email notifications
        email_users_about_missing_item(new_item_id)

        flash("Missing item report submitted successfully.")

        return redirect(url_for("dashboard"))

    return render_template(
        "report_lost.html",
        categories=CATEGORIES,
        locations=LOCATIONS,
        today=date.today().isoformat()
    )


# Found Item
@app.route("/report/found", methods=["GET", "POST"])
def report_found():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":

        item_name = request.form.get("item_name", "").strip()
        category = request.form.get("category", "")
        brand = request.form.get("brand", "").strip()
        colour = request.form.get("colour", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "")
        item_date = request.form.get("item_date", "")
        
        # Validate submitted fields on the server, not just in HTML.
        if not item_name or category not in CATEGORIES or location not in LOCATIONS:
            flash("Please enter an item name and select a valid category and location.")
            return redirect(url_for("report_found"))

        if len(item_name) > 150 or len(brand) > 100 or len(colour) > 100:
            flash("Item name must be at most 150 characters; brand and colour at most 100.")
            return redirect(url_for("report_found"))

        # Check that the date is valid and is not in the future
        try:
            selected_date = date.fromisoformat(item_date)

        except ValueError:
            flash("Please enter a valid date.")
            return redirect(url_for("report_found"))

        if selected_date > date.today():
            flash("The date cannot be in the future.")
            return redirect(url_for("report_found"))

        is_anonymous = "is_anonymous" in request.form

        image = request.files.get("image")

        image_path = None

        if image and image.filename:

            if not allowed_file(image.filename):
                flash("Please upload a PNG, JPG, JPEG or WEBP image.")

                return redirect(url_for("report_found"))

            # Verify the contents, not just the filename extension.
            try:
                with Image.open(image.stream) as uploaded_image:
                    if uploaded_image.format not in {"PNG", "JPEG", "WEBP"}:
                        raise ValueError("Unsupported image format")
                    uploaded_image.verify()
                image.stream.seek(0)
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, SyntaxError):
                flash("Please upload a valid, readable PNG, JPG, JPEG or WEBP image.")
                return redirect(url_for("report_found"))

            original_filename = secure_filename(image.filename)

            unique_filename = (
                f"{uuid4().hex}_{original_filename}"
            )

            save_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                unique_filename
            )

            image.save(save_path)

            image_path = f"uploads/{unique_filename}"

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            INSERT INTO items
            (
                user_id,
                report_type,
                item_name,
                category,
                brand,
                colour,
                description,
                location,
                item_date,
                image_path,
                is_anonymous,
                status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                session["user_id"],
                "FOUND",
                item_name,
                category,
                brand if brand else None,
                colour if colour else None,
                description if description else None,
                location,
                selected_date,
                image_path,
                is_anonymous,
                "AWAITING_HANDOVER"
            )
        )
        
        # Get the ID of the newly inserted item
        new_item_id = cursor.lastrowid

        connection.commit()

        cursor.close()
        connection.close()
        
        # Generate matches for the newly submitted found item
        generate_matches_for_item(new_item_id)
        
        # Notify the owner if the newly found item
        # matches their missing report (score > 60)
        notify_owner_about_new_found_matches(new_item_id)
        email_owner_about_new_found_matches(new_item_id)

        flash(
            "Found item report submitted successfully. "
            "Please hand the item to Student Affairs."
        )

        return redirect(url_for("dashboard"))

    return render_template(
        "report_found.html",
        categories=CATEGORIES,
        locations=LOCATIONS,
        today=date.today().isoformat()
    )


# Browse
@app.route("/browse")
def browse():

    if "user_id" not in session:
        return redirect(url_for("login"))

    # Get filter values from the URL
    search = request.args.get("search", "").strip()
    report_type = request.args.get("report_type", "")
    category = request.args.get("category", "")
    location = request.args.get("location", "")

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    query = """
        SELECT
            items.*,
            users.name AS reporter_name
        FROM items
        JOIN users
            ON items.user_id = users.user_id
        WHERE 1 = 1
    """

    values = []

    # Search item name, brand, colour and description
    if search:
        query += """
            AND (
                item_name LIKE %s
                OR brand LIKE %s
                OR colour LIKE %s
                OR description LIKE %s
            )
        """

        search_value = f"%{search}%"

        values.extend([
            search_value,
            search_value,
            search_value,
            search_value
        ])

    # Filter LOST / FOUND
    if report_type:
        query += " AND report_type = %s"
        values.append(report_type)

    # Filter category
    if category:
        query += " AND category = %s"
        values.append(category)

    # Filter location
    if location:
        query += " AND location = %s"
        values.append(location)

    # Show newest reports first
    query += " ORDER BY created_at DESC"

    cursor.execute(query, values)

    items = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "browse.html",
        items=items,
        categories=CATEGORIES,
        locations=LOCATIONS,
        search=search,
        report_type=report_type,
        selected_category=category,
        selected_location=location
    )


# Potential Matches
@app.route("/matches")
def potential_matches():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute(
        """
        SELECT
            matches.match_id,
            matches.details_score,
            matches.image_score,
            matches.overall_score,
            matches.created_at AS match_created_at,

            lost.item_id AS lost_item_id,
            lost.item_name AS lost_item_name,
            lost.status AS lost_status,
            cr.status AS request_status,
            lost.category AS lost_category,
            lost.brand AS lost_brand,
            lost.colour AS lost_colour,
            lost.description AS lost_description,
            lost.location AS lost_location,
            lost.item_date AS lost_date,
            lost.image_path AS lost_image,

            found.item_id AS found_item_id,
            found.item_name AS found_item_name,
            found.status AS found_status,
            found.category AS found_category,
            found.brand AS found_brand,
            found.colour AS found_colour,
            found.description AS found_description,
            found.location AS found_location,
            found.item_date AS found_date,
            found.image_path AS found_image

        FROM matches

        JOIN items AS lost
            ON matches.lost_item_id = lost.item_id

        JOIN items AS found
            ON matches.found_item_id = found.item_id

        LEFT JOIN collection_requests cr
            ON cr.match_id = matches.match_id
            AND cr.requester_user_id = lost.user_id

        WHERE lost.user_id = %s
        AND lost.user_id != found.user_id
        AND lost.status != 'RETURNED'
        AND found.status != 'RETURNED' 

        ORDER BY matches.overall_score DESC
        """,
        (session["user_id"],)
    )

    matches = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "matches.html",
        matches=matches
    )
    
    
# Unread Notifications Count
@app.context_processor
def notification_count():

    if "user_id" not in session:
        return {
            "unread_notification_count": 0
        }

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM notifications
        WHERE user_id = %s
        AND is_read = FALSE
        """,
        (session["user_id"],)
    )

    count = cursor.fetchone()[0]

    cursor.close()
    connection.close()

    return {
        "unread_notification_count": count
    }
        
        
# Notifications 
@app.route("/notifications")
def notifications_page():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute(
        """
        SELECT
            notifications.*,
            items.item_name,
            items.report_type,
            items.image_path,
            items.location,
            items.item_date
        FROM notifications

        JOIN items
            ON notifications.item_id = items.item_id

        WHERE notifications.user_id = %s

        ORDER BY notifications.created_at DESC
        """,
        (session["user_id"],)
    )

    notifications = cursor.fetchall()


    # Mark notifications as read
    cursor.execute(
        """
        UPDATE notifications
        SET is_read = TRUE
        WHERE user_id = %s
        """,
        (session["user_id"],)
    )

    connection.commit()

    cursor.close()
    connection.close()

    return render_template(
        "notifications.html",
        notifications=notifications
    )


# Verify Email
@app.route("/verify-email/<token>")
def verify_email(token):

    try:

        email = serializer.loads(
            token,
            salt="email-verification",
            max_age=3600
        )

    except Exception:

        flash(
            "Verification link is invalid or has expired."
        )

        return redirect(
            url_for("login")
        )


    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute(
        """
        UPDATE users
        SET email_verified = TRUE
        WHERE email = %s
        """,
        (email,)
    )

    connection.commit()

    cursor.close()
    connection.close()


    flash(
        "Email verified successfully. "
        "You can now log in."
    )

    return redirect(
        url_for("login")
    )
    

# Resend Verification Email    
@app.route("/resend-verification", methods=["GET", "POST"])
def resend_verification():

    if request.method == "POST":

        email = request.form["email"].strip()

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT *
            FROM users
            WHERE email = %s
            """,
            (email,)
        )

        user = cursor.fetchone()

        cursor.close()
        connection.close()


        if not user:
            flash("No account was found with that email.")
            return redirect(url_for("resend_verification"))


        if user["email_verified"]:
            flash("This email has already been verified.")
            return redirect(url_for("login"))


        # Create a new verification token
        token = serializer.dumps(
            email,
            salt="email-verification"
        )

        verification_link = url_for(
            "verify_email",
            token=token,
            _external=True
        )


        try:
            send_verification_email(email, verification_link)
        except Exception:
            app.logger.exception("Verification email could not be sent")
            flash("The verification email could not be sent. Please try again later.")
            return redirect(url_for("resend_verification"))


        flash(
            "A new verification link has been sent to your email."
        )

        return redirect(url_for("login"))


    return render_template("resend_verification.html")
    
    
# Student Affairs Admin Dashboard
@app.route("/admin")
def admin_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "ADMIN":
        return redirect(url_for("dashboard"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    # Found items waiting to be handed in
    cursor.execute(
        """
        SELECT
            items.*,
            users.name AS finder_name
        FROM items

        JOIN users
            ON items.user_id = users.user_id

        WHERE items.report_type = 'FOUND'
        AND items.status = 'AWAITING_HANDOVER'

        ORDER BY items.created_at DESC
        """
    )

    awaiting_handover = cursor.fetchall()


    # Items currently held by Student Affairs
    cursor.execute(
        """
        SELECT
            items.*,
            users.name AS finder_name
        FROM items

        JOIN users
            ON items.user_id = users.user_id

        WHERE items.report_type = 'FOUND'
        AND items.status = 'AT_STUDENT_AFFAIRS'

        ORDER BY items.created_at DESC
        """
    )

    at_student_affairs = cursor.fetchall()


    # Collection requests from owners of LOST reports
    cursor.execute(
        """
        SELECT
            collection_requests.request_id,
            collection_requests.status AS request_status,
            collection_requests.created_at AS request_created_at,

            matches.match_id,
            matches.overall_score,

            requester.name AS requester_name,
            requester.email AS requester_email,

            lost.item_id AS lost_item_id,
            lost.item_name AS lost_item_name,
            lost.image_path AS lost_image,

            found.item_id AS found_item_id,
            found.item_name AS found_item_name,
            found.image_path AS found_image,
            found.location AS found_location,

            finder.name AS finder_name

        FROM collection_requests

        JOIN matches
            ON collection_requests.match_id = matches.match_id

        JOIN users AS requester
            ON collection_requests.requester_user_id
            = requester.user_id

        JOIN items AS lost
            ON matches.lost_item_id = lost.item_id

        JOIN items AS found
            ON matches.found_item_id = found.item_id

        JOIN users AS finder
            ON found.user_id = finder.user_id

        WHERE collection_requests.status = 'PENDING'

        ORDER BY collection_requests.created_at DESC
        """
    )

    collection_requests = cursor.fetchall()
    
    
        # Total registered normal users
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM users
        WHERE role = 'USER'
        """
    )

    total_users = cursor.fetchone()["total"]


    # Total lost reports
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'LOST'
        """
    )

    total_lost_reports = cursor.fetchone()["total"]


    # Total found reports
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'FOUND'
        """
    )

    total_found_reports = cursor.fetchone()["total"]


    # Items awaiting handover
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'FOUND'
        AND status = 'AWAITING_HANDOVER'
        """
    )

    total_awaiting_handover = cursor.fetchone()["total"]


    # Items currently at Student Affairs
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'FOUND'
        AND status = 'AT_STUDENT_AFFAIRS'
        """
    )

    total_at_student_affairs = cursor.fetchone()["total"]


    # Pending collection requests
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM collection_requests
        WHERE status = 'PENDING'
        """
    )

    total_pending_requests = cursor.fetchone()["total"]


    # Returned found items
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM items
        WHERE report_type = 'FOUND'
        AND status = 'RETURNED'
        """
    )

    total_returned_items = cursor.fetchone()["total"]


    # Total reward points awarded
    cursor.execute(
        """
        SELECT COALESCE(SUM(points), 0) AS total
        FROM rewards
        """
    )

    total_reward_points = cursor.fetchone()["total"]
    
    # Get recent activity
    cursor.execute(
        """
        SELECT
            items.*,
            users.name AS reporter_name

        FROM items

        JOIN users
            ON items.user_id = users.user_id

        ORDER BY items.created_at DESC

        LIMIT 10
        """
    )

    recent_reports = cursor.fetchall()
    

    cursor.close()
    connection.close()


    return render_template(
        "admin_dashboard.html",

        awaiting_handover=awaiting_handover,
        at_student_affairs=at_student_affairs,
        collection_requests=collection_requests,
        recent_reports=recent_reports,

        total_users=total_users,
        total_lost_reports=total_lost_reports,
        total_found_reports=total_found_reports,
        total_awaiting_handover=total_awaiting_handover,
        total_at_student_affairs=total_at_student_affairs,
        total_pending_requests=total_pending_requests,
        total_returned_items=total_returned_items,
        total_reward_points=total_reward_points
    )


# Confirm Item received by Student Affairs
@app.route(
    "/admin/items/<int:item_id>/receive",
    methods=["POST"]
)
def confirm_item_received(item_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "ADMIN":
        return redirect(url_for("dashboard"))


    connection = get_db_connection()
    cursor = connection.cursor()


    cursor.execute(
        """
        UPDATE items
        SET status = 'AT_STUDENT_AFFAIRS'

        WHERE item_id = %s
        AND report_type = 'FOUND'
        AND status = 'AWAITING_HANDOVER'
        """,
        (item_id,)
    )


    item_received = cursor.rowcount == 1
    connection.commit()

    cursor.close()
    connection.close()


    if item_received:
        flash("Item received by Student Affairs.")
    else:
        flash("No item was updated. It may have already been received.")


    return redirect(
        url_for("admin_dashboard")
    )


# Collection Request from Lost Report Owner
@app.route(
    "/matches/<int:match_id>/request-collection",
    methods=["POST"]
)
def request_collection(match_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    # Get the match and make sure the LOST report actually belongs to the logged-in user
    cursor.execute(
        """
        SELECT
            matches.match_id,

            lost.item_id AS lost_item_id,
            lost.user_id AS lost_owner_id,
            lost.status AS lost_status,

            found.item_id AS found_item_id,
            found.user_id AS finder_user_id,
            found.status AS found_status

        FROM matches

        JOIN items AS lost
            ON matches.lost_item_id = lost.item_id

        JOIN items AS found
            ON matches.found_item_id = found.item_id

        WHERE matches.match_id = %s
        FOR UPDATE
        """,
        (match_id,)
    )

    match = cursor.fetchone()


    if not match:

        cursor.close()
        connection.close()

        flash("Potential match not found.")

        return redirect(
            url_for("potential_matches")
        )


    # Security: only the owner of the LOST report can request collection
    if match["lost_owner_id"] != session["user_id"]:

        cursor.close()
        connection.close()

        flash("You cannot request collection for this item.")

        return redirect(
            url_for("potential_matches")
        )


    # Only active missing reports may start a new request.
    if match["lost_status"] != "ACTIVE" or match["lost_owner_id"] == match["finder_user_id"]:
        cursor.close()
        connection.close()
        flash("This missing report is not eligible for a new collection request.")
        return redirect(url_for("potential_matches"))

    # Item must physically be at Student Affairs
    if match["found_status"] != "AT_STUDENT_AFFAIRS":

        cursor.close()
        connection.close()

        flash(
            "This item has not yet been received "
            "by Student Affairs."
        )

        return redirect(
            url_for("potential_matches")
        )


    # Check whether this user already requested it
    cursor.execute(
        """
        SELECT *
        FROM collection_requests
        WHERE match_id = %s
        AND requester_user_id = %s
        """,
        (
            match_id,
            session["user_id"]
        )
    )

    existing_request = cursor.fetchone()


    if existing_request:

        cursor.close()
        connection.close()

        flash(
            "You have already submitted a collection request "
            "for this item."
        )

        return redirect(
            url_for("potential_matches")
        )


    # Create collection request
    cursor.execute(
        """
        INSERT INTO collection_requests
        (
            match_id,
            requester_user_id
        )
        VALUES (%s, %s)
        """,
        (
            match_id,
            session["user_id"]
        )
    )


    # Change the owner's LOST report status
    cursor.execute(
        """
        UPDATE items
        SET status = 'COLLECTION_PENDING'
        WHERE item_id = %s
        """,
        (match["lost_item_id"],)
    )


    connection.commit()

    cursor.close()
    connection.close()


    flash(
        "Collection request submitted. "
        "Please visit Student Affairs for ownership verification."
    )


    return redirect(
        url_for("potential_matches")
    )


# Confirm Collection Request by Admin
@app.route(
    "/admin/collection/<int:request_id>/confirm",
    methods=["POST"]
)
def confirm_return(request_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "ADMIN":
        return redirect(url_for("dashboard"))


    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    # Find the collection request, matched items and original finder
    cursor.execute(
        """
        SELECT
            collection_requests.request_id,
            collection_requests.status AS request_status,

            lost.item_id AS lost_item_id,
            lost.status AS lost_status,

            found.item_id AS found_item_id,
            found.user_id AS finder_user_id,
            found.status AS found_status

        FROM collection_requests

        JOIN matches
            ON collection_requests.match_id
            = matches.match_id

        JOIN items AS lost
            ON matches.lost_item_id
            = lost.item_id

        JOIN items AS found
            ON matches.found_item_id
            = found.item_id

        WHERE collection_requests.request_id = %s
        FOR UPDATE
        """,
        (request_id,)
    )

    request_data = cursor.fetchone()


    if not request_data:

        cursor.close()
        connection.close()

        flash("Collection request not found.")

        return redirect(
            url_for("admin_dashboard")
        )


    # Only pending requests can be completed
    if request_data["request_status"] != "PENDING":

        cursor.close()
        connection.close()

        flash(
            "This collection request has already been processed."
        )

        return redirect(
            url_for("admin_dashboard")
        )


    # The physical item should still be held by Student Affairs
    if (request_data["found_status"] != "AT_STUDENT_AFFAIRS"
        or request_data["lost_status"] != "COLLECTION_PENDING"):

        cursor.close()
        connection.close()

        flash(
            "This request is no longer eligible for return confirmation."
        )

        return redirect(
            url_for("admin_dashboard")
        )
        
    
    # Mark lost item as returned
    cursor.execute(
        """
        UPDATE items
        SET status = 'RETURNED'
        WHERE item_id = %s
        """,
        (request_data["lost_item_id"],)
    )


    # Mark found item as returned
    cursor.execute(
        """
        UPDATE items
        SET status = 'RETURNED'
        WHERE item_id = %s
        """,
        (request_data["found_item_id"],)
    )


    # Complete the collection request
    cursor.execute(
        """
        UPDATE collection_requests
        SET status = 'COMPLETED'
        WHERE request_id = %s
        """,
        (request_id,)
    )


    # Reject other pending requests involving either returned report.
    # Restore competing missing reports only if they have no other pending request.
    cursor.execute(
        """
        SELECT DISTINCT m.lost_item_id
        FROM collection_requests cr
        JOIN matches m ON cr.match_id = m.match_id
        WHERE cr.status = 'PENDING'
        AND (m.found_item_id = %s OR m.lost_item_id = %s)
        """,
        (request_data["found_item_id"], request_data["lost_item_id"])
    )
    affected_lost_ids = [row["lost_item_id"] for row in cursor.fetchall()]

    cursor.execute(
        """
        UPDATE collection_requests cr
        JOIN matches m ON cr.match_id = m.match_id
        SET cr.status = 'REJECTED'
        WHERE cr.status = 'PENDING'
        AND (m.found_item_id = %s OR m.lost_item_id = %s)
        """,
        (request_data["found_item_id"], request_data["lost_item_id"])
    )

    for lost_id in affected_lost_ids:
        cursor.execute(
            """
            UPDATE items
            SET status = 'ACTIVE'
            WHERE item_id = %s AND status = 'COLLECTION_PENDING'
            AND NOT EXISTS (
                SELECT 1 FROM collection_requests cr
                JOIN matches m ON cr.match_id = m.match_id
                WHERE m.lost_item_id = %s AND cr.status = 'PENDING'
            )
            """,
            (lost_id, lost_id)
        )

    # Record the reward.
    # UNIQUE(item_id) prevents duplicate rewards.
    REWARD_POINTS = 100
    
    cursor.execute(
        """
        INSERT IGNORE INTO rewards
        (
            user_id,
            item_id,
            points,
            reason
        )
        VALUES (%s, %s, %s, %s)
        """,
        (
            request_data["finder_user_id"],
            request_data["found_item_id"],
            REWARD_POINTS,
            "Successfully returned a missing item"
        )
    )


    reward_was_created = cursor.rowcount == 1
    
    
    if reward_was_created:

        cursor.execute(
            """
            UPDATE users
            SET reward_points = reward_points + %s
            WHERE user_id = %s
            """,
            (
                REWARD_POINTS,
                request_data["finder_user_id"]
            )
        )
        

    connection.commit()

    cursor.close()
    connection.close()


    if reward_was_created:
        flash("Item return confirmed successfully. The finder has received 100 reward points.")
    else:
        flash("Item return confirmed. No additional reward was awarded.")


    return redirect(
        url_for("admin_dashboard")
    )


# Reject Collection Request by Admin
@app.route(
    "/admin/collection/<int:request_id>/reject",
    methods=["POST"]
)
def reject_collection_request(request_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "ADMIN":
        return redirect(url_for("dashboard"))


    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)


    cursor.execute(
        """
        SELECT
            collection_requests.status,
            matches.lost_item_id,
            matches.found_item_id

        FROM collection_requests

        JOIN matches
            ON collection_requests.match_id
            = matches.match_id

        WHERE collection_requests.request_id = %s
        FOR UPDATE
        """,
        (request_id,)
    )

    request_data = cursor.fetchone()


    if not request_data:

        cursor.close()
        connection.close()

        flash("Collection request not found.")

        return redirect(
            url_for("admin_dashboard")
        )


    if request_data["status"] != "PENDING":

        cursor.close()
        connection.close()

        flash(
            "This request has already been processed."
        )

        return redirect(
            url_for("admin_dashboard")
        )


    # Reject collection request
    cursor.execute(
        """
        UPDATE collection_requests
        SET status = 'REJECTED'
        WHERE request_id = %s
        """,
        (request_id,)
    )


    # Owner's missing-item report becomes active again
    cursor.execute(
        """
        UPDATE items
        SET status = 'ACTIVE'
        WHERE item_id = %s AND status = 'COLLECTION_PENDING'
        AND NOT EXISTS (
            SELECT 1 FROM collection_requests cr
            JOIN matches m ON cr.match_id = m.match_id
            WHERE m.lost_item_id = %s AND cr.status = 'PENDING'
        )
        """,
        (request_data["lost_item_id"], request_data["lost_item_id"])
    )


    # Found item remains physically at Student Affairs.


    connection.commit()

    cursor.close()
    connection.close()


    flash(
        "Collection request rejected. "
        "The found item will remain with Student Affairs."
    )


    return redirect(
        url_for("admin_dashboard")
    )


# Update Email Notification Preference
@app.route(
    "/settings/email-notifications",
    methods=["POST"]
)
def update_email_notifications():

    if "user_id" not in session:
        return redirect(url_for("login"))


    email_notifications = (
        "email_notifications" in request.form
    )


    connection = get_db_connection()
    cursor = connection.cursor()


    cursor.execute(
        """
        UPDATE users
        SET email_notifications = %s
        WHERE user_id = %s
        """,
        (
            email_notifications,
            session["user_id"]
        )
    )


    connection.commit()

    cursor.close()
    connection.close()


    flash(
        "Email notification preference updated."
    )


    return redirect(
        url_for("dashboard")
    )


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")