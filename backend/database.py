from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from config import get_settings

engine = create_engine(get_settings().database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


# Funkcja pomocnicza do pobierania sesji bazy danych w endpointach FastAPI
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
