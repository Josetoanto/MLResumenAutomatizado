import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["MLFLOW_TRACKING_URI"] = "http://localhost:5000"
os.environ["OPENAI_API_KEY"] = ""