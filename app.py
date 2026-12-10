import argparse
import json
import re
import secrets
import sqlite3
import string
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STATIC = Path(__file__).with_name('static')
SLUG = re.compile(r'[a-zA-Z0-9_-]{3,40}\Z')
ALPHABET = string.ascii_letters + string.digits
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
          '/style.css': ('style.css', 'text/css')}


@contextmanager
def database(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def destination(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\s\\\x00-\x1f\x7f]', value):
        raise ValueError('Enter a complete HTTP or HTTPS URL.')
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in {'http', 'https'} and parsed.hostname and parsed.port != 0
                and parsed.username is None and parsed.password is None):
            return value.encode('ascii').decode('ascii')
    except (ValueError, UnicodeError):
        pass
    raise ValueError('Enter an HTTP or HTTPS URL without credentials. Encode any non-ASCII characters.')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Keep IP addresses and request paths out of the application log.

    def send(self, status, body=b'', media='application/json', *, location=None):
        self.send_response(status)
        self.send_header('Content-Type', media + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if location:
            self.send_header('Location', location)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def json(self, status, value):
        self.send(status, json.dumps(value).encode())

    def do_POST(self):
        if self.path != '/api/links':
            return self.json(404, {'error': 'Page not found.'})
        if self.headers.get_content_type() != 'application/json':
            return self.json(415, {'error': 'Expected a JSON request.'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 1 <= length <= 8192:
                return self.json(413, {'error': 'Request size is out of range.'})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError('Expected a JSON object.')
            url = destination(payload.get('url'))
            alias = payload.get('alias', '')
            if not isinstance(alias, str) or (alias and not SLUG.fullmatch(alias)):
                raise ValueError('Use 3–40 letters, digits, hyphens or underscores in the alias.')
        except (ValueError, UnicodeError) as error:
            return self.json(400, {'error': str(error)})

        with database(self.server.db_path) as db:
            for _ in range(8):
                slug = alias or ''.join(secrets.choice(ALPHABET) for _ in range(7))
                inserted = db.execute('INSERT OR IGNORE INTO links VALUES (?, ?, ?)',
                                      (slug, url, datetime.now(timezone.utc).isoformat()))
                if inserted.rowcount:
                    break
                if alias:
                    return self.json(409, {'error': 'That alias is already taken.'})
            else:
                return self.json(503, {'error': 'Could not reserve an alias. Please try again.'})
        self.json(201, {'slug': slug, 'url': url, 'path': '/r/' + slug})

    def do_GET(self):
        path = self.path.partition('?')[0]
        if path in ASSETS:
            name, media = ASSETS[path]
            return self.send(200, (STATIC / name).read_bytes(), media)
        if path == '/api/links':
            with database(self.server.db_path) as db:
                rows = db.execute('''SELECT links.*, COALESCE(SUM(clicks.count), 0) AS total
                    FROM links LEFT JOIN clicks USING (slug) GROUP BY links.slug
                    ORDER BY created DESC''').fetchall()
            return self.json(200, [dict(row) for row in rows])
        if path.startswith('/api/stats/'):
            return self.stats(path.removeprefix('/api/stats/'))
        if path.startswith('/r/'):
            return self.redirect(path.removeprefix('/r/'))
        self.json(404, {'error': 'Page not found.'})

    do_HEAD = do_GET

    def redirect(self, slug):
        with database(self.server.db_path) as db:
            item = db.execute('SELECT url FROM links WHERE slug = ?', (slug,)).fetchone()
            if item and self.command == 'GET':
                day = datetime.now(timezone.utc).date().isoformat()
                db.execute('''INSERT INTO clicks VALUES (?, ?, 1)
                    ON CONFLICT(slug, day) DO UPDATE SET count = count + 1''', (slug, day))
        if item:
            return self.send(302, location=item['url'])
        self.json(404, {'error': 'Short link not found.'})

    def stats(self, slug):
        today = datetime.now(timezone.utc).date()
        days = [(today - timedelta(days=offset)).isoformat() for offset in range(29, -1, -1)]
        with database(self.server.db_path) as db:
            link = db.execute('SELECT * FROM links WHERE slug = ?', (slug,)).fetchone()
            if not link:
                return self.json(404, {'error': 'Short link not found.'})
            rows = db.execute('SELECT day, count FROM clicks WHERE slug = ?', (slug,)).fetchall()
        counts = {row['day']: row['count'] for row in rows}
        self.json(200, {**dict(link), 'total': sum(counts.values()),
                        'days': [{'day': day, 'count': counts.get(day, 0)} for day in days]})


def create_server(db_path, address=('127.0.0.1', 0)):
    with database(db_path) as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS links (
                slug TEXT PRIMARY KEY, url TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS clicks (
                slug TEXT NOT NULL REFERENCES links(slug), day TEXT NOT NULL,
                count INTEGER NOT NULL, PRIMARY KEY (slug, day));
        ''')
    server = ThreadingHTTPServer(address, Handler)
    server.db_path = db_path
    return server


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run Shortlink Lab locally.')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--db', type=Path, default=Path('links.sqlite3'))
    options = parser.parse_args()
    with create_server(options.db, ('127.0.0.1', options.port)) as app:
        print(f'Shortlink Lab · http://127.0.0.1:{app.server_port}', flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
