"""Validated normalized selections and real polygon masks for reference images."""

import math
from io import BytesIO
from PIL import Image, ImageDraw

MAX_POINTS = 512


def validate_regions(payload, source_hash, character_count):
    if not isinstance(payload, dict) or payload.get("source_hash") != source_hash:
        raise ValueError("The selection belongs to a different image. Select this image again.")
    if payload.get("dirty") is not False:
        raise ValueError("Apply the finished selections before preparing references.")
    regions = payload.get("regions")
    if (
        not isinstance(regions, list)
        or len(regions) > 6
        or type(character_count) is not int
        or not 1 <= character_count <= 3
    ):
        raise ValueError("Select at most six reference regions in each photo.")
    result, identifiers, shapes = [], set(), set()
    for region in regions:
        if not isinstance(region, dict):
            raise ValueError("Invalid region data.")
        character = region.get("character")
        kind = region.get("kind")
        points = region.get("points")
        if type(character) is not int or not 0 <= character < character_count:
            raise ValueError("Assign each reference to an existing character.")
        if (
            not isinstance(kind, str)
            or kind not in {"box", "polygon"}
            or not isinstance(points, list)
        ):
            raise ValueError("Use a box or a closed outline.")
        if (kind == "box" and len(points) != 2) or (
            kind == "polygon" and not 3 <= len(points) <= MAX_POINTS
        ):
            raise ValueError("An outline needs 3–512 points; a box needs two corners.")
        clean = []
        for point in points:
            if (
                not isinstance(point, (list, tuple))
                or len(point) != 2
                or not all(
                    type(v) in {int, float} and math.isfinite(v) and 0 <= v <= 1 for v in point
                )
            ):
                raise ValueError("Selection coordinates must be finite values between 0 and 1.")
            clean.append([float(v) for v in point])
        if kind == "box":
            (left, top), (right, bottom) = clean
            if left >= right or top >= bottom:
                raise ValueError("Draw a box with nonzero width and height.")
        else:
            area = (
                abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(clean, clean[1:] + clean[:1])))
                / 2
            )
            if area < 0.00001:
                raise ValueError("Draw an outline around an area, not a line.")
            if _crosses_itself(clean):
                raise ValueError("The outline crosses itself. Draw a simple closed outline.")
        shape = (kind, tuple(tuple(point) for point in clean))
        if shape in shapes:
            raise ValueError("Draw a distinct region for each reference in the photo.")
        shapes.add(shape)
        checked = {"character": character, "kind": kind, "points": clean}
        if "id" in region:
            identifier = region["id"]
            if (
                not isinstance(identifier, str)
                or not 1 <= len(identifier) <= 80
                or not all(c.isascii() and (c.isalnum() or c in "-_") for c in identifier)
                or identifier in identifiers
            ):
                raise ValueError("Each reference needs a distinct valid identifier.")
            identifiers.add(identifier)
            checked["id"] = identifier
        result.append(checked)
    return result


def _crosses_itself(points):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    edges = list(zip(points, points[1:] + points[:1]))
    for i, (a, b) in enumerate(edges):
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if orient(a, b, c) * orient(a, b, d) < 0 and orient(c, d, a) * orient(c, d, b) < 0:
                return True
    return False


def mask_region(data, region):
    """Keep the actual polygon, not just its bounding rectangle; white outside it."""
    if not isinstance(region, dict):
        raise ValueError("Invalid region data.")
    # Validate again at this boundary; callers cannot bypass geometry checks.
    checked = validate_regions(
        {"source_hash": "image", "dirty": False, "regions": [{**region, "character": 0}]},
        "image",
        1,
    )[0]
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > 25_000_000:
            raise ValueError("Use an image with at most 25 million pixels.")
        image = source.convert("RGB")
        image.thumbnail((2048, 2048))
        points = [(x * image.width, y * image.height) for x, y in checked["points"]]
        left, top = math.floor(min(p[0] for p in points)), math.floor(min(p[1] for p in points))
        right, bottom = (
            min(image.width, math.ceil(max(p[0] for p in points))),
            min(image.height, math.ceil(max(p[1] for p in points))),
        )
        if right - left < 16 or bottom - top < 16:
            raise ValueError("Keep at least 16 pixels in each selection dimension.")
        cropped = image.crop((left, top, right, bottom))
        if checked["kind"] == "polygon":
            mask = Image.new("L", (cropped.width * 4, cropped.height * 4), 0)
            ImageDraw.Draw(mask).polygon(
                [((x - left) * 4, (y - top) * 4) for x, y in points], fill=255
            )
            mask = mask.resize(cropped.size, Image.Resampling.LANCZOS)
            white = Image.new("RGB", cropped.size, "white")
            white.paste(cropped, mask=mask)
            cropped = white
        output = BytesIO()
        cropped.save(output, "PNG")
        return output.getvalue()
