"""How long an MP4 video is, read from the file itself (the server has no video tools).

An MP4 is a row of boxes: 4 bytes for the box's size, 4 for its name, then what is in it. The length is in the box
«mvhd», which is inside the box «moov»."""
import struct


def _boxes(f, start, end):
    """(name, where its content starts, where it ends) of every box between two places in the file."""
    while start + 8 <= end:
        f.seek(start)
        size, name = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:   # a big box: its size is in the 8 bytes after the name
            big = f.read(8)
            if len(big) < 8:
                return
            size, head = struct.unpack(">Q", big)[0], 16
        elif size == 0:   # the last box: up to the end of the file
            size = end - start
        if size < head:
            return   # not a real box: a damaged file
        yield name, start + head, min(start + size, end)
        start += size


def _find(f, name, start, end):
    return next(((a, b) for found, a, b in _boxes(f, start, end) if found == name), None)


def seconds(f, size):
    """The video's length in seconds, or 0 when the file isn't a whole MP4. `f`: the open file, `size`: its bytes."""
    if _find(f, b"ftyp", 0, size) is None:
        return 0
    moov = _find(f, b"moov", 0, size)
    mvhd = moov and _find(f, b"mvhd", *moov)
    if not mvhd:
        return 0
    f.seek(mvhd[0])
    data = f.read(32)
    if len(data) < 32:
        return 0
    # the first byte is the version: in version 1 the dates and the length are written in 8 bytes instead of 4
    scale, length = struct.unpack(">IQ", data[20:32]) if data[0] == 1 else struct.unpack(">II", data[12:20])
    return round(length / scale) if scale else 0
