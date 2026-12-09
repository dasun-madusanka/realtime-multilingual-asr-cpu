import os

# Tests never load the real model, whatever backend/.env says.
# Set before any app module is imported; load_dotenv won't override it.
os.environ["ASR_ENGINE"] = "dummy"
