"""Accessibility-based interaction and independent QR decoding for the packaged app test."""
import ctypes as C
import json
import os
import re
import time
from pathlib import Path

import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi
from PIL import ImageGrab

Atspi.init()


def until(fn, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(.2)
    raise AssertionError('Timed out waiting for desktop UI')


def walk(node):
    if node is None:
        return
    yield node
    for number in range(node.get_child_count()):
        yield from walk(node.get_child_at_index(number))


def find(role, text=None):
    def lookup():
        desktop = Atspi.get_desktop(0)
        for number in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(number)
            if not app or app.get_name() != 'app.py':
                continue
            for node in walk(app):
                if node.get_role_name() == role and (text is None or text in node.get_name()):
                    return node
        return None
    return until(lookup)


def click(node):
    # The test display has one undecorated window at (0, 0). GTK4 exposes window-relative extents.
    bounds = node.get_extents(Atspi.CoordType.WINDOW)
    assert bounds.width > 0 and bounds.height > 0
    # XTest performs real mouse events in the isolated display, including checkboxes.
    x11 = C.CDLL('libX11.so.6')
    xtst = C.CDLL('libXtst.so.6')
    x11.XOpenDisplay.restype = C.c_void_p
    display = x11.XOpenDisplay(None)
    assert display
    x11.XFlush.argtypes = [C.c_void_p]
    x11.XCloseDisplay.argtypes = [C.c_void_p]
    xtst.XTestFakeMotionEvent.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_ulong]
    xtst.XTestFakeButtonEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
    xtst.XTestFakeMotionEvent(display, -1, bounds.x + bounds.width // 2, bounds.y + bounds.height // 2, 0)
    xtst.XTestFakeButtonEvent(display, 1, 1, 0)
    xtst.XTestFakeButtonEvent(display, 1, 0, 0)
    x11.XFlush(display)
    x11.XCloseDisplay(display)
    time.sleep(.25)


def decode_qr():
    image = ImageGrab.grab(xdisplay=os.environ['DISPLAY']).convert('L')
    pixels = C.create_string_buffer(image.tobytes())
    zbar = C.CDLL('libzbar.so.0')
    def configure(name, result, *args):
        fn = getattr(zbar, name)
        fn.restype = result
        fn.argtypes = args
        return fn
    ptr = C.c_void_p
    scanner = configure('zbar_image_scanner_create', ptr)()
    scan_image = configure('zbar_image_create', ptr)()
    try:
        configure('zbar_image_set_format', None, ptr, C.c_ulong)(scan_image, int.from_bytes(b'Y800', 'little'))
        configure('zbar_image_set_size', None, ptr, C.c_uint, C.c_uint)(scan_image, image.width, image.height)
        configure('zbar_image_set_data', None, ptr, ptr, C.c_ulong, ptr)(scan_image, pixels, len(image.tobytes()), None)
        assert configure('zbar_scan_image', C.c_int, ptr, ptr)(scanner, scan_image) > 0, 'No QR decoded from the visible application'
        symbol = configure('zbar_image_first_symbol', ptr, ptr)(scan_image)
        return configure('zbar_symbol_get_data', C.c_char_p, ptr)(symbol).decode()
    finally:
        configure('zbar_image_destroy', None, ptr)(scan_image)
        configure('zbar_image_scanner_destroy', None, ptr)(scanner)


if __name__ == '__main__':
    find('frame', 'FreeShow Sync')
    click(find('check box', 'Testkapelle West'))
    click(find('button', 'Jetzt synchronisieren'))
    find('label', '3 Gottesdienste geprüft und offline gespeichert')
    cache = Path(os.environ['XDG_DATA_HOME']) / 'freeshow-sync-test/cache/beta'
    manifest = json.loads((cache / 'manifest.json').read_text())
    assert set(manifest['events']) == {'nord-1', 'nord-2', 'sued-1'}
    assert len(list(cache.rglob('*.project'))) == 3
    print('Multi-location cache contains exactly three selected synthetic services', flush=True)
    # The coincident north/south event is selected by its visible location, not the timestamp alone.
    click(find('check box', 'Offline-Modus'))
    find('label', 'Offline-Modus aktiv')
    # Locate the list's label, distinct from the site-selection checkbox label.
    row = until(lambda: next((node for node in walk(find('list')) if node.get_role_name() == 'label' and node.get_name() == 'Testkirche Süd'), None))
    click(row)
    password = find('password text')
    assert password.set_text_contents(os.environ['FREESHOW_TEST_PASSWORD'])
    assert find('button', 'In FreeShow öffnen').do_action(0)
    find('label', 'Gottesdienst in FreeShow geöffnet')
    assert find('button', 'In FreeShow öffnen').do_action(0)
    find('label', 'Bereits vorhanden')
    print('Offline opening and repeated import through the packaged window passed', flush=True)
    click(find('check box', 'Remote mit Passwort aktiviert'))
    combo = until(lambda: next((node for node in walk(find('frame', 'FreeShow Sync')) if node.get_role_name() == 'combo box'
                               and re.search(r'\b\d+\.\d+\.\d+\.\d+\b', node.get_name())), None))
    name = combo.get_name()
    assert ' · ' in name, 'Test requires an available selected LAN interface'
    address = name.split(' · ')[-1]
    link = f'http://{address}:15510'
    find('label', link)
    assert decode_qr() == link
    print('Visible QR decoded independently; correct LAN URL and no password', flush=True)
    assert os.environ['FREESHOW_TEST_PASSWORD'] not in (Path(os.environ['XDG_DATA_HOME']) / 'freeshow-sync-test/settings.json').read_text()
