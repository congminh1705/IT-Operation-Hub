import os

from app.infrastructure.database import Database, create_database_engine
from app.main import create_app
from local_runtime.pilot import profile

engine = create_database_engine(os.environ["ITOH_DATABASE_DSN"])
try:
    application = create_app(assistant_profile=profile(Database(engine)))
finally:
    engine.dispose()
