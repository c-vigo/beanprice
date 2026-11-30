"""
A source fetching prices from https://www.swissfunddata.ch/sfdpub/investment-funds

"""
import logging
import os
import subprocess
import time
from csv import DictReader
from decimal import Decimal
from pathlib import Path
from typing import Dict, Optional

from dateutil.parser import parse
from dateutil.tz import tz

from beanprice import source

# Where downloaded fund data is cached, and for how long (in seconds)
CACHE_DIR = '/tmp'
CACHE_TTL = 24 * 60 * 60


class SfdApiError(ValueError):
    """An error from the SCIF API."""


def _validate_response(response: str, link: str) -> None:
    # Reject HTML error pages and responses missing the three header rows,
    # so they are never cached
    if response.lstrip().startswith('<'):
        raise SfdApiError('Server returned an HTML page instead of CSV data '
                          'on URL {}'.format(link))
    if len(response.splitlines()) < 4:
        raise SfdApiError('Server returned truncated CSV data '
                          'on URL {}'.format(link))


def _fetch_prices(
        fund_id: str) -> tuple[Dict[str, source.SourcePrice], Optional[source.SourcePrice]]:
    # Download file, or was it cached recently enough?
    filename = os.path.join(CACHE_DIR, 'beanprice_sfd_{}.csv'.format(fund_id))
    path = Path(filename)
    if not path.is_file() or time.time() - path.stat().st_mtime >= CACHE_TTL:
        logging.debug('Fetching data from server for fund {}'.format(fund_id))
        # Fetch the HTML workbook with curl, see PortfolioPerformance documentation
        link = 'https://www.swissfunddata.ch/sfdpub/en/funds/excelData/{}'.format(fund_id)
        try:
            response = subprocess.check_output(['curl', '-s', link]).decode("utf-8")
        except BaseException as exc:
            raise SfdApiError('Error connecting to server on URL {}'.format(link)) from exc

        # Only cache a response that looks like the expected CSV
        _validate_response(response, link)

        # Save to file for future access
        with open(path, "w", encoding='utf8') as text_file:
            text_file.write(response)

    # Read CSV file
    prices: Dict[str, source.SourcePrice] = {}
    latest_price = None

    with open(filename, 'r', encoding='utf8') as csvfile:
        reader = DictReader(
            csvfile,
            fieldnames=[
                "date",
                "ccy",
                "price",
            ],
            delimiter=";"
        )

        # This skips the first row of the CSV file.
        next(reader)
        next(reader)
        next(reader)

        for row in reader:
            the_date = parse(row["date"]).replace(tzinfo=tz.gettz('Europe/Zurich'))
            key = the_date.strftime("%Y%m%d")
            latest_price = source.SourcePrice(
                Decimal(row["price"].replace("'", '')),
                the_date,
                row["ccy"].strip()
            )
            prices[key] = latest_price

    return prices, latest_price


class Source(source.Source):

    def get_latest_price(self, ticker) -> Optional[source.SourcePrice]:
        # Fetch data
        _, latest_price = _fetch_prices(ticker)

        if latest_price is not None:
            logging.debug('Latest price: {} {}, {}'.format(
                latest_price.price,
                latest_price.time,
                latest_price.quote_currency
            ))
        return latest_price

    def get_historical_price(self, ticker, time) -> Optional[source.SourcePrice]:
        # Fetch data
        prices, _ = _fetch_prices(ticker)

        # Find relevant date
        key = time.strftime("%Y%m%d")
        if key not in prices:
            return None
        else:
            the_price = prices[key]
            logging.debug('Historical price: {} {}, {}'.format(
                the_price.price,
                the_price.time,
                the_price.quote_currency
            ))
            return the_price
