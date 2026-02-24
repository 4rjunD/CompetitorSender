"""
SQLite database for competitor leads with source tracking.
"""
import sqlite3
import os
from datetime import datetime
from contextlib import contextmanager

from config import DB_PATH


def get_db_path():
    return DB_PATH


@contextmanager
def get_connection():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS competitor_leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                competitor TEXT NOT NULL,
                reviewer_name TEXT,
                first_name TEXT,
                last_name TEXT,
                job_title TEXT,
                company_name TEXT,
                company_size INTEGER,
                star_rating INTEGER,
                review_text TEXT,
                review_date TEXT,
                review_url TEXT,
                lead_score INTEGER DEFAULT 0,
                email TEXT,
                email_verified BOOLEAN DEFAULT FALSE,
                pushed_to_emailer BOOLEAN DEFAULT FALSE,
                pushed_date TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                reddit_username TEXT,
                subreddit TEXT,
                upvotes INTEGER,
                needs_manual_review BOOLEAN DEFAULT FALSE,
                UNIQUE(source, competitor, reviewer_name, company_name)
            );

            CREATE TABLE IF NOT EXISTS scrape_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                competitor TEXT,
                leads_found INTEGER,
                leads_qualified INTEGER,
                run_date TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS email_sends (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER,
                template_used TEXT,
                subject TEXT,
                sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                follow_up_number INTEGER DEFAULT 0,
                FOREIGN KEY(lead_id) REFERENCES competitor_leads(id)
            );
        """)


def upsert_lead(lead_data: dict) -> int | None:
    with get_connection() as conn:
        try:
            cursor = conn.execute("""
                INSERT INTO competitor_leads (
                    source, competitor, reviewer_name, first_name, last_name,
                    job_title, company_name, company_size, star_rating,
                    review_text, review_date, review_url, lead_score,
                    reddit_username, subreddit, upvotes, needs_manual_review
                ) VALUES (
                    :source, :competitor, :reviewer_name, :first_name, :last_name,
                    :job_title, :company_name, :company_size, :star_rating,
                    :review_text, :review_date, :review_url, :lead_score,
                    :reddit_username, :subreddit, :upvotes, :needs_manual_review
                )
                ON CONFLICT(source, competitor, reviewer_name, company_name)
                DO UPDATE SET
                    star_rating = excluded.star_rating,
                    review_text = excluded.review_text,
                    lead_score = excluded.lead_score
            """, {
                "source": lead_data.get("source", ""),
                "competitor": lead_data.get("competitor", ""),
                "reviewer_name": lead_data.get("reviewer_name", ""),
                "first_name": lead_data.get("first_name", ""),
                "last_name": lead_data.get("last_name", ""),
                "job_title": lead_data.get("job_title", ""),
                "company_name": lead_data.get("company_name", ""),
                "company_size": lead_data.get("company_size", 0),
                "star_rating": lead_data.get("star_rating", 0),
                "review_text": lead_data.get("review_text", ""),
                "review_date": lead_data.get("review_date", ""),
                "review_url": lead_data.get("review_url", ""),
                "lead_score": lead_data.get("lead_score", 0),
                "reddit_username": lead_data.get("reddit_username"),
                "subreddit": lead_data.get("subreddit"),
                "upvotes": lead_data.get("upvotes"),
                "needs_manual_review": lead_data.get("needs_manual_review", False),
            })
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None


def get_leads_without_emails():
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM competitor_leads
            WHERE email IS NULL
            AND reviewer_name IS NOT NULL
            AND company_name IS NOT NULL
            AND needs_manual_review = FALSE
            ORDER BY lead_score DESC
        """).fetchall()
        return [dict(r) for r in rows]


def get_leads(min_score=0, limit=50, pushed=None):
    with get_connection() as conn:
        query = "SELECT * FROM competitor_leads WHERE lead_score >= ?"
        params = [min_score]
        if pushed is not None:
            query += " AND pushed_to_emailer = ?"
            params.append(pushed)
        query += " ORDER BY lead_score DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def update_lead_email(lead_id: int, email: str, verified: bool = False):
    with get_connection() as conn:
        conn.execute("""
            UPDATE competitor_leads
            SET email = ?, email_verified = ?
            WHERE id = ?
        """, (email, verified, lead_id))


def update_lead_score(lead_id: int, score: int):
    with get_connection() as conn:
        conn.execute("""
            UPDATE competitor_leads SET lead_score = ? WHERE id = ?
        """, (score, lead_id))


def mark_pushed(lead_id: int):
    with get_connection() as conn:
        conn.execute("""
            UPDATE competitor_leads
            SET pushed_to_emailer = TRUE, pushed_date = ?
            WHERE id = ?
        """, (datetime.now().isoformat(), lead_id))


def record_scrape_run(source: str, competitor: str, leads_found: int, leads_qualified: int):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO scrape_runs (source, competitor, leads_found, leads_qualified)
            VALUES (?, ?, ?, ?)
        """, (source, competitor, leads_found, leads_qualified))


def record_email_send(lead_id: int, template: str, subject: str, follow_up: int = 0):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO email_sends (lead_id, template_used, subject, follow_up_number)
            VALUES (?, ?, ?, ?)
        """, (lead_id, template, subject, follow_up))


def get_stats():
    with get_connection() as conn:
        stats = {}
        stats["total_leads"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads"
        ).fetchone()[0]
        stats["qualified_leads"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads WHERE lead_score >= 30"
        ).fetchone()[0]
        stats["with_email"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads WHERE email IS NOT NULL"
        ).fetchone()[0]
        stats["verified_email"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads WHERE email_verified = TRUE"
        ).fetchone()[0]
        stats["pushed"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads WHERE pushed_to_emailer = TRUE"
        ).fetchone()[0]
        stats["needs_manual"] = conn.execute(
            "SELECT COUNT(*) FROM competitor_leads WHERE needs_manual_review = TRUE"
        ).fetchone()[0]

        by_competitor = conn.execute("""
            SELECT competitor, COUNT(*) as cnt, AVG(lead_score) as avg_score
            FROM competitor_leads GROUP BY competitor
        """).fetchall()
        stats["by_competitor"] = [dict(r) for r in by_competitor]

        by_source = conn.execute("""
            SELECT source, COUNT(*) as cnt
            FROM competitor_leads GROUP BY source
        """).fetchall()
        stats["by_source"] = [dict(r) for r in by_source]

        recent_runs = conn.execute("""
            SELECT * FROM scrape_runs ORDER BY run_date DESC LIMIT 10
        """).fetchall()
        stats["recent_runs"] = [dict(r) for r in recent_runs]

        return stats


def get_all_leads():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM competitor_leads ORDER BY lead_score DESC"
        ).fetchall()
        return [dict(r) for r in rows]
