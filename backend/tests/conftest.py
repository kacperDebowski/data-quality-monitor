import os

# Must be set before application modules are imported; the engine is created lazily,
# so no connection is attempted.
os.environ.setdefault("DATABASE_URL", "postgresql+pg8000://test:test@127.0.0.1:5433/test_db")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
