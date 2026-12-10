"""
Bundled DIY illustrations. Pingpal ships these with the app so they work with the
internet down (exactly when someone needs to see what an Ethernet cable looks like)
and so nothing is fetched from arbitrary websites at runtime.

The model can only choose an *id* from this fixed catalog; it never supplies a
path or URL.
"""
from __future__ import annotations

from typing import Any, Dict

ILLUSTRATIONS: Dict[str, Dict[str, str]] = {
    "ethernet_cable": {"file": "ethernet_cable.svg", "caption": "An Ethernet cable and its RJ45 plug. The gold pins go into the port first, and the clip clicks into place."},
    "router_back_ports": {"file": "router_back_ports.svg", "caption": "The back of a typical router: the blue Internet/WAN port, the LAN ports for computers, and the power connector."},
    "power_cycle_router": {"file": "power_cycle_router.svg", "caption": "How to restart a router: unplug, wait 30 seconds, plug back in, wait about 2 minutes."},
    "wifi_icon": {"file": "wifi_icon.svg", "caption": "What the Wi-Fi icon looks like when connected, off, or weak."},
    "usb_ports": {"file": "usb_ports.svg", "caption": "USB-A (rectangular) and USB-C (small oval) ports."},
    "printer_paper_tray": {"file": "printer_paper_tray.svg", "caption": "Where to look on a printer: the status light and the paper tray."},
}

URL_PREFIX = "/static/illustrations/"


def illustration_ids():
    return sorted(ILLUSTRATIONS)


def show_illustration(topic: Any = None) -> Dict[str, Any]:
    key = str(topic or "").strip().lower()
    item = ILLUSTRATIONS.get(key)
    if not item:
        return {
            "success": False, "operation": "show_illustration", "read_only": True,
            "error": "I don't have a picture for that yet. Available: " + ", ".join(illustration_ids()),
            "available": illustration_ids(), "warnings": [],
        }
    return {
        "success": True, "operation": "show_illustration", "read_only": True,
        "topic": key, "image_url": URL_PREFIX + item["file"],
        "alt": item["caption"].split(".")[0], "caption": item["caption"],
        "message": item["caption"], "warnings": [],
    }
