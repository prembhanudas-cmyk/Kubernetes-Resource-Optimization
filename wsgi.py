"""WSGI entry point used by Gunicorn: `gunicorn wsgi:app`."""
from app import create_app

app = create_app()

if __name__ == "__main__":  # local development only: python wsgi.py
    app.run(host="0.0.0.0", port=8080)
