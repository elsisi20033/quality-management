"""Where the app is opened from. The browser ties a key to the address it was made on, and makes one only over https, on
an address with a name (not numbers, as 192.168.1.10)."""
import ipaddress

from django.conf import settings
from django.http.request import split_domain_port

from ..security import current


def host(request):
    """The address with no port: what the key is tied to."""
    return split_domain_port(request.get_host())[0]


def port(request):
    """The port when the address has one (the staging copy), or ""."""
    return split_domain_port(request.get_host())[1]


def _is_numbers(name):
    try:
        ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        return False
    return True


def can_work(request):
    """Can a browser use keys on this address? (localhost is let through, for trying the app on one computer.)"""
    name = host(request)
    return name == "localhost" or (request.is_secure() and not _is_numbers(name))


def offered(request):
    """Is signing in this way there: switched on in the settings, and possible on this address."""
    return current().passkeys and can_work(request)


def origins(request):
    """The app's own addresses as the browser writes them, with the port."""
    return {f"{request.scheme}://{request.get_host()}", *settings.CSRF_TRUSTED_ORIGINS}
