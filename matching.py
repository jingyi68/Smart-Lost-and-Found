from difflib import SequenceMatcher

from image_matching import calculate_image_similarity

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from database import get_db_connection


# Name similarity
def name_similarity(text1, text2):

    if not text1 or not text2:
        return 0

    text1 = text1.strip().lower()
    text2 = text2.strip().lower()

    similarity = SequenceMatcher(
        None,
        text1,
        text2
    ).ratio()

    return similarity * 100


# Description similarity
def description_similarity(text1, text2):

    if not text1 or not text2:
        return 0

    text1 = text1.strip().lower()
    text2 = text2.strip().lower()

    vectorizer = TfidfVectorizer(
        stop_words="english"
    )

    try:
        tfidf_matrix = vectorizer.fit_transform([text1, text2])
    except ValueError as error:
        # Punctuation, stop words and one-letter tokens may leave no vocabulary.
        if "empty vocabulary" in str(error).lower():
            return 0
        raise

    similarity = cosine_similarity(
        tfidf_matrix[0:1],
        tfidf_matrix[1:2]
    )[0][0]

    return similarity * 100


# Exact matching
def exact_similarity(value1, value2):

    if not value1 or not value2:
        return 0

    if value1.strip().lower() == value2.strip().lower():
        return 100

    return 0


# Compare dates
def date_similarity(date1, date2):

    if not date1 or not date2:
        return 0

    difference = abs(
        (date1 - date2).days
    )

    if difference == 0:
        return 100

    elif difference <= 1:
        return 90

    elif difference <= 3:
        return 70

    elif difference <= 7:
        return 40

    else:
        return 0
   
    
# Main Comparison  
def calculate_match_score(lost_item, found_item):

    item_name_score = name_similarity(
        lost_item["item_name"],
        found_item["item_name"]
    )

    category_score = exact_similarity(
        lost_item["category"],
        found_item["category"]
    )

    brand_score = exact_similarity(
        lost_item["brand"],
        found_item["brand"]
    )

    colour_score = exact_similarity(
        lost_item["colour"],
        found_item["colour"]
    )

    location_score = exact_similarity(
        lost_item["location"],
        found_item["location"]
    )

    date_score = date_similarity(
        lost_item["item_date"],
        found_item["item_date"]
    )

    description_score = description_similarity(
        lost_item["description"],
        found_item["description"]
    )


    # Prevent obviously unrelated objects from matching
    if item_name_score < 40 and description_score < 40:
        return 0


    # Original weights
    fields = [
        {
            "score": item_name_score,
            "weight": 0.30,
            "available": bool(
                lost_item["item_name"]
                and found_item["item_name"]
            )
        },

        {
            "score": category_score,
            "weight": 0.15,
            "available": bool(
                lost_item["category"]
                and found_item["category"]
            )
        },

        {
            "score": brand_score,
            "weight": 0.10,
            "available": bool(
                lost_item["brand"]
                and found_item["brand"]
            )
        },

        {
            "score": colour_score,
            "weight": 0.05,
            "available": bool(
                lost_item["colour"]
                and found_item["colour"]
            )
        },

        {
            "score": location_score,
            "weight": 0.05,
            "available": bool(
                lost_item["location"]
                and found_item["location"]
            )
        },

        {
            "score": date_score,
            "weight": 0.10,
            "available": bool(
                lost_item["item_date"]
                and found_item["item_date"]
            )
        },

        {
            "score": description_score,
            "weight": 0.25,
            "available": bool(
                lost_item["description"]
                and found_item["description"]
            )
        }
    ]


    total_weight = 0
    weighted_score = 0


    for field in fields:

        if field["available"]:

            weighted_score += (
                field["score"]
                * field["weight"]
            )

            total_weight += field["weight"]


    if total_weight == 0:
        return 0


    final_score = (
        weighted_score / total_weight
    )

    # Debugging output
    print("\n--- MATCH DETAILS ---")
    print(
        lost_item["item_name"],
        "<->",
        found_item["item_name"]
    )

    print("Item Name:", round(item_name_score, 2))
    print("Category:", round(category_score, 2))

    if lost_item["brand"] and found_item["brand"]:
        print("Brand:", round(brand_score, 2))
    else:
        print("Brand: IGNORED")

    if lost_item["colour"] and found_item["colour"]:
        print("Colour:", round(colour_score, 2))
    else:
        print("Colour: IGNORED")

    print("Location:", round(location_score, 2))
    print("Date:", round(date_score, 2))

    if lost_item["description"] and found_item["description"]:
        print(
            "Description:",
            round(description_score, 2)
        )
    else:
        print("Description: IGNORED")

    print(
        "Final Score:",
        round(final_score, 2)
    )

    return round(final_score, 2)


# Generate matches for a newly submitted item
def generate_matches_for_item(item_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Get the newly submitted item
    cursor.execute(
        """
        SELECT *
        FROM items
        WHERE item_id = %s
        """,
        (item_id,)
    )

    new_item = cursor.fetchone()

    if not new_item:
        cursor.close()
        connection.close()
        return


    # Decide what kind of reports to compare against
    if new_item["report_type"] == "LOST":
        opposite_type = "FOUND"
    else:
        opposite_type = "LOST"


    cursor.execute(
        """
        SELECT *
        FROM items
        WHERE report_type = %s
        AND status IN (
            'ACTIVE',
            'AWAITING_HANDOVER',
            'AT_STUDENT_AFFAIRS'
        )
        AND category = %s
        AND item_id != %s
        AND user_id != %s
        """,
        (
            opposite_type,
            new_item["category"],
            item_id,
            new_item["user_id"]
        )
    )

    possible_items = cursor.fetchall()
    
    # Compare every candidate
    MATCH_THRESHOLD = 60

    for other_item in possible_items:

        if new_item["report_type"] == "LOST":

            lost_item = new_item
            found_item = other_item

        else:

            lost_item = other_item
            found_item = new_item


        # Calculate details score
        details_score = calculate_match_score(
            lost_item,
            found_item
        )
        
        
        # Calculate image similarity if both items have images
        image_score = None

        # Only run image comparison if the written details are at least somewhat similar
        if (
            details_score >= 40
            and lost_item["image_path"]
            and found_item["image_path"]
        ):

            image_score = calculate_image_similarity(
                lost_item["image_path"],
                found_item["image_path"]
            )
            
        
        # Combine details + image score
        if image_score is not None:

            overall_score = (
                details_score * 0.70
                + image_score * 0.30
            )

        else:

            overall_score = details_score


        overall_score = round(
            overall_score,
            2
        )
        
        
        # Debugging output
        print("\n==============================")

        print(
            lost_item["item_name"],
            "<->",
            found_item["item_name"]
        )

        print(
            "Details Score:",
            details_score
        )

        if image_score is not None:

            print(
                "Image Score:",
                image_score
            )

        else:

            print(
                "Image Score: SKIPPED / NOT AVAILABLE"
            )

        print(
            "Overall Score:",
            overall_score
        )

        print("==============================")


        # Save potential match
        if overall_score >= MATCH_THRESHOLD:

            cursor.execute(
                """
                INSERT INTO matches
                (
                    lost_item_id,
                    found_item_id,
                    details_score,
                    image_score,
                    overall_score
                )
                VALUES (%s, %s, %s, %s, %s)

                ON DUPLICATE KEY UPDATE
                    details_score = VALUES(details_score),
                    image_score = VALUES(image_score),
                    overall_score = VALUES(overall_score)
                """,
                (
                    lost_item["item_id"],
                    found_item["item_id"],
                    details_score,
                    image_score,
                    overall_score
                )
            )
            

    connection.commit()

    cursor.close()
    connection.close()