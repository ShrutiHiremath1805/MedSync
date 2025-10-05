import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import LabelEncoder
import joblib

# Load your dataset
df = pd.read_csv('dataset_shruti.csv')  # Make sure this path is correct

# Encode labels
label_encoder = LabelEncoder()
df["column_type"] = label_encoder.fit_transform(df["column_type"])  # 'health_related' -> 0, 'personal' -> 1

# Split
X = df["column_name"]
y = df["column_type"]
X_train, _, y_train, _ = train_test_split(X, y, test_size=0.2, random_state=42)

# Train model
model = make_pipeline(
    CountVectorizer(analyzer="char_wb", ngram_range=(1, 4)),
    LogisticRegression(max_iter=500)
)
model.fit(X_train, y_train)

# Save model and label encoder
joblib.dump(model, 'column_model.pkl')
joblib.dump(label_encoder, 'label_encoder.pkl')

print("✅ Model and encoder saved locally.")
