"""What the tests in a real browser (Playwright) share: a test server whose answers don't mix, and a phone's connection that
is really lost and comes back."""
import threading

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.servers.basehttp import ThreadedWSGIServer
from django.test.testcases import LiveServerThread, QuietWSGIRequestHandler


class _Request(QuietWSGIRequestHandler):
    """One request from the browser. With no connection it is closed with no answer."""

    def parse_request(self):
        if self.server.cut:
            self.close_connection = True
            return False
        return super().parse_request()


class _Server(ThreadedWSGIServer):
    """Answers one request at a time: all of them use the test's one SQLite connection, where two at the same moment read
    each other's rows and end each other's transactions (a page that breaks now and then, for no reason of its own)."""
    cut = False

    def __init__(self, address, _handler, **options):
        super().__init__(address, _Request, **options)

    def set_app(self, app):
        self.turn = threading.Lock()

        def one_at_a_time(environ, start_response):
            with self.turn:
                return app(environ, start_response)
        super().set_app(one_at_a_time)


class _ServerThread(LiveServerThread):
    server_class = _Server


class BrowserTests(StaticLiveServerTestCase):
    """Every test that opens the app in a real browser is made from this one."""
    server_thread_class = _ServerThread

    def between_answers(self):
        """`with self.between_answers():` around what a test writes while a page is open. The test has a database connection
        of its own once the browser has started, and SQLite refuses its write («database table is locked») while the server
        is still answering something the page asked for in the background."""
        return self.server_thread.httpd.turn

    def lose_connection(self, phone):
        """The browser `phone` is told that there is no connection, and the server stops answering it too: a page that is
        being closed thinks for a moment that the connection is back, and would send what waits."""
        phone.set_offline(True)
        self.server_thread.httpd.cut = True
        self.addCleanup(setattr, self.server_thread.httpd, "cut", False)   # for the next test

    def get_connection_back(self, phone):
        self.server_thread.httpd.cut = False
        phone.set_offline(False)
