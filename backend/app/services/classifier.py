"""Department classifier: TF-IDF + Logistic Regression trained on data/question_dataset.csv."""
import csv
import threading
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import FeatureUnion, Pipeline

from ..config import BASE_DIR, get_settings

DATASET = BASE_DIR / "data" / "question_dataset.csv"


def _pipeline() -> Pipeline:
    # word n-grams (stop words removed) + character n-grams (robust to typos / word forms such as leave/leaves)
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
    ])
    return Pipeline([("tfidf", features), ("clf", LogisticRegression(C=30, max_iter=3000, class_weight="balanced"))])


def load_dataset(path: Path = DATASET) -> tuple[list[str], list[str]]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [r["question"] for r in rows], [r["department"] for r in rows]


class DepartmentClassifier:
    def __init__(self):
        self.pipe: Pipeline | None = None
        self._lock = threading.Lock()

    @property
    def model_path(self) -> Path:
        return get_settings().model_dir / "department_classifier.joblib"

    def train(self, dataset: Path = DATASET, save: bool = True) -> dict:
        X, y = load_dataset(dataset)
        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        predicted = cross_val_predict(_pipeline(), X, y, cv=cv)
        report = classification_report(y, predicted, output_dict=True, zero_division=0)
        self.pipe = _pipeline().fit(X, y)
        if save:
            self.model_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(self.pipe, self.model_path)
        return {"samples": len(X), "cv_accuracy": round(report["accuracy"], 3), "report": report}

    def load_or_train(self) -> None:
        with self._lock:
            if self.pipe is not None:
                return
            if self.model_path.exists():
                self.pipe = joblib.load(self.model_path)
            else:
                self.train()

    def predict(self, text: str) -> tuple[str, float]:
        self.load_or_train()
        probs = self.pipe.predict_proba([text])[0]
        i = int(np.argmax(probs))
        return str(self.pipe.classes_[i]), float(probs[i])


classifier = DepartmentClassifier()
