"""The GitHub workflows that connect to the server: a long silent step must not leave them hanging."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

WORKFLOWS = Path(settings.BASE_DIR) / ".github" / "workflows"


class ServerConnectionTests(SimpleTestCase):
    def test_every_ssh_connection_sends_a_sign_of_life(self):
        # the backup says nothing while it uploads photos: without this the connection can be cut on the way
        for name in ("deploy.yml", "rollback.yml"):
            path = WORKFLOWS / name
            if not path.exists():
                self.skipTest("the workflows aren't part of the Docker image")
            text = path.read_text(encoding="utf-8")
            connections = text.count("ssh -i ")
            self.assertGreater(connections, 0, name)
            self.assertEqual(text.count("-o ServerAliveInterval="), connections, name)
            self.assertEqual(text.count("-o ServerAliveCountMax="), connections, name)
