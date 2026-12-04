"""Stream-safe devices: a kind from fixed tables, never the device's name.

A device's name (``FriendlyName``) is free text that a person can type
into ("<someone>'s headphones"), and hiding parts of it by pattern
cannot be proven complete. So in stream-safe mode a device is described
by values from the code's own tables only:

* Its kind, from the Windows device class and the bus (the instance id
  up to its first backslash). The bus comes first: a device on a
  Bluetooth bus is a paired device, whatever its class (a headset can
  be in the ``MEDIA`` class), and is a "Bluetooth device". The
  Bluetooth class holds both the PC's own radio and paired devices; it
  is a "Bluetooth adapter" only on a bus that shows it is built into
  the PC (see ``OWN_RADIO_BUSES``). Any other class is looked up in
  ``CLASS_KINDS``; a class not listed gives ``OTHER``.
* Its maker, from ``devicemaker``.

``safe_device`` turns a record into a ``SafeDevice``, which holds those
two table values and the three fields the rules judge by (status,
problem and numeric code). The name, the class, the bus and the
manufacturer text are left behind. ``generalize`` does that for every
record of a result.
"""

from __future__ import annotations

import dataclasses

from streammedic.devicemaker import maker_of
from streammedic.powershell import PsResult


@dataclasses.dataclass(frozen=True)
class Kind:
    """What sort of device it is, in the tool's words."""

    one: str
    many: str
    bluetooth: bool = False


BLUETOOTH_ADAPTER = Kind("Bluetooth adapter", "Bluetooth adapters", True)
BLUETOOTH_DEVICE = Kind("Bluetooth device", "Bluetooth devices", True)
OTHER = Kind("device", "devices")

_PRINTER = Kind("printer", "printers")
_STORAGE_CONTROLLER = Kind("storage controller", "storage controllers")

# Windows device classes (compared in lower case) and their kinds.
CLASS_KINDS = {
    "1394": Kind("FireWire device", "FireWire devices"),
    "audioendpoint": Kind("audio device", "audio devices"),
    "battery": Kind("battery", "batteries"),
    "biometric": Kind("biometric device", "biometric devices"),
    "camera": Kind("camera", "cameras"),
    "cdrom": Kind("CD or DVD drive", "CD or DVD drives"),
    "diskdrive": Kind("disk drive", "disk drives"),
    "display": Kind("graphics adapter", "graphics adapters"),
    "firmware": Kind("firmware device", "firmware devices"),
    "hdc": _STORAGE_CONTROLLER,
    "hidclass": Kind("input device", "input devices"),
    # Windows' Image class holds scanners as well as cameras.
    "image": Kind("imaging device", "imaging devices"),
    "infrared": Kind("infrared device", "infrared devices"),
    "keyboard": Kind("keyboard", "keyboards"),
    "media": Kind("sound device", "sound devices"),
    "modem": Kind("modem", "modems"),
    "monitor": Kind("monitor", "monitors"),
    "mouse": Kind("pointing device", "pointing devices"),
    "net": Kind("network adapter", "network adapters"),
    "ports": Kind("port", "ports"),
    "printer": _PRINTER,
    "printqueue": _PRINTER,
    "processor": Kind("processor", "processors"),
    "scsiadapter": _STORAGE_CONTROLLER,
    "sensor": Kind("sensor", "sensors"),
    "smartcardreader": Kind("smart card reader", "smart card readers"),
    "softwaredevice": Kind("software device", "software devices"),
    "system": Kind("system device", "system devices"),
    "usb": Kind("USB device", "USB devices"),
    "volume": Kind("storage volume", "storage volumes"),
    "wpd": Kind("phone or portable device", "phones or portable devices"),
}

# Every kind the tables can give.
ALL_KINDS = frozenset(
    {BLUETOOTH_ADAPTER, BLUETOOTH_DEVICE, OTHER, *CLASS_KINDS.values()}
)

# Buses a PC's own Bluetooth radio sits on (compared in lower case).
# Paired devices sit on BTHENUM, BTHLE, BTH and similar.
OWN_RADIO_BUSES = frozenset({"usb", "pci", "acpi", "sd"})

# Bluetooth buses all start with "bth" (BTH, BTHENUM, BTHLE, BTHLEDEVICE,
# BTHHFENUM and so on); compared in lower case.
BLUETOOTH_BUS_PREFIX = "bth"


# The problem codes Windows documents for a device (0 is "no problem").
PROBLEM_CODES = range(0, 58)


@dataclasses.dataclass(frozen=True)
class SafeDevice:
    """A device as stream-safe mode sees it: table values only.

    ``status`` and ``problem`` are kept as Windows gave them, because
    the rules decide from them whether the device is failing; the rules
    show only the problem code, as a number. ``code`` is the numeric
    code the collector already checked, or None.
    """

    kind: Kind
    maker: str | None
    status: object
    problem: object
    code: object = None


def _lower(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _bus_of(record: dict) -> str:
    """The bus in lower case, up to its first backslash; "" if none."""
    bus = record.get("bus")
    if not isinstance(bus, str):
        return ""
    return bus.split(chr(92), 1)[0].strip().lower()


def kind_of(record: dict) -> Kind:
    """The kind of the device in ``record``, from the tables above."""
    bus = _bus_of(record)
    device_class = _lower(record.get("class"))
    if bus.startswith(BLUETOOTH_BUS_PREFIX):
        return BLUETOOTH_DEVICE
    if device_class == "bluetooth":
        if bus in OWN_RADIO_BUSES:
            return BLUETOOTH_ADAPTER
        return BLUETOOTH_DEVICE
    return CLASS_KINDS.get(device_class, OTHER)


def safe_device(record: dict) -> SafeDevice:
    """The device in ``record`` with table values only."""
    return SafeDevice(
        kind=kind_of(record),
        maker=maker_of(record.get("manufacturer")),
        status=record.get("status"),
        problem=record.get("problem"),
        code=record.get("code"),
    )


def generalize(collected: PsResult) -> PsResult:
    """Return the devices result with each record as a ``SafeDevice``.

    A failed result is returned as it is. Records that are not
    dictionaries are dropped; the input is never changed.
    """
    if not collected.ok:
        return collected
    records = [
        safe_device(record)
        for record in collected.records
        if isinstance(record, dict)
    ]
    return dataclasses.replace(collected, records=records)
