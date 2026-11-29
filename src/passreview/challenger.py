"""Offline note-only baseline for evaluation; the operator engine never calls this module."""
from collections import Counter
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB

from .config import config


def normalized_note(text):
    """Compare complete wording across splits, ignoring case, spacing and punctuation."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def describe_predictions(expected, predicted, levels):
    rank = {level: i for i, level in enumerate(levels)}
    confusion = {a: {b: 0 for b in levels} for a in levels}
    widths = {str(i): 0 for i in range(len(levels))}
    total_error = 0
    for target, guess in zip(expected, predicted, strict=True):
        confusion[target][guess] += 1
        distance = abs(rank[target] - rank[guess])
        widths[str(distance)] += 1
        total_error += distance
    return {"n": len(expected), "matched": widths["0"], "mean_ordinal_error": round(total_error/len(expected), 4),
            "distance_counts": widths, "confusion_expected_by_predicted": confusion}


def evaluate_notes(passes):
    """Train a TF-IDF vocabulary and multinomial naive Bayes classifier on development notes."""
    levels = sorted(config("severity"), key=lambda name: config("severity")[name]["rank"])
    ids = [item["id"] for item in passes]
    if len(ids) != len(set(ids)):
        raise ValueError("Pass IDs must be unique across the note experiment.")
    development = [p for p in passes if p["split"] == "lexicon"]
    held_out = [p for p in passes if p["split"] == "held_out"]
    if len(development) + len(held_out) != len(passes):
        raise ValueError("Unexpected note split.")
    # A blank training document supplies no words. Every held-out document stays in the test.
    training = [p for p in development if normalized_note(p["note"])]
    if not training or not held_out:
        raise ValueError("Both nonempty development notes and held-out passes are required.")
    train_text = {normalized_note(p["note"]) for p in training}
    test_text = {normalized_note(p["note"]) for p in held_out}
    if train_text.intersection(test_text):
        raise ValueError("Repeated complete note wording across development and held-out data.")
    vectorizer = TfidfVectorizer()
    train_matrix = vectorizer.fit_transform(p["note"] for p in training)
    train_labels = [p["expected"] for p in training]
    classifier = MultinomialNB().fit(train_matrix, train_labels)
    # transform() cannot add held-out terms to the vocabulary or refit IDF weights.
    test_matrix = vectorizer.transform(p["note"] for p in held_out)
    guesses = classifier.predict(test_matrix).tolist()
    train_counts = Counter(train_labels)
    majority = max(levels, key=lambda level: train_counts[level])
    # For an empty/all-unseen vector there is no word evidence; use the training majority.
    zero_words = test_matrix.getnnz(axis=1) == 0
    for i, empty in enumerate(zero_words):
        if empty:
            guesses[i] = majority
    expected = [p["expected"] for p in held_out]
    return {
        "scope": "Evaluation only. Predict the scenario's intended urgency from handover text alone.",
        "training": {"split": "lexicon", "n_available": len(development), "n_used": len(training),
                     "excluded_empty": len(development)-len(training), "unique_wordings": len(train_text),
                     "vocabulary_size": len(vectorizer.vocabulary_), "majority": majority,
                     "class_counts": {level: train_counts[level] for level in levels}},
        "test": {"split": "held_out", "n": len(held_out), "unique_wordings_including_blank": len(test_text),
                 "empty_notes": sum(not normalized_note(p["note"]) for p in held_out),
                 "no_development_words": int(sum(zero_words)), "shared_complete_wordings_with_training": 0},
        "levels": levels, "model": describe_predictions(expected, guesses, levels),
        "baseline": describe_predictions(expected, [majority]*len(expected), levels),
        "predictions": [{"id": p["id"], "expected": label, "predicted": guess, "no_known_words": bool(empty)}
                        for p, label, guess, empty in zip(held_out, expected, guesses, zero_words, strict=True)],
    }
