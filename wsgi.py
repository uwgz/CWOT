"""Entry point: `flask run` locally, `gunicorn wsgi:app` elsewhere; Vercel finds `app` by itself."""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
