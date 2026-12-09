"""Train the department classifier:  python -m scripts.train_classifier"""
import json

from app.services.classifier import classifier

if __name__ == "__main__":
    result = classifier.train()
    print(f"Trained on {result['samples']} questions | 5-fold CV accuracy: {result['cv_accuracy']}")
    for label, m in result["report"].items():
        if isinstance(m, dict) and label not in ("macro avg", "weighted avg"):
            print(f"  {label:<30} precision {m['precision']:.2f}  recall {m['recall']:.2f}  f1 {m['f1-score']:.2f}")
    print(f"Saved to {classifier.model_path}")
