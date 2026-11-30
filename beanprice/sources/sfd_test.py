import datetime
import os
import tempfile
import unittest
from decimal import Decimal
from unittest import mock
from dateutil import tz

from beanprice.sources import sfd
from beanprice.source import SourcePrice


FUND_ID = '12345'

VALID_CSV = '' \
    'Swiss Fund Data;;\n' \
    'Some Fund;12345;\n' \
    'Date;Currency;Price\n' \
    "2022-03-21;CHF;1'037.75\n" \
    "2022-03-22;CHF;1'040.25\n"

NEWER_CSV = VALID_CSV + "2022-03-23;CHF;1'050.00\n"

HTML_ERROR = '' \
    '<meta charset="utf-8">\n' \
    '<html><body>500 Internal Server Error</body></html>\n'


def _fetch_response(contents):
    """Return a context manager to patch the curl response."""
    return mock.patch('subprocess.check_output',
                      return_value=contents.encode('utf-8'))


class SfdPriceFetcher(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        patcher = mock.patch.object(sfd, 'CACHE_DIR', tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cache_file = os.path.join(
            tmpdir.name, 'beanprice_sfd_{}.csv'.format(FUND_ID))

    def test_valid_response(self):
        with _fetch_response(VALID_CSV):
            srcprice: SourcePrice = sfd.Source().get_latest_price(FUND_ID)
        self.assertIsInstance(srcprice, SourcePrice)
        self.assertEqual(Decimal('1040.25'), srcprice.price)
        self.assertEqual('CHF', srcprice.quote_currency)
        self.assertEqual(
            datetime.datetime(2022, 3, 22, 0, 0, 0, tzinfo=tz.gettz('Europe/Zurich')),
            srcprice.time)
        self.assertTrue(os.path.exists(self.cache_file))

    def test_error_page_raises_and_is_not_cached(self):
        with _fetch_response(HTML_ERROR):
            with self.assertRaises(sfd.SfdApiError):
                sfd.Source().get_latest_price(FUND_ID)
        self.assertFalse(os.path.exists(self.cache_file))

    def test_truncated_response_raises_and_is_not_cached(self):
        with _fetch_response('Date;Currency;Price\n'):
            with self.assertRaises(sfd.SfdApiError):
                sfd.Source().get_latest_price(FUND_ID)
        self.assertFalse(os.path.exists(self.cache_file))

    def test_fresh_cache_is_reused(self):
        with open(self.cache_file, 'w', encoding='utf8') as cache:
            cache.write(VALID_CSV)
        mtime = os.path.getmtime(self.cache_file)
        with mock.patch('beanprice.sources.sfd.time.time',
                        return_value=mtime + 3600):
            with _fetch_response(NEWER_CSV) as check_output:
                srcprice = sfd.Source().get_latest_price(FUND_ID)
        check_output.assert_not_called()
        self.assertEqual(Decimal('1040.25'), srcprice.price)

    def test_stale_cache_is_refetched(self):
        with open(self.cache_file, 'w', encoding='utf8') as cache:
            cache.write(VALID_CSV)
        mtime = os.path.getmtime(self.cache_file)
        with mock.patch('beanprice.sources.sfd.time.time',
                        return_value=mtime + 2 * 24 * 3600):
            with _fetch_response(NEWER_CSV) as check_output:
                srcprice = sfd.Source().get_latest_price(FUND_ID)
        check_output.assert_called_once()
        self.assertEqual(Decimal('1050.00'), srcprice.price)
        with open(self.cache_file, 'r', encoding='utf8') as cache:
            self.assertEqual(NEWER_CSV, cache.read())


if __name__ == '__main__':
    unittest.main()
