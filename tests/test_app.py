import concurrent.futures
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from app import create_server


class ShortlinkTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(self.temp) / 'test.sqlite3'
        self.start()

    def start(self):
        self.server = create_server(self.db)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def tearDown(self):
        self.stop()

    def call(self, method, path, payload=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            if payload is None:
                conn.request(method, path)
            else:
                conn.request(method, path, json.dumps(payload), {'Content-Type': 'application/json'})
            response = conn.getresponse()
            return response.status, response.getheader('Location'), response.read()
        finally:
            conn.close()

    def create(self, url='https://example.com/article', alias=''):
        return self.call('POST', '/api/links', {'url': url, 'alias': alias})

    def test_aliases_and_invalid_destinations(self):
        self.assertEqual(self.create(alias='demo')[0], 201)
        self.assertEqual(self.create(alias='demo')[0], 409)
        self.assertEqual(self.create(alias='a/b')[0], 400)
        for url in ('javascript:alert(0)', '//example.com', 'https://user@example.com',
                    'https://example.com\r\nheader: value', 'https://example.com:abc'):
            with self.subTest(url=url):
                self.assertEqual(self.create(url=url)[0], 400)
        generated = json.loads(self.create()[2])
        self.assertRegex(generated['slug'], r'^[A-Za-z0-9]{7}$')

    def test_concurrent_visits_and_persistence(self):
        self.create(alias='demo')
        path = '/r/demo'
        self.assertEqual(self.call('HEAD', path)[:2], (302, 'https://example.com/article'))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.call('GET', path + '?source=test'), range(12)))
        self.assertTrue(all(result[:2] == (302, 'https://example.com/article') for result in results))
        self.stop()
        self.start()
        stats = json.loads(self.call('GET', '/api/stats/demo')[2])
        self.assertEqual(stats['total'], 12)
        self.assertEqual(len(stats['days']), 30)
        self.assertEqual(stats['days'][-1]['count'], 12)
        self.assertEqual(sum(day['count'] for day in stats['days'][:-1]), 0)
        self.assertEqual(json.loads(self.call('GET', '/api/links')[2])[0]['total'], 12)

    def test_pages_assets_and_missing_links(self):
        self.assertIn(b'Shortlink Lab', self.call('GET', '/')[2])
        self.assertEqual(self.call('GET', '/app.js')[0], 200)
        self.assertEqual(self.call('GET', '/style.css')[0], 200)
        self.assertEqual(self.call('GET', '/r/missing')[0], 404)
        self.assertEqual(self.call('GET', '/api/stats/missing')[0], 404)


if __name__ == '__main__':
    unittest.main()
