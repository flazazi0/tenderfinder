"""Coarse analytics labels only. IP geolocation by DB-IP (https://db-ip.com/).

DB-IP Lite City and ASN, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
Coordinates are rounded. The network operator may be a VPN or proxy.
"""

from functools import lru_cache
from ipaddress import IPv6Address, ip_address, ip_network


_BROWSERS = (
    ("Bot", ("bot", "spider", "crawler")),
    ("Edge", ("edg/", "edga/", "edgios/", "edge/")),
    ("Opera", ("opr/", "opera")),
    ("Samsung Internet", ("samsungbrowser/",)),
    ("Firefox", ("firefox/", "fxios/")),
    ("Chrome", ("chrome/", "crios/")),
    ("Safari", ("safari/",)),
)
_SYSTEMS = (
    ("iOS", ("iphone", "ipad", "ipod")),
    ("Android", ("android",)),
    ("ChromeOS", ("cros ",)),
    ("Windows", ("windows",)),
    ("macOS", ("macintosh", "mac os x")),
    ("Linux", ("linux",)),
)


def _family(agent, families):
    # Use fixed labels only, even for spoofed or malformed user agents.
    for label, tokens in families:
        if any(token in agent for token in tokens):
            return label
    return "Unknown"


@lru_cache(maxsize=1)
def _reader():
    """Share just the offline database reader across sessions."""
    from detector import Detector

    return Detector(
        datasets=["dbip-city", "dbip-asn"], cache_size=0,
        resolve_dns=False, include_raw=False,
    )


def _public_prefix(ip):
    if not isinstance(ip, str) or len(ip) > 45 or "%" in ip:
        return None
    try:
        address = ip_address(ip)
    except ValueError:
        return None
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    # Drop host bits before classification and lookup (/24 or /48).
    bits = 24 if address.version == 4 else 48
    prefix = ip_network((address, bits), strict=False).network_address
    if prefix.is_global and not prefix.is_multicast and not prefix.is_reserved:
        return str(prefix)
    return None


def describe(ip: str | None, user_agent: str) -> dict:
    """Return an allowlist of labels, never the IP, prefix or browser string."""
    agent = (user_agent or "")[:1024].lower()
    labels = {
        "country": "Unknown", "city": "Unknown", "lat": None, "lon": None,
        "network": "Unknown", "browser": _family(agent, _BROWSERS),
        "os": _family(agent, _SYSTEMS),
    }
    prefix = _public_prefix(ip)
    if prefix is None:
        return labels
    try:
        info = _reader().lookup(prefix, use_cache=False)
        city = (info.city_name or "").partition(" (")[0].strip()
        labels.update(
            country=info.country_name or "Unknown",
            city=city or "Unknown",
            network=info.asn_organization or "Unknown",
        )
        if city and info.coordinates:
            lat, lon = info.coordinates
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                labels.update(lat=round(lat, 1), lon=round(lon, 1))
    except Exception:
        # An absent or corrupt optional database must not interrupt browsing.
        # Reader exceptions may include input details, so never log them.
        pass
    return labels
