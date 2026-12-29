"""Show page view counts: python -m backend.stats"""
import os

from dotenv import load_dotenv

from . import db

load_dotenv()
if os.environ.get("DB_PATH"):
    db.configure(os.environ["DB_PATH"])
with db.connect() as con:
    for row in con.execute("SELECT day, path, views FROM page_views ORDER BY day DESC, path LIMIT 100"):
        print(row["day"], row["path"], row["views"])
