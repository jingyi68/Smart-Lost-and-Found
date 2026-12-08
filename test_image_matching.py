from image_matching import calculate_image_similarity


score = calculate_image_similarity(
    "uploads/YOUR_FIRST_IMAGE.jpg",
    "uploads/YOUR_SECOND_IMAGE.jpg"
)


print(
    "Image similarity:",
    score
)