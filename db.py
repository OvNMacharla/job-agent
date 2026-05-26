# db.py  —  MongoDB layer for JobFlow
"""
Collections:
  applications   — every job the agent has processed
  seen_jobs      — every URL ever fetched (dedup across runs)
  config         — agent_config stored in DB (single doc, _id='main')

Usage:
  Set MONGO_URI in .env  →  mongodb+srv://user:pass@cluster/jobflow
  If MONGO_URI missing, falls back to localhost:27017/jobflow
"""
from dotenv import load_dotenv
import os
from datetime import datetime
from typing    import Optional

try:
    from pymongo import MongoClient, DESCENDING, UpdateOne
    from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
    PYMONGO_OK = True
except ImportError:
    PYMONGO_OK = False

_client = None
_db     = None
load_dotenv()
# ── Connection ─────────────────────────────────────────────────────────────────

def get_db():
    global _client, _db
    if _db is not None:
        return _db

    if not PYMONGO_OK:
        raise RuntimeError("pymongo not installed. Run: pip install pymongo")

    uri = os.getenv("MONGO_URI")
    _client = MongoClient(uri, serverSelectionTimeoutMS=5000)

    # Probe connection
    _client.admin.command("ping")

    # DB name from URI or default
    db_name = uri.rstrip("/").split("/")[-1].split("?")[0] or "jobflow"
    _db = _client[db_name]

    # Indexes
    _db.applications.create_index([("url", 1)], unique=True, sparse=True)
    _db.applications.create_index([("status", 1)])
    _db.applications.create_index([("source", 1)])
    _db.applications.create_index([("timestamp", DESCENDING)])
    _db.seen_jobs.create_index([("url", 1)], unique=True)

    print(f" MongoDB connected  {db_name}")
    return _db


def is_connected() -> bool:
    try:
        get_db()
        return True
    except Exception as e:
        print(f"  MongoDB not available: {e}")
        return False


# ── Applications ───────────────────────────────────────────────────────────────

def upsert_application(record: dict) -> bool:
    """Insert or update an application by URL."""
    try:
        db  = get_db()
        url = record.get("url", "")
        if url:
            db.applications.update_one(
                {"url": url},
                {"$set": {**record, "updated_at": datetime.utcnow()}},
                upsert=True,
            )
        else:
            record["created_at"] = datetime.utcnow()
            db.applications.insert_one(record)
        return True
    except Exception as e:
        print(f"  DB upsert_application: {e}")
        return False


def get_all_applications(limit: int = 500, skip: int = 0,
                         status: Optional[str] = None,
                         source: Optional[str] = None,
                         search: Optional[str] = None) -> list:
    try:
        db     = get_db()
        query  = {}
        if status and status != "all":
            query["status"] = status
        if source and source != "all":
            query["source"] = source
        if search:
            query["$or"] = [
                {"title":   {"$regex": search, "$options": "i"}},
                {"company": {"$regex": search, "$options": "i"}},
            ]
        cursor = (db.applications
                  .find(query, {"_id": 0})
                  .sort("timestamp", DESCENDING)
                  .skip(skip)
                  .limit(limit))
        return list(cursor)
    except Exception as e:
        print(f"  DB get_all_applications: {e}")
        return []


def count_applications(status: Optional[str] = None) -> int:
    try:
        db    = get_db()
        query = {"status": status} if status else {}
        return db.applications.count_documents(query)
    except Exception as e:
        print(f" DB count: {e}")
        return 0


def get_stats() -> dict:
    try:
        db = get_db()
        pipeline = [
            {"$group": {"_id": "$status", "count": {"$sum": 1}}}
        ]
        rows   = list(db.applications.aggregate(pipeline))
        by_status = {r["_id"]: r["count"] for r in rows}
        total  = sum(by_status.values())
        return {
            "total":       total,
            "applied":     by_status.get("applied",    0),
            "redirected":  by_status.get("redirected", 0),
            "skipped":     by_status.get("skipped",    0),
            "failed":      by_status.get("failed",     0),
            "low_score":   by_status.get("low_score",  0),
            "preview":     by_status.get("preview",    0),
            "not_applied": (by_status.get("low_score", 0) +
                            by_status.get("failed",    0) +
                            by_status.get("skipped",   0)),
            "seen_total":  count_seen_urls(),
        }
    except Exception as e:
        print(f"  DB get_stats: {e}")
        return {k: 0 for k in ["total","applied","redirected","skipped",
                                "failed","low_score","preview","not_applied","seen_total"]}


def update_application_status(url: str, status: str) -> bool:
    try:
        db = get_db()
        db.applications.update_one(
            {"url": url},
            {"$set": {"status": status, "updated_at": datetime.utcnow()}}
        )
        return True
    except Exception as e:
        print(f" DB update_status: {e}")
        return False


def delete_application(url: str) -> bool:
    try:
        db = get_db()
        db.applications.delete_one({"url": url})
        db.seen_jobs.delete_one({"url": url})   # also un-mark as seen
        return True
    except Exception as e:
        print(f"  DB delete_application: {e}")
        return False


def get_applied_urls() -> set:
    """Return all URLs that were successfully applied or redirected."""
    try:
        db   = get_db()
        docs = db.applications.find(
            {"status": {"$in": ["applied", "redirected"]}},
            {"url": 1, "_id": 0}
        )
        return {d["url"] for d in docs if d.get("url")}
    except Exception as e:
        print(f"  DB get_applied_urls: {e}")
        return set()


def clear_all_applications() -> bool:
    try:
        db = get_db()
        db.applications.delete_many({})
        return True
    except Exception as e:
        print(f"  DB clear_applications: {e}")
        return False


# ── Seen jobs ──────────────────────────────────────────────────────────────────

def load_seen_urls() -> set:
    try:
        db   = get_db()
        docs = db.seen_jobs.find({}, {"url": 1, "_id": 0})
        urls = {d["url"] for d in docs if d.get("url")}
        print(f" Seen-jobs: {len(urls)} URLs in DB")
        return urls
    except Exception as e:
        print(f"  DB load_seen_urls: {e}")
        return set()


def add_seen_urls(urls: list):
    """Bulk upsert URLs into seen_jobs."""
    if not urls:
        return
    try:
        db  = get_db()
        ops = [
            UpdateOne({"url": u}, {"$setOnInsert": {"url": u, "seen_at": datetime.utcnow()}}, upsert=True)
            for u in urls if u
        ]
        if ops:
            db.seen_jobs.bulk_write(ops, ordered=False)
    except Exception as e:
        print(f" DB add_seen_urls: {e}")


def count_seen_urls() -> int:
    try:
        return get_db().seen_jobs.count_documents({})
    except:
        return 0


def clear_seen_urls() -> bool:
    try:
        get_db().seen_jobs.delete_many({})
        return True
    except Exception as e:
        print(f"  DB clear_seen_urls: {e}")
        return False


# ── Config ─────────────────────────────────────────────────────────────────────

def save_config(cfg: dict) -> bool:
    try:
        db = get_db()
        db.config.update_one(
            {"_id": "main"},
            {"$set": {**cfg, "_id": "main", "updated_at": datetime.utcnow()}},
            upsert=True,
        )
        return True
    except Exception as e:
        print(f"  DB save_config: {e}")
        return False


def load_config() -> dict:
    try:
        db  = get_db()
        doc = db.config.find_one({"_id": "main"}, {"_id": 0})
        return doc or {}
    except Exception as e:
        print(f"  DB load_config: {e}")
        return {}


# ── Generated resumes ──────────────────────────────────────────────────────────

def get_jobs_with_resumes() -> list:
    """Return applications that have a generated tailored resume."""
    try:
        db = get_db()
        cursor = db.applications.find(
            {"resume_filename": {"$exists": True, "$ne": ""}},
            {"_id": 0}
        ).sort("timestamp", DESCENDING)
        return list(cursor)
    except Exception as e:
        print(f"  DB get_jobs_with_resumes: {e}")
        return []


def get_ats_stats() -> dict:
    """Average ATS score and grade distribution."""
    try:
        db = get_db()
        pipeline = [
            {"$match": {"ats_score": {"$gt": 0}}},
            {"$group": {
                "_id": None,
                "avg_score": {"$avg": "$ats_score"},
                "max_score": {"$max": "$ats_score"},
                "min_score": {"$min": "$ats_score"},
            }}
        ]
        rows = list(db.applications.aggregate(pipeline))
        if rows:
            r = rows[0]
            return {
                "avg_score": round(r["avg_score"], 1),
                "max_score": round(r["max_score"], 1),
                "min_score": round(r["min_score"], 1),
            }
    except Exception as e:
        print(f"  DB get_ats_stats: {e}")
    return {"avg_score": 0, "max_score": 0, "min_score": 0}