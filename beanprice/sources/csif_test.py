import datetime
import os
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

from dateutil import tz
from dateutil.parser import parse

from beanprice.sources import csif
from beanprice.source import MissingDate, SourcePrice


TICKER = 'CH0030849712'

VALID_HTML = '' \
    '<some gibber>' \
    '        <td>CH0030849712</td>' \
    '        <td>3084971</td>' \
    '        <td>USD</td> ' \
    '        <td>21.03.2022</td>' \
    '        <td>3037.75000</td>' \
    '<more gibber>'

NEWER_HTML = '' \
    '<some gibber>' \
    '        <td>CH0030849712</td>' \
    '        <td>3084971</td>' \
    '        <td>USD</td> ' \
    '        <td>22.03.2022</td>' \
    '        <td>3040.25000</td>' \
    '<more gibber>'

HTML_ERROR = '' \
    '<meta charset="utf-8">\n' \
    '<html><body>500 Internal Server Error</body></html>\n'


def _fetch_response(contents):
    """Return a context manager to patch the curl response."""
    return mock.patch('subprocess.check_output',
                      return_value=contents.encode('utf-8'))


class CsifPriceFetcher(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        patcher = mock.patch.object(csif, 'CACHE_DIR', tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cache_dir = tmpdir.name
        self.cache_file = os.path.join(
            tmpdir.name, 'beanprice_csif_{}.html'.format(TICKER))

    def test_error_invalid_ticker(self):
        with _fetch_response(VALID_HTML):
            with self.assertRaises(csif.CsifApiError):
                csif.Source().get_latest_price('INVALID')
        self.assertFalse(os.path.exists(
            os.path.join(self.cache_dir, 'beanprice_csif_INVALID.html')))

    def test_error_invalid_date(self):
        with _fetch_response(VALID_HTML):
            with self.assertRaises(MissingDate):
                csif.Source().get_historical_price(TICKER, parse('2050-01-01'))

    def test_valid_response(self):
        with _fetch_response(VALID_HTML):
            srcprice = csif.Source().get_latest_price(TICKER)
        self.assertIsInstance(srcprice, SourcePrice)
        self.assertEqual(Decimal('3037.75000'), srcprice.price)
        self.assertEqual('USD', srcprice.quote_currency)
        self.assertEqual(
            datetime.datetime(2022, 3, 21, 0, 0, 0,
                              tzinfo=tz.gettz('Europe/Zurich')),
            srcprice.time)
        self.assertTrue(os.path.exists(self.cache_file))

    def test_error_page_raises_and_is_not_cached(self):
        with _fetch_response(HTML_ERROR):
            with self.assertRaises(csif.CsifApiError):
                csif.Source().get_latest_price(TICKER)
        self.assertFalse(os.path.exists(self.cache_file))

    def test_fresh_cache_is_reused(self):
        with open(self.cache_file, 'w', encoding='utf8') as cache:
            cache.write(VALID_HTML)
        mtime = os.path.getmtime(self.cache_file)
        with mock.patch('beanprice.sources.csif.time.time',
                        return_value=mtime + 3600):
            with _fetch_response(NEWER_HTML) as check_output:
                srcprice = csif.Source().get_latest_price(TICKER)
        check_output.assert_not_called()
        self.assertEqual(Decimal('3037.75000'), srcprice.price)

    def test_stale_cache_is_refetched(self):
        with open(self.cache_file, 'w', encoding='utf8') as cache:
            cache.write(VALID_HTML)
        mtime = os.path.getmtime(self.cache_file)
        with mock.patch('beanprice.sources.csif.time.time',
                        return_value=mtime + 2 * 24 * 3600):
            with _fetch_response(NEWER_HTML) as check_output:
                srcprice = csif.Source().get_latest_price(TICKER)
        check_output.assert_called_once()
        self.assertEqual(Decimal('3040.25000'), srcprice.price)
        with open(self.cache_file, 'r', encoding='utf8') as cache:
            self.assertEqual(NEWER_HTML, cache.read())


if __name__ == '__main__':
    unittest.main()
