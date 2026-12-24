"""Generate a standards-compatible QR matrix using Ubuntu's libqrencode."""
import ctypes as C


class QRcode(C.Structure):
    _fields_ = [('version', C.c_int), ('width', C.c_int), ('data', C.POINTER(C.c_ubyte))]


def matrix(text):
    library = C.CDLL('libqrencode.so.4')
    library.QRcode_encodeString8bit.argtypes = [C.c_char_p, C.c_int, C.c_int]
    library.QRcode_encodeString8bit.restype = C.POINTER(QRcode)
    library.QRcode_free.argtypes = [C.POINTER(QRcode)]
    code = library.QRcode_encodeString8bit(text.encode('utf-8'), 0, 1)
    if not code:
        raise ValueError('QR-Code konnte nicht erzeugt werden')
    try:
        width = code.contents.width
        return [[bool(code.contents.data[row * width + col] & 1) for col in range(width)] for row in range(width)]
    finally:
        library.QRcode_free(code)
