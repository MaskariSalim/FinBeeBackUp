from sqlalchemy import create_engine, event
import os
from sqlalchemy.orm import declarative_base, sessionmaker

# Read database URL from environment variable, default to local SQLite
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./finbee.db")

# Fix Render/Heroku postgres:// vs postgresql:// scheme difference
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
)

# Only register SQLite-specific pragma event listener
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

