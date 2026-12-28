from __future__ import annotations

from oci_vision.core.models import TextDetectionResult


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance, by Myers' bit-parallel algorithm (in Hyyrö's 2003 form).

    Neighbouring cells of the usual table differ by at most 1, so a whole column fits in two
    integers: the bits where it steps up and the bits where it steps down. Pages of text take
    milliseconds, where the cell-by-cell loop takes seconds.
    """
    if not a:
        return len(b)
    where: dict[str, int] = {}
    for i, char in enumerate(a):
        where[char] = where.get(char, 0) | 1 << i
    mask, last = (1 << len(a)) - 1, 1 << (len(a) - 1)
    up, down, distance = mask, 0, len(a)
    for char in b:
        equal = where.get(char, 0)
        vertical = equal | down
        horizontal = (((equal & up) + up) ^ up) | equal
        right_up = down | (~(horizontal | up) & mask)
        right_down = up & horizontal
        distance += bool(right_up & last) - bool(right_down & last)
        right_up = right_up << 1 | 1
        up = (right_down << 1 | ~(vertical | right_up)) & mask
        down = right_up & vertical & mask
    return distance


def normalized_edit_distance(a: str, b: str) -> float:
    return edit_distance(a, b) / max(len(a), len(b), 1)


def text_similarity(prediction: TextDetectionResult, truth: TextDetectionResult) -> float:
    return 1.0 - normalized_edit_distance(prediction.full_text, truth.full_text)


def line_accuracy(prediction: TextDetectionResult, truth: TextDetectionResult) -> float:
    """Share of the true lines that were read exactly, in order (longest common subsequence).

    A line that is not in the truth costs nothing here; ``text_similarity`` accounts for it.
    """
    if not truth.lines:
        return 0.0 if prediction.lines else 1.0
    matched = [0] * (len(truth.lines) + 1)
    for predicted in prediction.lines:
        above = matched
        matched = [0]
        for j, actual in enumerate(truth.lines):
            matched.append(above[j] + 1 if predicted.text == actual.text else max(above[j + 1], matched[j]))
    return matched[-1] / len(truth.lines)
