import joblib

# Load the pre-trained model and label encoder (update the path as needed)
model = joblib.load('accounts/column_model.pkl')
label_encoder = joblib.load('accounts/label_encoder.pkl')

def predict_column_type(column_name):
    """Return 'health_related' or 'personal' for the given column name."""
    prediction = model.predict([column_name])[0]
    return label_encoder.inverse_transform([prediction])[0]
