import logging
import unittest
from unittest import mock

import web


class ProdLoggingTest(unittest.TestCase):
    def test_request_urls_stay_out_of_the_log(self):
        """urllib3 logs each url at DEBUG, and a webhook's url is its password."""
        urllib3 = logging.getLogger("urllib3")
        self.addCleanup(urllib3.setLevel, urllib3.level)
        urllib3.setLevel(logging.DEBUG)
        with mock.patch("web.debug", return_value=False), mock.patch("google.cloud.logging.Client"), \
                mock.patch("builtins.print"):
            web.configure_logging()
        self.assertFalse(logging.getLogger("urllib3.connectionpool").isEnabledFor(logging.DEBUG))


if __name__ == "__main__":
    unittest.main()
