import os

import torch

from PIL import Image
from transformers import CLIPModel, CLIPProcessor


MODEL_NAME = "openai/clip-vit-base-patch32"


# Load the pretrained model
processor = CLIPProcessor.from_pretrained(MODEL_NAME)
model = CLIPModel.from_pretrained(MODEL_NAME)

model.eval()


# Image Comparison
def calculate_image_similarity(image_path1, image_path2):

    if not image_path1 or not image_path2:
        return None

    full_path1 = os.path.join(
        "static",
        image_path1
    )

    full_path2 = os.path.join(
        "static",
        image_path2
    )

    try:

        image1 = Image.open(full_path1).convert("RGB")
        image2 = Image.open(full_path2).convert("RGB")


        inputs = processor(
            images=[image1, image2],
            return_tensors="pt"
        )


        with torch.no_grad():

            image_output = model.get_image_features(
                pixel_values=inputs["pixel_values"]
            )

            # Transformers v5:
            # actual image embeddings are here
            image_features = image_output.pooler_output


        # Normalize the embeddings
        image_features = (
            image_features
            / image_features.norm(
                dim=-1,
                keepdim=True
            )
        )


        similarity = torch.dot(
            image_features[0],
            image_features[1]
        ).item()


        similarity_score = similarity * 100


        # Prevent negative scores
        similarity_score = max(
            0,
            similarity_score
        )


        return round(
            similarity_score,
            2
        )


    except Exception as error:

        print(
            "Image comparison error:",
            error
        )

        return None